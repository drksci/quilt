"""A view: a task's tree made real on disk, so that a command can run in it.

The task's branch is the truth and a view is a cache of it. A view is a
linked worktree whose files are not checked out but borrowed from the main
checkout, so untracked dependencies and build output come
along. Four tiers, finest first, and quilt takes the finest the machine
supports without being told:

- overlay: an overlayfs mount over the main checkout and at its path, inside
  a user and mount namespace. Linux 5.11 or later. Only the command sees the
  mount; the written layer is kept between commands.
- clone: a copy-on-write copy of the main checkout, made file by file with the
  `reflink-copy` library: APFS on macOS, Btrfs or XFS on Linux, and ReFS on
  Windows. If one file cannot be cloned, the whole clone is refused and quilt
  makes a plain copy instead, so a clone view is never a half-copy.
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
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import reflink_copy

from . import alone as private
from . import ports
from . import task as tasks
from .git import GitError, git

try:
    import fcntl
except ImportError:  # native Windows; materialise() refuses there before it is needed
    fcntl = None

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
    if sys.platform == "win32":
        raise GitError(
            "git quilt does not run on native Windows yet: it starts commands with `sh` and "
            "takes file locks that Windows lacks. Use WSL 2: run `wsl --install` in PowerShell, "
            "then in the Linux shell run `git clone <url> ~/repo` and `cd ~/repo`, and run "
            "`git quilt` there. Keep the repository in the Linux filesystem, not under /mnt/c."
        )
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
    chosen = tier is not None
    tier = tier or pick(repo)
    if tier not in TIERS:
        raise GitError(f"'{tier}' is not a kind of view. Use one of: {', '.join(TIERS)}.")
    if chosen:  # a kind asked for by name is checked first, so a refusal can say why
        problem = _problem(repo, tier)
        if problem:
            raise GitError(_refusal(repo, task, tier, problem))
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
        if tier == CLONE and not chosen:  # the probe passed, but a file would not clone
            print(
                f"git quilt: a file could not be cloned ({error}). Making a plain copy instead.",
                file=sys.stderr,
            )
            return _make(repo, task, COPY, start, root, marker)
        raise GitError(_refusal(repo, task, tier, str(error), probed=False)) from None
    if tier in (COPY, CHECKOUT) and not chosen and _on_windows_drive(main):
        print(f"git quilt: {_WINDOWS_DRIVE}", file=sys.stderr)
    if start:  # Git's own record of where a branch belongs: its upstream
        git(repo, "branch", "--quiet", f"--set-upstream-to={start}", task)
    marker.write_text(tier + "\n")
    view.made_in = time.perf_counter() - started
    return view


def run(
    repo: str,
    task: str,
    argv: list[str],
    tier: str | None = None,
    start: str | None = None,
    net: str = ports.PRIVATE,
) -> int:
    """Run a command in the task's view and return its exit status.

    `net` says what the command gets: its own localhost with the outside network kept
    (PRIVATE, the default), its own localhost and no network (ALONE), or the machine's own
    ports (SHARED). Where a private localhost cannot be made, the command runs as with SHARED.
    """
    return _spawn(repo, task, argv, tier, start=start, net=net).returncode


def run_captured(
    repo: str,
    task: str,
    argv: list[str],
    tier: str | None = None,
    start: str | None = None,
    env: dict[str, str] | None = None,
    net: str = ports.PRIVATE,
) -> tuple[int, str]:
    """Run a command in the task's view and return its exit status and its output."""
    done = _spawn(
        repo,
        task,
        argv,
        tier,
        start=start,
        extra=env,
        net=net,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _spawn(
    repo: str,
    task: str,
    argv: list[str],
    tier: str | None,
    start=None,
    extra=None,
    net=ports.PRIVATE,
    **pipes,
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
    # Only the command is isolated: the saving before and after it is Git's, and keeps the network.
    if net == ports.ALONE:
        argv = private.wrap(argv)
    elif net == ports.PRIVATE:
        argv = ports.wrap(argv)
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


_WINDOWS_DRIVE = (
    "this repository is on the Windows drive (under /mnt), where views are slow and cannot "
    "be cloned or overlaid. Clone it into the Linux filesystem instead, for example "
    "`git clone <url> ~/repo`."
)


def _on_windows_drive(main: Path) -> bool:
    """True inside WSL when the checkout is on a Windows drive, mounted under /mnt."""
    return "microsoft" in platform.release().lower() and main.parts[:2] == ("/", "mnt")


def _copy_into(main: Path, tree: Path, tier: str) -> None:
    """Copy everything in the main checkout but `.git` into `tree`.

    A clone makes each file a reflink, and refuses at the first one that will not
    clone, so that the caller can make a plain copy and no view is half a copy. Both
    tiers keep modes and times, and recreate directories and symbolic links. Sockets,
    pipes and device files are left out: a copy of one would not be the same thing.
    """
    copy = _clone_file if tier == CLONE else shutil.copyfile
    made: list[tuple[str, str]] = []  # directories, whose times are set last
    pending = [
        (str(entry), str(tree / entry.name)) for entry in main.iterdir() if entry.name != ".git"
    ]
    while pending:
        source, target = pending.pop()
        info = os.lstat(source)
        if stat.S_ISLNK(info.st_mode):
            os.symlink(os.readlink(source), target)
            with contextlib.suppress(OSError, NotImplementedError):
                os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns), follow_symlinks=False)
        elif stat.S_ISDIR(info.st_mode):
            os.mkdir(target)
            made.append((source, target))
            with os.scandir(source) as entries:
                pending.extend((e.path, os.path.join(target, e.name)) for e in entries)
        elif stat.S_ISREG(info.st_mode):
            copy(source, target)
            shutil.copystat(source, target)
    for source, target in reversed(made):
        shutil.copystat(source, target)


def _clone_file(source: str, target: str) -> None:
    if os.path.getsize(source) == 0:  # nothing to share
        open(target, "wb").close()
        return
    try:
        reflink_copy.reflink(source, target)
    except OSError as error:
        raise GitError(f"{source} cannot be cloned: {error}") from None


def _relocate(repo: str, main: Path, tree: Path) -> int:
    """Rewrite the main checkout's path to the view's, in the copied untracked text files."""
    tracked = {line.split("/")[0] for line in git(repo, "ls-files").splitlines()}
    roots = [str(e) for e in tree.iterdir() if e.name != ".git" and e.name not in tracked]
    if not roots:
        return 0
    old, new = str(main).encode(), str(tree).encode()
    # -I leaves binary files alone and -F takes the path literally. The names come back
    # separated by NUL: spelt --null, because BSD grep on macOS reads -Z as "decompress".
    found = subprocess.run(
        ["grep", "-rlIF", "--null", "-e", str(main), *roots], capture_output=True, check=False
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
    return _clone_problem(home) is None


def _clone_problem(home: Path) -> str | None:
    """Why this filesystem cannot clone a file, or None when it can."""
    probe, copy = home / ".probe", home / ".probe2"
    probe.write_text("x")
    try:
        reflink_copy.reflink(probe, copy)
        return None
    except OSError as error:
        return f"the filesystem under {home} cannot clone files ({error})"
    finally:
        probe.unlink(missing_ok=True)
        copy.unlink(missing_ok=True)


def _overlay_works(main: Path, home: Path) -> bool:
    return _overlay_problem(main, home) is None


def _overlay_problem(main: Path, home: Path) -> str | None:
    """Why an unprivileged overlay mount is not possible here, or None when it is."""
    if sys.platform != "linux":
        return f"an overlay mount needs Linux, and this is {platform.system()}"
    if shutil.which("unshare") is None:
        return "the `unshare` command is missing (it is part of util-linux)"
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
    if done.returncode == 0:
        return None
    why = done.stderr.decode("utf-8", "replace").strip().splitlines()
    return (
        "the kernel refused an unprivileged overlay mount"
        + (f" ({why[-1]})" if why else "")
        + ". Linux 5.11 or later is needed, and a container may switch user namespaces off"
    )


def _problem(repo: str, tier: str) -> str | None:
    """Why a kind of view asked for by name cannot be made on this machine, if it cannot."""
    home = views_dir(repo)
    home.mkdir(parents=True, exist_ok=True)
    if tier == OVERLAY:
        return _overlay_problem(main_checkout(repo), home)
    if tier == CLONE:
        return _clone_problem(home)
    return None


def _refusal(repo: str, task: str, tier: str, why: str, probed: bool = True) -> str:
    """A refusal that names the next thing to type: the next coarser kind of view."""
    coarser = TIERS[TIERS.index(tier) + 1] if tier != CHECKOUT else None
    head = f"No {tier} view here: {why}" if probed else f"Could not make a {tier} view: {why}"
    if coarser is None:
        return f"{head}\nCheck that the disk has room, then run the command again."
    advice = (
        f"\nUse a coarser kind: `git quilt run {task} --tier {coarser} -- COMMAND`, "
        f"or leave out --tier and quilt takes the finest that works. `git quilt status` "
        "shows which that is."
    )
    if tier in (CLONE, COPY) and _on_windows_drive(main_checkout(repo)):
        advice += f"\n{_WINDOWS_DRIVE[0].upper()}{_WINDOWS_DRIVE[1:]}"
    return head + advice
