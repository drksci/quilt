"""A view: a task's tree made real on disk, so that a command can run in it.

The task's branch is the truth and a view is a cache of it. A view is a
linked worktree whose files are not checked out but borrowed from the main
checkout, so untracked dependencies and build output come
along. Four tiers, finest first, and quilt takes the finest the machine
supports without being told:

- overlay: an overlayfs mount over the main checkout and at its path, inside
  a user and mount namespace. Linux 5.11 or later. Only the command sees the
  mount; the written layer is kept between commands.
- clone: a copy-on-write copy of the main checkout. APFS on macOS, and Btrfs
  or XFS on Linux.
- copy: a plain copy of the main checkout. Works on any filesystem, and
  costs the time and space of the copy.
- checkout: a plain linked worktree with no dependencies. Never chosen
  automatically.

A clone or a copy sits at a path of its own, and dependencies often record
the absolute path they were installed at. So the main checkout's path,
wherever a text file among the copied dependencies records it, is rewritten
to the view's path.

In each tier the tracked files are then reset to the task's commit, which
rewrites only the files that differ from the main checkout.

This is a prototype, built to measure how long a view takes to make.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import task as tasks
from .git import GitError, git

OVERLAY, CLONE, COPY, CHECKOUT = "overlay", "clone", "copy", "checkout"
INSIDE = "QUILT_BRANCH"  # set for every command in a view, to the branch it is on
TIERS = (OVERLAY, CLONE, COPY, CHECKOUT)
# The copied index was written for other inodes. Size and time are enough to tell
# which files the reset has to rewrite.
QUIET_STAT = ("-c", "core.checkStat=minimal", "-c", "core.trustctime=false")
# What happens around every command in a view. The view has its task's branch
# checked out, so Git commands in it act on that branch. On the way in, the
# files are made to match the branch: it may have moved while nobody was in
# the view, and in an overlay the files beneath may have changed, or new ones
# appeared, when something was merged. Ignored files are left alone. On the
# way out, everything the command wrote that Git
# does not ignore is committed to the branch. Commits the command made itself
# are simply there. `busy` exists while a command runs, so a view that was cut
# off mid-command, or left in the middle of a merge, is recognised and kept.
SESSION = """
G="git -c core.checkStat=minimal -c core.trustctime=false"
synced=$1; busy=$1.busy; shift
if [ ! -e "$busy" ]; then $G reset -q --hard && $G clean -fdq || exit 125
elif [ "$(cat "$synced" 2>/dev/null)" != "$($G rev-parse HEAD)" ]; then exit 124
fi
: > "$busy"
"$@"; code=$?
merging=$($G rev-parse --git-path MERGE_HEAD); rebasing=$($G rev-parse --git-path rebase-merge)
if [ -e "$merging" ] || [ -d "$rebasing" ]; then
  echo "git quilt: a merge is unfinished in this view. It is left exactly as it is." >&2
  echo "git quilt: settle it and commit, with further commands on this branch." >&2
  exit $code
fi
$G add -A || exit 125
tree=$($G write-tree) || exit 125
if [ "$tree" != "$($G rev-parse 'HEAD^{tree}')" ]; then
  made=$($G commit-tree "$tree" -p HEAD -m "Save work from the view") || exit 125
  $G update-ref -m "quilt: save" HEAD "$made" || exit 125
fi
$G rev-parse HEAD > "$synced"
rm -f "$busy"
exit $code
"""
# The overlay is mounted on the main checkout's own path, inside a user and
# mount namespace, so every absolute path recorded in a virtual environment or
# a build cache leads into the view. The real Git directory is bound to a second
# path first, because the overlay hides it.
MOUNT = (
    'mount --bind "$1" "$2" '
    '&& mount -t overlay overlay -o "lowerdir=$3,upperdir=$4,workdir=$5,userxattr" "$3" '
    '&& cd "$3" && shift 5 || exit 125\n'
)
IDENTITY = {  # used only where the repository has no identity configured
    "GIT_AUTHOR_NAME": "quilt",
    "GIT_AUTHOR_EMAIL": "quilt@localhost",
    "GIT_COMMITTER_NAME": "quilt",
    "GIT_COMMITTER_EMAIL": "quilt@localhost",
}


@dataclass
class View:
    task: str
    tier: str
    root: Path  # everything the view owns
    tree: Path  # where a command runs; for overlay, the main checkout's path inside the mount
    made_in: float | None = None  # seconds, when this call created the view


def main_checkout(repo: str) -> Path:
    top = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    worktree = git(repo, "-C", top, "worktree", "list", "--porcelain").splitlines()[0]
    return Path(worktree.removeprefix("worktree "))


def views_dir(repo: str) -> Path:
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(common) / "quilt" / "views"


def pick(repo: str) -> str:
    """The finest tier this machine and filesystem support."""
    home = views_dir(repo)
    home.mkdir(parents=True, exist_ok=True)
    if _overlay_works(main_checkout(repo), home):
        return OVERLAY
    if _clone_works(main_checkout(repo), home):
        return CLONE
    return COPY


def materialise(repo: str, task: str, tier: str | None = None, start: str | None = None) -> View:
    """Make the task's view, and its branch if new, started from `start` or the main line."""
    tasks.ref(task)
    root = views_dir(repo) / task
    marker = root / "tier"
    if marker.exists():
        view = _view(repo, task, marker.read_text().strip(), root)
        if tier in (None, view.tier):
            return view  # brought up to date on the way in to each command
        remove(repo, task)
    with _one_at_a_time(repo):  # Git's config and worktree records take one writer at a time
        return _make(repo, task, tier, start, root, marker)


@contextlib.contextmanager
def _one_at_a_time(repo: str):
    home = views_dir(repo)
    home.mkdir(parents=True, exist_ok=True)
    with open(home / ".lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


def _make(repo: str, task: str, tier: str | None, start: str | None, root: Path, marker: Path):
    if marker.exists():  # another process made it while this one waited
        return _view(repo, task, marker.read_text().strip(), root)
    tier = tier or pick(repo)
    if tier not in TIERS:
        raise GitError(f"'{tier}' is not a kind of view. Use one of: {', '.join(TIERS)}.")
    started = time.perf_counter()
    main = main_checkout(repo)
    view = _view(repo, task, tier, root)
    root.mkdir(parents=True, exist_ok=True)
    # The view checks the task's branch out, and makes the branch on first use.
    new = tasks.tip(repo, task) is None
    if start and not new:
        raise GitError(
            f"Branch '{task}' exists already, so it cannot be started from '{start}'. "
            "Leave out --from to carry on with it."
        )
    if start and tasks.tip(repo, start) is None:
        raise GitError(f"There is no branch '{start}' to start from. See `git quilt status`.")
    branch = ["-b", task, start or tasks.base(repo)] if new else [task]
    try:
        if tier == CHECKOUT:
            git(repo, "worktree", "add", "--quiet", str(view.tree), *branch)
        else:
            # A worktree with no files: `.git` here is a file, and in an overlay it
            # hides the main checkout's `.git` directory beneath it.
            held = root / "upper" if tier == OVERLAY else view.tree
            git(repo, "worktree", "add", "--quiet", "--no-checkout", str(held), *branch)
            index = git(str(held), "rev-parse", "--path-format=absolute", "--git-path", "index")
            shutil.copyfile(_index_of(main), index.strip())
            if tier == OVERLAY:
                (root / "work").mkdir()
            else:
                _copy_into(main, view.tree, tier)
                _relocate(repo, main, view.tree)
                git(str(view.tree), *QUIET_STAT, "reset", "--quiet", "--hard")
    except (GitError, OSError, subprocess.CalledProcessError) as error:
        remove(repo, task)
        raise GitError(
            f"Could not make a {tier} view: {error}\nTry a coarser one with --tier checkout."
        ) from None
    if start:  # Git's own record of where a branch belongs: its upstream
        git(repo, "branch", "--quiet", f"--set-upstream-to={start}", task)
    marker.write_text(tier + "\n")
    view.made_in = time.perf_counter() - started
    return view


def run(
    repo: str, task: str, argv: list[str], tier: str | None = None, start: str | None = None
) -> int:
    """Run a command in the task's view and return its exit status."""
    return _spawn(repo, task, argv, tier, start=start).returncode


def run_captured(
    repo: str,
    task: str,
    argv: list[str],
    tier: str | None = None,
    start: str | None = None,
    env: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Run a command in the task's view and return its exit status and its output."""
    done = _spawn(
        repo,
        task,
        argv,
        tier,
        start=start,
        extra=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _spawn(
    repo: str, task: str, argv: list[str], tier: str | None, start=None, extra=None, **pipes
):
    view = materialise(repo, task, tier, start)
    synced = view.root / "synced"
    if os.environ.get(INSIDE):
        raise GitError(
            f"This is already the view of '{os.environ[INSIDE]}', and a view cannot open "
            "another. Leave it first, or ask whoever started this session."
        )
    env = {**os.environ, **({} if tasks._has_identity(repo) else IDENTITY), INSIDE: task}
    env.update(extra or {})
    try:
        if view.tier != OVERLAY:
            session = ["sh", "-c", SESSION, "quilt", str(synced), *argv]
            done = subprocess.run(session, cwd=view.tree, check=False, env=env, **pipes)
        else:
            done = _in_overlay(repo, view, synced, argv, env, pipes)
    except OSError as error:
        raise GitError(f"Could not start the command: {error.strerror}.") from None
    if done.returncode == 124:
        raise GitError(
            f"The view of '{task}' holds work that was never saved, and the branch has since "
            f"moved. Look at it under {view.root}, then discard it with "
            f"`git quilt clean {task}` and run this again."
        )
    if done.returncode == 127 and view.tier == CHECKOUT:
        print(
            "git quilt: a checkout view starts without dependencies. Install them in it first, "
            f"for example `git quilt run {task} -- npm install`.",
            file=sys.stderr,
        )
    return done


def _in_overlay(repo, view, synced, argv, env, pipes):
    upper = view.root / "upper"
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    admin = git(str(upper), "rev-parse", "--path-format=absolute", "--git-dir").strip()
    pointer = upper / ".git"
    outside = pointer.read_text()
    with tempfile.TemporaryDirectory(prefix="quilt-git-") as bound:
        # Inside the mount the Git directory is reached through `bound`.
        pointer.write_text(f"gitdir: {bound}/{os.path.relpath(admin, common)}\n")
        inside = f"{bound}/{os.path.relpath(synced, common)}"
        paths = [common, bound, str(view.tree), str(upper), str(view.root / "work")]
        session = ["sh", "-c", MOUNT + SESSION, "quilt", *paths, inside, *argv]
        try:
            return subprocess.run(["unshare", "-Urm", *session], check=False, env=env, **pipes)
        finally:
            pointer.write_text(outside)


def tier_of(repo: str, task: str) -> str | None:
    """The kind of view a task has on disk, or None when it has none."""
    marker = views_dir(repo) / task / "tier"
    return marker.read_text().strip() if marker.exists() else None


def remove(repo: str, task: str) -> None:
    root = views_dir(repo) / task
    for held in (root / "upper", root / "tree"):
        if (held / ".git").exists():
            # If Git refuses, the directory goes below and the prune clears its record.
            with contextlib.suppress(GitError):
                git(repo, "worktree", "remove", "--force", str(held))
    work = root / "work" / "work"  # overlayfs leaves this without any permission bits
    if work.exists():
        work.chmod(0o700)
    shutil.rmtree(root, ignore_errors=True)
    git(repo, "worktree", "prune")


def _view(repo: str, task: str, tier: str, root: Path) -> View:
    return View(task, tier, root, main_checkout(repo) if tier == OVERLAY else root / "tree")


def _index_of(main: Path) -> str:
    return git(str(main), "rev-parse", "--path-format=absolute", "--git-path", "index").strip()


def _clone_command() -> list[str]:
    # -c on macOS asks for clonefile(2); GNU cp spells it --reflink.
    return ["cp", "-cRp"] if sys.platform == "darwin" else ["cp", "-Rp", "--reflink=always"]


def _copy_into(main: Path, tree: Path, tier: str) -> None:
    entries = [str(entry) for entry in main.iterdir() if entry.name != ".git"]
    if not entries:
        return
    copy = _clone_command() if tier == CLONE else ["cp", "-Rp"]
    done = subprocess.run([*copy, *entries, str(tree)], capture_output=True, check=False)
    if done.returncode != 0:
        why = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise GitError(why[0] if why else "the files could not be copied")


def _relocate(repo: str, main: Path, tree: Path) -> int:
    """Rewrite the main checkout's path to the view's, in the copied untracked text files."""
    tracked = {line.split("/")[0] for line in git(repo, "ls-files").splitlines()}
    roots = [str(e) for e in tree.iterdir() if e.name != ".git" and e.name not in tracked]
    if not roots:
        return 0
    old, new = str(main).encode(), str(tree).encode()
    found = subprocess.run(  # -I leaves binary files alone, -F takes the path literally
        ["grep", "-rlIFZ", "-e", str(main), *roots], capture_output=True, check=False
    ).stdout
    count = 0
    for name in filter(None, found.split(b"\0")):
        path = Path(os.fsdecode(name))
        if path.is_symlink():
            continue
        was = path.stat()
        path.write_bytes(path.read_bytes().replace(old, new))
        os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))  # caches judge by time
        count += 1
    return count


def _clone_works(main: Path, home: Path) -> bool:
    probe = home / ".probe"
    probe.write_text("x")
    try:
        done = subprocess.run(
            [*_clone_command(), str(probe), str(home / ".probe2")], capture_output=True, check=False
        )
        return done.returncode == 0
    finally:
        probe.unlink(missing_ok=True)
        (home / ".probe2").unlink(missing_ok=True)


def _overlay_works(main: Path, home: Path) -> bool:
    if sys.platform != "linux" or shutil.which("unshare") is None:
        return False
    with tempfile.TemporaryDirectory(dir=home) as scratch:
        for name in ("upper", "work", "merged"):
            os.mkdir(os.path.join(scratch, name))
        paths = [str(main), *(os.path.join(scratch, n) for n in ("upper", "work", "merged"))]
        probe = 'mount -t overlay overlay -o "lowerdir=$1,upperdir=$2,workdir=$3,userxattr" "$4"'
        done = subprocess.run(
            ["unshare", "-Urm", "sh", "-c", probe, "quilt", *paths],
            capture_output=True,
            check=False,
        )
        return done.returncode == 0
