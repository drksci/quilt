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
