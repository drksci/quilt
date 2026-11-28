"""What is in flight: each task, what it touches, and where tasks overlap.

Also the first look at a repository, which reports what quilt found there
and writes nothing.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import locks, patches, ports, view
from . import task as tasks
from .git import Blobs, Commit, GitError, attempt, changes, git, raw
from .locks import PERSON, Lock
from .survey import CODE, DERIVED, LIST, Report, Touched, _collides, _read, _touched, file_kind
from .units import TOP, units


@dataclass
class PatchState:
    id: str
    where: str  # `path::function` when the function is known, else `path:line`
    assigned: str | None  # the branch it is for
    generated: bool = False  # written by an outline step, not by a person


@dataclass
class TaskState:
    name: str
    commit: str
    edits: int  # commits the task has that the main line does not
    behind: int  # commits its base has gained since the task began
    onto: str  # the branch it merges into
    idle_seconds: int
    view: str | None
    files: list[str] = field(default_factory=list)
    surfaces: dict[str, str] = field(default_factory=dict)  # surface to kind
    edges: list[str] = field(default_factory=list)  # units whose signature it changes or removes
    layout: list[str] = field(default_factory=list)  # those of `edges` that differ in layout only
    patches: list[PatchState] = field(default_factory=list)  # patches still open on the branch


@dataclass
class Overlap:
    surface: str
    kind: str
    tasks: list[str]
    collides: bool  # False when the kind's rule lets both changes stand
    verdict: str = ""  # what the merge will do, in words


@dataclass
class Status:
    head: str
    branch: str
    tasks: list[TaskState] = field(default_factory=list)
    overlaps: list[Overlap] = field(default_factory=list)
    locks: list[Lock] = field(default_factory=list)
    # A function assigned to a branch is a patch: not declared yet, open, or being filled.
    holes: dict[str, str] = field(default_factory=dict)
    # Whether a command in a view has a localhost of its own: "private" or "shared". Empty when
    # no branch has a view, since finding out costs a moment.
    ports: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _branch(repo: str) -> str:
    """The branch the main checkout is on: the main line."""
    try:
        main = str(view.main_checkout(repo))
        return git(main, "symbolic-ref", "--short", "-q", "HEAD").strip()
    except GitError:
        return "detached"


def status(repo: str, only: str | None = None) -> Status:
    """Everything in flight, or with `only` a single branch, which is quicker."""
    head = git(str(view.main_checkout(repo)), "rev-parse", "HEAD").strip()
    out = Status(head, _branch(repo))
    # Work in flight is every local branch with commits the main line does not have.
    listed = git(
        repo,
        "for-each-ref",
        "--no-merged",
        head,
        "--format=%(refname) %(objectname) %(committerdate:unix)",
        tasks.REFS,
    )
    touched: dict[str, Touched] = {}
    deleted: dict[str, set[str]] = {}  # the files each branch removes
    held = locks.held(repo)
    given = patches.owners(held)
    blobs, cache = Blobs(repo), {}
    try:
        for line in listed.splitlines():
            name, commit, when = line.split()
            name = name.removeprefix(tasks.REFS)
            if only not in (None, name):
                continue
            # A branch is measured against the branch it was started from.
            onto = tasks.parent(repo, name)
            under = tasks.tip(repo, onto) if onto else head
            start = git(repo, "merge-base", under, commit).strip()
            changed = changes(repo, start, commit)
            touched[name] = _touched(Commit(commit, changed), blobs, cache, set(), Report())
            deleted[name] = {c.path for c in changed if c.new is None}
            out.tasks.append(
                TaskState(
                    name,
                    commit,
                    int(git(repo, "rev-list", "--count", f"{start}..{commit}")),
                    int(git(repo, "rev-list", "--count", f"{start}..{under}")),
                    onto or out.branch,
                    max(0, int(time.time()) - int(when)),
                    view.tier_of(repo, name),
                    sorted(c.path for c in changed),
                    dict(sorted(touched[name].units.items())),
                    sorted(touched[name].edge_changed),
                    sorted(touched[name].layout_only),
                    [
                        PatchState(
                            m.id,
                            patches.where(repo, commit, m),
                            patches.owner(m, given),
                            m.generated,
                        )
                        for m in patches.find(repo, commit)
                    ],
                )
            )
    finally:
        blobs.close()

    out.locks = sorted((lock for lock, _ in held.values()), key=lambda k: k.surface)
    for lock in out.locks:
        if lock.by != PERSON and not lock.surface.startswith(patches.PATCH):
            mine = next((t for t in out.tasks if t.name == lock.holder), None)
            out.holes[lock.surface] = (
                "being filled"
                if mine and any(lock.covers(surface) for surface in mine.surfaces)
                else "open"
                if _exists(
                    repo,
                    tasks.tip(repo, tasks.parent(repo, lock.holder) or "") or head,
                    lock.surface,
                )
                else "not declared yet"
            )
    holders: dict[str, list[str]] = {}
    for name, t in touched.items():
        for surface in t.units:
            holders.setdefault(surface, []).append(name)
    onto = {t.name: t.onto for t in out.tasks}
    tips = {t.name: t.commit for t in out.tasks}
    views = {t.name: t.view for t in out.tasks}
    code_files = set().union(*(t.code_files for t in touched.values())) if touched else set()
    ancestors: dict[tuple[str, str], bool] = {}
    merges: dict[tuple[str, str], set[str] | None] = {}

    def under(name: str) -> set[str]:
        seen: set[str] = set()
        while name in onto and name not in seen:
            seen.add(name)
            name = onto[name]
        return seen

    def within(n: str, m: str) -> bool:
        """Whether branch n is part of branch m's work: its parent, or contained in it.

        A branch an agent makes for itself inside its view points at, or behind, the agent's own
        branch. Of two at the same commit the one with a view is the agent, else the first by name.
        """
        if n in under(m):
            return True
        if tips[n] == tips[m]:
            keeper = min((n, m), key=lambda x: (views[x] is None, x))
            return keeper == m
        if (n, m) not in ancestors:
            code, _ = attempt(repo, "merge-base", "--is-ancestor", tips[n], tips[m])
            ancestors[(n, m)] = code == 0
        return ancestors[(n, m)]

    def conflicts(a: str, b: str) -> set[str] | None:
        """The paths on which Git cannot merge two branches, or None where it cannot say."""
        if (a, b) not in merges:
            code, said = attempt(
                repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", tips[a], tips[b]
            )
            merges[(a, b)] = set(said.strip().splitlines()[1:]) if code in (0, 1) else None
        return merges[(a, b)]

    for surface, names in sorted(holders.items()):
        # A branch and the branch it was started from are one line of work, not two.
        names = [n for n in names if not any(n != m and within(n, m) for m in names)]
        if len(names) < 2:
            continue
        pairs = [(a, b) for i, a in enumerate(names) for b in names[i + 1 :]]
        clash = any(_collides(surface, touched[b], touched[a]) for a, b in pairs)
        kind = touched[names[0]].units[surface]
        verdict = "collide" if clash else _stands(kind)
        path = surface.partition("::")[0]
        # Where the kind's rule is not what the merge does, ask Git: loose text in a code file is
        # merged by Git alone, and a file one branch removes may have been renamed.
        removed = any(path in deleted[n] for n in names) and not all(
            path in deleted[n] for n in names
        )
        if kind != DERIVED and (removed or (surface.endswith("::<top>") and path in code_files)):
            found = [conflicts(a, b) for a, b in pairs]
            if None not in found:
                clash = any(path in c for c in found)
                verdict = (
                    "collide"
                    if clash
                    else "merge follows the rename"
                    if removed
                    else "merge is clean, as the edits are apart"
                )
        out.overlaps.append(Overlap(surface, kind, names, clash, verdict))
    return out


def words_added(repo: str, old: str, new: str) -> set[str]:
    """The words in the code lines added between two commits: what the change mentions.

    Only files that hold functions count. A word such as `get` or `request` in a changelog or a
    document is prose, and would send a fill back for nothing.
    """
    blobs = Blobs(repo)
    try:
        code = [
            c
            for c in changes(repo, old, new)
            if file_kind(c.path, [blobs.read(sha) for sha in (c.old, c.new) if sha]) == CODE
        ]
        return _touched(Commit(new, code), blobs, {}, set(), Report()).mentions
    finally:
        blobs.close()


def edges_between(repo: str, old: str, new: str) -> list[str]:
    """The units whose signature changed or went away between two commits."""
    return edge_changes(repo, old, new)[0]


def edge_changes(repo: str, old: str, new: str) -> tuple[list[str], list[str]]:
    """The units whose signature changed or went away between two commits, and those of them
    that differ in layout only."""
    if old == new:
        return [], []
    blobs = Blobs(repo)
    try:
        touched = _touched(Commit(new, changes(repo, old, new)), blobs, {}, set(), Report())
    finally:
        blobs.close()
    return sorted(touched.edge_changed), sorted(touched.layout_only)


def renames(repo: str, task: str) -> dict[str, str]:
    """The functions a branch only renamed or moved, as the old surface and the new one.

    One unit removed and one added with exactly the same body (the text after the signature,
    nested units apart), and no other removed or added unit with that body. That is as much as
    Git can show of a rename. Anything less sure is left as a change to the old function.
    """
    tip = tasks.tip(repo, task)
    onto = tasks.parent(repo, task)
    main = str(view.main_checkout(repo))
    under = tasks.tip(repo, onto) if onto else git(main, "rev-parse", "HEAD").strip()
    if tip is None or not under:
        return {}
    start = git(repo, "merge-base", under, tip).strip()
    gone: dict[str, list[str]] = {}
    came: dict[str, list[str]] = {}
    blobs, cache = Blobs(repo), {}
    try:
        for change in changes(repo, start, tip):
            old = _read(change.path, change.old, blobs, cache)
            new = _read(change.path, change.new, blobs, cache)
            before = (old.units if old else None) or {}
            after = (new.units if new else None) or {}
            for name, unit in before.items():
                if name != TOP and name not in after:
                    gone.setdefault(unit.interior, []).append(f"{change.path}::{name}")
            for name, unit in after.items():
                if name != TOP and name not in before:
                    came.setdefault(unit.interior, []).append(f"{change.path}::{name}")
    finally:
        blobs.close()
    return dict(
        sorted(
            (was[0], came[body][0])
            for body, was in gone.items()
            if len(was) == 1 and len(came.get(body, [])) == 1
        )
    )


def followed(repo: str, task: str, found: Status) -> dict[str, str]:
    """Functions assigned to another branch that this branch renamed or moved, old to new."""
    mine = next((t for t in found.tasks if t.name == task), None)
    held = {k.surface for k in found.locks if k.by == locks.TASK and k.holder != task}
    if mine is None or not held & set(mine.surfaces):
        return {}
    return {old: new for old, new in renames(repo, task).items() if old in held}


def concerns(repo: str, task: str, found: Status | None = None) -> list[str]:
    """What stands between a task and a clean merge, each with what to do about it."""
    found = found or status(repo)
    mine = next((t for t in found.tasks if t.name == task), None)
    if mine is None:
        return []
    out = []
    seen, moved = locks.last_seen(repo), followed(repo, task, found)
    for lock in found.locks:
        hit = sorted(
            s
            for s in mine.surfaces
            if lock.covers(s)
            and lock.holder != task
            and not (lock.by == locks.TASK and s == lock.surface and s in moved)
        )
        if hit:
            where = ", ".join(s.removesuffix("::<top>") for s in hit[:3])
            held = (
                f"locked by {lock.holder}" if lock.by == PERSON else f"assigned to '{lock.holder}'"
            )
            if lock.by == locks.TASK and lock.lapsed(seen(lock.holder)):
                then = (
                    f"The assignment has lapsed, as '{lock.holder}' has been idle for over "
                    f"{_age(locks.IDLE)}: take it over with `git quilt assign --for {task} "
                    f"{lock.surface}`, or ask for `git quilt unlock {lock.surface}`."
                )
            else:
                then = f"Undo it, or ask for `git quilt unlock {lock.surface}`."
            out.append(f"{where} is {held}, so this branch cannot merge with that change. {then}")
    into = found.head if mine.onto == found.branch else tasks.tip(repo, mine.onto) or found.head
    out += patches.removed_from_others(repo, task, into, mine.commit)
    for o in found.overlaps:
        if o.collides and task in o.tasks:
            others = ", ".join(f"'{n}'" for n in o.tasks if n != task)
            out.append(
                f"{o.surface} is also changed by {others}. The first to merge wins, and "
                "the other updates its branch with `git merge` inside its view."
            )
    return out


def with_ports(s: Status) -> Status:
    """Say whether commands in a view have a localhost of their own. Asking costs a moment, so
    only the commands that show it ask."""
    if any(t.view for t in s.tasks):
        s.ports = "shared" if ports.problem() else "private"
    return s


def render(s: Status) -> str:
    lines = [f"{s.branch}  {s.head[:8]}"]
    if not s.tasks:
        lines.append("  no branches in flight. Start one with `git quilt switch BRANCH`.")
        return "\n".join(lines + _locks_section(s, set()))
    for i, t in enumerate(s.tasks):
        last = i == len(s.tasks) - 1
        fork, rail = ("└─", "  ") if last else ("├─", "│ ")
        notes = [
            f"{t.edits} edit{'s' * (t.edits != 1)}",
            f"{len(t.files)} file{'s' * (len(t.files) != 1)}",
        ]
        notes.append(f"idle {_age(t.idle_seconds)}")
        if t.behind:
            notes.append(f"{t.behind} behind")
        if t.view:
            notes.append(f"{t.view} view")
            if s.ports:
                notes.append(f"{s.ports} ports")
        onto = "" if t.onto == s.branch else f" (onto {t.onto})"
        lines.append(f"{fork} {t.name}{onto}  " + ", ".join(notes))
        shared = {o.surface: o for o in s.overlaps if t.name in o.tasks}
        for surface, kind in t.surfaces.items():
            mark = " "
            if surface in shared:
                mark = "!" if shared[surface].collides else "~"
            lines.append(f"{rail}   {mark} {kind:<7} {surface}")
        for p in t.patches:
            who = f", for {p.assigned}" if p.assigned else ""
            made = ", generated" if p.generated else ""
            lines.append(f"{rail}     patch   {p.id}  {p.where}{who}{made}")
    if s.overlaps:
        lines += ["", "overlaps"]
        for o in s.overlaps:
            verdict = o.verdict or ("collide" if o.collides else _stands(o.kind))
            lines.append(
                f"  {'!' if o.collides else '~'} {o.surface}  {', '.join(o.tasks)}  {verdict}"
            )
    else:
        lines += ["", "no two branches change the same file or function"]
    written = {surface for t in s.tasks for surface in t.surfaces}
    return "\n".join(lines + _locks_section(s, written))


def _locks_section(s: Status, written: set[str]) -> list[str]:
    out = []
    holes = [k for k in s.locks if k.by != PERSON and not k.surface.startswith(patches.PATCH)]
    if holes:
        out += ["", "patches"]
        out += [f"  {k.surface}  {s.holes.get(k.surface, 'open')}, for {k.holder}" for k in holes]
    text = render_locks([k for k in s.locks if k.by == PERSON])
    return out + (["", "locked by a person", text] if text else [])


def render_locks(found: list[Lock], seen=None) -> str:
    """The locks, one to a line. With `seen` (see `locks.last_seen`), an assignment whose branch
    has been idle too long is marked as lapsed, which a fresh `assign` takes over."""
    lines = []
    for lock in found:
        who = (
            lock.holder
            if lock.by == PERSON
            else "released, for no one"
            if lock.by == "released"
            else f"for {lock.holder}"
        )
        line = f"  {lock.surface}  {who}, {_age(max(0, int(time.time()) - lock.since))}"
        if seen and lock.by == locks.TASK and lock.lapsed(seen(lock.holder)):
            line += (
                f", lapsed: idle for over {_age(locks.IDLE)}. "
                f"`git quilt assign --for BRANCH {lock.surface}` takes it over"
            )
        lines.append(line)
    return "\n".join(lines)


def _exists(repo: str, at: str, surface: str) -> bool:
    """Whether a surface is on the main line already."""
    path, _, name = surface.partition("::")
    try:
        data = raw(repo, "cat-file", "blob", f"{at}:{path}")
    except GitError:
        return False
    return not name or name in (units(path, data) or {})


def _stands(kind: str) -> str:
    if kind == DERIVED:
        return "regenerated, not merged"
    return "entries commute" if kind == LIST else "compatible"


def _age(seconds: int) -> str:
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{seconds // size} {unit}"
    return f"{seconds} s"


# ---- first look at a repository ----

COMMAND = re.compile(r"`([^`\n]{3,80})`")
RULE_FILES = ("AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md", ".github/copilot-instructions.md")


def first_look(repo: str) -> dict:
    """What quilt found in this repository. Reads only."""
    root = view.main_checkout(repo)
    tracked = git(repo, "ls-files").splitlines()
    home = view.views_dir(repo)
    fresh = not home.parent.exists()
    tier = view.pick(repo)
    if fresh:  # the probe made quilt's directory; a first look leaves nothing behind
        shutil.rmtree(home.parent, ignore_errors=True)
    return {
        "repository": str(root),
        "tracked_files": len(tracked),
        "branch": _branch(repo),
        "view": tier,
        "ports": "shared" if ports.problem() else "private",
        "ports_note": ports.note(),
        "untracked_at_top": sorted(
            p.name for p in root.iterdir() if p.name != ".git" and not _tracked(p.name, tracked)
        ),
        "rule_files": [name for name in RULE_FILES if (root / name).is_file()],
        "tool_directories": sorted(
            {path.split("/")[0] for path in tracked if path.startswith(".") and "/" in path}
        ),
        "workflows": sorted(p for p in tracked if p.startswith(".github/workflows/")),
        "check_commands": _checks(root),
        "tasks": len(status(repo).tasks),
    }


def render_first_look(found: dict) -> str:
    def listed(items: list[str], none: str) -> str:
        return ", ".join(items) if items else none

    checks = found["check_commands"]
    lines = [
        f"quilt in {found['repository']}",
        "",
        f"  tracked files        {found['tracked_files']}",
        f"  view                 {found['view']}  ({VIEW_NOTE[found['view']]})",
        f"  ports                {found['ports']}  ({found['ports_note']})",
        "  shared with views    " + listed(found["untracked_at_top"], "nothing untracked"),
        "  rule files found     " + listed(found["rule_files"], "none"),
        "  tool directories     " + listed(found["tool_directories"], "none"),
        "  check command        "
        + (checks[0] if checks else "none found; name one with --check when merging"),
    ]
    lines += [f"                       {other}" for other in checks[1:]]
    lines += [
        f"  branches in flight   {found['tasks']}",
        "",
        "Nothing was written. quilt keeps its state in refs/quilt/ and .git/quilt/.",
        "",
        "  git quilt switch BRANCH           a shell on BRANCH; no checkout is switched",
        "  git quilt run BRANCH -- COMMAND   a command, or an agent, on BRANCH",
        "  git quilt status                  branches in flight, locks, patches and overlaps",
        "  git quilt merge BRANCH            merge it; the check runs if a signature changed",
        "  git quilt lock PATH               keep every branch out of a file or directory",
        "  git quilt brief                   a briefing to hand to an agent",
    ]
    return "\n".join(lines)


VIEW_NOTE = {
    view.OVERLAY: "overlay mount: instant, dependencies shared",
    view.CLONE: "copy-on-write clone: dependencies shared",
    view.COPY: "plain copy: dependencies copied; slower to make and uses their space again",
    view.CHECKOUT: "plain checkout: dependencies must be installed in each view",
}


def _tracked(name: str, tracked: list[str]) -> bool:
    return any(path == name or path.startswith(name + "/") for path in tracked)


def _checks(root: Path) -> list[str]:
    """Check commands the repository itself declares, most direct first."""
    found: list[str] = []
    for folder in ("scripts", "bin", "."):
        for name in ("check", "test"):
            script = root / folder / name
            if script.is_file() and os.access(script, os.X_OK):
                found.append(f"./{name}" if folder == "." else f"{folder}/{name}")
    makefile = root / "Makefile"
    if makefile.is_file():
        text = makefile.read_text(errors="replace")
        found += [f"make {t}" for t in ("check", "test") if re.search(rf"^{t}:", text, re.M)]
    for name in RULE_FILES:
        if (root / name).is_file():
            for command in COMMAND.findall((root / name).read_text(errors="replace")):
                if re.search(r"\b(test|check|pytest)\b", command) and " " in command.strip():
                    found.append(command.strip())
    return list(dict.fromkeys(found))[:5]


def brief(found: dict) -> str:
    """A briefing for an agent: what quilt found here and how to fit in with it."""

    def listed(items: list[str]) -> str:
        return ", ".join(f"`{item}`" for item in items)

    inside = os.environ.get(view.INSIDE)
    lines = [
        "Several agents are working on this repository at once, each on its own branch.",
        "",
    ]
    if inside:
        lines += [
            f"You are on branch `{inside}`, in a private view of the repository. No other agent "
            "sees your files and you do not see theirs, although everyone is at this same path.",
            "",
            "Work exactly as you normally would.",
            "- Edit files, run the tests and builds, and use `git` as usual: commit, diff, log, "
            "push. The installed dependencies are already here.",
            "- Stay on this branch. Do not switch branches or check out another one.",
            *(
                [
                    "- Every command you run has a `localhost` of its own, so a test server on a "
                    "fixed port cannot clash with another agent's. The outside network works as "
                    "usual. Nothing needs choosing."
                ]
                if found["ports"] == "private"
                else [
                    "- Ports are shared on this machine, so a test server on a fixed port can "
                    "clash with another agent's. `git quilt alone -- COMMAND` gives a command a "
                    "private `localhost` and no outside network."
                ]
            ),
            "- When you stop, anything you have not committed is committed to the branch for "
            "you. Nothing is lost.",
            "- To see what the other branches are changing, run `git quilt status`.",
            f"- If the main line has moved and you need it, run `git merge {found['branch']}` "
            "and settle any conflict here, as in any Git merge.",
            "- You do not merge your own branch. Whoever started you does that.",
        ]
    else:
        lines += [
            "Each branch gets a private view of the repository at this same path, with the "
            "installed dependencies, so nobody switches the checkout and nobody waits.",
            "",
            "- Start an agent or a shell on a branch (made if new): "
            "`git quilt run BRANCH -- COMMAND`, or `git quilt switch BRANCH`.",
            "- Inside, work as usual with ordinary tools and ordinary `git`. On the way out, "
            "uncommitted work is committed to the branch.",
            "- You cannot move a running process into a view. If you are already running and "
            "must change a file on a branch, do it through a command, for example "
            "`git quilt run BRANCH -- sh -c 'cat > PATH' < NEWFILE`. Do not edit the checkout "
            "itself.",
            "- See every branch in flight, and where two of them touch the same thing, with "
            "`git quilt status`.",
            "- Merge a finished branch with `git quilt merge BRANCH`. It merges onto the "
            "current main line, runs the check on the result if a function's signature changed, "
            "and only then moves the branch. A refusal says what to do.",
        ]
    lines += [
        "",
        "quilt changes only where work happens. Keep following the process, roles, "
        "specifications and conventions this repository already has:",
    ]
    facts = [
        ("rule files", found["rule_files"]),
        ("tool and process directories", found["tool_directories"]),
        ("pipelines", found["workflows"]),
        ("check commands", found["check_commands"]),
    ]
    lines += [f"- {label}: {listed(items)}" for label, items in facts if items]
    if not any(items for _, items in facts):
        lines.append("- none were found. Ask before assuming a process.")
    lines += [
        "",
        "A file or directory that a person has locked (see `git quilt locks`) is not yours to "
        "change, such as a specification or a test. A branch that changes one will not merge.",
    ]
    return "\n".join(lines)
