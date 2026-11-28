"""The command line itself: version, usage errors, -C, init, brief and survey."""

import re

from conftest import without_notice

COMMANDS = [
    "status",
    "switch",
    "run",
    "clean",
    "lock",
    "assign",
    "locks",
    "unlock",
    "merge",
    "plan",
    "init",
    "brief",
    "mcp",
    "survey",
    "units",
]


def test_version_prints_a_version_number(quilt):
    done = quilt("--version")
    assert done.code == 0
    assert re.fullmatch(r"(git[- ]quilt )?\d+\.\d+\.\d+\S*", done.out.strip())


def test_no_command_is_a_usage_error(quilt):
    done = quilt()
    assert done.code == 2
    assert "usage" in done.err.lower() and done.out == ""


def test_an_unknown_command_is_a_usage_error_that_names_it(quilt):
    done = quilt("bogus")
    assert done.code == 2
    assert "bogus" in done.err and done.out == ""


def test_help_lists_every_command_and_each_command_answers_help(quilt):
    done = quilt("--help")
    assert done.code == 0
    for name in COMMANDS:
        assert name in done.out
    for name in COMMANDS:
        assert quilt(name, "--help").code == 0, name


def test_a_missing_required_argument_is_a_usage_error(quilt):
    for args in (["run"], ["merge"], ["clean"], ["switch"], ["lock"], ["plan"]):
        done = quilt(*args)
        assert done.code == 2 and "usage" in done.err.lower(), args


def test_a_flag_with_a_value_it_does_not_allow_is_a_usage_error(quilt):
    assert quilt("run", "b", "--tier", "bogus", "--", "true").code == 2
    assert quilt("status", "--bogus").code == 2


def test_outside_a_repository_the_error_says_to_pass_dash_c(repo, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    done = repo.quilt("status", cwd=outside)
    assert done.code == 1
    assert "not a Git repository" in done.err and "-C" in done.err


def test_dash_c_names_the_repository_from_anywhere(repo, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    repo.edit("b", "echo x >> notes.txt")
    done = repo.quilt("-C", str(repo.path), "status", cwd=outside)
    assert done.code == 0 and "b  1 edit" in done.out
    assert repo.quilt("-C", str(repo.path), "locks", cwd=outside).out.strip() == "no locks"


def test_a_subdirectory_of_the_repository_works_like_its_root(repo):
    repo.edit("b", "echo x >> notes.txt")
    done = repo.quilt("status", cwd=repo.path / "src")
    assert done.code == 0 and "b  1 edit" in done.out


def test_a_repository_with_no_commit_is_told_to_make_one(empty_repo):
    done = empty_repo.quilt("run", "b", "--", "true")
    assert done.code == 1 and "no commit yet" in done.err and "Make a first commit" in done.err


def test_status_init_and_brief_in_a_repository_with_no_commit_say_so_as_run_does(empty_repo):
    for command in ("status", "init", "brief"):
        done = empty_repo.quilt(command)
        assert done.code == 1 and "no commit yet" in done.err and "Make a first commit" in done.err
        assert "ambiguous argument" not in done.err and "Git does not know" not in done.err


def test_init_reports_what_it_found_and_writes_nothing(repo):
    repo.write("AGENTS.md", "Run `make test` before a commit.\n")
    repo.write("scripts/check", "#!/bin/sh\nexit 0\n", 0o755)
    repo.write(".github/workflows/ci.yml", "on: push\n")
    repo.commit("rules")
    before = (repo.git("for-each-ref"), (repo.path / ".git" / "quilt").exists())
    done = repo.quilt("init")
    assert done.code == 0
    assert f"quilt in {repo.path.resolve()}" in done.out
    assert re.search(r"shared with views\s+\.venv, node_modules", done.out)
    assert re.search(r"rule files found\s+AGENTS.md", done.out)
    assert re.search(r"check command\s+scripts/check", done.out)
    assert "Nothing was written" in done.out
    assert "git quilt run BRANCH -- COMMAND" in done.out
    assert (repo.git("for-each-ref"), (repo.path / ".git" / "quilt").exists()) == before
    assert repo.git("status", "--porcelain") == ""


def test_init_json_gives_the_same_facts_as_data(repo):
    repo.write("AGENTS.md", "Run `make test` before a commit.\n")
    repo.write("Makefile", "test:\n\ttrue\n")
    repo.write("scripts/check", "#!/bin/sh\nexit 0\n", 0o755)
    repo.write(".github/workflows/ci.yml", "on: push\n")
    repo.commit("rules")
    found = repo.json("init", "--json")
    assert found["repository"] == str(repo.path.resolve())
    assert found["tracked_files"] == len(repo.git("ls-files").splitlines())
    assert found["branch"] == "main"
    assert found["view"] in ("overlay", "clone", "copy", "checkout")
    assert found["untracked_at_top"] == [".venv", "node_modules"]
    assert found["rule_files"] == ["AGENTS.md"]
    assert found["tool_directories"] == [".github"]
    assert found["workflows"] == [".github/workflows/ci.yml"]
    assert found["check_commands"][0] == "scripts/check"
    assert "make test" in found["check_commands"]
    assert found["tasks"] == 0


def test_init_counts_the_branches_in_flight(repo):
    repo.edit("one", "echo x >> notes.txt")
    repo.edit("two", "echo y >> CHANGES.md")
    assert repo.json("init", "--json")["tasks"] == 2
    assert re.search(r"branches in flight\s+2", repo.quilt("init").out)


def test_brief_outside_a_view_says_how_to_start_and_merge(repo):
    done = repo.quilt("brief")
    assert done.code == 0
    assert "`git quilt run BRANCH -- COMMAND`" in done.out
    assert "`git quilt merge BRANCH`" in done.out
    assert "`git quilt status`" in done.out
    assert "none were found" in done.out
    assert "You are on branch" not in done.out


def test_brief_names_the_rule_files_and_check_commands_the_repository_has(repo):
    repo.write("CONTRIBUTING.md", "Run `pytest -q` first.\n")
    repo.write("scripts/check", "#!/bin/sh\nexit 0\n", 0o755)
    repo.write(".github/workflows/ci.yml", "on: push\n")
    repo.commit("rules")
    out = repo.quilt("brief").out
    assert "`CONTRIBUTING.md`" in out
    assert "`.github/workflows/ci.yml`" in out
    assert "`scripts/check`" in out and "`pytest -q`" in out
    assert "none were found" not in out


def test_brief_says_where_a_locked_path_comes_from(repo):
    assert "`git quilt locks`" in repo.quilt("brief").out


def history(repo, base_only=False):
    """Commits in three languages: a unit added, a body changed, a signature changed."""
    steps = [
        ("lib.py", lambda t: t + "\n\ndef gamma(x):\n    return x\n", "add gamma"),
        ("lib.py", lambda t: t.replace("x * 2", "x * 3"), "change a body"),
        ("app.js", lambda t: t.replace("greet(name)", "greet(name, other)"), "change a signature"),
        ("src/lib.rs", lambda t: t + "\npub fn mul(a: i32) -> i32 {\n    a\n}\n", "add mul"),
    ]
    for name, change, message in steps[: 1 if base_only else None]:
        repo.write(name, change((repo.path / name).read_text()))
        repo.commit(message)


def test_survey_prints_a_report_of_how_history_collides(repo):
    history(repo)
    done = repo.quilt("survey")
    assert done.code == 0
    assert re.search(r"^5 commits, window of 8, \d+ pairs", done.out)
    assert "by file" in done.out and "by unit" in done.out and "by kind" in done.out
    for kind in ("code", "list", "derived", "opaque"):
        assert re.search(rf"^\s+{kind}\s+\d+\s+\d+\s+\d+", done.out, re.M)
    assert "shape of commits" in done.out


def test_survey_json_gives_the_raw_counts(repo):
    history(repo)
    found = repo.json("survey", "--json")
    assert found["commits"] == 5 and found["window"] == 8
    assert found["pairs"] == 10 and found["edge_change_commits"] >= 1
    assert set(found["files_by_kind"]) == {"code", "list", "derived", "opaque"}
    assert set(found["shapes"]) == {"no code", "interiors only", "adds a unit", "changes an edge"}
    assert found["shapes"]["changes an edge"] >= 1


def test_survey_reads_only_as_many_commits_as_asked_in_the_window_given(repo):
    history(repo)
    done = repo.quilt("survey", "-n", "3", "-w", "2")
    assert re.search(r"^3 commits, window of 2, 2 pairs", done.out)
    assert repo.json("survey", "--json", "--commits", "3", "--window", "2")["commits"] == 3


def test_survey_reads_history_from_the_revision_named(repo):
    history(repo)
    assert repo.json("survey", "HEAD~2", "--json")["commits"] == 3


def test_survey_with_too_little_history_says_to_raise_n(repo):
    done = repo.quilt("survey")
    assert done.code == 1 and "fewer than two commits" in done.err and "-n" in done.err


def test_survey_of_an_unknown_revision_says_how_to_look_for_one(repo):
    history(repo, base_only=True)
    done = repo.quilt("survey", "no-such-rev")
    assert done.code == 1 and "Git does not know that revision" in done.err
    assert "git log" in done.err


def test_survey_writes_nothing(repo):
    history(repo)
    before = repo.git("for-each-ref")
    repo.quilt("survey")
    assert repo.git("for-each-ref") == before and repo.git("status", "--porcelain") == ""


def run_on_a_terminal(repo, *args):
    """Run the binary with a pseudo-terminal as standard output, as a person's shell would."""
    import os
    import pty
    import select
    import subprocess

    master, slave = pty.openpty()
    said = b""
    try:
        child = subprocess.Popen(
            [repo.binary, *args],
            cwd=repo.path,
            stdout=slave,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            env=repo.env(),
        )
        # Read while the command runs, and keep our end of the terminal open until it has ended
        # and nothing more is waiting: macOS throws away what is unread when the last one closes.
        while True:
            ended = child.poll() is not None
            ready, _, _ = select.select([master], [], [], 0.05)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                said += chunk
            elif ended:
                break
        err = child.stderr.read().decode(errors="replace")
        child.stderr.close()
        child.wait(timeout=120)
    finally:
        os.close(slave)
        os.close(master)
    return child.returncode, said.decode(errors="replace"), err


def test_run_says_what_it_saved_to_a_person_at_a_terminal_and_nothing_to_a_pipe(repo):
    piped = repo.quilt("run", "piped", "--", "sh", "-c", "echo a >> notes.txt")
    # data stays clean (a machine with no private ports says so once, which is not this test)
    assert piped.code == 0 and piped.out == "" and without_notice(piped.err) == ""
    code, out, err = run_on_a_terminal(
        repo, "run", "saved", "--", "sh", "-c", "echo a >> notes.txt"
    )
    assert code == 0 and without_notice(err) == ""
    assert "saved to 'saved': 1 file changed (notes.txt)." in out
    assert "git quilt merge saved" in out
    code, out, _ = run_on_a_terminal(repo, "run", "saved", "--", "true")
    assert "nothing new was saved to 'saved'." in out


def test_a_run_that_changed_nothing_on_a_new_branch_leaves_no_branch_and_no_view(repo):
    piped = repo.quilt("run", "idle", "--", "true")
    assert piped.code == 0 and piped.out == "" and without_notice(piped.err) == ""
    assert "idle" not in repo.branches() and repo.views() == []
    assert repo.git("config", "--get-regexp", "branch.idle", check=False) == ""
    # a command that fails is not a reason to keep an empty branch either, and its status is kept
    assert repo.quilt("run", "idle", "--", "sh", "-c", "exit 3").code == 3
    assert "idle" not in repo.branches() and repo.views() == []
    # said to a person at a terminal, and only there
    code, out, err = run_on_a_terminal(repo, "run", "idle", "--", "true")
    assert code == 0 and without_notice(err) == ""
    assert "nothing was saved to 'idle', so its branch and view were not kept." in out
    assert "idle" not in repo.branches() and repo.views() == []
    # --timing asks for the view first, and the branch still goes
    repo.quilt("run", "idle", "--timing", "--", "true")
    assert "idle" not in repo.branches() and repo.views() == []


def test_a_run_that_saved_something_or_that_found_the_branch_there_keeps_it(repo):
    assert repo.quilt("run", "kept", "--", "sh", "-c", "echo a >> notes.txt").code == 0
    assert "kept" in repo.branches() and repo.views() == ["kept"]
    # a branch that is there already is not the run's to remove, changed or not
    assert repo.quilt("run", "kept", "--", "true").code == 0
    repo.git("branch", "made-by-hand")
    assert repo.quilt("run", "made-by-hand", "--", "true").code == 0
    assert "made-by-hand" in repo.branches() and "kept" in repo.branches()
    # a command that commits for itself leaves work on a new branch, which is kept
    commit = "git add -A && git -c user.name=t -c user.email=t@t commit -qm own --allow-empty"
    assert repo.quilt("run", "own", "--", "sh", "-c", commit).code == 0
    assert "own" in repo.branches()


def test_a_run_that_changed_nothing_on_a_branch_started_from_another_leaves_nothing(repo):
    repo.edit("parent", "echo p >> notes.txt")
    done = repo.quilt("run", "child", "--from", "parent", "--", "true")
    assert done.code == 0 and "child" not in repo.branches() and "parent" in repo.branches()
    assert repo.views() == ["parent"]


def test_brief_with_no_rule_files_says_whom_to_ask(repo):
    done = repo.quilt("brief")
    assert done.code == 0
    assert "Ask the person who gave you the task before assuming a process." in done.out


def test_status_watch_redraws_at_a_terminal_and_prints_once_into_a_pipe(repo):
    import os
    import pty
    import select
    import subprocess
    import time

    repo.edit("work", "echo more >> notes.txt")
    piped = repo.quilt("status", "--watch")
    assert piped.code == 0 and "work" in piped.out and "\x1b[" not in piped.out
    assert repo.quilt("status", "--watch", "--json").code != 0  # the two cannot be combined
    master, slave = pty.openpty()
    child = subprocess.Popen(
        [repo.binary, "status", "--watch"],
        cwd=repo.path,
        stdout=slave,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        env=repo.env(),
    )
    said, deadline = b"", time.time() + 30
    try:
        while said.count(b"Ctrl-C to stop") < 2 and time.time() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                said += os.read(master, 4096)
        assert child.poll() is None  # it keeps going until it is interrupted
    finally:
        child.kill()
        child.wait()
        os.close(slave)
        os.close(master)
    shown = said.decode(errors="replace")
    assert shown.count("\x1b[H\x1b[2J") >= 2 and "work  1 edit" in shown
