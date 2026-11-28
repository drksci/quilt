"""The benchmark's results table, from the logged runs.

    uv run python scripts/bench_table.py docs/pages

One row for each combination that was run: the tool that keeps the agents apart, the
agent, the method layered on it, and the model.

A task is one real request, taken from the history of a library, given to several agents at
once. It is described by how much the agents' work overlapped, counted over every pair of
agents as `bench_real.py` logged it: the pairs that changed the same file, that changed the
same function, and where one depends on a signature the other changed.

What is measured for each task:

  resolved      1 if the tests the real commit added, which the agents never saw, pass on
                the main line at the end (as `bench_tasks.py judge` runs them) and every part
                merged, otherwise 0. A part whose work never reached the main line counts
                against the run even when the tests pass
  unmerged      how many parts never merged, per task
  interference  how often agents got in each other's way: merges that conflicted or were
                refused, plus pieces of work an agent had to redo, per agent
  slowdown      wall-clock time over the ideal, where the ideal is the orchestrator's time
                to divide the request plus the time the slowest agent took for its own
                part: what the run would take if working side by side cost nothing
  disk          what the agents' workspaces add on disk, in megabytes: a full copy and its own
                install of the dependencies for a worktree, a copy-on-write layer for quilt
  cost          what the orchestrator and the agents cost in US dollars

The score is success weighted by time, after "success weighted by path length" (SPL;
Anderson et al., 2018, "On Evaluation of Embodied Navigation Agents"): for each task,
resolved times ideal over actual time, averaged over the tasks and given out of 100. A
tool scores 100 only if every task ends with passing tests in the time the agents' own
work takes. A task that ends with failing tests scores nothing, however fast it was.

It reads `results-real.json`, which `bench_real_pages.py` gathers from the runs of each task,
writes `leaderboard.json` beside it for the page, and prints the tables as Markdown.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SYSTEMS = {"quilt": "quilt", "worktree": "git worktree"}
RUNS = {"results-real.json": True}


# The agent on its own, with no method layered on it, is "default". Older logs say "none".
METHOD = {"none": "default", "default": "default"}


def named(model: str | None) -> str | None:
    """A model as people say it: `claude-sonnet-5-5` is Sonnet 5.5."""
    if not model:
        return None
    family, *version = model.removeprefix("claude-").split("-")
    return f"{family.capitalize()} {'.'.join(version)}".strip()


def ideal(result: dict) -> float:
    """The orchestrator's time, then the slowest agent's for its own part, with nothing else in its way."""
    steps = result["steps"]
    divide = sum(s["seconds"] for s in steps if s["phase"] == "orchestrate")
    return divide + max((s["seconds"] for s in steps if s["phase"] == "fill"), default=0.0)


def measure(result: dict, agents: int) -> dict:
    steps = result["steps"]
    clashes = sum(1 for s in steps if s["phase"] == "merge" and not s["ok"])
    redone = sum(1 for s in steps if s["phase"] in ("settle", "replan"))
    best, took = ideal(result), result["wall_seconds"]
    resolved = bool(result.get("resolved", result["main_passes"]))
    return {
        "resolved": 1 if resolved else 0,
        "unmerged": result.get("parts_unmerged", 0),
        "passed": result.get("judged", {}).get("passed", 0),
        "total": result.get("judged", {}).get("total", 0),
        "interference": (clashes + redone) / agents,
        "slowdown": took / best if best else 1.0,
        "disk": float(result.get("disk_mb") or 0),
        "dollars": result.get("cost_usd") or 0.0,
        "score": (100 * best / max(took, best) if best else 100.0) if resolved else 0,
    }


def row(run: dict, arm: str, live: bool) -> dict:
    scenarios = [sc for sc in run["scenarios"] if sc.get("withheld")]
    each = {sc["key"]: measure(sc[arm], len(sc["agents"])) for sc in scenarios}
    model = next((s["model"] for sc in scenarios for s in sc[arm]["steps"] if s.get("model")), None)
    versions = run.get("versions", {})

    def mean(name: str) -> float:
        return sum(m[name] for m in each.values()) / len(each)

    return {
        "system": SYSTEMS[arm],
        "arm": arm,
        "version": (versions.get(arm if arm == "quilt" else "git") or "").split(" ")[0],
        "model": model if live else None,
        "short": named(model) if live else None,
        "agent": (versions.get("agent") or "").split(" (")[0] if live else None,
        "method": METHOD.get(versions.get("harness") or "none", versions.get("harness")),
        "tasks": len(each),
        "resolved": sum(m["resolved"] for m in each.values()),
        "unmerged": sum(m["unmerged"] for m in each.values()),
        "interference": mean("interference"),
        "slowdown": mean("slowdown"),
        "disk": mean("disk"),
        "dollars": mean("dollars") if live else None,
        "score": mean("score"),
        "each": {
            key: {name: round(value, 2) for name, value in m.items()} for key, m in each.items()
        },
    }


def table(folder: Path) -> dict:
    rows, about, tasks = [], {}, []
    for name, live in RUNS.items():
        path = folder / name
        if not path.exists():
            continue
        run = json.loads(path.read_text())
        rows += [row(run, arm, live) for arm in SYSTEMS]
        if not about:
            real = [sc for sc in run["scenarios"] if sc.get("withheld")]
            agents = len(real[0]["agents"])
            about = {
                "repositories": [sc["repository"] for sc in real],
                "date": run.get("versions", {}).get("date"),
                "agents": agents,
                "pairs": agents * (agents - 1) // 2,
            }
            # in order of how much the agents' work overlapped, the least first
            ordered = sorted(
                real,
                key=lambda sc: tuple(sc["overlap"][k] for k in ("depend", "function", "file")),
            )
            tasks = [
                {
                    "key": sc["key"],
                    "name": sc["kind"],
                    "title": sc["title"],
                    "language": sc.get("language"),
                    "file": sc["overlap"]["file"],
                    "function": sc["overlap"]["function"],
                    "depend": sc["overlap"]["depend"],
                }
                for sc in ordered
            ]
    return {"about": about, "tasks": tasks, "rows": rows}


def markdown(board: dict) -> str:
    pairs = board["about"]["pairs"]
    lines = [
        "| Task | Agents | Pairs sharing a file | Pairs sharing a function | Pairs that depend |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {t['title']} | {board['about']['agents']} | {t['file']}/{pairs} | {t['function']}/{pairs} "
        f"| {t['depend']}/{pairs} |"
        for t in board["tasks"]
    ]
    lines += [
        "",
        "| Tool | Agent | Model | Method | Resolved ↑ | Unmerged parts ↓ | Interference ↓ | Slowdown ↓ | Disk ↓ | Cost ↓ | Score ↑ |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in board["rows"]:
        cost = f"${r['dollars']:.2f}" if r["dollars"] is not None else "n/a"
        lines.append(
            f"| {r['system']} | {(r['agent'] or 'script').rsplit(' ', 1)[0] if r['agent'] else 'script'} "
            f"| {r['short'] or 'none'} | {r['method']} | {r['resolved']}/{r['tasks']} | {r['unmerged']} | {r['interference']:.2f} "
            f"| {r['slowdown']:.2f}× | {r['disk']:.0f} MB | {cost} | {r['score']:.0f} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    board = table(out)
    (out / "leaderboard.json").write_text(json.dumps(board, indent=1) + "\n")
    print(markdown(board))
