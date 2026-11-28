"""`git quilt`: Git finds this as a subcommand once `git-quilt` is on PATH."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, mcp, task, view
from . import status as statuses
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

    w = commands.add_parser("write", help="prototype: commit a file's content to a task's ref")
    w.add_argument("task")
    w.add_argument("path", help="path from the repository root; content is read from stdin")
    w.add_argument("--remove", action="store_true", help="remove the file and read nothing")

    r = commands.add_parser("read", help="prototype: print a file as a task sees it")
    r.add_argument("task")
    r.add_argument("path")

    x = commands.add_parser(
        "run", help="prototype: run a command, or with none a shell, in a view of a task"
    )
    x.add_argument("task")
    x.add_argument(
        "--tier", choices=view.TIERS, help="kind of view (default: the finest that works)"
    )
    x.add_argument("--timing", action="store_true", help="report how long the view took to make")
    x.add_argument("argv", nargs="*", metavar="-- command", help="what to run")

    d = commands.add_parser("drop-view", help="prototype: delete a task's view; the ref stays")
    d.add_argument("task")

    t = commands.add_parser("status", help="show tasks in flight and where they overlap")
    t.add_argument("--json", action="store_true", help="print it as JSON")
    i = commands.add_parser(
        "init", help="report what quilt found in this repository; writes nothing"
    )
    i.add_argument("--json", action="store_true", help="print it as JSON")
    commands.add_parser("mcp", help="serve quilt as tools for an agent, over MCP on stdio")

    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except GitError as error:
        print(f"git quilt: {error}", file=sys.stderr)
        return 1


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "write":
        data = None if args.remove else sys.stdin.buffer.read()
        print(task.write(args.repo, args.task, args.path, data))
        return 0
    if args.command == "read":
        sys.stdout.buffer.write(task.read(args.repo, args.task, args.path))
        return 0
    if args.command == "status":
        found = statuses.status(args.repo)
        print(json.dumps(found.as_dict(), indent=2) if args.json else statuses.render(found))
        return 0
    if args.command == "init":
        look = statuses.first_look(args.repo)
        print(json.dumps(look, indent=2) if args.json else statuses.render_first_look(look))
        return 0
    if args.command == "mcp":
        return mcp.serve(args.repo)
    if args.command == "drop-view":
        view.remove(args.repo, args.task)
        return 0
    if args.command == "run":
        # With no command it is a subshell: the task's view until the shell exits.
        argv = args.argv or [os.environ.get("SHELL", "sh")]
        if args.timing:
            made = view.materialise(args.repo, args.task, args.tier)
            took = "reused" if made.made_in is None else f"made in {made.made_in:.3f} s"
            print(f"git quilt: {made.tier} view {took}", file=sys.stderr)
        return view.run(args.repo, args.task, argv, args.tier)
    report = survey(args.repo, args.rev, args.commits, args.window)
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
