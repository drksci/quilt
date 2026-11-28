"""Run a plan: a change written down as holes and the commands that fill them.

A plan is a small TOML file. Running it is a fixed procedure with no choices
left in it, from declaring the holes to the last merge:

1. declare: run a command on the plan's branch, which adds the units with
   stand-in bodies;
2. reserve: lock each hole for the branch that will fill it, all or none;
3. fill: run every fill's command at once, each on its own branch started
   from the plan's branch, in its own view;
4. merge the fills into the plan's branch, in the order the file lists them;
5. merge the plan's branch into the main line, if every fill merged.

Each step is appended to a log as one line of JSON, with when it started,
how long it took, how it ended, what it said, and where every branch stood
when it finished. The commands are
where an agent goes: any program that works in the directory it is started
in. quilt does not know or care which.

    name = "helpers"                       # the plan's branch; leave out for no plan branch
    declare = "sh plans/declare-helpers.sh"
    check = "pytest -q"                    # used where a merge needs a check

    [[fill]]
    branch = "fill-slugify"
    holes = ["src/helpers.py::slugify"]
    run = "claude -p 'Fill in slugify in src/helpers.py'"
"""

from __future__ import annotations

import json
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import locks, merge, view
from . import task as tasks
from .git import GitError, git


def snapshot(repo: str) -> dict:
    """Where every branch stands: the main line's commit, and how far each branch is ahead."""
    main = str(view.main_checkout(repo))
    head = git(main, "rev-parse", "HEAD").strip()
    names = git(
        repo, "for-each-ref", "--no-merged", head, "--format=%(refname:short)", "refs/heads"
    )
    ahead = {n: int(git(repo, "rev-list", "--count", f"{head}..{n}")) for n in names.split()}
    return {"main": head[:8], "branches": ahead}


class Log:
    def __init__(self, path: str | None, repo: str | None = None):
        self.path, self.repo, self.steps, self.zero = path, repo, [], time.perf_counter()
        if path:
            Path(path).write_text("")

    def step(self, phase: str, who: str, action) -> bool:
        """Run one step and record it. Returns whether it succeeded."""
        started = time.perf_counter()
        try:
            said, ok = action(), True
        except GitError as error:
            said, ok = str(error), False
        if isinstance(said, tuple):  # an exit status and what the command printed
            ok, said = said[0] == 0, said[1]
        ended = time.perf_counter()
        last = [line for line in str(said or "").strip().splitlines() if line.strip()]
        entry = {
            "phase": phase,
            "who": who,
            "start": round(started - self.zero, 3),
            "seconds": round(ended - started, 3),
            "ok": ok,
            "said": last[-1] if last else "",
            "output": "\n".join(last[-12:])[-1500:],
        }
        if self.repo:
            entry.update(snapshot(self.repo))
        self.steps.append(entry)
        if self.path:
            with open(self.path, "a") as out:
                out.write(json.dumps(entry) + "\n")
        return ok


def load(path: str) -> dict:
    try:
        with open(path, "rb") as source:
            plan = tomllib.load(source)
    except OSError as error:
        raise GitError(f"Could not read the plan {path}: {error.strerror}.") from None
    except tomllib.TOMLDecodeError as error:
        raise GitError(
            f"The plan {path} is not valid TOML: {error}. Fix it and run again."
        ) from None
    fills = plan.get("fill", [])
    for fill in fills:
        if not fill.get("branch") or not fill.get("run"):
            raise GitError(f"Every [[fill]] in {path} needs a `branch` and a `run` command.")
        tasks.ref(fill["branch"])
    if not fills:
        raise GitError(f"The plan {path} has no [[fill]]. Add at least one.")
    if plan.get("declare") and not plan.get("name"):
        raise GitError(f"The plan {path} has a `declare` command and no `name` for its branch.")
    return plan


def run(repo: str, path: str, log_path: str | None = None, merge_plan: bool = True) -> Log:
    plan, log = load(path), Log(log_path, repo)
    name, check = plan.get("name"), plan.get("check")
    fills = plan["fill"]

    def command(branch: str, line: str, start: str | None):
        fresh = start if tasks.tip(repo, branch) is None else None
        return view.run_captured(repo, branch, ["sh", "-c", line], start=fresh)

    declared = plan.get("declare")
    if declared and not log.step("declare", name, lambda: command(name, declared, None)):
        return log
    for fill in fills:
        holes = fill.get("holes", [])
        if holes and not log.step(
            "reserve", fill["branch"], lambda f=fill: locks.take(repo, f["branch"], f["holes"])
        ):
            return log

    with ThreadPoolExecutor(len(fills)) as pool:
        list(
            pool.map(
                lambda f: log.step(
                    "fill", f["branch"], lambda: command(f["branch"], f["run"], name)
                ),
                fills,
            )
        )
    merged = [
        log.step("merge", f["branch"], lambda f=f: merge.merge(repo, f["branch"], check))
        for f in fills
    ]
    if name and merge_plan and all(merged):
        log.step("merge", name, lambda: merge.merge(repo, name, check))
    return log


def render(log: Log) -> str:
    lines = ["  start  took    step      branch"]
    for s in log.steps:
        mark = " " if s["ok"] else "x"
        lines.append(
            f"{mark} {s['start']:5.1f}s {s['seconds']:5.1f}s  {s['phase']:<8}  {s['who']}"
            + (f"\n{'':27}{s['said']}" if not s["ok"] or s["phase"] == "merge" else "")
        )
    failed = [s for s in log.steps if not s["ok"]]
    lines.append("")
    lines.append(
        "Every step succeeded."
        if not failed
        else f"{len(failed)} step(s) did not succeed. Each says what to do. Fix, then run it again."
    )
    return "\n".join(lines)
