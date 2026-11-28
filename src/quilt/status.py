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

from . import task as tasks
from . import view
from .git import Blobs, Commit, GitError, changes, git
from .survey import DERIVED, LIST, Report, Touched, _collides, _touched


@dataclass
class TaskState:
    name: str
    commit: str
    edits: int  # commits the task has that the main line does not
    behind: int  # commits the main line has gained since the task began
    idle_seconds: int
    view: str | None
    files: list[str] = field(default_factory=list)
    surfaces: dict[str, str] = field(default_factory=dict)  # surface to kind


@dataclass
class Overlap:
    surface: str
    kind: str
    tasks: list[str]
    collides: bool  # False when the kind's rule lets both changes stand


@dataclass
class Status:
    head: str
    branch: str
    tasks: list[TaskState] = field(default_factory=list)
    overlaps: list[Overlap] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def status(repo: str) -> Status:
    head = tasks.base(repo)
    try:
        branch = git(repo, "symbolic-ref", "--short", "-q", "HEAD").strip()
    except GitError:
        branch = "detached"
    out = Status(head, branch)
    listed = git(
        repo, "for-each-ref", "--format=%(refname) %(objectname) %(committerdate:unix)", tasks.REFS
    )
    touched: dict[str, Touched] = {}
    blobs, cache = Blobs(repo), {}
    try:
        for line in listed.splitlines():
            name, commit, when = line.split()
            name = name.removeprefix(tasks.REFS)
            start = git(repo, "merge-base", head, commit).strip()
            changed = changes(repo, start, commit)
            touched[name] = _touched(Commit(commit, changed), blobs, cache, set(), Report())
            out.tasks.append(
                TaskState(
                    name,
                    commit,
                    int(git(repo, "rev-list", "--count", f"{start}..{commit}")),
                    int(git(repo, "rev-list", "--count", f"{start}..{head}")),
                    max(0, int(time.time()) - int(when)),
                    view.tier_of(repo, name),
                    sorted(c.path for c in changed),
                    dict(sorted(touched[name].units.items())),
                )
            )
    finally:
        blobs.close()

    holders: dict[str, list[str]] = {}
    for name, t in touched.items():
        for surface in t.units:
            holders.setdefault(surface, []).append(name)
    for surface, names in sorted(holders.items()):
        if len(names) < 2:
            continue
        clash = any(
            _collides(surface, touched[b], touched[a])
            for i, a in enumerate(names)
            for b in names[i + 1 :]
        )
        out.overlaps.append(Overlap(surface, touched[names[0]].units[surface], names, clash))
    return out


def render(s: Status) -> str:
    lines = [f"{s.branch}  {s.head[:8]}"]
    if not s.tasks:
        return lines[0] + "\n  no tasks. Start one with `git quilt write TASK PATH`."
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
        lines.append(f"{fork} {t.name}  " + ", ".join(notes))
        shared = {o.surface: o for o in s.overlaps if t.name in o.tasks}
        for surface, kind in t.surfaces.items():
            mark = " "
            if surface in shared:
                mark = "!" if shared[surface].collides else "~"
            lines.append(f"{rail}   {mark} {kind:<7} {surface}")
    if s.overlaps:
        lines += ["", "overlaps"]
        for o in s.overlaps:
            verdict = "collide" if o.collides else _stands(o.kind)
            lines.append(
                f"  {'!' if o.collides else '~'} {o.surface}  {', '.join(o.tasks)}  {verdict}"
            )
    else:
        lines += ["", "no two tasks touch the same surface"]
    return "\n".join(lines)


def _stands(kind: str) -> str:
    if kind == DERIVED:
        return "regenerated at land"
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
        "view": tier,
        "untracked_at_top": sorted(
            p.name for p in root.iterdir() if p.name != ".git" and not _tracked(p.name, tracked)
        ),
        "rule_files": [name for name in RULE_FILES if (root / name).is_file()],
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
        "  shared with views    " + listed(found["untracked_at_top"], "nothing untracked"),
        "  rule files found     " + listed(found["rule_files"], "none"),
        "  check command        " + (checks[0] if checks else "none found; name one when landing"),
    ]
    lines += [f"                       {other}" for other in checks[1:]]
    lines += [
        f"  tasks in flight      {found['tasks']}",
        "",
        "Nothing was written. quilt keeps its state in refs/quilt/ and .git/quilt/.",
        "",
        "  git quilt run TASK              a shell in a view of TASK",
        "  git quilt run TASK -- COMMAND   one command in that view",
        "  git quilt status                tasks and where they overlap",
        "  git quilt survey                how this repository's history collides",
        "  git quilt mcp                   the same as tools for an agent",
    ]
    return "\n".join(lines)


VIEW_NOTE = {
    view.OVERLAY: "overlay mount: instant, dependencies shared",
    view.CLONE: "copy-on-write clone: dependencies shared",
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
