import subprocess

import pytest

from quilt import task, view
from quilt.cli import main
from quilt.git import GitError


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        done = subprocess.run(
            ["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("one\n")
    (tmp_path / "run.sh").write_text("#!/bin/sh\necho ran\n")
    (tmp_path / "run.sh").chmod(0o755)
    (tmp_path / ".gitignore").write_text("deps/\n")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "first")
    (tmp_path / "deps").mkdir()
    (tmp_path / "deps" / "lib.txt").write_text("installed\n")
    (tmp_path / "deps" / "where.txt").write_text(f"installed at {tmp_path}/deps\n")
    return tmp_path, git


def test_write_commits_to_the_task_and_leaves_the_checkout_alone(repo):
    path, git = repo
    head, index = git("rev-parse", "HEAD"), (path / ".git" / "index").read_bytes()
    commit = task.write(str(path), "t1", "a.txt", b"two\n")
    assert git("rev-parse", "refs/heads/t1") == commit
    assert git("rev-parse", commit + "^") == head
    assert (path / "a.txt").read_text() == "one\n"
    assert (git("rev-parse", "HEAD"), git("status", "--porcelain")) == (head, "")
    assert (path / ".git" / "index").read_bytes() == index


def test_a_task_reads_its_own_branch_over_head(repo):
    path, _ = repo
    task.write(str(path), "t1", "a.txt", b"two\n")
    assert task.read(str(path), "t1", "a.txt") == b"two\n"
    assert task.read(str(path), "t2", "a.txt") == b"one\n"


def test_edits_stack_and_tasks_do_not_see_each_other(repo):
    path, git = repo
    task.write(str(path), "t1", "a.txt", b"two\n")
    task.write(str(path), "t1", "new/b.txt", b"b\n")
    task.write(str(path), "t2", "a.txt", b"other\n")
    assert git("rev-list", "--count", "main..refs/heads/t1") == "2"
    assert task.read(str(path), "t1", "new/b.txt") == b"b\n"
    assert task.read(str(path), "t2", "a.txt") == b"other\n"
    with pytest.raises(GitError, match="does not exist on branch"):
        task.read(str(path), "t2", "new/b.txt")


def test_write_keeps_the_file_mode_and_can_remove(repo):
    path, git = repo
    task.write(str(path), "t1", "run.sh", b"#!/bin/sh\necho changed\n")
    assert git("ls-tree", "refs/heads/t1", "run.sh").startswith("100755")
    task.write(str(path), "t1", "a.txt", None)
    assert git("ls-tree", "--name-only", "refs/heads/t1") == ".gitignore\nrun.sh"


def test_unchanged_content_makes_no_commit(repo):
    path, git = repo
    assert task.write(str(path), "t1", "a.txt", b"one\n") == git("rev-parse", "HEAD")
    assert task.tip(str(path), "t1") is None


def test_paths_outside_the_repository_are_refused(repo):
    path, _ = repo
    for bad in ("../x", "/etc/passwd", ".git/config"):
        with pytest.raises(GitError, match="not a path inside"):
            task.write(str(path), "t1", bad, b"x")
    with pytest.raises(GitError, match="cannot name a branch"):
        task.write(str(path), "bad name", "a.txt", b"x")


@pytest.mark.parametrize("tier", view.TIERS)
def test_a_view_shows_the_task_with_the_dependencies(repo, tier, tmp_path_factory):
    path, git = repo
    if tier == view.OVERLAY and not view._overlay_works(path, path / ".git"):
        pytest.skip("no unprivileged overlay mount on this machine")
    if tier == view.CLONE and not view._clone_works(path, path / ".git"):
        pytest.skip("no copy-on-write clone on this filesystem")
    task.write(str(path), "t1", "a.txt", b"two\n")
    out = tmp_path_factory.mktemp("out") / "out.txt"
    show = (
        f"cat a.txt deps/lib.txt > {out} 2>&1; ./run.sh >> {out}; "
        "mkdir -p deps; echo built > deps/built.txt"
    )
    assert view.run(str(path), "t1", ["sh", "-c", show], tier) == 0
    seen = out.read_text().splitlines()
    assert seen[0] == "two"
    assert seen[-1] == "ran"
    if tier != view.CHECKOUT:  # a plain checkout has no dependencies until they are installed
        assert seen[1] == "installed"
    if tier in (view.CLONE, view.COPY):  # a path the dependencies recorded now leads to the view
        tree = path / ".git" / "quilt" / "views" / "t1" / "tree"
        assert (tree / "deps" / "where.txt").read_text() == f"installed at {tree}/deps\n"
        assert (path / "deps" / "where.txt").read_text() == f"installed at {path}/deps\n"
    # The main checkout saw none of it.
    assert (path / "a.txt").read_text() == "one\n"
    assert not (path / "deps" / "built.txt").exists()
    assert git("status", "--porcelain") == ""

    # A later edit reaches the same view, which kept what the command built.
    task.write(str(path), "t1", "a.txt", b"three\n")
    again = f"cat a.txt deps/built.txt > {out}"
    assert view.run(str(path), "t1", ["sh", "-c", again], tier) == 0
    assert out.read_text() == "three\nbuilt\n"

    view.remove(str(path), "t1")
    assert not (path / ".git" / "quilt" / "views" / "t1").exists()
    assert "quilt" not in git("worktree", "list")
    assert task.read(str(path), "t1", "a.txt") == b"three\n"  # the ref is the truth


def test_switch_is_a_subshell_in_the_view(repo, monkeypatch, tmp_path_factory):
    path, git = repo
    out = tmp_path_factory.mktemp("out") / "seen.txt"
    shell = tmp_path_factory.mktemp("bin") / "shell"
    shell.write_text(f"#!/bin/sh\ncat a.txt > {out}\n")
    shell.chmod(0o755)
    monkeypatch.setenv("SHELL", str(shell))
    task.write(str(path), "t1", "a.txt", b"two\n")
    assert main(["-C", str(path), "switch", "t1"]) == 0
    assert out.read_text() == "two\n"
    assert (path / "a.txt").read_text() == "one\n"
    view.remove(str(path), "t1")


def test_commands_use_the_words_git_users_know(repo, capsys):
    path, git = repo
    assert main(["-C", str(path), "lock", "run.sh"]) == 0
    assert main(["-C", str(path), "locks"]) == 0
    assert "run.sh" in capsys.readouterr().out
    assert main(["-C", str(path), "unlock", "run.sh"]) == 0
    assert main(["-C", str(path), "unlock", "run.sh"]) == 1
    assert "List the locks with `git quilt locks`" in capsys.readouterr().err
    assert main(["-C", str(path), "run", "t1"]) == 1
    assert "git quilt switch BRANCH" in capsys.readouterr().err


def test_a_task_is_an_ordinary_branch_that_git_and_its_remotes_understand(repo, tmp_path_factory):
    path, git = repo
    remote = tmp_path_factory.mktemp("remote")
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git("remote", "add", "origin", str(remote))
    script = (
        'test "$(git branch --show-current)" = t1 && echo more >> a.txt && git push -q origin t1'
    )
    assert view.run(str(path), "t1", ["sh", "-c", script]) == 0
    assert git("branch", "--list", "t1") != ""
    assert git("log", "--format=%s", "main..t1") == "Save work from the view"
    # The push went before the save, so the remote has the branch as it was then.
    assert git("ls-remote", "--heads", "origin", "t1").split()[0] == git("rev-parse", "main")
    refused = subprocess.run(
        ["git", "-C", str(path), "switch", "t1"], capture_output=True, text=True
    )
    assert refused.returncode != 0  # Git itself keeps the main checkout off a branch in use
    view.remove(str(path), "t1")
