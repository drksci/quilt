"""Several agents on one repository at once, each on its own branch in a private view.

Git finds this as `git quilt` once `git-quilt` is on PATH.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict

from . import __version__, alone, locks, mcp, patches, ports, task, view
from . import merge as merges
from . import plan as plans
from . import status as statuses
from .git import GitError
from .survey import KINDS, SHAPES, Report, survey

# GitHub's word for giving a piece of work to someone: `git quilt assign` is `lock`.
ALSO = {"assign": "lock"}
SHARED_HELP = (
    "use the machine's own ports, not a localhost of the command's own "
    "(the default is a private localhost that keeps the outside network)"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="git quilt", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-C", dest="repo", default=".", help="repository to use (default: here)")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(name: str, text: str, *arguments: str, json_too: bool = False):
        made = commands.add_parser(
            name, help=text, description=text, aliases=[a for a, to in ALSO.items() if to == name]
        )
        for argument in arguments:
            made.add_argument(argument)
        if json_too:
            made.add_argument("--json", action="store_true", help="print it as JSON")
        return made

    command(
        "status",
        "show branches in flight, locks, patches, and where branches overlap",
        json_too=True,
    )
    x = command("switch", "open a shell on a branch, made if new; no checkout is switched", "task")
    x.add_argument("--from", dest="start", metavar="BRANCH", help="start a new branch there")
    x.add_argument(
        "--tier", choices=view.TIERS, help="kind of view (default: the finest that works)"
    )
    x.add_argument("--shared", action="store_true", help=SHARED_HELP)
    x = command("run", "run a command on a branch: git quilt run BRANCH -- COMMAND", "task")
    x.add_argument("--from", dest="start", metavar="BRANCH", help="start a new branch there")
    x.add_argument(
        "--tier", choices=view.TIERS, help="kind of view (default: the finest that works)"
    )
    x.add_argument("--timing", action="store_true", help="report how long the view took to make")
    x.add_argument("--merge", action="store_true", help="merge the branch if the command succeeds")
    x.add_argument(
        "--alone",
        action="store_true",
        help="give the command a private localhost and no outside network (a test run)",
    )
    x.add_argument("--shared", action="store_true", help=SHARED_HELP)
    x.add_argument("argv", nargs="*", metavar="-- command", help="what to run")
    x = command("alone", "run a command with a private localhost: git quilt alone -- COMMAND")
    x.add_argument("argv", nargs="*", metavar="-- command", help="what to run")
    command("clean", "delete a branch's view on disk; the branch stays", "task")
    x = command(
        "lock",
        "lock a file, directory or function against every branch, or assign it to one branch",
    )
    x.add_argument("surface", nargs="+", help="a path, or a function as PATH::NAME; all or none")
    x.add_argument(
        "--for",
        dest="task",
        metavar="BRANCH",
        help="assign it to a branch to fill (`git quilt assign` is the same command)",
    )
    command("locks", "list the locks", json_too=True)
    x = command("unlock", "release a lock, or with --for everything assigned to a branch")
    x.add_argument("surface", nargs="?")
    x.add_argument("--for", dest="task", metavar="BRANCH", help="release everything assigned to it")
    x = command("merge", "merge a branch into the branch it started from, or the main line", "task")
    x.add_argument(
        "--check", metavar="COMMAND", help="the check command to use (default: the one found)"
    )
    x.add_argument(
        "--always", action="store_true", help="run the check even if no signature changed"
    )
    x.add_argument("--no-check", action="store_true", help="merge without running the check")
    x.add_argument(
        "--shared",
        action="store_true",
        help="run the check with the outside network and the machine's ports (default: alone)",
    )
    x = command("plan", "run a plan file: declare patches, fill them in parallel, merge", "file")
    x.add_argument("--log", metavar="FILE", help="write each step as a line of JSON")
    x.add_argument("--keep", action="store_true", help="do not merge the plan's branch at the end")
    command("init", "report what quilt found in this repository; writes nothing", json_too=True)
    command("brief", "print a briefing for an agent about quilt in this repository")
    command("mcp", "serve quilt as tools for an agent, over MCP on stdio")
    s = command("survey", "measure how history collides by file, by function and by kind of file")
    s.add_argument("rev", nargs="?", default="HEAD", help="where to read history from")
    s.add_argument("-n", "--commits", type=int, default=200, help="commits to read (default 200)")
    s.add_argument(
        "-w", "--window", type=int, default=8, help="commits treated as in flight together"
    )
    s.add_argument("--json", action="store_true", help="print the raw counts as JSON")

    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except GitError as error:
        print(f"git quilt: {error}", file=sys.stderr)
        return 1


def _dispatch(args: argparse.Namespace) -> int:
    repo, name = args.repo, ALSO.get(args.command, args.command)
    if name == "status":
        found = statuses.with_ports(statuses.status(repo))
        print(json.dumps(found.as_dict(), indent=2) if args.json else statuses.render(found))
    elif name == "switch":
        net = ports.choose(False, args.shared)
        code = view.run(
            repo, args.task, [os.environ.get("SHELL", "sh")], args.tier, args.start, net
        )
        _warn(repo, args.task)
        return code
    elif name == "plan":
        log = plans.run(repo, args.file, args.log, not args.keep)
        print(plans.render(log))
        return 0 if all(step["ok"] for step in log.steps) else 1
    elif name == "merge":
        print(
            merges.merge(
                repo, args.task, args.check, not args.no_check, args.always, shared=args.shared
            )
        )
    elif name == "run":
        if not args.argv:
            raise GitError(
                "no command given. Put it after `--`, as in `git quilt run BRANCH -- make test`, "
                "or open a shell with `git quilt switch BRANCH`."
            )
        net = ports.choose(args.alone, args.shared)
        if args.timing:
            made = view.materialise(repo, args.task, args.tier, args.start)
            took = "reused" if made.made_in is None else f"made in {made.made_in:.3f} s"
            print(f"git quilt: {made.tier} view {took}", file=sys.stderr)
            print(f"git quilt: commands get {ports.kind(net)}", file=sys.stderr)
        fresh = args.start if task.tip(repo, args.task) is None else None
        code = view.run(repo, args.task, args.argv, args.tier, fresh, net)
        if args.merge and code == 0:
            print(merges.merge(repo, args.task), file=sys.stderr)
        else:
            _warn(repo, args.task)
        return code
    elif name == "alone":
        if not args.argv:
            raise GitError(
                "no command given. Put it after `--`, as in `git quilt alone -- pytest`."
            )
        return alone.run(args.argv)
    elif name == "clean":
        view.remove(repo, args.task)
    elif name == "lock":
        holder, by = (args.task, locks.TASK) if args.task else (locks.person(repo), locks.PERSON)
        if args.task:
            task.ref(args.task)
        locks.take(
            repo,
            holder,
            [surface.rstrip("/") for surface in args.surface],
            by,
            locks.last_seen(repo),
        )
        verb = f"Assigned {{}} to {holder}." if args.task else f"Locked {{}} for {holder}."
        print("\n".join(verb.format(surface) for surface in args.surface))
    elif name == "locks":
        found = [lock for lock, _ in locks.held(repo).values()]
        if args.json:
            print(json.dumps([asdict(lock) for lock in found], indent=2))
        else:
            print(statuses.render_locks(found, locks.last_seen(repo)) or "no locks")
    elif name == "unlock":
        if not args.surface and not args.task:
            raise GitError("name what to unlock: `git quilt unlock SURFACE` or `--for BRANCH`.")
        dropped = locks.release(repo, args.task, args.surface and args.surface.rstrip("/"))
        by_marker = (
            patches.release_marked(repo, args.task) if args.task and not args.surface else []
        )
        if not dropped and not by_marker:
            raise GitError("nothing matching is locked. List the locks with `git quilt locks`.")
        print(
            "\n".join(
                [
                    f"Released {lock.surface}, assigned to {lock.holder}."
                    if lock.by == locks.TASK
                    else f"Unlocked {lock.surface}, held by {lock.holder}."
                    for lock in dropped
                ]
                + [
                    f"Released the patch {patch_id}, marked for {args.task}."
                    for patch_id in by_marker
                ]
            )
        )
    elif name == "init":
        look = statuses.first_look(repo)
        print(json.dumps(look, indent=2) if args.json else statuses.render_first_look(look))
    elif name == "brief":
        print(statuses.brief(statuses.first_look(repo)))
    elif name == "mcp":
        return mcp.serve(repo)
    else:
        report = survey(repo, args.rev, args.commits, args.window)
        if report.commits < 2:
            raise GitError("fewer than two commits to compare. Make some history, or raise -n.")
        print(json.dumps(report.as_dict(), indent=2) if args.json else render(report))
    return 0


def _warn(repo: str, name: str) -> None:
    for concern in statuses.concerns(repo, name):
        print(f"git quilt: {concern}", file=sys.stderr)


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
        f"  file collisions removed by unit locks   {removed(r.unit_pairs, r.file_pairs)}",
        f"  file collisions removed by kind rules    {removed(r.rule_pairs, r.file_pairs)}",
        f"  commits that change a signature          {pct(r.edge_change_commits, r.commits)}",
        f"  changed files with units found           {pct(r.files_resolved, r.files_changed)}",
        "",
        "  kind of file      files changed   pairs sharing one   still colliding",
    ]
    lines += [
        f"  {kind:<16}  {r.files_by_kind[kind]:13d}   {r.kind_pairs[kind]:17d}   "
        f"{r.kind_rule_pairs[kind]:15d}"
        for kind in KINDS
    ]
    lines += [
        "",
        f"  among the {r.code_file_pairs} pairs that share a file with units found",
        f"    removed by unit locks                 "
        f"{removed(r.code_file_unit_pairs, r.code_file_pairs)}",
        f"    removed by kind rules                  "
        f"{removed(r.code_file_rule_pairs, r.code_file_pairs)}",
    ]
    lines += ["", "  shape of commits"]
    lines += [f"    {shape:<36}   {pct(r.shapes[shape], r.commits)}" for shape in SHAPES]
    lines += [
        "",
        f"  pairs where the later commit uses a unit the earlier one added   {r.uses_pairs}",
        f"    of which no rule sees a collision                              {r.unseen_uses_pairs}",
    ]
    if r.contested:
        lines += ["", "  most contested files and functions (pairs)"]
        lines += [f"  {n:5d}  {kind:<7}  {unit}" for unit, kind, n in r.contested]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
