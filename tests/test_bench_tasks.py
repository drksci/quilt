import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_real  # noqa: E402
import bench_tasks as real  # noqa: E402


def git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def source(tmp_path):
    """A commit that changes a file in two places, adds a file and adds a test."""
    here = tmp_path / "source"
    here.mkdir()
    git(here, "init", "-q", "-b", "main")
    (here / "a.txt").write_text("".join(f"line {i}\n" for i in range(40)))
    git(here, "add", "-A")
    git(here, "commit", "-qm", "parent")
    parent = git(here, "rev-parse", "HEAD")
    lines = (
        (here / "a.txt")
        .read_text()
        .replace("line 2\n", "two\n")
        .replace("line 35\n", "thirty-five\n")
    )
    (here / "a.txt").write_text(lines)
    (here / "b.txt").write_text("new\n")
    (here / "tests").mkdir()
    (here / "tests" / "test_x.py").write_text("new tests\n")
    git(here, "add", "-A")
    git(here, "commit", "-qm", "commit")
    return here, parent, git(here, "rev-parse", "HEAD")


def task_of(parent, commit, parts, **more):
    return real.Task(
        key="t",
        title="t",
        repository="o/source",
        commit=commit,
        parent=parent,
        request="r",
        withheld=("tests/test_x.py",),
        install="true",
        test="grep -q 'new tests' tests/test_x.py && echo '3 passed, 1 skipped in 0.01s'",
        check="true",
        existing="true <a test file>",
        deps=(),
        focus=("a.txt",),
        parts=parts,
        **more,
    )


def test_parts_together_are_the_commits_diff_without_its_tests(source):
    here, parent, commit = source
    task = task_of(
        parent,
        commit,
        (
            real.Part("one", "first", {"a.txt": [0]}),
            real.Part("two", "second", {"a.txt": [1], "b.txt": None}),
        ),
    )
    made = real.patches(task, here)
    assert list(made) == ["one", "two"]
    assert "two" in made["one"] and "thirty-five" not in made["one"]
    assert "thirty-five" in made["two"] and "b.txt" in made["two"]
    assert "test_x" not in "".join(made.values())
    # each part applies on its own to the parent, and together they make the commit's files
    git(here, "checkout", "-q", parent)
    for text in made.values():
        subprocess.run(["git", "-C", str(here), "apply", "-"], input=text, text=True, check=True)
    assert (here / "a.txt").read_text() == git(here, "show", f"{commit}:a.txt") + "\n"
    assert (here / "b.txt").read_text() == "new\n"


@pytest.mark.parametrize(
    "parts, said",
    [
        ((real.Part("one", "x", {"a.txt": [0]}),), "no part takes"),
        (
            (
                real.Part("one", "x", {"a.txt": [0, 1], "b.txt": None}),
                real.Part("two", "y", {"a.txt": [1]}),
            ),
            "belong to another part",
        ),
    ],
)
def test_a_split_that_loses_or_repeats_a_hunk_is_refused(source, parts, said):
    here, parent, commit = source
    with pytest.raises(ValueError, match=said):
        real.patches(task_of(parent, commit, parts), here)


def test_the_judge_runs_the_commits_tests_and_leaves_the_tree_as_it_was(source, tmp_path):
    here, parent, commit = source
    task = task_of(parent, commit, (), unset=("NO_SUCH_VARIABLE",))
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(here), str(work))
    git(work, "checkout", "-q", parent)
    found = real.judge(task, work, here)
    assert (found["ok"], found["passed"], found["skipped"]) == (True, 3, 1)
    assert found["last"] == "3 passed, 1 skipped in 0.01s"
    assert not (work / "tests" / "test_x.py").exists()
    assert git(work, "status", "--porcelain") == ""


def test_the_judge_fails_a_task_whose_tests_fail(source, tmp_path):
    here, parent, commit = source
    task = task_of(parent, commit, ())
    task = real.Task(**{**task.__dict__, "test": "echo '2 failed in 0.01s'; exit 1"})
    found = real.judge(task, here, here)
    assert (found["ok"], found["failed"], found["passed"]) == (False, 2, 0)


def test_the_test_command_starts_without_the_variables_to_unset():
    task = real.TASKS["httpx-proxy"]
    assert real.command(task).startswith("env -u HTTPS_PROXY ")
    assert real.command(task).endswith(task.test)
    assert real.command(real.TASKS["click-deprecated"]) == real.TASKS["click-deprecated"].test


def test_every_task_names_each_branch_once_and_shows_files_it_changes():
    for task in real.TASKS.values():
        branches = [part.branch for part in task.parts]
        assert len(set(branches)) == len(branches) == 4, task.key
        changed = {path for part in task.parts for path in part.paths}
        assert set(task.focus) <= changed, task.key
        assert task.commit != task.parent and task.withheld, task.key


def test_an_orchestrators_reply_becomes_one_branch_per_part():
    parts = bench_real.split_of('Here you go: ["do a", {"task": "do b"}] done', 2)
    assert parts == [{"branch": "part-1", "told": "do a"}, {"branch": "part-2", "told": "do b"}]
    with pytest.raises(ValueError, match="did not give 3 parts"):
        bench_real.split_of('["only one"]', 3)
    with pytest.raises(ValueError, match="did not give 2 parts"):
        bench_real.split_of("no list here", 2)


def test_a_test_run_is_counted_the_way_its_task_reads_it(source, tmp_path):
    here, parent, commit = source
    jest = "echo 'Tests:       1 failed, 5 passed, 6 total'; echo 'Ran all test suites.'; exit 1"
    cargo = (
        "echo 'test result: ok. 4 passed; 0 failed; 1 ignored; 0 measured'; "
        "echo 'test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured'"
    )
    jq = "echo '453 of 456 tests passed (3 malformed, 1 skipped)'; exit 1"
    go = (
        "printf -- '--- PASS: TestA (0.00s)\\n    --- FAIL: TestA/b (0.00s)\\n"
        "--- FAIL: TestB (0.00s)\\nFAIL\\n'; exit 1"
    )
    for test, summary, tally, last, counts in (
        (jest, r"^Tests:", real.TALLY, "Tests:       1 failed, 5 passed, 6 total", (5, 1, 0)),
        (cargo, r"^test result:", real.TALLY, "test result: ok. 2 passed; 0 failed", (6, 0, 1)),
        (
            jq,
            real.TASKS["jq-trim"].summary,
            real.TASKS["jq-trim"].tally,
            "453 of 456 tests passed",
            (453, 3, 1),
        ),
        (go, r"^--- ", r"^--- (?P<word>PASS|FAIL)", "--- FAIL: TestB (0.00s)", (1, 1, 0)),
    ):
        task = task_of(parent, commit, (), summary=summary, tally=tally)
        task = real.Task(**{**task.__dict__, "test": test})
        found = real.judge(task, here, here)
        assert found["last"].startswith(last)
        assert (found["passed"], found["failed"], found["skipped"]) == counts, test


def test_a_build_that_fails_before_any_test_is_reported_by_its_last_line(source):
    here, parent, commit = source
    task = task_of(parent, commit, (), summary=r"^test result:")
    task = real.Task(**{**task.__dict__, "test": "echo 'error: could not compile'; exit 101"})
    found = real.judge(task, here, here)
    assert (found["ok"], found["passed"], found["last"]) == (False, 0, "error: could not compile")


def test_the_commits_tests_beside_its_source_are_left_out_of_the_parts(source):
    here, parent, commit = source
    git(here, "checkout", "-q", commit)
    (here / "a_test.txt").write_text("a test beside the source\n")
    git(here, "add", "-A")
    git(here, "commit", "-qm", "test beside")
    commit = git(here, "rev-parse", "HEAD")
    parts = (
        real.Part("one", "first", {"a.txt": [0]}),
        real.Part("two", "second", {"a.txt": [1], "b.txt": None}),
    )
    task = task_of(parent, commit, parts)
    task = real.Task(**{**task.__dict__, "withheld": ("tests/test_x.py", "a_test.txt")})
    assert "a_test" not in "".join(real.patches(task, here).values())


def test_a_scripted_agent_parses_only_the_files_its_task_names(source, tmp_path):
    here, parent, commit = source
    parts = (
        real.Part("one", "first", {"a.txt": [0]}),
        real.Part("two", "second", {"a.txt": [1], "b.txt": None}),
    )
    task = task_of(parent, commit, parts, syntax="check {files}", suffixes=(".txt",))
    bench_real.scripts(task, here, tmp_path)
    assert (tmp_path / "one.sh").read_text().splitlines()[-1] == "check a.txt"
    assert (tmp_path / "two.sh").read_text().splitlines()[-1] == "check a.txt b.txt"
    task = task_of(parent, commit, parts, syntax="check {files}", suffixes=(".py",))
    bench_real.scripts(task, here, tmp_path)
    assert "check a.txt" not in (tmp_path / "one.sh").read_text()


def test_a_scripted_agent_run_a_second_time_leaves_its_work_as_it_is(source, tmp_path):
    """A part sent back runs again on a branch that holds its work already."""
    here, parent, commit = source
    parts = (
        real.Part("one", "first", {"a.txt": [0, 1]}),
        real.Part("two", "rest", {"b.txt": None}),
    )
    task = task_of(parent, commit, parts)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    run = bench_real.scripts(task, here, scratch)["one"]
    work = tmp_path / "work"
    git(here, "clone", "-q", str(here), str(work))
    git(work, "checkout", "-q", parent)
    for _ in range(2):
        done = subprocess.run(run, shell=True, cwd=work, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    assert "two\n" in (work / "a.txt").read_text() and "thirty-five" in (work / "a.txt").read_text()


def test_the_workers_prompt_asks_for_the_tasks_own_test_command():
    for task in real.TASKS.values():
        asked = bench_real.WORK.format(
            request=task.request,
            n=4,
            told="part",
            without=real.without(task),
            existing=task.existing,
        )
        assert task.existing in asked, task.key


def test_only_the_python_tasks_mention_python_or_uv():
    for task in real.TASKS.values():
        text = " ".join([task.install, task.test, task.check, task.existing, task.syntax])
        python = ".venv" in task.deps
        assert python == any(word in text for word in (".venv", "pytest", "uv ")), task.key
        assert python == ("__pycache__/" in task.excluded), task.key
        assert all(f"{path}/" in task.excluded for path in task.deps), task.key


def test_the_tasks_cover_python_javascript_go_rust_c_and_php():
    languages = {
        task.key: {Path(path).suffix for part in task.parts for path in part.paths}
        for task in real.TASKS.values()
    }
    assert len(real.TASKS) == 20
    for key, suffix in (
        ("httpx-proxy", ".py"),
        ("commander-help-groups", ".js"),
        ("cobra-completion-desc", ".go"),
        ("ripgrep-max-bytes", ".rs"),
        ("git-branch-forked", ".c"),
        ("bat-fallback-syntax", ".rs"),
        ("ytdlp-exec-safe", ".py"),
        ("black-comparison-parens", ".py"),
        ("jq-trim", ".c"),
        ("wp-password-hash", ".php"),
        ("wp-ability-capabilities", ".php"),
        ("wp-secrets-hardening", ".php"),
        ("wp-script-tag-helper", ".php"),
        ("wp-unicode-email", ".php"),
        ("wp-theme-has-theme-json", ".php"),
        ("wp-template-revisions", ".php"),
    ):
        assert suffix in languages[key], key


def test_a_php_tasks_runner_turns_phpunits_closing_lines_into_one_line_of_counts(tmp_path):
    runner = real.PHP_SETUP.split("cat > .wp-tools/run-tests <<'RUN'\n")[1].split("\nRUN\n")[0]
    for key in ("wp-password-hash", "wp-template-revisions"):
        task = real.TASKS[key]
        assert task.test.startswith(".wp-tools/run-tests ") and ".wp-tools" in task.deps, key
        assert "wp-tests-config.php" in task.excluded, key
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # the database is there already when `existing` holds 1; asked whether it is, it says 0 or 1
    (bin_dir / "mysql").write_text(
        '#!/bin/sh\necho "$@" >> mysql.log\n'
        'case "$*" in *information_schema*) cat existing 2>/dev/null || echo 0;; esac\n'
    )
    (bin_dir / "php").write_text(
        '#!/bin/sh\ncase "$2" in\n'
        "  ok) echo 'OK (4 tests, 9 assertions)';;\n"
        "  bad) printf 'FAILURES!\\nTests: 6, Assertions: 7, Failures: 2, Skipped: 1.\\n'\n"
        "      exit 1;;\n"
        "  *) echo 'PHP Fatal error';; esac\n"
    )
    for name in ("mysql", "php"):
        (bin_dir / name).chmod(0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "feature-x")
    (repo / "run-tests").write_text(runner + "\n")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    # The runner passes the file as the phar's argument, so `php PHAR FILE` has the file second.
    done = subprocess.run(
        ["bash", "run-tests", "ok", "bad", "gone"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1
    assert done.stdout.strip() == "7 passed, 2 failed, 1 errors, 1 skipped"
    log = (repo / "mysql.log").read_text()
    assert "CREATE DATABASE IF NOT EXISTS wp_feature_x" in log
    assert log.rstrip().endswith("DROP DATABASE IF EXISTS wp_feature_x")  # the last thing it did
    # a database that was there before the run is left alone
    (repo / "existing").write_text("1\n")
    (repo / "mysql.log").unlink()
    subprocess.run(["bash", "run-tests", "ok"], cwd=repo, env=env, capture_output=True, text=True)
    assert "DROP" not in (repo / "mysql.log").read_text()
    # and one it made is dropped when the run is cut short
    (repo / "existing").unlink()
    (bin_dir / "php").write_text("#!/bin/sh\nkill -TERM $(ps -o ppid= -p $PPID)\nsleep 5\n")
    cut = subprocess.run(
        ["bash", "run-tests", "ok"], cwd=repo, env=env, capture_output=True, text=True, timeout=60
    )
    assert (
        cut.returncode != 0
        and "DROP DATABASE IF EXISTS wp_feature_x" in (repo / "mysql.log").read_text()
    )
