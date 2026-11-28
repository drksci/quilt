"""Run one real task two ways, a worktree per agent and quilt, and log every step.

    scripts/bench_real.py httpx-proxy OUT.json --work DIR --dry-run
    scripts/bench_real.py httpx-proxy OUT.json --work DIR --agent claude --model sonnet

The task is a request a maintainer fulfilled, from the history of a widely used library (see
bench_tasks.py). Each tool's run is: an orchestrator turns the request into parts, the agents work
on the parts at the same time, each on its own branch, each merges as it finishes, a conflict or a
refused merge is settled, and the tests the commit added, which the agents never saw, judge the
main line.

The same orchestrator call also writes the shared seams (new types, parameters and signatures,
with working stand-in bodies marked `quilt:patch ID for part-K`) into a copy of the repository.
Its diff is the outline. The quilt arm commits it to a plan branch, `git quilt plan` checks it
before any part starts, and the parts start from it. The worktree arm does not use it.

With --dry-run no model is called. A fixed split of the real commit stands in for the orchestrator,
and each agent applies its share of the commit's diff. That measures the mechanics, and shows
whether the parts of a real change merge. With --agent each is a real agent, given by the same
command line as in bench_scenarios.py, and this spends tokens.

The results have the shape bench_scenarios.py writes, with one scenario.
"""

from __future__ import annotations

import json
import platform
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bench_scenarios as base
import bench_tasks as real

HERE = Path(__file__).resolve().parent
# What a person or an agent does by hand when told of a conflict: keep both sides' lines and commit.
SETTLE = (
    "for f in $(git diff --name-only --diff-filter=U); do "
    "perl -ni -e 'print unless /^<<<<<<< / || /^=======$/ || /^>>>>>>> /' \"$f\"; done\ngit add -A\ngit commit -qm 'Settle the merge' 2>/dev/null || true\n"
)
# The scripted agents finish this far apart, in the order of the parts, so that the order of the
# merges is the same on every run.
STAGGER = 0.4

# The method `outline` asks for the shared seams as well. The method `default` does not, and the
# parts then say nothing about them.
ORCHESTRATE_OUTLINE = (
    'The maintainers of {repository} have been asked: "{request}"\n\nYou lead {n} engineers who '
    "will do this at the same time, each in their own copy of this repository, without waiting "
    "for each other. Look at the code, then divide the work into {n} parts.\n\n"
    "Before they start, write the shared seams into this copy yourself, and only those: every new "
    "type, alias, parameter or function signature that more than one part needs or calls. Give "
    "each new or changed function a working stand-in body, not a blank: its final signature and a "
    "body that returns a simple value of the right type, so that the code still imports and the "
    "existing tests still run. Where an engineer is to replace a stand-in, put the comment "
    "`quilt:patch ID for part-K generated` on a line of its body, where ID is a short name such as "
    "`proxy.map` and K is the number of the part that fills it; the engineer deletes that line "
    "when done. Write nothing that is one engineer's own part, and change no test.\n\n"
    "Then reply with only a JSON list of {n} strings, one for each engineer: in plain words, what "
    "to change and where. Write each so that it makes sense whether or not the seams are already "
    "in the code. Do not mention tests."
)
ORCHESTRATE = (
    'The maintainers of {repository} have been asked: "{request}"\n\nYou lead {n} engineers who '
    "will do this at the same time, each in their own copy of this repository, without waiting "
    "for each other. Look at the code, then divide the work into {n} parts. Do not change "
    "anything. Reply with only a JSON list of {n} strings, one for each engineer: in plain words, "
    "what to change and where. Do not mention tests."
)
WORK = (
    'A request has been made of this repository: "{request}"\n\nIt is shared between {n} '
    "engineers who work at the same time. Your part is: {told}\n\nDo only your part; the others "
    "do the rest. If a function you are to write has a stand-in body with a comment line that "
    "contains `quilt:patch`, replace the body and delete that comment line. Run the existing "
    "tests for the code you change with `{without}{existing}`, and do not break them."
)


def split_of(reply: str, n: int) -> list[dict]:
    """The parts an orchestrator named: the JSON list in its reply, as branches with their instructions."""
    try:
        told = json.loads(reply[reply.index("[") : reply.rindex("]") + 1])
        told = [str(x.get("task", x) if isinstance(x, dict) else x) for x in told]
    except ValueError:
        told = []
    if len(told) != n:
        raise ValueError(
            f"The orchestrator did not give {n} parts, as a JSON list. Run again, or change --n. "
            f"It said: {reply[:300]!r}"
        )
    return [{"branch": f"part-{i}", "told": text} for i, text in enumerate(told, 1)]


def reply_of(scratch: Path, tag: str) -> str:
    """What the orchestrator finally said, whole. Claude Code ends its events with a `result`."""
    said = ""
    for line in (scratch / f"told-{tag}.jsonl").read_text().splitlines():
        event = json.loads(line).get("event")
        if isinstance(event, dict) and event.get("type") == "result":
            said = str(event.get("result", ""))
    return said


def scripts(task: real.Task, source: Path, scratch: Path) -> dict[str, str]:
    """For a dry run, each part's agent: a script that applies its share of the commit's diff."""
    out = {}
    for i, (part, patch) in enumerate(
        zip(task.parts, real.patches(task, source).values(), strict=True)
    ):
        branch = part.branch
        (scratch / f"{branch}.patch").write_text(patch)
        parsed = [path for path in part.paths if path.endswith(task.suffixes)]
        # A part sent back runs again on a branch that already holds its work, as the note tells a
        # real agent, so the script applies its share only if it is not there yet.
        file = f"{scratch}/{branch}.patch"
        lines = [
            f"sleep {STAGGER * i}",
            f"git apply --check --reverse --whitespace=nowarn {file} 2>/dev/null"
            f" || git apply --whitespace=nowarn {file}",
        ]
        if task.syntax and parsed:
            lines.append(task.syntax.format(files=" ".join(parsed)))
        (scratch / f"{branch}.sh").write_text("set -e\n" + "\n".join(lines) + "\n")
        out[branch] = f"sh {scratch}/{branch}.sh"
    return out


def begin(
    arm: base.Arm, task: real.Task, source: Path, scratch: Path, tag: str, n: int
) -> list[tuple[dict, str]]:
    """The orchestrator's step, then each part with the command that works on it."""
    if base.LIVE:
        # Both tools are given the same split, so they differ only in how the parts are kept
        # apart and brought together. The first tool to run asks the orchestrator; the next
        # reads what it said.
        shared = scratch / "split.json"
        if shared.exists():
            # The orchestrator's step is charged to this tool as it was to the first: the same
            # seconds, turns and cost, so neither side gets the split for nothing.
            asked = json.loads((scratch / "orchestrate.json").read_text())
            arm.zero -= asked["seconds"]
            arm.steps.append({**asked, "start": 0.0, "shared": True})
            parts = json.loads(shared.read_text())
        else:
            outlined = base.HARNESS == "outline"
            prompt = (ORCHESTRATE_OUTLINE if outlined else ORCHESTRATE).format(
                repository=task.repository, request=task.request, n=n
            )
            # With the outline method the orchestrator works in a copy of the main line, which
            # it may edit. What it changes there is the outline, and both tools start from it.
            copy, git = scratch / "outline-copy", f"git -C {arm.repo}"
            if outlined:
                subprocess.run(
                    f"{git} worktree add -q --detach {copy} HEAD", shell=True, check=True
                )
            arm.step(
                "orchestrate",
                "orchestrator",
                base.ask_agent(scratch, f"{tag}-orchestrator", prompt),
                cwd=str(copy) if outlined else None,
            )
            if outlined:
                subprocess.run(
                    f"git add -A && git diff --cached --binary > {scratch}/outline.patch",
                    shell=True,
                    cwd=copy,
                    check=False,
                )
                subprocess.run(
                    f"{git} worktree remove --force {copy}",
                    shell=True,
                    check=False,
                    capture_output=True,
                )
            parts = split_of(reply_of(scratch, f"{tag}-orchestrator"), n)
            shared.write_text(json.dumps(parts, indent=1) + "\n")
        return [
            (
                part,
                base.ask_agent(
                    scratch,
                    f"{tag}-{part['branch']}",
                    WORK.format(
                        request=task.request,
                        n=n,
                        told=part["told"],
                        without=real.without(task),
                        existing=task.existing,
                    )
                    + base.DONE,
                ),
            )
            for part in parts
        ]
    parts = [{"branch": p.branch, "told": p.told} for p in task.parts]
    (scratch / "split.txt").write_text("".join(f"{p['branch']}: {p['told']}\n" for p in parts))
    arm.step("orchestrate", "orchestrator", f"cat {scratch}/split.txt")
    run = scripts(task, source, scratch)
    return [(part, run[part["branch"]]) for part in parts]


# What branches are measured against: the main line, or the plan branch when the outline is used.
BASE = "main"


def changed(repo: str, branch: str) -> list[str]:
    """The files a branch changed since it left the main line."""
    done = subprocess.run(
        ["git", "-C", repo, "diff", "--name-only", f"{BASE}...{branch}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.split()


# What each branch changed, by function, for the first tool to run: filled by `record`.
SHAPE: dict[str, dict] = {}


def show(repo: str, rev: str, path: str) -> bytes | None:
    done = subprocess.run(
        ["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True, check=False
    )
    return done.stdout if done.returncode == 0 else None


WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")

# The kind quilt gives each file a branch touched (code, list, derived or opaque): filled by `record`.
KINDS: dict[str, str] = {}


def shape(repo: str, branch: str, files: list[str]) -> dict:
    """The functions a branch changed, those whose signature changed, and the words it added.

    The functions and signatures are what `git quilt status --json` says about the branch, by
    quilt's own rule for finding functions. A file with no grammar has none, so its lines count
    only towards the words. The file kinds are noted on the way, in KINDS.
    """
    done = subprocess.run(
        [base.quilt_bin(), "-C", repo, "status", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    found = {}
    if done.returncode == 0:
        found = next((t for t in json.loads(done.stdout)["tasks"] if t["name"] == branch), {})
    surfaces = found.get("surfaces", {})
    for surface, kind in surfaces.items():
        path = surface.partition("::")[0]
        if kind == "code" or path not in KINDS:
            KINDS[path] = kind
    start = subprocess.run(
        ["git", "-C", repo, "merge-base", BASE, branch], capture_output=True, text=True
    ).stdout.strip()
    words: set[str] = set()
    for path in files:
        old, new = show(repo, start, path), show(repo, branch, path)
        gone = set((old or b"").decode(errors="replace").splitlines())
        for line in (new or b"").decode(errors="replace").splitlines():
            if line not in gone:
                words.update(WORD.findall(line))
    return {
        "functions": sorted(s for s, kind in surfaces.items() if kind == "code"),
        "signatures": sorted(found.get("edges", [])),
        "words": sorted(words),
    }


def record(repo: str, branch: str, touched: dict) -> None:
    """Note what a branch changed, once its agent has finished."""
    touched[branch] = changed(repo, branch)
    SHAPE[branch] = shape(repo, branch, touched[branch])


def overlap(touched: dict, shapes: dict) -> dict:
    """Of the pairs of agents, how many changed the same file, the same function, or depend.

    A pair depends when one added a word that is the name of a function whose signature the
    other changed.
    """
    names = sorted(touched)
    out = {"pairs": 0, "file": 0, "function": 0, "depend": 0}

    def uses(one: str, other: str) -> bool:
        called = {s.rpartition("::")[2].rpartition(".")[2] for s in shapes[other]["signatures"]}
        return bool(called & set(shapes[one]["words"]))

    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            out["pairs"] += 1
            out["file"] += bool(set(touched[a]) & set(touched[b]))
            out["function"] += bool(set(shapes[a]["functions"]) & set(shapes[b]["functions"]))
            out["depend"] += uses(a, b) or uses(b, a)
    return out


def together(arm: base.Arm, parts: list[tuple[dict, str]], work, merge) -> None:
    """Every agent works at once, and each merges as it finishes, one merge at a time."""
    lock = threading.Lock()

    def one(item: tuple[dict, str]) -> None:
        part, run = item
        work(part["branch"], run)
        with lock:
            merge(part["branch"])

    with ThreadPoolExecutor(len(parts)) as pool:
        list(pool.map(one, parts))


def left_out(arm: base.Arm, repo: str, branches: list[str]) -> list[str]:
    """The parts whose work never reached the main line, by name.

    A part is left out when the plan said so (an `unmerged` step in its log) or when its branch is
    still there and the main line does not hold it. A merged branch is deleted by quilt and a
    worktree arm's merge leaves it in the main line's history, so what is left is what did not
    merge, whatever the tool said about it.
    """
    out = {s["who"] for s in arm.steps if s["phase"] == "unmerged" and not s["ok"]}
    for branch in branches:
        exists = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
            capture_output=True,
            check=False,
        )
        if exists.returncode:
            continue
        inside = subprocess.run(
            ["git", "-C", repo, "merge-base", "--is-ancestor", f"refs/heads/{branch}", "main"],
            capture_output=True,
            check=False,
        )
        if inside.returncode:
            out.add(branch)
    return sorted(out)


def finish(
    arm: base.Arm, task: real.Task, repo: str, clones: Path, disk: int, branches: list[str]
) -> dict:
    """The judge's step on the main line, and the arm's totals.

    A run is resolved only if the withheld tests pass on the main line and every part merged: a
    part that never merged is work the run lost, however the tests came out.
    """
    judge = f"{sys.executable} {HERE}/bench_tasks.py judge {task.key} {repo} --clones {clones}"
    arm.step("final check", "main", judge)
    merges = [s for s in arm.steps if s["phase"] == "merge"]
    left = left_out(arm, repo, branches)
    return {
        "steps": arm.steps,
        "wall_seconds": round(
            max(s["start"] + s["seconds"] for s in arm.steps if s["phase"] != "final check"), 2
        ),
        "disk_mb": disk,
        "merges_refused": sum(not s["ok"] for s in merges),
        "settled_by_hand": sum(s["phase"] == "settle" for s in arm.steps),
        "parts_unmerged": len(left),
        "unmerged": left,
        "main_passes": arm.steps[-1]["ok"],
        "resolved": bool(arm.steps[-1]["ok"]) and not left,
        "final": arm.steps[-1]["said"],
    }


def counted(out: dict, arm: base.Arm, scratch: Path, tag: str) -> None:
    """With real agents, put each run on its step, the orchestrator's included, and add up the cost."""
    steps = out["steps"]
    first = next(s for s in steps if s["phase"] == "orchestrate")
    first["phase"] = (
        "fill"  # `attach` reads the runs of fills; the orchestrator's is read the same way
    )
    out.update(base.attach(steps, scratch, tag))
    for step in steps:  # how long each turn and each tool took, to tell a slow agent from a stall
        turns = step.get("trace") or []
        if turns:
            step["turn_seconds"] = round(sum(t["end"] - t["start"] for t in turns) / len(turns), 2)
            tools = [x["end"] - x["start"] for t in turns for x in t["tools"]]
            step["slowest_tool_seconds"] = round(max(tools), 1) if tools else 0.0
    first["phase"] = "orchestrate"
    if first.get("shared"):  # read from the first tool's run, so add it to this one's totals
        for total in ("turns", "cost_usd", "tokens_in", "tokens_out"):
            if total in out and total in first:
                out[total] = round(out[total] + first[total], 4)
    else:
        (scratch / "orchestrate.json").write_text(json.dumps(first) + "\n")


def worktree_arm(
    task: real.Task, repo: str, scratch: Path, source: Path, clones: Path, n: int, touched: dict
) -> dict:
    """A worktree per agent. With the outline method the outline is committed to a base branch,
    each worktree is made from it, merges go into that branch, and it merges into main at the end."""
    global BASE
    arm, trees = base.Arm(repo, list(task.focus)), scratch / f"wt-{task.key}"
    parts = begin(arm, task, source, scratch, f"{task.key}-worktree", n)
    (scratch / "settle.sh").write_text(SETTLE)
    outline = scratch / "outline.patch"
    plan, into = None, repo
    if base.HARNESS == "outline" and outline.exists() and outline.read_text().strip():
        plan, into = "plan", f"{trees}/plan"
        made = arm.step(
            "declare",
            plan,
            f"git worktree add -q {into} -b {plan} main && cd {into} && "
            f"git apply --whitespace=nowarn {outline} && git add -A && git commit -qm 'Outline'",
        )
        if not made:
            plan, into = None, repo
    start = plan or "main"
    BASE = start

    def work(branch: str, run: str) -> None:
        tree = f"{trees}/{branch}"
        arm.step(
            "workspace",
            branch,
            f"for n in 1 2 3 4 5; do git worktree add -q {tree} -b {branch} {start} 2>/dev/null && break; git branch -qD {branch} 2>/dev/null; sleep 0.2; done; cd {tree} && {task.install}",
        )
        arm.step(
            "fill",
            branch,
            f"{run}; git add -A; git commit -qm 'Work' >/dev/null 2>&1; true",
            cwd=tree,
        )
        record(repo, branch, touched)

    def merge(branch: str, final: bool = False) -> None:
        here = None if final or into == repo else into
        if not arm.step("merge", branch, f"git merge -q --no-edit {branch}", cwd=here):
            if base.LIVE:  # a real agent is asked to settle it, where the merge stopped
                ask = (
                    f"`git merge {branch}` has just stopped with conflicts in this checkout. Resolve them, "
                    "keeping what both sides intended wherever they do not contradict each other. Run the "
                    f"tests for the files you touched with {real.without(task)}{task.existing}, then "
                    "finish the merge with a commit."
                )
                tag = f"{task.key}-worktree-settle-{branch}"
                arm.step("settle", branch, base.ask_agent(scratch, tag, ask), cwd=here)
            else:
                arm.step("settle", branch, f"sh {scratch}/settle.sh", cwd=here)

    together(arm, parts, work, merge)
    if plan:  # the plan's branch joins the main line once, at the end
        merge(plan, final=True)
    BASE = "main"
    disk = base.megabytes(str(trees))
    out = finish(arm, task, repo, clones, disk, [p["branch"] for p, _ in parts] + [plan or ""])
    if base.LIVE:
        counted(out, arm, scratch, f"{task.key}-worktree")
    subprocess.run(
        f"git worktree list --porcelain | grep -o '{trees}/[^ ]*' | xargs -r -n1 git worktree remove --force; git branch --list | grep -v '\\*' | xargs -r git branch -qD",
        shell=True,
        cwd=repo,
        capture_output=True,
    )
    return out | {"parts": [p for p, _ in parts]}


def quilt_arm(
    task: real.Task, repo: str, scratch: Path, source: Path, clones: Path, n: int, touched: dict
) -> dict:
    """The outline on a plan branch and checked, then every part from it, each merged as it is done."""
    arm = base.Arm(repo, list(task.focus))
    # The agents are given quilt's own page for agents, docs/llms.txt, as they would be in use.
    base.GUIDE = HERE.parent / "docs" / "llms.txt" if base.LIVE else None
    parts = begin(arm, task, source, scratch, f"{task.key}-quilt", n)
    quilt, check, peak = f"{base.quilt_bin()} -C {repo}", shlex.quote(task.check), [0]
    outline = scratch / "outline.patch"
    used = base.HARNESS == "outline" and outline.exists() and outline.read_text().strip()
    plan = "plan" if used else None
    if plan and not arm.step(
        "declare", plan, f"{quilt} run {plan} -- git apply --whitespace=nowarn {outline}"
    ):
        plan = None  # the outline did not apply: say so, and run the parts without it
    log = scratch / "plan.jsonl"
    for attempt in (plan, None):
        lines = [f'check = """{task.check}"""'] + ([f'name = "{attempt}"'] if attempt else [])
        for part, run in parts:
            lines += ["", "[[fill]]", f'branch = "{part["branch"]}"', f"run = '''{run}'''"]
        (scratch / "plan.toml").write_text("\n".join(lines) + "\n")
        shift = time.perf_counter() - arm.zero
        with subprocess.Popen(
            [base.quilt_bin(), "-C", repo, "plan", str(scratch / "plan.toml"), "--log", str(log)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as running:
            while running.poll() is None:
                peak[0] = max(peak[0], base.megabytes(f"{repo}/.git/quilt"))
                time.sleep(0.2)
        before = len(arm.steps)
        arm.absorb(str(log), shift)
        arm.zero = time.perf_counter() - max(s["start"] + s["seconds"] for s in arm.steps)
        early = [
            s
            for s in arm.steps[before:]
            if not s["ok"] and s["phase"] in ("update", "outline", "check")
        ]
        if not (early and attempt):
            break
        # The outline was refused before any part started, so nothing is lost but its time.
        # Start again from the main line with no plan branch.
        subprocess.run(
            f"git branch -qD {attempt}; git for-each-ref --format='%(refname)' refs/quilt/locks "
            "| xargs -r -n1 git update-ref -d",
            shell=True,
            cwd=repo,
            capture_output=True,
        )
        plan = None
    peak[0] = max(peak[0], base.megabytes(f"{repo}/.git/quilt"))
    into = plan or "main"

    def settle(branch: str, said: str) -> None:
        """A refused merge is handed to an agent with quilt's own words, and merged again."""
        if base.LIVE:
            ask = (
                "Your branch could not be merged. This is what the merge said:\n\n"
                f"{said}\n\nYou are on that branch now. Run `git merge {into}`, put right "
                "whatever is needed, run the tests for the files you touched with "
                f"{real.without(task)}{task.existing}, and commit."
            )
            tag = f"{task.key}-quilt-settle-{branch}"
            asked = base.ask_agent(scratch, tag, ask)
            arm.step("settle", branch, f"{quilt} run {branch} -- {asked}")
        else:
            (scratch / "settle.sh").write_text(f"git merge -q --no-edit {into} || true\n" + SETTLE)
            arm.step("settle", branch, f"{quilt} run {branch} -- sh {scratch}/settle.sh")
        arm.step("merge", branch, f"{quilt} merge {branch} --check {check}")

    refused = [s for s in arm.steps if s["phase"] == "merge" and not s["ok"] and s["who"] != plan]
    for step in refused:
        settle(step["who"], step["output"])
    kept = subprocess.run(
        ["git", "-C", repo, "rev-parse", "--verify", "-q", f"refs/heads/{plan}"],
        capture_output=True,
        check=False,
    )
    if (
        plan
        and kept.returncode == 0
        and not arm.step("merge", plan, f"{quilt} merge {plan} --check {check}")
    ):
        settle(plan, arm.steps[-1]["output"])
    out = finish(arm, task, repo, clones, peak[0], [p["branch"] for p, _ in parts] + [plan or ""])
    if base.LIVE:
        counted(out, arm, scratch, f"{task.key}-quilt")
    base.GUIDE = None
    return out | {"parts": [p for p, _ in parts]}


# A tool keeps the agents apart and brings their work together: the key its result is stored
# under, and the function that runs one task.
TOOLS = {"git-worktree": ("worktree", worktree_arm), "quilt": ("quilt", quilt_arm)}


def tidy(repo: str, start: str) -> None:
    """Put the repository back at the task's start commit: the main line clean, no branches, no views."""
    subprocess.run(
        "git worktree list --porcelain | grep -o '/[^ ]*wt-[^ ]*' | xargs -r -n1 git worktree remove --force; "
        f"git checkout -q main; git reset -q --hard {start}; git clean -qfd; "
        "git branch --list | grep -v '\\*' | xargs -r git branch -qD; "
        "git for-each-ref --format='%(refname)' refs/quilt | xargs -r -n1 git update-ref -d; "
        "rm -rf .git/quilt; git worktree prune",
        shell=True,
        cwd=repo,
        capture_output=True,
        check=False,
    )


def drop_test_databases(task: real.Task) -> list[str]:
    """Drop the databases the WordPress tasks' test runner made, so that no arm starts with another's.

    The runner makes one `wp_<branch>` database for each branch and drops it when its run ends,
    but a run that was killed leaves its database behind. Returns the names dropped. Tasks that do
    not use the runner, and a machine with no `mysql`, are left alone.
    """
    if real.RUN_TESTS not in task.test:
        return []
    login = ["mysql", "-u", "wp", "-pwp"]
    try:
        listed = subprocess.run(
            [*login, "-N", "-e", "SHOW DATABASES LIKE 'wp\\_%'"],
            capture_output=True,
            text=True,
            check=False,
        )
        names = [n for n in listed.stdout.split() if n.startswith("wp_")]
        for name in names:
            subprocess.run(
                [*login, "-e", f"DROP DATABASE IF EXISTS `{name}`"],
                capture_output=True,
                check=False,
            )
    except FileNotFoundError:
        return []
    return names


def system() -> str:
    cpu = platform.processor()
    info = Path("/proc/cpuinfo")
    if info.exists():
        cpu = next(
            (
                line.split(":")[1].strip()
                for line in info.read_text().splitlines()
                if line.startswith("model name")
            ),
            cpu,
        )
    return f"{platform.system()} {platform.release().split('-')[0]}, {cpu}"


def main(
    key: str,
    out: str,
    work: str,
    clones: str | None,
    model: str | None,
    n: int,
    tools: list[str],
    reuse: str | None = None,
) -> None:
    base.LIVE = model
    task, root = real.TASKS[key], Path(work).resolve()
    clones_at = Path(clones).resolve() if clones else root / "clones"
    if not model and n != len(task.parts):
        raise SystemExit(
            f"The fixed split of {key} has {len(task.parts)} parts. Run a dry run with --n {len(task.parts)}."
        )
    repo = str(real.prepare(task, root, clones_at))
    source, scratch = real.clone(task, clones_at), Path(repo).parent / "scratch"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir()
    for name in ("split.json", "orchestrate.json", "outline.patch") if reuse else ():
        # An earlier run's orchestrator call, charged to this run as it was to that one.
        shutil.copy(Path(reuse) / name, scratch / name)
    entry = {
        "key": task.key,
        "title": task.title,
        "about": f"A request fulfilled in {task.repository} by {task.commit[:8]}: “{task.request}”. "
        f"The agents start from its parent, {task.parent[:8]}, and the tests that commit added are "
        "withheld and judge the result.",
        "request": task.request,
        "focus": list(task.focus),
        "withheld": list(task.withheld),
        "commit": task.commit[:8],
    }
    result = {
        "agents": f"{base.AGENTS[base.AGENT]['name']}, {model}, headless" if model else "scripts",
        "versions": base.stamp(repo, model),
        "repository": task.repository,
        "commit": task.parent[:8],
        "system": system(),
        "scenarios": [entry],
    }
    start = subprocess.run(
        ["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    touched: dict[str, list[str]] = {}
    shapes: dict[str, dict] = {}
    kinds: dict[str, str] = {}
    for name, arm in (TOOLS[tool] for tool in tools):
        tidy(repo, start)
        drop_test_databases(task)
        entry["start_files"] = base.files(repo, "HEAD", list(task.focus))
        seen: dict[str, list[str]] = {}
        entry[name] = arm(task, repo, scratch, source, clones_at, n, seen)
        if not touched:
            touched, shapes = seen, dict(SHAPE)
        SHAPE.clear()
        entry.setdefault("agents", entry[name]["parts"])
        print(
            f"{task.key:<18} {name:<9} {entry[name]['wall_seconds']:6.1f} s  refused {entry[name]['merges_refused']}  settled {entry[name]['settled_by_hand']}  unmerged {entry[name]['parts_unmerged']}  main passes: {entry[name]['main_passes']}  resolved: {entry[name]['resolved']}  ({entry[name]['final']})",
            file=sys.stderr,
        )
        entry[name].pop("parts")
        kinds |= {p: KINDS[p] for files in touched.values() for p in files if p in KINDS}
        tidy(repo, start)
        drop_test_databases(task)
        Path(out).write_text(json.dumps(result, indent=1) + "\n")
    entry["units"] = [{"name": path, "kind": kinds.get(path, "code")} for path in sorted(kinds)]
    entry["touches"] = touched
    entry["overlap"] = overlap(touched, shapes) if touched else {}
    entry["changes"] = {b: {k: v for k, v in s.items() if k != "words"} for b, s in shapes.items()}
    Path(out).write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task", choices=sorted(real.TASKS), help="the task to run")
    parser.add_argument("out", help="where to write the results, as JSON")
    parser.add_argument("--work", required=True, help="a directory for the repository and clones")
    parser.add_argument("--clones", help="where the library's clone lives (default: under --work)")
    parser.add_argument(
        "--dry-run", action="store_true", help="no model: apply the commit's own diff"
    )
    parser.add_argument(
        "--agent", choices=sorted(base.AGENTS), help="run real agents with this command line tool"
    )
    parser.add_argument(
        "--model", default="sonnet", help="the model the agents use (default: sonnet)"
    )
    parser.add_argument(
        "--method",
        "--harness",
        dest="harness",
        choices=sorted(base.HARNESSES),
        default="default",
        help="how the work is set up: default is the parts alone; outline gives every tool the same "
        "shared seams to start from",
    )
    parser.add_argument(
        "--reuse",
        metavar="SCRATCH",
        help="start from the orchestrator's call in an earlier run's scratch directory",
    )
    parser.add_argument(
        "--n", type=int, default=4, help="how many agents work at once (default: 4)"
    )
    parser.add_argument(
        "--tool",
        action="append",
        choices=sorted(TOOLS),
        help="a tool to run; give it more than once (default: all)",
    )
    given = parser.parse_args()
    if given.dry_run == bool(given.agent):
        parser.error("give --dry-run to use no model, or --agent to spend tokens on real agents.")
    base.AGENT, base.HARNESS = given.agent or base.AGENT, given.harness
    main(
        given.task,
        given.out,
        given.work,
        given.clones,
        given.model if given.agent else None,
        given.n,
        given.tool or sorted(TOOLS),
        given.reuse,
    )
