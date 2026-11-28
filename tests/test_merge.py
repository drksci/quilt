"""The whole loop: work in a view with ordinary tools, then merge."""

import subprocess
import sys

import pytest

from quilt import merge, status, task, view
from quilt.git import GitError

M = "import os\n\n\ndef a():\n    return {a}\n\n\ndef b():\n    return {b}\n"


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        done = subprocess.run(
            ["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@example.com")
    (tmp_path / "m.py").write_text(M.format(a=1, b=2))
    (tmp_path / "CHANGES.md").write_text("# Changes\n\n- first\n")
    (tmp_path / ".gitignore").write_text("deps/\n")
    git("add", "-A")
    git("commit", "-qm", "first")
    (tmp_path / "deps").mkdir()
    (tmp_path / "deps" / "lib.txt").write_text("installed\n")
    return str(tmp_path), git


def sh(repo, name, script):
    assert view.run(repo, name, ["sh", "-c", script]) == 0


def test_work_done_in_a_view_with_ordinary_tools_is_saved_to_the_task(repo):
    path, git = repo
    sh(path, "one", "sed -i 's/return 1/return 10/' m.py; echo new > extra.txt; echo x > deps/y")
    assert task.read(path, "one", "m.py").decode() == M.format(a=10, b=2)
    assert task.read(path, "one", "extra.txt") == b"new\n"
    assert git("ls-tree", "-r", "--name-only", "refs/heads/one").count("deps") == 0
    assert git("status", "--porcelain") == ""  # the main checkout saw none of it
    sh(path, "one", "grep -q 'return 10' m.py && rm extra.txt")
    assert "extra.txt" not in git("ls-tree", "-r", "--name-only", "refs/heads/one")


def test_commits_the_agent_makes_itself_are_kept_as_they_are(repo):
    path, git = repo
    sh(path, "one", "sed -i 's/return 1/return 10/' m.py; git commit -qam 'Return ten from a'")
    assert git("log", "-1", "--format=%s", "refs/heads/one") == "Return ten from a"
    assert git("rev-list", "--count", "main..refs/heads/one") == "1"


def test_tasks_that_touch_different_units_and_one_list_both_merge(repo):
    path, git = repo
    sh(path, "one", "sed -i 's/return 1/return 10/' m.py; echo '- from one' >> CHANGES.md")
    sh(path, "two", "sed -i 's/return 2/return 20/' m.py; echo '- from two' >> CHANGES.md")
    assert status.concerns(path, "two") == []
    assert "Merged task 'one' into main" in merge.merge(path, "one", check="python3 m.py")
    assert "checked with `python3 m.py`" in merge.merge(path, "two", check="python3 m.py")
    with open(f"{path}/m.py") as merged:  # the main checkout follows its branch
        assert merged.read() == M.format(a=10, b=20)
    with open(f"{path}/CHANGES.md") as merged:
        assert set(merged.read().splitlines()[2:]) == {"- first", "- from one", "- from two"}
    assert git("status", "--porcelain") == ""
    assert status.status(path).tasks == []  # merged tasks are gone, and so are their views


def test_a_true_conflict_is_settled_inside_the_task_with_plain_git(repo):
    path, git = repo
    sh(path, "one", "sed -i 's/return 1/return 10/' m.py")
    sh(path, "two", "sed -i 's/return 1/return 11/' m.py")
    merge.merge(path, "one", checked=False)
    with pytest.raises(GitError) as refused:
        merge.merge(path, "two", checked=False)
    assert "both changed: m.py" in str(refused.value)
    assert "`git quilt run two -- git merge main`" in str(refused.value)
    assert view.run(path, "two", ["git", "merge", "-q", "main"]) != 0  # Git reports the conflict
    sh(path, "two", "sed -i -e '/^[<=>]/d' -e '/return 10/d' m.py; git commit -qam 'Settle a'")
    assert "Merged task 'two' into main" in merge.merge(path, "two", checked=False)
    with open(f"{path}/m.py") as merged:
        assert merged.read() == M.format(a=11, b=2)


def test_a_failing_check_stops_the_merge_and_says_why(repo):
    path, git = repo
    head = git("rev-parse", "main")
    sh(path, "one", "sed -i 's/return 1/return 1 +/' m.py")
    with pytest.raises(GitError) as refused:
        merge.merge(path, "one", check="python3 m.py")
    assert "the check `python3 m.py` then fails, so nothing was merged" in str(refused.value)
    assert "SyntaxError" in str(refused.value)
    assert git("rev-parse", "main") == head
    assert task.tip(path, "one") is not None  # the work is still there to fix


def test_one_command_does_the_work_and_merges_it(repo, capsys):
    from quilt.cli import main

    path, git = repo
    edit = "sed -i 's/return 1/return 10/' m.py"
    assert main(["-C", path, "run", "one", "--merge", "--", "sh", "-c", edit]) == 0
    assert "Merged task 'one' into main" in capsys.readouterr().err
    with open(f"{path}/m.py") as merged:
        assert "return 10" in merged.read()
    assert git("branch", "--list", "one") == ""


def test_an_agent_inside_a_view_is_briefed_for_where_it_is(repo, tmp_path_factory):
    path, _ = repo
    out = tmp_path_factory.mktemp("out") / "brief.txt"
    quilt = [sys.executable, "-m", "quilt.cli"]
    script = f"{' '.join(quilt)} brief > {out}; {' '.join(quilt)} merge one; echo $? >> {out}"
    assert view.run(path, "one", ["sh", "-c", script]) == 0
    inside = out.read_text()
    assert "You are on branch `one`, in a private view" in inside
    assert "run `git merge main`" in inside
    assert inside.strip().endswith("1")  # a merge is refused from inside the view
    outside = status.brief(status.first_look(path))
    assert "`git quilt run BRANCH -- COMMAND`" in outside
