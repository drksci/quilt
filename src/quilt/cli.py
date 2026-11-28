"""`git quilt`: Git finds this as a subcommand once `git-quilt` is on PATH."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .git import GitError
from .survey import KINDS, Report, survey


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="git quilt", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-C", dest="repo", default=".", help="repository to read (default: here)")
    commands = parser.add_subparsers(dest="command", required=True)

    s = commands.add_parser(
        "survey", help="measure collisions by file, by unit and by kind of shared surface"
    )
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

    def removed(left: int, whole: int) -> str:
        return pct(whole - left, whole)

    lines = [
        f"{r.commits} commits, window of {r.window}, {r.pairs} pairs",
        "",
        "                          by file   by unit   by kind",
        f"  pairs that collide      {pct(r.file_pairs, r.pairs)}    {pct(r.unit_pairs, r.pairs)}"
        f"    {pct(r.rule_pairs, r.pairs)}",
        f"  commits blocked         {pct(r.blocked_by_file, r.commits)}    "
        f"{pct(r.blocked_by_unit, r.commits)}    {pct(r.blocked_by_rule, r.commits)}",
        "",
        f"  file collisions removed by unit claims   {removed(r.unit_pairs, r.file_pairs)}",
        f"  file collisions removed by kind rules    {removed(r.rule_pairs, r.file_pairs)}",
        f"  commits that change an existing edge     {pct(r.edge_change_commits, r.commits)}",
        f"  changed files split into units           {pct(r.files_resolved, r.files_changed)}",
        "",
        "  kind of surface   files changed   pairs sharing one   still colliding",
    ]
    lines += [
        f"  {kind:<16}  {r.files_by_kind[kind]:13d}   {r.kind_pairs[kind]:17d}   "
        f"{r.kind_rule_pairs[kind]:15d}"
        for kind in KINDS
    ]
    lines += [
        "",
        f"  among the {r.code_file_pairs} pairs that share a file split into units",
        f"    removed by unit claims                 "
        f"{removed(r.code_file_unit_pairs, r.code_file_pairs)}",
        f"    removed by kind rules                  "
        f"{removed(r.code_file_rule_pairs, r.code_file_pairs)}",
    ]
    if r.contested:
        lines += ["", "  most contested surfaces (pairs)"]
        lines += [f"  {n:5d}  {kind:<7}  {unit}" for unit, kind, n in r.contested]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
