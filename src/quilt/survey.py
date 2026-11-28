"""Ask a repository's own history how much symbol-level claims would buy.

Each commit is treated as one agent's change. Commits within a window of
each other are treated as if they had been in flight together. Two of them
collide at file level when they touch the same file, and at unit level when
they touch the same unit. The gap between the two rates is the work that
unit-level claims would let run side by side.

History is a proxy: neighbouring commits are often one person building on
their own last change, which overstates collisions. The comparison between
the two levels is still fair, because both see the same commits.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field

from .git import Blobs, Commit, history
from .units import TOP, Unit, units


@dataclass
class Touched:
    files: set[str] = field(default_factory=set)
    units: set[str] = field(default_factory=set)
    edge_changed: set[str] = field(default_factory=set)


@dataclass
class Report:
    commits: int = 0
    window: int = 0
    pairs: int = 0
    file_pairs: int = 0
    unit_pairs: int = 0
    blocked_by_file: int = 0
    blocked_by_unit: int = 0
    edge_change_commits: int = 0
    files_changed: int = 0
    files_resolved: int = 0
    contested: list[tuple[str, int]] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def survey(repo: str, rev: str = "HEAD", count: int = 200, window: int = 8) -> Report:
    commits = history(repo, rev, count)
    blobs = Blobs(repo)
    parsed: dict[tuple[str, str], dict[str, Unit] | None] = {}
    report = Report(commits=len(commits), window=window)
    try:
        touched = [_touched(c, blobs, parsed, report) for c in commits]
    finally:
        blobs.close()

    contested: Counter[str] = Counter()
    for j, later in enumerate(touched):
        by_file = by_unit = False
        for earlier in touched[max(0, j - window + 1) : j]:
            report.pairs += 1
            if later.files & earlier.files:
                report.file_pairs += 1
                by_file = True
            shared = later.units & earlier.units
            if shared:
                report.unit_pairs += 1
                by_unit = True
                contested.update(shared)
        report.blocked_by_file += by_file
        report.blocked_by_unit += by_unit
        report.edge_change_commits += bool(later.edge_changed)
    report.contested = contested.most_common(10)
    return report


def _touched(commit: Commit, blobs: Blobs, parsed: dict, report: Report) -> Touched:
    out = Touched()
    for change in commit.changes:
        out.files.add(change.path)
        report.files_changed += 1
        old = _units(change.path, change.old, blobs, parsed)
        new = _units(change.path, change.new, blobs, parsed)
        if old is None and new is None:
            out.units.add(change.path)  # no grammar: the file is the unit
            continue
        report.files_resolved += 1
        old, new = old or {}, new or {}
        for path in old.keys() | new.keys():
            before, after = old.get(path), new.get(path)
            if before == after:
                continue
            unit = f"{change.path}::{path or '<top>'}"
            out.units.add(unit)
            if path != TOP and before is not None and (after is None or after.edge != before.edge):
                out.edge_changed.add(unit)
    return out


def _units(path: str, sha: str | None, blobs: Blobs, parsed: dict) -> dict[str, Unit] | None:
    if sha is None:
        return None
    key = (path.rpartition(".")[2], sha)
    if key not in parsed:
        parsed[key] = units(path, blobs.read(sha))
    return parsed[key]
