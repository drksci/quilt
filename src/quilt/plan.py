"""Run a plan: a change written down as patches and the commands that fill them.

A plan is a small TOML file. Running it is a fixed procedure with no choices
left in it, from the outline to the last merge:

1. outline: the plan's branch holds the shared seams (types, signatures with
   working stand-ins, each marked `quilt:patch ID for BRANCH`). Either the
   orchestrator committed them there before the plan ran, or the plan's
   `declare` command writes them. A branch committed beforehand is brought up
   to date with the main line, its patches are checked against the fills, and
   the check runs on it, all before any fill starts;
2. reserve: lock each patch for the branch that will fill it, all or none;
3. fill: run every fill's command at once, each on its own branch started
   from the plan's branch, in its own view;
4. merge each fill into the plan's branch as soon as it is done, without
   waiting for another. A fill that changed a signature has changed the plan:
   once it has merged, any fill that finishes after it and uses what it
   changed is brought up to date and run again, with a note saying what
   changed, before it merges;
5. merge the plan's branch into the main line, if every fill merged.

A fill's command may contain `{note}`, which is empty the first time and holds
that note when the fill is sent back. The note is also in `QUILT_NOTE`. A fill
may name a `prompt_file`, whose path is `{prompt_file}` and `QUILT_PROMPT_FILE`
in the command and whose text is `QUILT_PROMPT`, so that a long prompt needs no
quoting in the plan.

Each step is appended to a log as one line of JSON, with when it started,
how long it took, how it ended, what it said, and where every branch stood
when it finished. The commands are
where an agent goes: any program that works in the directory it is started
in. quilt does not know or care which.

    name = "helpers"                       # the plan's branch; leave out for no plan branch
    declare = "sh plans/declare-helpers.sh"  # leave out if `helpers` already holds the outline
    check = "pytest -q"                    # used where a merge needs a check
    shared = true                          # leave out: each fill has a localhost of its own
                                           # and each check one with no network

    [[fill]]
    branch = "fill-slugify"
    patches = ["helpers.slugify"]          # marked `quilt:patch helpers.slugify` in the stand-in
    prompt_file = "prompts/slugify.md"     # optional, relative to this file
    run = "claude -p \"$QUILT_PROMPT\""
"""

from __future__ import annotations

import json
import shlex
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import alone, locks, merge, patches, ports, view
from . import status as statuses
from . import task as tasks
from .git import GitError, attempt, git


def snapshot(repo: str) -> dict:
    """Where every branch stands: the main line's commit, and how far each branch is ahead."""
    main = str(view.main_checkout(repo))
    head = git(main, "rev-parse", "HEAD").strip()
    names = git(
        repo, "for-each-ref", "--no-merged", head, "--format=%(refname:short)", "refs/heads"
    )
    ahead = {}
    for n in names.split():  # a branch that a merge removes meanwhile is simply not there
        code, count = attempt(repo, "rev-list", "--count", f"{head}..{n}")
        if code == 0:
            ahead[n] = int(count)
    return {"main": head[:8], "branches": ahead}


class Log:
    def __init__(self, path: str | None, repo: str | None = None):
        self.path, self.repo, self.steps, self.zero = path, repo, [], time.perf_counter()
        self.plan: tuple[str, str | None] = ("", None)  # the plan file and its branch, to resume
        if path:
            Path(path).write_text("")

    def step(self, phase: str, who: str, action, silent: str | None = None) -> bool:
        """Run one step and record it. Returns whether it succeeded.

        With `silent`, a step whose action asks for that phase is not recorded.
        """
        started = time.perf_counter()
        try:
            said, ok = action(), True
        except GitError as error:
            said, ok = str(error), False
        if isinstance(said, tuple):  # an exit status, what the command printed, maybe a new phase
            ok, said, phase = said[0] == 0, said[1], (said[2] if len(said) > 2 else phase)
        if silent and phase == silent:
            return ok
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
        if fill.get("prompt_file"):
            where = Path(path).resolve().parent / str(fill["prompt_file"])
            try:
                fill["prompt"], fill["prompt_file"] = where.read_text(), str(where)
            except OSError:
                raise GitError(
                    f"The prompt_file of '{fill['branch']}' in {path} cannot be read: {where}. "
                    "Give its path relative to the plan file, or as an absolute path."
                ) from None
    if not fills:
        raise GitError(f"The plan {path} has no [[fill]]. Add at least one.")
    if plan.get("declare") and not plan.get("name"):
        raise GitError(f"The plan {path} has a `declare` command and no `name` for its branch.")
    return plan


ROUNDS = 3  # how many times a fill may be sent back before the plan stops


def run(repo: str, path: str, log_path: str | None = None, merge_plan: bool = True) -> Log:
    plan, log = load(path), Log(log_path, repo)
    name, check = plan.get("name"), plan.get("check")
    log.plan = (path, name)
    shared = bool(plan.get("shared"))
    fills = plan["fill"]
    declared = plan.get("declare")
    # A fill that already merged into the plan's branch is not run again: its branch is gone and
    # its merge is in the plan's history. The outline is there already too, and running `declare`
    # again could write the stand-ins over what the fills put in.
    done_before = [f["branch"] for f in fills if name and _was_merged(repo, name, f["branch"])]
    if done_before:
        fills = [f for f in fills if f["branch"] not in done_before]
        declared = None
        log.step(
            "resume",
            name,
            lambda: (
                f"{', '.join(done_before)} already merged into '{name}', so "
                f"{'it is' if len(done_before) == 1 else 'they are'} not run again."
            ),
        )

    def command(
        branch: str, line: str, start: str | None, note: str = "", fill: dict | None = None
    ):
        fresh = start if tasks.tip(repo, branch) is None else None
        line = line.replace("{note}", note.replace("'", "’"))
        env = {"QUILT_NOTE": note}
        if fill and fill.get("prompt_file"):
            line = line.replace("{prompt_file}", shlex.quote(fill["prompt_file"]))
            env |= {"QUILT_PROMPT_FILE": fill["prompt_file"], "QUILT_PROMPT": fill["prompt"]}
        net = ports.SHARED if shared else ports.PRIVATE
        return view.run_captured(repo, branch, ["sh", "-c", line], start=fresh, env=env, net=net)

    if name and _behind(repo, name) and not log.step("update", name, lambda: _update(repo, name)):
        return log
    if declared and not log.step("declare", name, lambda: command(name, declared, None)):
        return log
    wanted = [i for f in fills for i in f.get("patches", [])]
    if name and not declared:  # the outline was committed beforehand, so it is read, not trusted
        if not log.step("outline", name, lambda: _outlined(repo, name, fills)):
            return log
        if not log.step("check", name, lambda: _outline_check(repo, name, check, shared)):
            return log
    elif wanted and not log.step("patches", name or "", lambda: _marked(repo, name, wanted)):
        return log
    for fill in fills:
        held = fill.get("holes", []) + [patches.PATCH + i for i in fill.get("patches", [])]
        if held and not log.step(
            "reserve", fill["branch"], lambda f=fill, h=held: locks.take(repo, f["branch"], h)
        ):
            return log

    # Each fill is merged as soon as it is done, one merge at a time, and no fill waits for
    # another that is still running, being sent back or refused. A fill that changed a signature
    # has changed the plan: it is merged like any other, and every fill that finishes after it
    # and mentions what it changed is sent back first, with a note.
    gate, landed = threading.Lock(), []  # landed: what each merged signature change did
    state = {"refused": False, "halted": False}
    verify = bool(name and not declared)  # the outline passed its check, so the plan can be checked

    # A check that fails on a clean merge may only be waiting for a fill that has not merged
    # yet. So that fill is parked, not refused, and tried again each time another one merges.
    parked: dict[str, tuple[dict, list[str], str, set[str], int]] = {}
    # Fills already merged, with the words they added and how often they were sent back. One
    # that mentions a signature that changes after it merged is sent back too, from the plan's
    # branch as it now is, so the rule holds whichever fill finishes first.
    done: dict[str, tuple[dict, set[str], int]] = {}
    later: list = []  # the runs of fills sent back after they merged
    pool = ThreadPoolExecutor(max(1, len(fills)) * (ROUNDS + 1))

    def try_merge(fill, edges, words, sent, quiet=False) -> bool:
        branch, failed = fill["branch"], []

        def action():
            try:
                return 0, merge.merge(repo, branch, check, within=verify, shared=shared)
            except merge.CheckFailed as error:
                failed.append(str(error))
                return (
                    0,
                    f"Parked: the check `{check}` failed on the merged result, which may need a "
                    "fill that has not merged yet. It is tried again as the others merge.",
                    "park",
                )

        ok = log.step("merge", branch, action, silent="park" if quiet else None)
        if failed:
            parked[branch] = (fill, edges, failed[0], words, sent)
            return False
        parked.pop(branch, None)
        state["refused"] = state["refused"] or not ok
        if ok:
            done[branch] = (fill, words, sent)
            if edges:
                landed.append(edges)
                send_back(branch, edges)
        return ok

    def send_back(changer: str, edges: list[str]) -> None:
        """Fills that merged before this signature changed, and mention it, are run again."""
        names = {e.rpartition("::")[2].rpartition(".")[2]: e for e in edges}
        for branch, (fill, words, sent) in list(done.items()):
            uses = words & names.keys()
            if branch == changer or not uses:
                continue
            del done[branch]
            if sent >= ROUNDS:
                log.step("merge", branch, lambda b=branch: _stuck(b))
                state["refused"] = True
                continue
            units = ", ".join(sorted(names[u] for u in uses))
            note = (
                f"The plan changed after your work merged: the signature of {units} is different "
                "now. Your work is in the plan branch, which has the new signature. Read it "
                "and adjust your work to it."
            )
            later.append(pool.submit(one, fill, note, len(landed), sent + 1))

    def merged(fill, edges, words, sent) -> None:
        """Merge a fill, then try again those parked, for as long as one of them gets in."""
        again = try_merge(fill, edges, words, sent)
        while again and parked:
            again = any(try_merge(f, e, w, n, True) for f, e, _, w, n in list(parked.values()))

    def one(fill: dict, note: str = "", seen: int = 0, first_round: int = 0) -> None:
        branch = fill["branch"]
        for sent in range(first_round, ROUNDS + 1):
            ran = log.step(
                "fill" if sent == 0 else "replan",
                branch,
                lambda n=note: command(branch, fill["run"], name, n, fill),
            )
            if not ran:
                state["halted"] = True  # a fill whose command failed has filled nothing
                return
            with gate:
                if state["halted"]:
                    return
                tip = tasks.tip(repo, branch)
                if tip is None:  # sent back after it merged, and it had nothing to change
                    log.step("merge", branch, lambda: "Nothing to merge: nothing was changed.")
                    done[branch] = (fill, set(), sent)
                    return
                target = tasks.tip(repo, name) if name else tasks.base(repo)
                start = git(repo, "merge-base", target, branch).strip()
                names = {
                    e.rpartition("::")[2].rpartition(".")[2]: e
                    for found in landed[seen:]
                    for e in found
                }
                words = statuses.words_added(repo, start, tip)
                uses = words & names.keys()
                if not uses:
                    edges = statuses.edges_between(repo, start, tip)
                    merged(fill, edges, words, sent)
                    return
                if sent == ROUNDS:
                    log.step("merge", branch, lambda: _stuck(branch))
                    state["refused"] = True
                    return
                units = ", ".join(sorted(names[u] for u in uses))
                note, seen = (
                    f"The plan changed while you worked: the signature of {units} is different "
                    "now. Your branch has been brought up to date. Read the new signature and "
                    "adjust your work to it.",
                    len(landed),
                )
            onto = name or statuses._branch(repo)  # bring it up to date, then run it again
            command(branch, f"git merge -q --no-edit {onto} || true", name)

    first = [pool.submit(one, fill) for fill in fills]
    for run_ in first:
        run_.result()
    while later:  # a fill sent back after it merged may send others back in turn
        later.pop(0).result()
    pool.shutdown()
    for branch, (_, _, said, _, _) in parked.items():  # still failing with every other fill merged
        log.step("merge", branch, lambda said=said: _raise(said))
        state["refused"] = True
    if name and merge_plan and not state["refused"] and not state["halted"]:
        log.step(
            "merge", name, lambda: merge.merge(repo, name, check, always=bool(check), shared=shared)
        )
    return log


def _was_merged(repo: str, name: str, branch: str) -> bool:
    """Whether a fill's branch is gone because it was merged into the plan's branch."""
    tip = tasks.tip(repo, name)
    if tip is None or tasks.tip(repo, branch) is not None:
        return False
    into = tasks.parent(repo, name) or statuses._branch(repo)
    start = tasks.tip(repo, into)
    if start is None:
        return False
    code, said = attempt(repo, "log", "--merges", "--format=%s", f"{start}..{tip}")
    return code == 0 and f"Merge branch '{branch}'" in said.splitlines()


def _behind(repo: str, name: str) -> bool:
    """Whether the plan's branch is there and the main line has commits it does not."""
    tip, into = tasks.tip(repo, name), tasks.parent(repo, name) or statuses._branch(repo)
    onto = tasks.tip(repo, into)
    return bool(tip and onto and attempt(repo, "merge-base", "--is-ancestor", onto, tip)[0] != 0)


def _update(repo: str, name: str) -> str:
    """A plan branch that is behind the main line is brought up to date, or refused."""
    into = tasks.parent(repo, name) or statuses._branch(repo)
    code, said = view.run_captured(
        repo,
        name,
        ["sh", "-c", f"git merge -q --no-edit {into} || {{ git merge --abort; exit 1; }}"],
        net=ports.SHARED,  # Git only: it binds no port
    )
    if code != 0:
        raise GitError(
            f"The plan branch '{name}' is out of date: {into} has moved on, and the two conflict. "
            f"Run `git quilt run {name} -- git merge {into}`, settle the conflict there, commit, "
            "then run the plan again."
        )
    return f"'{name}' was out of date, and has been updated from {into}."


def _outlined(repo: str, name: str, fills: list[dict]) -> str:
    """The outline is on the plan's branch, and every patch in it has a fill."""
    tip = tasks.tip(repo, name)
    into = tasks.parent(repo, name) or statuses._branch(repo)
    head = tasks.tip(repo, into) or tasks.base(repo)
    if tip is None or git(repo, "rev-parse", f"{tip}^{{tree}}") == git(
        repo, "rev-parse", f"{head}^{{tree}}"
    ):
        raise GitError(
            f"The plan branch '{name}' has no outline: it is "
            f"{'not there' if tip is None else 'no different from ' + into}. Commit the shared "
            "signatures, each with a working stand-in marked "
            f"`{patches.WORD} ID for BRANCH`, to it with `git quilt run {name} -- COMMAND`, then "
            "run the plan again. Or give the plan a `declare` command that writes them."
        )
    marks = patches.find(repo, tip)
    have = {m.id for m in marks}
    listed = {i for f in fills for i in f.get("patches", [])}
    missing = sorted(listed - have)
    if missing:
        raise GitError(
            f"The plan lists patches that have no marker on {name}: {', '.join(missing)}. Add "
            f"`{patches.WORD} ID for BRANCH` to each stand-in (in its doc comment or a comment "
            f"line in its body) and commit it to {name}, then run the plan again."
        )
    branches = {f["branch"] for f in fills}
    stray = sorted({m.id for m in marks if m.branch and m.branch not in branches})
    loose = sorted({m.id for m in marks if not m.branch and m.id not in listed})
    if stray or loose:
        said = []
        if stray:
            said.append(f"marked for a branch that is not a fill: {', '.join(stray)}")
        if loose:
            said.append(f"with no fill: {', '.join(loose)}")
        raise GitError(
            f"The outline on {name} has patches {'; '.join(said)}. Give each a fill: add its ID "
            f"to the `patches` of a [[fill]], or mark it `{patches.WORD} ID for BRANCH` with the "
            "branch of a fill, then run the plan again."
        )
    unmarked = sorted(
        f["branch"]
        for f in fills
        if not f.get("patches")
        and not f.get("holes")
        and not any(m.branch == f["branch"] for m in marks)
    )
    note = f" {', '.join(unmarked)} fill no patch." if unmarked else ""
    return f"The outline on {name} has {len(have)} patches, each with a fill.{note}"


def _outline_check(repo: str, name: str, check: str | None, shared: bool = False) -> str:
    """The check passes on the outline, before any fill starts."""
    check = check or next(iter(statuses.first_look(repo)["check_commands"]), None)
    if not check:
        return "The outline was not checked: the plan names no `check` and none was found."
    trial = f"quilt-outline-{name}"
    git(repo, "update-ref", tasks.ref(trial), tasks.tip(repo, name))
    try:
        code, output = view.run_captured(
            repo, trial, ["sh", "-c", check], net=ports.SHARED if shared else ports.ALONE
        )
    finally:
        view.remove(repo, trial)
        attempt(repo, "update-ref", "-d", tasks.ref(trial))
    if code != 0:
        tail = "\n".join(output.rstrip().splitlines()[-30:])
        hint = ""
        if not shared and alone.needed_outside(output):
            hint = " " + alone.NEEDS_NETWORK.format(run="put `shared = true` in the plan file")
        raise GitError(
            f"{tail}\nThe check `{check}` fails on the outline in '{name}', so no fill was "
            f"started. Fix the stand-ins on the branch with `git quilt run {name} -- COMMAND`, "
            f"commit, and run the plan again.{hint}"
        )
    return f"The outline passes the check (`{check}`)."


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


def _raise(said: str) -> str:
    raise GitError(said)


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
            + (
                f"\n{'':27}{s['said']}"
                if not s["ok"] or s["phase"] in ("merge", "park", "resume")
                else ""
            )
        )
    failed = [s for s in log.steps if not s["ok"]]
    lines.append("")
    if not failed:
        lines.append("Every step succeeded.")
        return "\n".join(lines)
    path, name = log.plan
    first = failed[0]
    more = f" {len(failed) - 1} more did not succeed; each says what to do." if failed[1:] else ""
    again = f"`git quilt plan {path}`" if path else "the plan"
    lines.append(
        f"Stopped at the {first['phase']} step for '{first['who']}'.{more} To resume, fix what "
        f"it says, then run {again} again."
    )
    merged = [s["who"] for s in log.steps if s["ok"] and s["phase"] == "merge" and s["who"] != name]
    if name and merged:
        lines.append(
            f"Fills already merged into '{name}' ({', '.join(merged)}) are not run again. The "
            "others run again on the branches they have, with what they saved."
        )
    elif name:
        lines.append("Every fill runs again, on the branch it has, with what it saved.")
    return "\n".join(lines)
