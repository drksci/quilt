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

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

# Kept out of every commit and every view: what an install and a test run leave behind.
IGNORED = [".venv/", "__pycache__/", ".pytest_cache/", "*.egg-info/", ".hypothesis/"]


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
    install: str
    test: str
    check: str  # what quilt runs where a merge changes a signature: the package still imports
    focus: tuple[str, ...]  # the files a replay shows
    parts: tuple[Part, ...]
    unset: tuple[str, ...] = ()  # environment variables that must not reach the tests

    @property
    def name(self) -> str:
        return self.repository.rpartition("/")[2]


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

    The tests are left out, so the parts together are all of the commit but its tests. A hunk
    that no part takes, or that two parts take, is an error in the split and says where.
    """
    files = parse(diff_between(task, source, ("tests",)))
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
    (repo / ".git" / "info" / "exclude").write_text("\n".join(IGNORED) + "\n")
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
            subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"HEAD:{path}"]).returncode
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
    last = lines[-1] if lines else ""
    found = {
        word.rstrip("s") if word.startswith("error") else word: int(n)
        for n, word in re.findall(r"(\d+) (passed|failed|errors?|skipped)", last)
    }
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
        print(found["last"])
        return 0 if found["ok"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
