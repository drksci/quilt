"""The benchmark's results table, from the logged runs.

    uv run python scripts/bench_table.py docs/pages

One row for each combination that was run: the tool that keeps the agents apart, the
agent, the method layered on it, and the model.

A task is one request given to several agents at once. It is described by how much the
agents' work overlaps, counted over every pair of agents: the share of pairs that change
the same file, that change the same function, and where one depends on a signature the
other changes.

What is measured for each task:

  resolved      1 if the tests pass on the main line at the end, otherwise 0
  interference  how often agents got in each other's way: merges that conflicted or were
                refused, plus pieces of work an agent had to redo, per agent
  slowdown      wall-clock time over the ideal, where the ideal is the time the slowest
                agent took for its own task: what the run would take if working side by
                side cost nothing
  disk          what the agents' workspaces add on disk, in megabytes: a full copy and its own
                install of the dependencies for a worktree, a copy-on-write layer for quilt
  cost          what the agents cost in US dollars (runs with a model)

The score is success weighted by time, after "success weighted by path length" (SPL;
Anderson et al., 2018, "On Evaluation of Embodied Navigation Agents"): for each task,
resolved times ideal over actual time, averaged over the tasks and given out of 100. A
tool scores 100 only if every task ends with passing tests in the time the agents' own
work takes. A task that ends with failing tests scores nothing, however fast it was.

It writes `leaderboard.json` beside the results for the page, and prints the tables as
Markdown.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SYSTEMS = {"quilt": "quilt", "worktree": "git worktree"}
RUNS = {"results-live.json": True, "results.json": False}
# Each task by construction: its name, and of the six pairs among four agents, how many
# change the same file, change the same function, and depend on a changed signature.
TASKS = {
    "disjoint": ("independent", 0, 0, 0),
    "fills": ("same file", 6, 0, 0),
    "collision": ("same function", 6, 1, 0),
    "signature": ("dependent", 3, 0, 1),
}


# The agent on its own, with no method layered on it, is "default". Older logs say "none".
METHOD = {"none": "default", "default": "default"}


def named(model: str | None) -> str | None:
    """A model as people say it: `claude-sonnet-5-5` is Sonnet 5.5."""
    if not model:
        return None
    family, *version = model.removeprefix("claude-").split("-")
    return f"{family.capitalize()} {'.'.join(version)}".strip()


def ideal(result: dict) -> float:
    """The time the slowest agent took for its own task, with nothing else in its way."""
    return max((s["seconds"] for s in result["steps"] if s["phase"] == "fill"), default=0.0)


def measure(result: dict, agents: int) -> dict:
    steps = result["steps"]
    clashes = sum(1 for s in steps if s["phase"] == "merge" and not s["ok"])
    redone = sum(1 for s in steps if s["phase"] in ("settle", "replan"))
    best, took = ideal(result), result["wall_seconds"]
    return {
        "resolved": 1 if result["main_passes"] else 0,
        "interference": (clashes + redone) / agents,
        "slowdown": took / best if best else 1.0,
        "disk": float(result.get("disk_mb") or 0),
        "dollars": result.get("cost_usd") or 0.0,
        "score": (100 * best / max(took, best) if best else 100.0) if result["main_passes"] else 0,
    }


def row(run: dict, arm: str, live: bool) -> dict:
    scenarios = run["scenarios"]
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
            agents = len(run["scenarios"][0]["agents"])
            pairs = agents * (agents - 1) // 2
            about = {
                "repository": run.get("repository"),
                "commit": run.get("commit"),
                "date": run.get("versions", {}).get("date"),
                "agents": agents,
                "pairs": pairs,
            }
            tasks = [
                dict(
                    zip(
                        ("key", "name", "file", "function", "depend"),
                        (sc["key"], *TASKS[sc["key"]]),
                        strict=True,
                    )
                )
                for sc in run["scenarios"]
                if sc["key"] in TASKS
            ]
    return {"about": about, "tasks": tasks, "rows": rows}


def markdown(board: dict) -> str:
    pairs = board["about"]["pairs"]
    lines = [
        "| Task | Agents | Pairs sharing a file | Pairs sharing a function | Pairs that depend |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {t['name']} | {board['about']['agents']} | {t['file']}/{pairs} | {t['function']}/{pairs} "
        f"| {t['depend']}/{pairs} |"
        for t in board["tasks"]
    ]
    lines += [
        "",
        "| Tool | Agent | Model | Method | Resolved ↑ | Interference ↓ | Slowdown ↓ | Disk ↓ | Cost ↓ | Score ↑ |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in board["rows"]:
        cost = f"${r['dollars']:.2f}" if r["dollars"] is not None else "n/a"
        lines.append(
            f"| {r['system']} | {(r['agent'] or 'script').rsplit(' ', 1)[0] if r['agent'] else 'script'} "
            f"| {r['short'] or 'none'} | {r['method']} | {r['resolved']}/{r['tasks']} | {r['interference']:.2f} "
            f"| {r['slowdown']:.2f}× | {r['disk']:.0f} MB | {cost} | {r['score']:.0f} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    board = table(out)
    (out / "leaderboard.json").write_text(json.dumps(board, indent=1) + "\n")
    print(markdown(board))
