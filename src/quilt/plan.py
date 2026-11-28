"""Run a plan: a change written down as holes and the commands that fill them.

A plan is a small TOML file. Running it is a fixed procedure with no choices
left in it, from declaring the holes to the last merge:

1. declare: run a command on the plan's branch, which adds the units with
   stand-in bodies;
2. reserve: lock each hole for the branch that will fill it, all or none;
3. fill: run every fill's command at once, each on its own branch started
   from the plan's branch, in its own view;
4. merge the fills into the plan's branch, in the order the file lists them.
   A fill that changed a signature has changed the plan: it merges first, and
   every other fill that uses what it changed is brought up to date and run
   again, with a note saying what changed, before it merges;
5. merge the plan's branch into the main line, if every fill merged.

A fill's command may contain `{note}`, which is empty the first time and holds
that note when the fill is sent back. The note is also in `QUILT_NOTE`.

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
    patches = ["helpers.slugify"]          # marked `quilt:patch helpers.slugify` in the stand-in
    run = "claude -p 'Fill in slugify in src/helpers.py'"
"""

from __future__ import annotations

import json
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import locks, merge, patches, view
from . import status as statuses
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
        for patch_id in fill.get("patches", []):
            if not isinstance(patch_id, str) or not patches.valid(patch_id):
                raise GitError(
                    f"'{patch_id}' in `patches` of {path} is not a patch ID. Use letters, digits, "
                    '`-`, `_` and `.`, as in `patches = ["search.index"]`.'
                )
    if not fills:
        raise GitError(f"The plan {path} has no [[fill]]. Add at least one.")
    if plan.get("declare") and not plan.get("name"):
        raise GitError(f"The plan {path} has a `declare` command and no `name` for its branch.")
    return plan


ROUNDS = 3  # how many times a fill may be sent back before the plan stops


def run(repo: str, path: str, log_path: str | None = None, merge_plan: bool = True) -> Log:
    plan, log = load(path), Log(log_path, repo)
    name, check = plan.get("name"), plan.get("check")
    fills = plan["fill"]

    def command(branch: str, line: str, start: str | None, note: str = ""):
        fresh = start if tasks.tip(repo, branch) is None else None
        line = line.replace("{note}", note.replace("'", "’"))
        return view.run_captured(
            repo, branch, ["sh", "-c", line], start=fresh, env={"QUILT_NOTE": note}
        )

    declared = plan.get("declare")
    if declared and not log.step("declare", name, lambda: command(name, declared, None)):
        return log
    wanted = [i for f in fills for i in f.get("patches", [])]
    if wanted and not log.step("patches", name or "", lambda: _marked(repo, name, wanted)):
        return log
    for fill in fills:
        held = fill.get("holes", []) + [patches.PATCH + i for i in fill.get("patches", [])]
        if held and not log.step(
            "reserve", fill["branch"], lambda f=fill, h=held: locks.take(repo, f["branch"], h)
        ):
            return log

    def together(phase: str, batch: list[dict], notes: dict[str, str]) -> None:
        with ThreadPoolExecutor(len(batch)) as pool:
            list(
                pool.map(
                    lambda f: log.step(
                        phase,
                        f["branch"],
                        lambda: command(f["branch"], f["run"], name, notes.get(f["branch"], "")),
                    ),
                    batch,
                )
            )

    together("fill", fills, {})
    if not all(step["ok"] for step in log.steps):
        return log  # a fill whose command failed has filled nothing, so nothing is merged
    waiting, refused = list(fills), False
    for _ in range(ROUNDS):
        # A fill that changed a signature has changed the plan. It merges first, and
        # every fill still waiting that uses what it changed is sent back with a note.
        target = tasks.tip(repo, name) if name else tasks.base(repo)
        changed: dict[str, list[str]] = {}
        for fill in waiting:
            start = git(repo, "merge-base", target, fill["branch"]).strip()
            edges = statuses.edges_between(repo, start, tasks.tip(repo, fill["branch"]))
            if edges:
                changed[fill["branch"]] = edges
        first = [f for f in waiting if f["branch"] in changed]
        rest = [f for f in waiting if f["branch"] not in changed]
        for fill in first:
            ok = log.step(
                "merge", fill["branch"], lambda f=fill: merge.merge(repo, f["branch"], check)
            )
            refused = refused or not ok
        names = {e.rpartition("::")[2].rpartition(".")[2]: e for es in changed.values() for e in es}
        back: dict[str, str] = {}
        for fill in rest:
            start = git(repo, "merge-base", target, fill["branch"]).strip()
            uses = statuses.words_added(repo, start, tasks.tip(repo, fill["branch"])) & names.keys()
            if uses:
                units = ", ".join(sorted(names[u] for u in uses))
                back[fill["branch"]] = (
                    f"The plan changed while you worked: the signature of {units} is different "
                    "now. Your branch has been brought up to date. Read the new signature and "
                    "adjust your work to it."
                )
        for fill in rest:
            if fill["branch"] not in back:
                ok = log.step(
                    "merge", fill["branch"], lambda f=fill: merge.merge(repo, f["branch"], check)
                )
                refused = refused or not ok
        waiting = [f for f in rest if f["branch"] in back]
        if not waiting:
            break
        onto = name or statuses._branch(repo)
        for fill in waiting:  # bring each up to date, then let its command settle and adjust
            command(fill["branch"], f"git merge -q --no-edit {onto} || true", name)
        together("replan", waiting, back)
        if not all(step["ok"] for step in log.steps):
            return log
    else:
        for fill in waiting:
            log.step("merge", fill["branch"], lambda f=fill: _stuck(f["branch"]))
        refused = True
    if name and merge_plan and not refused:
        log.step("merge", name, lambda: merge.merge(repo, name, check))
    return log


def _marked(repo: str, name: str | None, wanted: list[str]) -> str:
    """Every patch a fill lists has a marker on the plan's branch."""
    at = (name and tasks.tip(repo, name)) or tasks.base(repo)
    have = {m.id for m in patches.find(repo, at)}
    missing = [i for i in dict.fromkeys(wanted) if i not in have]
    if missing:
        raise GitError(
            f"The plan lists patches that have no marker on {name or 'the current branch'}: "
            f"{', '.join(missing)}. Make the declare command write `{patches.WORD} ID` in each "
            "stand-in (in its doc comment or a comment line in its body), then run the plan again."
        )
    return f"{len(set(wanted))} patches are marked."


def _stuck(branch: str) -> str:
    raise GitError(
        f"'{branch}' was updated {ROUNDS} times and the plan was still changing under it. "
        "Settle the signatures by hand, then run the plan again."
    )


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
