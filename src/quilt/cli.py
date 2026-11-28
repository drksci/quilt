"""`git quilt`: Git finds this as a subcommand once `git-quilt` is on PATH."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .git import GitError
from .survey import Report, survey


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="git quilt", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-C", dest="repo", default=".", help="repository to read (default: here)")
    commands = parser.add_subparsers(dest="command", required=True)

    s = commands.add_parser("survey", help="measure file-level against unit-level collisions")
    s.add_argument("rev", nargs="?", default="HEAD", help="where to read history from")
    s.add_argument("-n", "--commits", type=int, default=200, help="commits to read (default 200)")
    s.add_argument(
        "-w",
        "--window",
        type=int,
        default=8,
        help="commits treated as in flight together (default 8)",
    )
    s.add_argument("--json", action="store_true", help="print the raw counts as JSON")

    args = parser.parse_args(argv)
    try:
        report = survey(args.repo, args.rev, args.commits, args.window)
    except GitError as error:
        print(f"git quilt: {error}", file=sys.stderr)
        return 1
    if report.commits < 2:
        print(
            "git quilt: fewer than two commits to compare. Make some history first, or raise -n.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report.as_dict(), indent=2) if args.json else render(report))
    return 0


def render(r: Report) -> str:
    def pct(part: int, whole: int) -> str:
        return f"{100 * part / whole:5.1f}%" if whole else "    -"

    saved = r.file_pairs - r.unit_pairs
    lines = [
        f"{r.commits} commits, window of {r.window}, {r.pairs} pairs",
        "",
        "                          by file   by unit",
        f"  pairs that collide      {pct(r.file_pairs, r.pairs)}    {pct(r.unit_pairs, r.pairs)}",
        f"  commits blocked         {pct(r.blocked_by_file, r.commits)}    "
        f"{pct(r.blocked_by_unit, r.commits)}",
        "",
        f"  file collisions removed by unit claims   {pct(saved, r.file_pairs)}",
        f"  commits that change an existing edge     {pct(r.edge_change_commits, r.commits)}",
        f"  changed files split into units           {pct(r.files_resolved, r.files_changed)}",
    ]
    if r.contested:
        lines += ["", "  most contested units (pairs)"]
        lines += [f"  {n:5d}  {unit}" for unit, n in r.contested]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
