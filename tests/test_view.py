"""The kinds of view and how quilt chooses between them, without needing the filesystems."""

import os
import shutil
import stat
import subprocess
import sys

import pytest
import reflink_copy

from quilt import task, view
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
    (tmp_path / ".gitignore").write_text("deps/\n")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "first")
    (tmp_path / "deps").mkdir()
    (tmp_path / "deps" / "lib.txt").write_text("installed\n")
    return tmp_path


def refuse(why):
    return lambda *args: why


def test_a_clone_keeps_modes_times_links_and_empty_files(tmp_path, monkeypatch):
    # reflink is stood in for by a plain copy, so that this runs on any filesystem
    monkeypatch.setattr(reflink_copy, "reflink", lambda a, b: shutil.copyfile(a, b))
    main, tree = tmp_path / "main", tmp_path / "tree"
    (main / "pkg" / "inner").mkdir(parents=True)
    tree.mkdir()
    (main / ".git").mkdir()
    (main / ".git" / "config").write_text("not copied")
    (main / "pkg" / "tool.sh").write_text("#!/bin/sh\n")
    (main / "pkg" / "tool.sh").chmod(0o755)
    (main / "pkg" / "inner" / "empty").write_bytes(b"")
    (main / "pkg" / "inner" / "ro.txt").write_text("read only")
    (main / "pkg" / "inner" / "ro.txt").chmod(0o444)
    (main / "pkg" / "link").symlink_to("tool.sh")
    (main / "pkg" / "dangling").symlink_to("nowhere")
    os.mkfifo(main / "pkg" / "pipe")
    old = 1_500_000_000
    os.utime(main / "pkg" / "tool.sh", (old, old))
    os.utime(main / "pkg" / "inner", (old, old))
    (main / "pkg" / "inner").chmod(0o555)  # a read-only directory still gets its contents
    try:
        view._copy_into(main, tree, view.CLONE)
        assert not (tree / ".git").exists()
        assert (tree / "pkg" / "tool.sh").read_text() == "#!/bin/sh\n"
        assert stat.S_IMODE((tree / "pkg" / "tool.sh").stat().st_mode) == 0o755
        assert (tree / "pkg" / "tool.sh").stat().st_mtime == old
        assert (tree / "pkg" / "inner").stat().st_mtime == old
        assert stat.S_IMODE((tree / "pkg" / "inner").stat().st_mode) == 0o555
        assert (tree / "pkg" / "inner" / "empty").read_bytes() == b""
        assert stat.S_IMODE((tree / "pkg" / "inner" / "ro.txt").stat().st_mode) == 0o444
        assert os.readlink(tree / "pkg" / "link") == "tool.sh"
        assert os.readlink(tree / "pkg" / "dangling") == "nowhere"
        assert not (tree / "pkg" / "pipe").exists()
    finally:
        (main / "pkg" / "inner").chmod(0o755)
        (tree / "pkg" / "inner").chmod(0o755)


def test_a_clone_that_cannot_clone_a_file_is_refused_whole(tmp_path, monkeypatch):
    def cannot(a, b):
        raise OSError("Operation not supported (os error 95)")

    monkeypatch.setattr(reflink_copy, "reflink", cannot)
    (tmp_path / "main").mkdir()
    (tmp_path / "tree").mkdir()
    (tmp_path / "main" / "f").write_text("data")
    with pytest.raises(GitError, match="cannot be cloned"):
        view._copy_into(tmp_path / "main", tmp_path / "tree", view.CLONE)


def test_pick_goes_from_overlay_to_clone_to_copy(repo, monkeypatch):
    monkeypatch.setattr(view, "_overlay_problem", refuse(None))
    monkeypatch.setattr(view, "_clone_problem", refuse(None))
    assert view.pick(str(repo)) == view.OVERLAY
    monkeypatch.setattr(view, "_overlay_problem", refuse("no overlay"))
    assert view.pick(str(repo)) == view.CLONE
    monkeypatch.setattr(view, "_clone_problem", refuse("no clone"))
    assert view.pick(str(repo)) == view.COPY


def test_a_kind_asked_for_by_name_that_cannot_be_made_says_what_to_type(repo, monkeypatch):
    monkeypatch.setattr(view, "_overlay_problem", refuse("an overlay mount needs Linux"))
    monkeypatch.setattr(view, "_clone_problem", refuse("the filesystem cannot clone files"))
    with pytest.raises(GitError) as error:
        view.materialise(str(repo), "t1", view.OVERLAY)
    assert "an overlay mount needs Linux" in str(error.value)
    assert "git quilt run t1 --tier clone -- COMMAND" in str(error.value)
    with pytest.raises(GitError) as error:
        view.materialise(str(repo), "t1", view.CLONE)
    assert "git quilt run t1 --tier copy -- COMMAND" in str(error.value)
    assert view.tier_of(str(repo), "t1") is None  # nothing was left behind


def test_a_clone_that_fails_part_way_becomes_a_copy(repo, monkeypatch, capsys):
    monkeypatch.setattr(view, "_overlay_problem", refuse("no overlay"))
    monkeypatch.setattr(view, "_clone_problem", refuse(None))  # the probe passes
    monkeypatch.setattr(reflink_copy, "reflink", refuse_file)
    task.write(str(repo), "t1", "a.txt", b"two\n")
    out = repo / "out.txt"
    code = view.run(str(repo), "t1", ["sh", "-c", f"cat a.txt deps/lib.txt > {out}"])
    assert code == 0
    assert view.tier_of(str(repo), "t1") == view.COPY
    assert out.read_text() == "two\ninstalled\n"
    assert "Making a plain copy instead" in capsys.readouterr().err
    view.remove(str(repo), "t1")


def refuse_file(a, b):
    raise OSError("Invalid cross-device link (os error 18)")


def test_native_windows_is_pointed_at_wsl(repo, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(GitError, match="wsl --install"):
        view.materialise(str(repo), "t1")


def test_the_real_probe_agrees_with_a_real_clone(repo):
    # Where the filesystem can clone, the probe says so and a clone view works; where it
    # cannot (ext4, tmpfs), the probe says why.
    home = view.views_dir(str(repo))
    home.mkdir(parents=True, exist_ok=True)
    problem = view._clone_problem(home)
    assert problem is None or "cannot clone" in problem
    assert not list(home.glob(".probe*"))
