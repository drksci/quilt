"""Real tasks for the benchmark: a request a maintainer fulfilled, judged by the tests its commit added.

    python3 scripts/bench_tasks.py verify KEY WORK    # check the judge on the parent and on the commit
    python3 scripts/bench_tasks.py prepare KEY WORK   # leave a repository ready for agents

Each task is a commit in the history of a widely used library. The agents are given its
request and the repository as it stood at the commit's parent, with none of the later history.
The tests the commit added or changed are withheld, as in SWE-bench: afterwards they are copied
in from the commit and run, and the task is resolved if they pass.

A task also holds a fixed split of the commit's own diff into four parts, one per agent. A
dry run applies those parts in place of a model, so the mechanics around the agents can be
measured for nothing. Where a file is shared the split gives each part some of its hunks, so
the parts genuinely meet in one file.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

# How a test run reports its results, for a task that does not say otherwise: a count and a
# word, as in "3 passed, 1 skipped". A pattern with no count counts each match as one.
TALLY = r"(?P<n>\d+) (?P<word>passed|failed|errors?|skipped|ignored)"
WORDS = {
    "pass": "passed",
    "fail": "failed",
    "skip": "skipped",
    "ignored": "skipped",
    "malformed": "failed",
    "ok": "passed",
    "not ok": "failed",
}


@dataclass(frozen=True)
class Part:
    """One agent's share of the commit: what it is told, and the hunks of the diff it applies."""

    branch: str
    told: str
    paths: dict[str, list[int] | None]  # a file to its hunks by position, or None for all of it


@dataclass(frozen=True)
class Task:
    key: str
    title: str
    repository: str
    commit: str
    parent: str
    request: str
    withheld: tuple[str, ...]
    install: str  # fetches the dependencies, and builds them where tests need a build first
    test: str  # runs the withheld tests, building what they need
    check: str  # what quilt runs where a merge changes a signature: the project still builds
    existing: str  # what an agent runs to see the existing tests of the code it changes
    deps: tuple[str, ...]  # directories in the repository that an install fills
    focus: tuple[str, ...]  # the files a replay shows
    parts: tuple[Part, ...]
    unset: tuple[str, ...] = ()  # environment variables that must not reach the tests
    ignore: tuple[str, ...] = ()  # more of what a test run leaves behind, kept out of commits
    syntax: str = ""  # a command that parses files, with `{files}`, for a scripted agent to run
    suffixes: tuple[str, ...] = ()  # the files `syntax` is run on
    summary: str = ""  # lines of the test output that hold the counts; the last line if empty
    tally: str = TALLY  # how a line of counts is read

    @property
    def name(self) -> str:
        return self.repository.rpartition("/")[2]

    @property
    def excluded(self) -> list[str]:
        """What an install and a test run leave behind: kept out of every commit and every view."""
        return [f"{path}/" for path in self.deps] + list(self.ignore)


PROXY_VARS = (
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "https_proxy",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
)

# What the tasks in Python share: a virtual environment made by uv, and pytest.
PYTHON = {
    "deps": (".venv",),
    "ignore": ("__pycache__/", ".pytest_cache/", "*.egg-info/", ".hypothesis/"),
    "syntax": ".venv/bin/python -m compileall -q {files}",
    "suffixes": (".py",),
}
PYTEST = ".venv/bin/python -m pytest -q"

# What the Git task builds with: no translations, Tcl, curl, expat, OpenSSL, Perl or Python.
GIT_BUILD = (
    "make -j4 NO_GETTEXT=1 NO_TCLTK=1 NO_CURL=1 NO_EXPAT=1 NO_OPENSSL=1 NO_PERL=1 NO_PYTHON=1 all"
)

# What the WordPress tasks share: PHPUnit 9.6 as a phar, the Yoast polyfills it needs, a test
# configuration made from the sample, and a runner that gives each branch its own database.
# The machine needs `php` (with mysqli), `curl`, `git`, `base64`, and MariaDB or MySQL running with
# a user `wp` (password `wp`) that may create databases, listening on /run/mysqld/mysqld.sock.
# A socket and not a TCP port: a view's 127.0.0.1 is its own, and a forwarded port is slow.
PHP_SETUP = r"""set -e
mkdir -p .wp-tools
[ -f .wp-tools/phpunit.phar ] || curl -fsSL -o .wp-tools/phpunit.phar https://phar.phpunit.de/phpunit-9.6.phar
[ -d .wp-tools/polyfills ] || git clone -q --depth 1 --branch 1.1.5 https://github.com/Yoast/PHPUnit-Polyfills .wp-tools/polyfills
sed -e "s#'youremptytestdbnamehere'#getenv('WP_TEST_DB')#" -e "s#'yourusernamehere'#'wp'#" \
    -e "s#'yourpasswordhere'#'wp'#" -e "s#'localhost'#'localhost:/run/mysqld/mysqld.sock'#" \
    wp-tests-config-sample.php > wp-tests-config.php
echo "define( 'WP_TESTS_PHPUNIT_POLYFILLS_PATH', __DIR__ . '/.wp-tools/polyfills' );" >> wp-tests-config.php
cat > .wp-tools/run-tests <<'RUN'
#!/bin/bash
# Runs each PHPUnit file on a database named for the branch, and prints one line of counts.
# A database this run made is dropped when it ends, however it ends; one that was there is not.
db=wp_$(git branch --show-current | tr -c 'a-z0-9\n' _)
had=$(mysql -u wp -pwp -N -e "SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name='$db'") || exit 2
mysql -u wp -pwp -e "CREATE DATABASE IF NOT EXISTS $db" || exit 2
if [ "$had" = 0 ]; then
  trap 'mysql -u wp -pwp -e "DROP DATABASE IF EXISTS $db" >/dev/null 2>&1' EXIT
  trap 'exit 143' TERM INT HUP
fi
p=0; f=0; e=0; s=0; rc=0
for t in "$@"; do
  out=$(WP_TEST_DB=$db php .wp-tools/phpunit.phar "$t" 2>&1) || rc=1
  line=$(echo "$out" | grep -E '^(OK|Tests:)' | tail -1)
  n=$(echo "$line" | grep -oE '[0-9]+ tests?|Tests: [0-9]+' | grep -oE '[0-9]+' | head -1)
  nf=$(echo "$line" | grep -oE 'Failures: [0-9]+' | grep -oE '[0-9]+'); ne=$(echo "$line" | grep -oE 'Errors: [0-9]+' | grep -oE '[0-9]+')
  ns=$(echo "$line" | grep -oE 'Skipped: [0-9]+' | grep -oE '[0-9]+')
  if [ -z "$n" ]; then e=$((e+1)); rc=1; echo "$t: $(echo "$out" | tail -1)" >&2; continue; fi
  f=$((f+${nf:-0})); e=$((e+${ne:-0})); s=$((s+${ns:-0})); p=$((p+n-${nf:-0}-${ne:-0}-${ns:-0}))
done
echo "$p passed, $f failed, $e errors, $s skipped"
exit $rc
RUN
chmod +x .wp-tools/run-tests
"""
PHP_INSTALL = "echo " + base64.b64encode(PHP_SETUP.encode()).decode() + " | base64 -d | sh"
PHP = {
    "install": PHP_INSTALL,
    "deps": (".wp-tools",),
    "ignore": ("wp-tests-config.php",),
    "syntax": "for f in {files}; do php -l $f > /dev/null || exit 1; done",
    "suffixes": (".php",),
}
RUN_TESTS = ".wp-tools/run-tests"

TASKS = {
    task.key: task
    for task in (
        Task(
            key="httpx-proxy",
            title="httpx: a single proxy argument",
            repository="encode/httpx",
            commit="f8981f3d124f9b8db9073fd5c8afa11acb55a738",
            parent="b471f01d668b9ef730e8843531b07b1c21b74c47",
            request="add a simple `proxy=` argument for the common single-proxy case, everywhere "
            "`proxies=` is accepted today, and deprecate `proxies`",
            withheld=("tests/client/test_proxies.py",),
            install="uv venv .venv && uv pip install -p .venv/bin/python -e '.[brotli,cli,http2,socks]' "
            "pytest trio trustme uvicorn chardet cryptography",
            test=".venv/bin/python -m pytest -q tests/client/test_proxies.py",
            unset=PROXY_VARS,
            check=".venv/bin/python -c 'import httpx'",
            existing=f"{PYTEST} <a test file>",
            **PYTHON,
            focus=("httpx/_client.py", "CHANGELOG.md"),
            parts=(
                Part(
                    "proxy-types",
                    "Add a `ProxyTypes` type for one proxy (a URL or a `Proxy`) in httpx/_types.py, "
                    "and let `HTTPTransport` and `AsyncHTTPTransport` take it for their `proxy` "
                    "argument, turning a URL into a `Proxy`. Import `ProxyTypes` where `Client` and "
                    "`AsyncClient` will need it.",
                    {
                        "httpx/_types.py": None,
                        "httpx/_transports/default.py": None,
                        "httpx/_client.py": [0],
                        "httpx/_api.py": [0],
                    },
                ),
                Part(
                    "client-proxy",
                    "Give `Client` a `proxy=` argument: document it, put it before `proxies`, warn "
                    "that `proxies` is deprecated, refuse both together, and use whichever was given.",
                    {"httpx/_client.py": [1, 2, 3]},
                ),
                Part(
                    "async-client-proxy",
                    "Do the same for `AsyncClient`, and rename the command line's `--proxies` "
                    "option to `--proxy`.",
                    {"httpx/_client.py": [4, 5, 6], "httpx/_main.py": None},
                ),
                Part(
                    "api-proxy-docs",
                    "Add `proxy=` to the top-level functions in httpx/_api.py, from `request` to "
                    "`delete`, and write it up in the changelog and the documentation.",
                    {
                        "httpx/_api.py": list(range(1, 20)),
                        "CHANGELOG.md": None,
                        "docs/advanced.md": None,
                        "docs/compatibility.md": None,
                        "docs/contributing.md": None,
                        "docs/troubleshooting.md": None,
                    },
                ),
            ),
        ),
        Task(
            key="click-deprecated",
            title="click: deprecate options and arguments",
            repository="pallets/click",
            commit="5961d31fb566f089ad468a5b26a32f1ebfa7f63e",
            parent="fde47b4b4f978f179b9dff34583cb2b99021f482",
            request="let me mark individual options and arguments as deprecated, like commands can "
            "be, and let `deprecated` take a string with a custom message. show it in help and warn "
            "when the thing is used",
            withheld=("tests/test_arguments.py", "tests/test_commands.py", "tests/test_options.py"),
            install="uv venv .venv && uv pip install -p .venv/bin/python -e . pytest",
            test=".venv/bin/python -m pytest -q tests/test_arguments.py tests/test_commands.py "
            "tests/test_options.py",
            check=".venv/bin/python -c 'import click'",
            existing=f"{PYTEST} <a test file>",
            **PYTHON,
            focus=("src/click/core.py", "CHANGES.rst"),
            parts=(
                Part(
                    "command-message",
                    "Let `Command.deprecated` be a string as well as a bool: show it in the help "
                    "as `help (DEPRECATED: message)` and add it to the warning printed on use.",
                    {"src/click/core.py": [0, 1, 2, 3, 4], "CHANGES.rst": None},
                ),
                Part(
                    "parameter-deprecated",
                    "Add a `deprecated` argument to `Parameter`, refuse a deprecated parameter "
                    "that is required, and print a warning when its value does not come from the "
                    "default.",
                    {"src/click/core.py": [5, 6, 7, 8, 9]},
                ),
                Part(
                    "option-deprecated",
                    "Pass `deprecated` through `Option`, add it to the option's help, and refuse "
                    "a deprecated option that prompts.",
                    {"src/click/core.py": [10, 11, 12, 13]},
                ),
                Part(
                    "argument-deprecated",
                    "Mark a deprecated `Argument` in its usage metavar.",
                    {"src/click/core.py": [14]},
                ),
            ),
        ),
        Task(
            key="click-flag-envvar",
            title="click: flag options set from the environment",
            repository="pallets/click",
            commit="9caedb9206103dfb5465e1916bc2f13b9c10c0e4",
            parent="5c1239b0116b66492cdd0848144ab3c78a04495a",
            request="flag options behave wrongly when set from an env var: values like ' true ' or "
            "'TruE' aren't recognised, and a flag with a non-boolean flag_value doesn't turn on "
            "when the env var holds that value. make default, flag_value, type and envvar agree",
            withheld=(
                "tests/test_arguments.py",
                "tests/test_basic.py",
                "tests/test_imports.py",
                "tests/test_options.py",
            ),
            install="uv venv .venv && uv pip install -p .venv/bin/python -e . 'pytest<9'",
            test=".venv/bin/python -m pytest -q tests/test_arguments.py tests/test_basic.py "
            "tests/test_imports.py tests/test_options.py",
            check=".venv/bin/python -c 'import click'",
            existing=f"{PYTEST} <a test file>",
            **PYTHON,
            focus=("src/click/core.py", "CHANGES.rst"),
            parts=(
                Part(
                    "types-bool",
                    "Make the boolean type accept values in any case and with spaces around them, "
                    "and record the change in the changelog.",
                    {"src/click/types.py": None, "CHANGES.rst": None},
                ),
                Part(
                    "flag-setup",
                    "Reconcile `default`, `flag_value` and `type` when an `Option` is made.",
                    {"src/click/core.py": [0, 1, 2, 3, 4]},
                ),
                Part(
                    "flag-envvar",
                    "Read a flag's value from its environment variable in agreement with its "
                    "`flag_value` and `type`.",
                    {"src/click/core.py": [5, 6, 7, 8]},
                ),
                Part(
                    "flag-docs",
                    "Describe how a flag option reads its environment variable in docs/options.md.",
                    {"docs/options.md": None},
                ),
            ),
        ),
        Task(
            key="attrs-converter",
            title="attrs: a converter that receives the instance and the field",
            repository="python-attrs/attrs",
            commit="f5683b852b1e7ec1f26aabbb55aad332de79066d",
            parent="0f045cd231f01716c9c81ac78fa2c237c0dd1933",
            request="add an `attrs.Converter` wrapper so a converter can also receive the instance "
            "being built and/or the field definition (`takes_self`, `takes_field`); it should work "
            "with `pipe` and on setattr too",
            withheld=(
                "tests/test_annotations.py",
                "tests/test_converters.py",
                "tests/test_make.py",
            ),
            install="uv venv .venv && uv pip install -p .venv/bin/python -e '.[tests]'",
            test=".venv/bin/python -m pytest -q tests/test_annotations.py tests/test_converters.py "
            "tests/test_make.py",
            check=".venv/bin/python -c 'import attrs'",
            existing=f"{PYTEST} <a test file>",
            **PYTHON,
            focus=("src/attr/_make.py",),
            parts=(
                Part(
                    "converter-class",
                    "Add the `Converter` class, which wraps a converter and says whether it takes "
                    "the instance and the field, and make `pipe` accept it.",
                    {"src/attr/_make.py": [0, 2, 16, 17, 18]},
                ),
                Part(
                    "converter-generated-code",
                    "Make the generated `__init__` and the generated setattr call a `Converter` with "
                    "the instance and the field when it asks for them.",
                    {"src/attr/_make.py": [1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]},
                ),
                Part(
                    "converter-exports",
                    "Export `Converter` from `attr` and `attrs`, and add it to their type stubs.",
                    {
                        "src/attr/__init__.py": None,
                        "src/attrs/__init__.py": None,
                        "src/attr/__init__.pyi": None,
                        "src/attrs/__init__.pyi": None,
                    },
                ),
                Part(
                    "converter-docs",
                    "Write `Converter` up in the documentation and the changelog.",
                    {
                        "docs/api.rst": None,
                        "docs/init.md": None,
                        "changelog.d/1267.change.md": None,
                    },
                ),
            ),
        ),
        Task(
            key="commander-help-groups",
            title="commander: named groups in the help",
            repository="tj/commander.js",
            commit="c324ea3d70e00d8cff6d14edde4366af1ed3b7c3",
            parent="00af6030686912a9101f18974d7d0189c42e2f3e",
            request="let me put options and subcommands into named groups in the help, so a program "
            "with many of them lists each under its own heading instead of one `Options:` and one "
            "`Commands:`. add `.helpGroup(heading)` for a single option or command, and "
            "`.optionsGroup(heading)` and `.commandsGroup(heading)` to set the heading for the ones "
            "added after",
            withheld=(
                "tests/command.chain.test.js",
                "tests/command.helpOption.test.js",
                "tests/helpGroup.test.js",
                "tests/option.chain.test.js",
            ),
            install="npm ci --no-audit --no-fund",
            test="npx jest tests/command.chain.test.js tests/command.helpOption.test.js "
            "tests/helpGroup.test.js tests/option.chain.test.js",
            check="node -e \"require('./index.js')\"",
            existing="npx jest <a test file>",
            deps=("node_modules",),
            ignore=("coverage/",),
            syntax="node --check {files}",
            suffixes=(".js",),
            summary=r"^Tests:",
            focus=("lib/command.js", "lib/help.js"),
            parts=(
                Part(
                    "group-methods",
                    "Give `Command` the group state and the methods: `helpGroup()` to set or read "
                    "the heading a command has in its parent's help, `commandsGroup()` and "
                    "`optionsGroup()` for the default headings of what is added later, and the two "
                    "private helpers that give a new command or option the default heading.",
                    {"lib/command.js": [0, 6]},
                ),
                Part(
                    "option-groups",
                    "Give `Option` a `helpGroup()` and a place to keep its heading, and have "
                    "`addOption`, `helpOption` and `addHelpOption` give an option the default "
                    "options heading. Turning the help option back on must also respect it.",
                    {"lib/option.js": None, "lib/command.js": [4, 7, 8, 9]},
                ),
                Part(
                    "command-groups",
                    "Have `addCommand`, `helpCommand` and `addHelpCommand` give a command the "
                    "default commands heading, and make the implicit help command carry it too.",
                    {"lib/command.js": [1, 2, 3, 5]},
                ),
                Part(
                    "help-output",
                    "Make the help print options and commands under their own headings, in the "
                    "order the groups first appear, and fall back to `Options:` and `Commands:`. "
                    "Add a working example, examples/help-groups.js, and a Help Groups section in "
                    "the Readme.",
                    {
                        "lib/help.js": None,
                        "examples/help-groups.js": None,
                        "Readme.md": None,
                    },
                ),
            ),
        ),
        Task(
            key="cobra-completion-desc",
            title="cobra: a completion type with a description helper",
            repository="spf13/cobra",
            commit="8cb30f9ca53a004a6fe88c5cfcc79ac7b24fc638",
            parent="17b6dca2ffaf6113cbd1cf433ec988fa7d63c6f3",
            request="add a `cobra.Completion` type for one shell completion and a "
            "`cobra.CompletionWithDesc(choice, description)` helper that builds one with its "
            "description, so nobody has to format `choice\\tdescription` by hand. use them in "
            "cobra's own completion code and in the docs",
            withheld=("completions_test.go",),
            install="go mod download",
            # Go's own `-skip` leaves out the one test that cannot pass for a user who is root.
            test="go test -count=1 -v -skip TestFailGen .",
            check="go build ./...",
            existing="go test -skip TestFailGen -run <a test name> .",
            deps=(),
            syntax="gofmt -e {files} >/dev/null",
            suffixes=(".go",),
            summary=r"^(--- (PASS|FAIL|SKIP)|ok\s|FAIL\s)",
            tally=r"^--- (?P<word>PASS|FAIL|SKIP)",
            focus=("completions.go", "command.go"),
            parts=(
                Part(
                    "completion-type",
                    "In completions.go add the `Completion` type, which is another name for "
                    "`string`, and `CompletionWithDesc`, which joins a choice and its description "
                    "with a tab. Make `NoFileCompletions`, `FixedCompletions` and "
                    "`AppendActiveHelp` use the new type.",
                    {"completions.go": [0, 1], "active_help.go": None},
                ),
                Part(
                    "get-completions",
                    "In `getCompletions` and the functions it returns through, use `[]Completion` "
                    "for every list of completions and `CompletionWithDesc` where a command is "
                    "listed with its short description.",
                    {"completions.go": [2, 3, 4, 5, 6, 7, 8]},
                ),
                Part(
                    "flag-completions",
                    "Do the same for the completions of flags: the flag names with their usage, "
                    "and the required flags. Make `ValidArgs`, and the help command's own "
                    "completion function, use `Completion` too.",
                    {"completions.go": [9, 10], "command.go": None},
                ),
                Part(
                    "completion-docs",
                    "In the documentation under site/content, show completion functions that "
                    "return `[]cobra.Completion` rather than `[]string`.",
                    {
                        "site/content/active_help.md": None,
                        "site/content/completions/_index.md": None,
                    },
                ),
            ),
        ),
        Task(
            key="ripgrep-max-bytes",
            title="ripgrep: a limit on the bytes searched in each file",
            repository="BurntSushi/ripgrep",
            commit="5302ffaeb2d8b582603f5c88bf352d4c631cf684",
            parent="855d9d30b551261d82912556897d0df1fe33936e",
            request="add a `--max-bytes NUM` flag that limits how many bytes ripgrep reads and "
            "searches from each file or stream, so a search for something near the top of huge "
            "files can stop early",
            withheld=("tests/max_bytes.rs", "tests/tests.rs", "tests/util.rs"),
            install="cargo test --test integration --no-run",
            test="cargo test --test integration max_bytes",
            check="cargo build",
            existing="cargo test --workspace <a test name>",
            deps=("target",),
            syntax="rustfmt --edition 2024 --emit stdout {files} >/dev/null",
            suffixes=(".rs",),
            summary=r"^test result:",
            focus=("crates/searcher/src/searcher/mod.rs", "crates/core/flags/defs.rs"),
            parts=(
                Part(
                    "flag",
                    "Define the `--max-bytes` flag with its documentation and a unit test, keep "
                    "its value in the low-level arguments, and add it to the zsh completions and "
                    "to the list of options in GUIDE.md.",
                    {
                        "crates/core/flags/defs.rs": None,
                        "crates/core/flags/lowargs.rs": None,
                        "crates/core/flags/complete/rg.zsh": None,
                        "GUIDE.md": None,
                    },
                ),
                Part(
                    "searcher-setting",
                    "Add a `max_bytes` setting to the searcher's `Config` and its builder, and "
                    "pass the flag's value from the high-level arguments to that builder.",
                    {
                        "crates/core/flags/hiargs.rs": None,
                        "crates/searcher/src/searcher/mod.rs": [0, 1, 2],
                    },
                ),
                Part(
                    "memory-map",
                    "When a file is searched through a memory map, search only its first "
                    "`max_bytes` bytes.",
                    {"crates/searcher/src/searcher/mod.rs": [3]},
                ),
                Part(
                    "readers",
                    "When a file or a stream is read rather than mapped, whether for an ordinary "
                    "search or a multi-line one, read at most `max_bytes` bytes of it, and size the "
                    "multi-line buffer to match.",
                    {"crates/searcher/src/searcher/mod.rs": [4, 5, 6]},
                ),
            ),
        ),
        Task(
            key="bat-fallback-syntax",
            title="bat: a fallback language for files it cannot identify",
            repository="sharkdp/bat",
            commit="844bfded506e99c06237472bd83a8af5af433538",
            parent="ab80bd9717448d988445841fc9634e7d7c2f8cf6",
            request="add a `--fallback-syntax <language>` option (alias `--fallback-language`) that "
            "sets the language to highlight with, but only when bat cannot work the syntax out from "
            "the file name, the syntax mappings or the first line. it must not override a syntax "
            "that was detected or an explicit `--language`, and an unknown language is an error",
            withheld=("tests/integration_tests.rs",),
            install="cargo test --test integration_tests --no-run",
            test="cargo test --test integration_tests",
            check="cargo build",
            existing="cargo test --test integration_tests <a test name>",
            deps=("target",),
            syntax="rustfmt --edition 2021 --emit stdout {files} >/dev/null",
            suffixes=(".rs",),
            summary=r"^test result:",
            focus=("src/assets.rs", "src/printer.rs"),
            parts=(
                Part(
                    "syntax-lookup",
                    "In src/assets.rs give `get_syntax` a `fallback_syntax` argument, used after "
                    "first-line detection fails (an unknown name is an `UnknownSyntax` error), "
                    "and update the test helpers in that file that call it.",
                    {"src/assets.rs": [0, 1, 2, 3, 4, 5, 6]},
                ),
                Part(
                    "config-printer",
                    "Add a `fallback_syntax` setting to `Config` and pass it to `get_syntax` "
                    "from the interactive printer.",
                    {"src/config.rs": None, "src/printer.rs": None},
                ),
                Part(
                    "cli-option",
                    "Add the `--fallback-syntax` option, with the alias `--fallback-language`, to "
                    "the command line and read it into the config.",
                    {"src/bin/bat/clap_app.rs": None, "src/bin/bat/app.rs": None},
                ),
                Part(
                    "help-docs",
                    "Describe the option in the long and short help and in the changelog.",
                    {
                        "doc/long-help.txt": None,
                        "doc/short-help.txt": None,
                        "CHANGELOG.md": None,
                    },
                ),
            ),
        ),
        Task(
            key="jq-trim",
            title="jq: trim, ltrim and rtrim",
            repository="jqlang/jq",
            commit="be437ec049bb2300731522ca93f37cd2629b4cc8",
            parent="81f4f883ac76de11ae9d99266554d31d3b7f0c0c",
            request="add `trim`, `ltrim` and `rtrim` builtins that remove whitespace from the "
            "start and end of a string, from both ends, the start only and the end only. count "
            "all the Unicode whitespace characters, not only spaces and tabs. a value that is not "
            "a string is an error that says `trim input must be a string`, for all three. add "
            "them to the manual",
            withheld=("tests/jq.test", "tests/man.test"),
            install="autoreconf -i && ./configure --disable-docs --disable-valgrind "
            "--with-oniguruma=no && make -j4",
            test="make -j4 jq >/dev/null; rc=0; for t in jqtest mantest; do "
            "NO_VALGRIND=1 sh tests/$t || rc=1; done; exit $rc",
            check="make -j4 jq",
            existing="./jq -L tests/modules --run-tests <a .test file>",
            deps=(),
            ignore=(),
            summary=r"^\d+ of \d+ tests passed",
            tally=r"(?P<n>\d+)(?: of \d+ tests)? (?P<word>passed|malformed|skipped)",
            focus=("src/builtin.c", "src/jv_unicode.c"),
            parts=(
                Part(
                    "whitespace-test",
                    "Add `jvp_codepoint_is_whitespace(int c)` to src/jv_unicode.c and declare it "
                    "in src/jv_unicode.h: true for the characters with the Unicode White_Space "
                    "property.",
                    {"src/jv_unicode.c": None, "src/jv_unicode.h": None},
                ),
                Part(
                    "trim-function",
                    "In src/builtin.c write `string_trim(jv, op)`, which strips whitespace from "
                    "the left, the right or both, returns the same string when there is nothing "
                    "to strip, and fails for a non-string with `trim input must be a string`, and "
                    "the three wrappers `f_string_trim`, `f_string_ltrim` and `f_string_rtrim`.",
                    {"src/builtin.c": [0]},
                ),
                Part(
                    "register-builtins",
                    "Register `trim`, `ltrim` and `rtrim` in the table of C builtins in "
                    "src/builtin.c.",
                    {"src/builtin.c": [1]},
                ),
                Part(
                    "manual",
                    "Document the three builtins in the manual, docs/content/manual/manual.yml, "
                    "with an example, and in the prebuilt man page jq.1.prebuilt.",
                    {
                        "docs/content/manual/manual.yml": None,
                        "jq.1.prebuilt": None,
                    },
                ),
            ),
        ),
        Task(
            key="ytdlp-exec-safe",
            title="yt-dlp: --exec refuses unsafe conversions",
            repository="yt-dlp/yt-dlp",
            commit="5faffa999fd33b373d47773e8ee639d072accec2",
            parent="7aac95eae663be82cffeaf2a8c1193a5e349e401",
            request="make `--exec` refuse output template conversions that are not safe to put in a "
            "shell command. only `i`, `d`, `f` and `q` conversions are allowed. a command with any "
            "other conversion raises `UnsafeExecExpansionError` (a `YoutubeDLError` that lives in "
            "`yt_dlp.utils`) when the `ExecPP` is made, with a message that starts `Unsafe "
            "conversion`; a default in the template (`%(title|;)q`) that has shell characters in "
            "it starts `Unsafe default`, and an unsafe `--output-na-placeholder` starts `Unsafe "
            "placeholder`. `--compat-options allow-unsafe-exec-expansion` turns the check off. "
            "document it in the help and the readme",
            withheld=("test/test_postprocessors.py",),
            install="uv venv .venv && uv pip install -p .venv/bin/python -e . 'pytest<9'",
            test=".venv/bin/python -m pytest -q test/test_postprocessors.py",
            check=".venv/bin/python -c 'import yt_dlp'",
            existing=f"{PYTEST} <a test file>",
            **PYTHON,
            focus=("yt_dlp/YoutubeDL.py", "yt_dlp/postprocessor/exec.py"),
            parts=(
                Part(
                    "error-type",
                    "Add `UnsafeExecExpansionError` to yt_dlp/utils/_utils.py, import it in "
                    "yt_dlp/__init__.py and yt_dlp/YoutubeDL.py, make the command line exit with "
                    "status 1 on it, and have `YoutubeDL` report it as an error when a "
                    "post-processor refuses its command.",
                    {
                        "yt_dlp/utils/_utils.py": None,
                        "yt_dlp/__init__.py": None,
                        "yt_dlp/YoutubeDL.py": [0, 1],
                    },
                ),
                Part(
                    "exec-check",
                    "Give `prepare_outtmpl` an `_exec` argument. When it is set, raise the error "
                    "for any conversion that is not `d`, `i`, `f` or `q`, for a default with shell "
                    "characters in it, and for an unsafe `outtmpl_na_placeholder`. Make `ExecPP` "
                    "check each of its commands that way once it has a downloader, unless the "
                    "compat option `allow-unsafe-exec-expansion` is set.",
                    {"yt_dlp/YoutubeDL.py": [2, 3, 4], "yt_dlp/postprocessor/exec.py": None},
                ),
                Part(
                    "compat-option",
                    "Add the `allow-unsafe-exec-expansion` compat option in yt_dlp/options.py, "
                    "drop it from the `youtube-dl` and `youtube-dlc` aliases, and say in the "
                    "`--exec` help which conversions are allowed.",
                    {"yt_dlp/options.py": None},
                ),
                Part(
                    "readme",
                    "Explain the `allow-unsafe-exec-expansion` compat option, and the new limit "
                    "on `--exec`, in the readme.",
                    {"README.md": None},
                ),
            ),
        ),
        Task(
            key="black-comparison-parens",
            title="black: redundant parentheses in comparisons",
            repository="psf/black",
            commit="f33c3e3c66263d4a3a0e14c722da2a4dcbd455d4",
            parent="92494b594b0b494663d1888c3937a26ae8e2cd88",
            request="in the preview style, remove redundant parentheses around the operands of a "
            'comparison, so `assert name == ("x")` and `x = (1) < (2) <= (3)` lose them. do it '
            "for literals, names, attribute access, calls, subscripts, await, lists, dicts, sets "
            "and unary operators. keep them round tuples, generators, binary operators, `and`, "
            "`or`, `not`, conditional expressions, lambdas, walrus and anything with a comment "
            "inside. make it a preview feature called `remove_redundant_comparison_parentheses` and "
            "document it",
            withheld=("tests/data/cases/preview_redundant_comparison_parentheses.py",),
            install="uv venv .venv && SETUPTOOLS_SCM_PRETEND_VERSION=0 uv pip install "
            "-p .venv/bin/python -e . 'pytest<9' pytest-xdist",
            test=".venv/bin/python -m pytest -q tests/test_format.py",
            check=".venv/bin/python -c 'import black'",
            existing=f"{PYTEST} <a test file>",
            **PYTHON,
            focus=("src/black/linegen.py", "src/black/mode.py"),
            parts=(
                Part(
                    "preview-flag",
                    "Add the `remove_redundant_comparison_parentheses` preview feature to "
                    "src/black/mode.py and the JSON schema, and describe it in the changelog and "
                    "in docs/the_black_code_style/future_style.md.",
                    {
                        "src/black/mode.py": None,
                        "src/black/resources/black.schema.json": None,
                        "CHANGES.md": None,
                        "docs/the_black_code_style/future_style.md": None,
                    },
                ),
                Part(
                    "operand-check",
                    "In src/black/linegen.py add the sets of node types that may not lose their "
                    "parentheses in a comparison and the helpers that say whether an operand is "
                    "one of them, and a `_normalize_comparison_operands` function that makes "
                    "the parentheses of each operand invisible when it may.",
                    {"src/black/linegen.py": [0, 2]},
                ),
                Part(
                    "visit-comparison",
                    "Add `visit_comparison` to the line generator, which normalises the operands "
                    "when the preview feature is on.",
                    {"src/black/linegen.py": [1]},
                ),
                Part(
                    "parens-removal",
                    "In `maybe_make_parens_invisible_in_atom` refuse to hide the parentheses of a "
                    "disallowed operand of a comparison and handle a walrus in one, and tidy the "
                    "line that wraps an over-long condition in src/black/trans.py.",
                    {"src/black/linegen.py": [3, 4], "src/black/trans.py": None},
                ),
            ),
        ),
        Task(
            key="git-branch-forked",
            title="git: branch --forked",
            repository="git/git",
            commit="876029beca8495a44e3b6c335b7fac5208e8da86",
            parent="13c7afec212fc97ce257d15601659314c6673d6c",
            request="add a `--forked <branch>` filter to `git branch --list` that shows only the "
            "branches whose upstream is the given branch. it takes a ref like `origin/main`, a "
            "remote name like `origin` for the branch its HEAD points at, or a shell-style glob "
            "like `'origin/*'`, can be given more than once to widen the filter, implies `--list`, "
            "and refuses an argument that is not a valid branch or pattern. document it",
            withheld=("t/t3200-branch.sh",),
            install=GIT_BUILD,
            test=f"{GIT_BUILD} >/dev/null && cd t && sh ./t3200-branch.sh",
            check=f"{GIT_BUILD} >/dev/null",
            existing="cd t && sh ./<a test script> -v",
            deps=(),
            summary=r"^(not )?ok ",
            tally=r"^(?P<word>not ok|ok) ",
            syntax="",
            focus=("ref-filter.c", "builtin/branch.c"),
            parts=(
                Part(
                    "filter-state",
                    "In ref-filter.h give `struct ref_filter` a `forked` list of patterns, start "
                    "and clear it, and declare `ref_filter_forked_add(filter, arg)`, which "
                    "registers one `--forked` argument and returns -1 if it is not valid.",
                    {"ref-filter.h": None, "ref-filter.c": [2]},
                ),
                Part(
                    "forked-match",
                    "In ref-filter.c write `ref_filter_forked_add` and the matching: a branch is "
                    "kept when its upstream matches a registered ref, or a glob against the "
                    "short upstream name, and apply it in `apply_ref_filter`.",
                    {"ref-filter.c": [0, 1]},
                ),
                Part(
                    "branch-option",
                    "Add the repeatable `--forked <branch>` option to `git branch`, with its "
                    "usage line, an error for an invalid argument, and make it imply `--list`.",
                    {"builtin/branch.c": None},
                ),
                Part(
                    "branch-docs",
                    "Describe `--forked` in Documentation/git-branch.adoc, in the synopsis, the "
                    "description of the listing form and the options.",
                    {"Documentation/git-branch.adoc": None},
                ),
            ),
        ),
        Task(
            key="git-add-resolved",
            title="git: add --resolved",
            repository="git/git",
            commit="94cf62176ec5e416b7748d60b59bf8f6aa6dd7b3",
            parent="341ce9229e9b5619b686ed9d169b54e33b29f594",
            request="add `git add --resolved`, which stages only the unmerged paths (limited by "
            "an optional pathspec) that have no conflict markers left in the working tree, so "
            "that after fixing conflicts the finished files can be added without picking up "
            "other modified files the way `-u` does. it must refuse to stage anything if any "
            "path still has conflict markers, work for deleted and binary files, and not be "
            "usable together with `-u` or `-A`. document it",
            withheld=("t/t2207-add-resolved.sh", "t/meson.build"),
            install=GIT_BUILD,
            test=f"{GIT_BUILD} >/dev/null && cd t && sh ./t2207-add-resolved.sh",
            check=f"{GIT_BUILD} >/dev/null",
            existing="cd t && sh ./<a test script> -v",
            deps=(),
            summary=r"^(not )?ok ",
            tally=r"^(?P<word>not ok|ok) ",
            focus=("builtin/add.c", "merge-ll.c"),
            parts=(
                Part(
                    "marker-check",
                    "In merge-ll.c add a function, declared in merge-ll.h, that says whether a "
                    "file in the working tree still has conflict marker lines.",
                    {"merge-ll.c": None, "merge-ll.h": None},
                ),
                Part(
                    "resolved-files",
                    "In builtin/add.c add the `add_resolved` setting and `add_resolved_files`, "
                    "which collects the unmerged paths that match the pathspec, refuses to stage "
                    "any if one still has conflict markers, and otherwise stages them, handling "
                    "files that were deleted.",
                    {"builtin/add.c": [0, 1, 3]},
                ),
                Part(
                    "resolved-option",
                    "Add the `--resolved` option to `cmd_add`: refuse it with `-u` and `-A`, "
                    "do not require a pathspec or add new files with it, and call "
                    "`add_resolved_files` in place of the usual add.",
                    {"builtin/add.c": [2, 4, 5, 6, 7]},
                ),
                Part(
                    "resolved-docs",
                    "Describe `--resolved` in the synopsis and the options of "
                    "Documentation/git-add.adoc.",
                    {"Documentation/git-add.adoc": None},
                ),
            ),
        ),
        Task(
            key="wp-password-hash",
            title="WordPress: bcrypt for passwords, BLAKE2b for keys",
            repository="WordPress/wordpress-develop",
            commit="f444639e0852f7c0635a09d0dcee561af22a6515",
            parent="3b5b6ed6063d576810e02848cc28fd3fac404536",
            request="passwords are still hashed with something older than half our users. switch to a "
            "modern hash, keep every existing hash working, rehash quietly when people next log in, "
            "and try not to lock out the whole user base while you're at it. the fast hash for keys "
            "is wp_fast_hash() and wp_verify_fast_hash()",
            withheld=(
                "tests/phpunit/includes/bootstrap.php",
                "tests/phpunit/includes/class-wp-fake-hasher.php",
                "tests/phpunit/tests/auth.php",
                "tests/phpunit/tests/pluggable/signatures.php",
                "tests/phpunit/tests/user/passwordHash.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/auth.php tests/phpunit/tests/pluggable/signatures.php "
            "tests/phpunit/tests/user/passwordHash.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/formatting/escHtml.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=("src/wp-includes/pluggable.php", "src/wp-includes/functions.php"),
            parts=(
                Part(
                    "fast-hash",
                    "Add `wp_fast_hash()` and `wp_verify_fast_hash()` to functions.php (BLAKE2b, with a "
                    "prefix that says which hash it is), and the first half of the changes to pluggable.php "
                    "(hashing, checking and rehash detection for user passwords).",
                    {
                        "src/wp-includes/functions.php": None,
                        "src/wp-includes/pluggable.php": [0, 1, 2, 3],
                    },
                ),
                Part(
                    "pluggable-rest",
                    "The second half of the changes to pluggable.php: the callers of the new hashing "
                    "functions in `wp_check_password()`, `wp_set_password()` and the rest.",
                    {"src/wp-includes/pluggable.php": [4, 5, 6, 7]},
                ),
                Part(
                    "keys-and-tokens",
                    "Use `wp_fast_hash()` and `wp_verify_fast_hash()` for application passwords, the "
                    "recovery mode key and user request confirmation keys.",
                    {
                        "src/wp-includes/class-wp-application-passwords.php": None,
                        "src/wp-includes/class-wp-recovery-mode-key-service.php": None,
                        "src/wp-includes/class-wp-user-request.php": None,
                    },
                ),
                Part(
                    "user-and-upgrade",
                    "Make the user API and `WP_User` accept the new hashes and rehash on login, and "
                    "migrate stored keys in the upgrade routine.",
                    {
                        "src/wp-includes/user.php": None,
                        "src/wp-includes/class-wp-user.php": None,
                        "src/wp-admin/includes/upgrade.php": None,
                    },
                ),
            ),
        ),
        Task(
            key="wp-ability-capabilities",
            title="WordPress: abilities declare the capabilities they need",
            repository="WordPress/wordpress-develop",
            commit="1881d63d198d2389b2a7e3f1ec6736acdc3aa512",
            parent="1f935706e9829a6898e29feceaf21095e0e18c2a",
            request="let abilities say which capabilities they need so the framework checks before running "
            "anything, instead of trusting every callback to remember. and show it in the rest api, "
            "because someone will ask",
            withheld=(
                "tests/phpunit/tests/abilities-api/wpAbility.php",
                "tests/phpunit/tests/abilities-api/wpGetAbilities.php",
                "tests/phpunit/tests/rest-api/wpRestAbilitiesV1ListController.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/abilities-api/wpAbility.php "
            "tests/phpunit/tests/abilities-api/wpGetAbilities.php "
            "tests/phpunit/tests/rest-api/wpRestAbilitiesV1ListController.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/abilities-api/wpAbility.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=(
                "src/wp-includes/abilities-api/class-wp-ability.php",
                "src/wp-includes/abilities-api.php",
            ),
            parts=(
                Part(
                    "ability-class",
                    "Teach `WP_Ability` the `required_capabilities` property: validate it, keep it, check it "
                    "before the permission callback, and let the callback be omitted when capabilities are "
                    "declared.",
                    {"src/wp-includes/abilities-api/class-wp-ability.php": None},
                ),
                Part(
                    "registry-and-api",
                    "Pass `required_capabilities` through registration, and add the "
                    "`has_required_capabilities` filter to `wp_get_abilities()` and the registry.",
                    {
                        "src/wp-includes/abilities-api.php": None,
                        "src/wp-includes/abilities-api/class-wp-abilities-registry.php": None,
                    },
                ),
                Part(
                    "rest-list",
                    "Show `required_capabilities` in the REST abilities collection and let the collection "
                    "filter on `has_required_capabilities`.",
                    {
                        "src/wp-includes/rest-api/endpoints/class-wp-rest-abilities-v1-list-controller.php": None
                    },
                ),
                Part(
                    "core-abilities",
                    "Declare the required capabilities of the abilities core registers.",
                    {
                        "src/wp-includes/abilities.php": None,
                        "src/wp-includes/abilities/class-wp-abilities-settings.php": None,
                    },
                ),
            ),
        ),
        Task(
            key="wp-secrets-hardening",
            title="WordPress: three holes in the Secrets API",
            repository="WordPress/wordpress-develop",
            commit="9f50c08c0a4cc28301aba501367359d45ad71287",
            parent="74413573134d15fbdf3a0e2c223546f8ccf06eb3",
            request="the secrets api has three holes: a name with a trailing newline shares a row with its "
            "sibling, secret values can leak into stack traces, and the settings screen will let anyone "
            "overwrite the root key. close all three, quietly",
            withheld=(
                "tests/phpunit/tests/secrets/wpSecretsValidateName.php",
                "tests/phpunit/tests/secrets/wpSetSecretAndWpGetSecret.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/secrets/wpSecretsValidateName.php "
            "tests/phpunit/tests/secrets/wpSetSecretAndWpGetSecret.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/secrets/wpSecretsValidateName.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=("src/wp-includes/secrets.php", "src/wp-admin/options.php"),
            parts=(
                Part(
                    "secret-names",
                    "Make `wp_secrets_validate_name()` and the functions in secrets.php refuse a name "
                    "that ends in a newline.",
                    {"src/wp-includes/secrets.php": [0, 1, 2, 3]},
                ),
                Part(
                    "sensitive-parameters",
                    "Mark every parameter that receives a secret value or key material as sensitive in "
                    "the cipher and the libsodium provider, so it stays out of stack traces.",
                    {
                        "src/wp-includes/secrets/class-wp-secrets-cipher.php": None,
                        "src/wp-includes/secrets/class-wp-secrets-libsodium-provider.php": None,
                    },
                ),
                Part(
                    "interfaces-and-providers",
                    "Mark the same parameters sensitive on the keyring and provider interfaces and the "
                    "other providers.",
                    {
                        "src/wp-includes/secrets/interface-wp-secrets-keyring.php": None,
                        "src/wp-includes/secrets/interface-wp-secrets-provider.php": None,
                        "src/wp-includes/secrets/class-wp-secrets-broken-keyring.php": None,
                        "src/wp-includes/secrets/class-wp-secrets-broken-provider.php": None,
                        "src/wp-includes/secrets/class-wp-secrets-config-key-provider.php": None,
                    },
                ),
                Part(
                    "root-key-field",
                    "On the All Settings screen, show the root key field masked and disabled, and leave "
                    "it out of what the screen saves.",
                    {"src/wp-admin/options.php": None},
                ),
            ),
        ),
        Task(
            key="wp-script-tag-helper",
            title="WordPress: one careful helper for stripping script tags",
            repository="WordPress/wordpress-develop",
            commit="8c0adc93df9501da684fef9c53cbc9de8c2ea487",
            parent="4baf0a1eda8df99c8f6c9c57ee4d796962f5626e",
            request="we strip script tags off captured javascript with a regex in six places and hope. write "
            "one careful helper, wp_remove_surrounding_empty_script_tags(), that does it properly "
            "and complains when it is misused, and use it everywhere",
            withheld=(
                "tests/phpunit/tests/customize/manager.php",
                "tests/phpunit/tests/dependencies/scripts.php",
                "tests/phpunit/tests/dependencies/wpRemoveSurroundingEmptyScriptTags.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/dependencies/wpRemoveSurroundingEmptyScriptTags.php "
            "tests/phpunit/tests/dependencies/scripts.php tests/phpunit/tests/customize/manager.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/dependencies/wpInlineScriptTag.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=("src/wp-includes/script-loader.php", "src/wp-includes/functions.php"),
            parts=(
                Part(
                    "helper",
                    "Add `wp_remove_surrounding_empty_script_tags()` to script-loader.php, with the "
                    "wrong-use warning and the clarifying comments, and the matching phpcs rule.",
                    {"src/wp-includes/script-loader.php": None, "phpcs.xml.dist": None},
                ),
                Part(
                    "customizer-and-login",
                    "Call `wp_remove_surrounding_empty_script_tags()` where the Customizer manager and "
                    "the login screen print captured scripts.",
                    {
                        "src/wp-includes/class-wp-customize-manager.php": None,
                        "src/wp-login.php": None,
                    },
                ),
                Part(
                    "widgets",
                    "Call `wp_remove_surrounding_empty_script_tags()` in the archives and categories "
                    "widgets.",
                    {
                        "src/wp-includes/widgets/class-wp-widget-archives.php": None,
                        "src/wp-includes/widgets/class-wp-widget-categories.php": None,
                    },
                ),
                Part(
                    "theme-and-functions",
                    "Call `wp_remove_surrounding_empty_script_tags()` in functions.php, theme.php and "
                    "theme-templates.php.",
                    {
                        "src/wp-includes/functions.php": None,
                        "src/wp-includes/theme.php": None,
                        "src/wp-includes/theme-templates.php": None,
                    },
                ),
            ),
        ),
        Task(
            key="wp-unicode-email",
            title="WordPress: unicode email addresses",
            repository="WordPress/wordpress-develop",
            commit="2001ef14e6bada1575d2e8b144efff4ce9c01dab",
            parent="6939aa7d2450c2e8fcdd111381b41d2492f8529a",
            request="email addresses with non-ascii characters get rejected as invalid. make the checking and "
            "the cleaning accept them, without letting through the things we reject for good reasons",
            withheld=(
                "tests/phpunit/tests/auth.php",
                "tests/phpunit/tests/formatting/antispambot.php",
                "tests/phpunit/tests/formatting/isEmail.php",
                "tests/phpunit/tests/formatting/sanitizeEmail.php",
                "tests/phpunit/tests/privacy/wpCreateUserRequest.php",
                "tests/phpunit/tests/rest-api/rest-comments-controller.php",
                "tests/phpunit/tests/wp-email-address/wpEmailAddress.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/wp-email-address/wpEmailAddress.php "
            "tests/phpunit/tests/formatting/isEmail.php tests/phpunit/tests/formatting/sanitizeEmail.php "
            "tests/phpunit/tests/formatting/antispambot.php tests/phpunit/tests/privacy/wpCreateUserRequest.php "
            "tests/phpunit/tests/auth.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/formatting/isEmail.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=("src/wp-includes/formatting.php", "src/wp-includes/class-wp-email-address.php"),
            parts=(
                Part(
                    "email-class",
                    "Add the new `WP_Email_Address` class (parsing, normalising and validating an address, "
                    "unicode included) and load it in wp-settings.php.",
                    {
                        "src/wp-includes/class-wp-email-address.php": None,
                        "src/wp-settings.php": None,
                    },
                ),
                Part(
                    "is-email",
                    "Make `is_email()` and the nearby formatting.php functions use `WP_Email_Address`.",
                    {"src/wp-includes/formatting.php": [1, 2]},
                ),
                Part(
                    "sanitize-email",
                    "Make `sanitize_email()` in formatting.php use `WP_Email_Address`.",
                    {"src/wp-includes/formatting.php": [3]},
                ),
                Part(
                    "filters-and-usernames",
                    "Register the new email filters in default-filters.php and adjust `sanitize_user()`.",
                    {
                        "src/wp-includes/default-filters.php": None,
                        "src/wp-includes/formatting.php": [0],
                    },
                ),
            ),
        ),
        Task(
            key="wp-theme-has-theme-json",
            title="WordPress: one public answer to 'does this theme have a theme.json'",
            repository="WordPress/wordpress-develop",
            commit="6a9e92dc76e397737cdf5f2322c2540eacaf0c45",
            parent="410889469f29a39c308619c7437d8a7520575860",
            request="every plugin asks whether the active theme has a theme.json and each one gets it wrong in "
            "its own way. give them one public function for it, wp_theme_has_theme_json(), and use it "
            "wherever core guesses",
            withheld=(
                "tests/phpunit/data/themedir1/block-theme-child-no-theme-json/style.css",
                "tests/phpunit/data/themedir1/default-child-no-theme-json/style.css",
                "tests/phpunit/includes/abstract-testcase.php",
                "tests/phpunit/tests/theme/themeDir.php",
                "tests/phpunit/tests/theme/wpThemeHasThemeJson.php",
                "tests/phpunit/tests/theme/wpThemeJsonResolver.php",
                "tests/phpunit/tests/webfonts/wpThemeJsonWebfontsHandler.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/theme/wpThemeHasThemeJson.php "
            "tests/phpunit/tests/theme/themeDir.php tests/phpunit/tests/webfonts/wpThemeJsonWebfontsHandler.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/theme/themeDir.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=(
                "src/wp-includes/global-styles-and-settings.php",
                "src/wp-includes/class-wp-theme-json-resolver.php",
            ),
            parts=(
                Part(
                    "define-it",
                    "Add `wp_theme_has_theme_json()` (cached, for the active theme) in "
                    "global-styles-and-settings.php, make the resolver's own check call it and deprecate "
                    "the old one, and clear its cache where themes switch.",
                    {
                        "src/wp-includes/global-styles-and-settings.php": None,
                        "src/wp-includes/class-wp-theme-json-resolver.php": None,
                        "src/wp-includes/load.php": None,
                        "src/wp-includes/default-filters.php": None,
                    },
                ),
                Part(
                    "admin-callers",
                    "Call `wp_theme_has_theme_json()` in the editor screens and the block editor and "
                    "block patterns code instead of the old check.",
                    {
                        "src/wp-admin/edit-form-blocks.php": None,
                        "src/wp-admin/site-editor.php": None,
                        "src/wp-includes/block-editor.php": None,
                        "src/wp-includes/block-patterns.php": None,
                    },
                ),
                Part(
                    "template-callers",
                    "Call `wp_theme_has_theme_json()` in the block template, theme template and layout "
                    "support code.",
                    {
                        "src/wp-includes/block-template-utils.php": None,
                        "src/wp-includes/theme-templates.php": None,
                        "src/wp-includes/block-supports/layout.php": None,
                    },
                ),
                Part(
                    "multisite-and-scripts",
                    "Call `wp_theme_has_theme_json()` in the multisite blog switching code and the "
                    "script loader.",
                    {
                        "src/wp-includes/ms-blogs.php": None,
                        "src/wp-includes/script-loader.php": None,
                    },
                ),
            ),
        ),
        Task(
            key="wp-template-revisions",
            title="WordPress: revisions and autosaves for templates in the REST API",
            repository="WordPress/wordpress-develop",
            commit="1f51e1f4f6c81238fffed706ff165795ea34d522",
            parent="a9bb470f8b20fb10848666942ac55b796cf6f9bc",
            request="templates and template parts are named by theme and slug, not by number, so their "
            "revisions and autosaves in the rest api don't work. make them work",
            withheld=(
                "tests/phpunit/tests/post/wpPostType.php",
                "tests/phpunit/tests/rest-api/rest-schema-setup.php",
                "tests/phpunit/tests/rest-api/wpRestTemplateAutosavesController.php",
                "tests/phpunit/tests/rest-api/wpRestTemplateRevisionsController.php",
            ),
            test=f"{RUN_TESTS} tests/phpunit/tests/rest-api/wpRestTemplateRevisionsController.php "
            "tests/phpunit/tests/rest-api/wpRestTemplateAutosavesController.php",
            check=f"{RUN_TESTS} tests/phpunit/tests/rest-api/wpRestTemplatesController.php",
            existing=f"{RUN_TESTS} <a test file>",
            **PHP,
            focus=("src/wp-includes/post.php", "src/wp-includes/class-wp-post-type.php"),
            parts=(
                Part(
                    "post-type-support",
                    "Let a post type register its own revisions and autosave REST controllers "
                    "(`revisions_rest_controller`, `autosave_rest_controller`) in `WP_Post_Type`, and set "
                    "them for templates and template parts where post.php registers them.",
                    {
                        "src/wp-includes/class-wp-post-type.php": None,
                        "src/wp-includes/post.php": [0, 1, 2, 3, 4, 5],
                    },
                ),
                Part(
                    "registration",
                    "Use those controllers when routes are registered (`get_post_types`, rest-api.php), "
                    "load the new classes in wp-settings.php, and let "
                    "`_build_block_template_result_from_post()` take a revision.",
                    {
                        "src/wp-includes/post.php": [6, 7],
                        "src/wp-includes/rest-api.php": None,
                        "src/wp-settings.php": None,
                        "src/wp-includes/block-template-utils.php": None,
                    },
                ),
                Part(
                    "autosaves",
                    "Add the template autosaves controller, with the template controller's response shape "
                    "and permission checks, and adjust the shared autosaves and templates controllers.",
                    {
                        "src/wp-includes/rest-api/endpoints/class-wp-rest-template-autosaves-controller.php": None,
                        "src/wp-includes/rest-api/endpoints/class-wp-rest-autosaves-controller.php": None,
                        "src/wp-includes/rest-api/endpoints/class-wp-rest-templates-controller.php": None,
                    },
                ),
                Part(
                    "revisions",
                    "Add the template revisions controller, with a URL pattern that names a template by "
                    "slug and the template controller's response shape and permissions.",
                    {
                        "src/wp-includes/rest-api/endpoints/class-wp-rest-template-revisions-controller.php": None
                    },
                ),
            ),
        ),
    )
}


def git(repo: Path | str, *args: str, stdin: str | None = None) -> str:
    """Run Git in a repository and return what it printed. A failure says what was asked."""
    done = subprocess.run(
        ["git", "-C", str(repo), *args], input=stdin, capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed in {repo}: {done.stderr.strip()[-400:]}")
    return done.stdout


def sh(command: str, cwd: Path | str) -> subprocess.CompletedProcess:
    return subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True, check=False)


def clone(task: Task, clones: Path) -> Path:
    """The task's repository, cloned in full: a clone without file contents cannot be fetched from."""
    here = clones / task.name
    if not here.exists():
        clones.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(
            [
                "git",
                "clone",
                "-q",
                f"https://github.com/{task.repository}",
                str(here),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode:
            raise RuntimeError(f"Could not clone {task.repository}: {done.stderr.strip()[-300:]}")
    for rev in (task.parent, task.commit):
        if subprocess.run(
            ["git", "-C", str(here), "cat-file", "-e", f"{rev}^{{commit}}"]
        ).returncode:
            git(here, "fetch", "-q", "origin")
    return here


def parse(diff: str) -> dict[str, tuple[str, list[str]]]:
    """A diff as each file's header and its hunks, in the order Git gave them."""
    out: dict[str, tuple[str, list[str]]] = {}
    for block in re.split(r"(?m)^(?=diff --git )", diff):
        if not block.strip():
            continue
        head, *hunks = re.split(r"(?m)^(?=@@ )", block)
        out[re.match(r"diff --git a/.* b/(.*)", head).group(1)] = (head, hunks)
    return out


def diff_between(task: Task, source: Path, omit: tuple[str, ...]) -> str:
    """The commit's diff, with some paths left out."""
    leave = [f":(exclude){path}" for path in omit]
    return git(source, "diff", "--binary", "-U3", task.parent, task.commit, "--", ".", *leave)


def patches(task: Task, source: Path) -> dict[str, str]:
    """Each part as a patch: its whole files and its chosen hunks of the commit's diff.

    The withheld tests and the tests directory are left out, so the parts together are all of
    the commit but its tests. A hunk
    that no part takes, or that two parts take, is an error in the split and says where.
    """
    files = parse(diff_between(task, source, ("tests", *task.withheld)))
    taken: dict[str, set[int]] = {path: set() for path in files}
    out = {}
    for part in task.parts:
        text = ""
        for path, picks in part.paths.items():
            if path not in files:
                raise ValueError(
                    f"{task.key}: part {part.branch} names {path}, which is not in the diff."
                )
            head, hunks = files[path]
            chosen = range(len(hunks)) if picks is None else picks
            twice = taken[path] & set(chosen)
            if twice or any(i >= len(hunks) for i in chosen):
                raise ValueError(
                    f"{task.key}: part {part.branch} takes hunks {sorted(twice)} of {path} that do not exist or belong to another part."
                )
            taken[path] |= set(chosen)
            text += head + "".join(hunks[i] for i in sorted(chosen))
        out[part.branch] = text
    for path, (_, hunks) in files.items():
        if taken[path] != set(range(len(hunks))):
            raise ValueError(
                f"{task.key}: no part takes hunks {sorted(set(range(len(hunks))) - taken[path])} of {path}."
            )
    return out


def prepare(task: Task, work: Path, clones: Path) -> Path:
    """A repository at the task's parent, on `main`, with its dependencies installed.

    It holds the history up to the parent and nothing later, so an agent cannot look the
    answer up. The withheld tests are as they were at the parent. Nothing is committed.
    """
    source, repo = clone(task, clones), work / task.key / "repo"
    shutil.rmtree(repo.parent, ignore_errors=True)
    repo.mkdir(parents=True)
    ref = f"refs/bench/{task.key}"
    git(source, "update-ref", ref, task.parent)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "fetch", "-q", "--no-tags", str(source), ref)
    git(repo, "checkout", "-q", "-B", "main", "FETCH_HEAD")
    git(repo, "config", "user.name", "bench")
    git(repo, "config", "user.email", "bench@localhost")
    (repo / ".git" / "info" / "exclude").write_text("\n".join(task.excluded) + "\n")
    done = sh(task.install, repo)
    if done.returncode:
        raise RuntimeError(
            f"The install for {task.key} failed: {(done.stdout + done.stderr).strip()[-500:]}"
        )
    return repo


def without(task: Task) -> str:
    """What goes in front of a test command to take the task's unwanted variables out of it."""
    return "env " + "".join(f"-u {name} " for name in task.unset) if task.unset else ""


def command(task: Task) -> str:
    """The task's test command, run without the variables that would upset it."""
    return without(task) + task.test


def judge(task: Task, repo: Path, source: Path) -> dict:
    """Run the withheld tests, as the commit has them, on the repository as it is now.

    They are copied in over whatever is there and put back afterwards, so the tree is left as
    it was found.
    """
    saved = {}
    for path in task.withheld:
        saved[path] = (
            subprocess.run(
                ["git", "-C", str(repo), "cat-file", "-e", f"HEAD:{path}"], capture_output=True
            ).returncode
            == 0
        )
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(git(source, "show", f"{task.commit}:{path}"))
    started = time.perf_counter()
    try:
        done = sh(command(task), repo)
    finally:
        for path, tracked in saved.items():
            if tracked:
                git(repo, "checkout", "-q", "HEAD", "--", path)
            else:
                (repo / path).unlink()
    lines = [line for line in (done.stdout + done.stderr).strip().splitlines() if line.strip()]
    counted = [line for line in lines if re.search(task.summary, line)] if task.summary else []
    counted = counted or lines[-1:]
    last = counted[-1] if counted else ""
    found: dict[str, int] = {}
    for line in counted:
        for match in re.finditer(task.tally, line):
            word = match["word"].lower()
            word = "error" if word.startswith("error") else WORDS.get(word, word)
            found[word] = found.get(word, 0) + int(match.groupdict().get("n") or 1)
    return {
        "ok": done.returncode == 0,
        "passed": found.get("passed", 0),
        "failed": found.get("failed", 0),
        "errors": found.get("error", 0),
        "skipped": found.get("skipped", 0),
        "last": last,
        "seconds": round(time.perf_counter() - started, 1),
    }


def verify(task: Task, work: Path, clones: Path) -> dict:
    """Judge a repository at the parent, which must fail, and with the commit applied, which must pass."""
    repo, source = prepare(task, work, clones), clone(task, clones)
    parent = judge(task, repo, source)
    git(
        repo,
        "apply",
        "--binary",
        "--whitespace=nowarn",
        "-",
        stdin=diff_between(task, source, task.withheld),
    )
    commit = judge(task, repo, source)
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")
    clean = not git(repo, "status", "--porcelain").strip()
    return {"task": task.key, "parent": parent, "commit": commit, "restored": clean}


def main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["prepare", "verify", "judge"])
    parser.add_argument("key", choices=sorted(TASKS))
    parser.add_argument("where", help="the working directory, or for judge the repository")
    parser.add_argument("--clones", default=str(Path(tempfile.gettempdir()) / "quilt-bench-clones"))
    given = parser.parse_args(argv)
    task, clones = TASKS[given.key], Path(given.clones)
    if given.action == "prepare":
        print(prepare(task, Path(given.where), clones))
    elif given.action == "verify":
        print(json.dumps(verify(task, Path(given.where), clones), indent=1))
    else:
        found = judge(task, Path(given.where), clone(task, clones))
        counts = {k: found[k] for k in ("passed", "failed", "errors", "skipped")}
        print(json.dumps(counts))  # then the test run's own last line, which is what a reader sees
        print(found["last"])
        return 0 if found["ok"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
