"""The benchmark's results table, from the logged runs.

    uv run python scripts/bench_table.py docs/pages

One row for each system and model. The metrics follow the usual conventions for a
benchmark of coding agents: a primary success rate, then secondary rates and costs,
each as a mean over the tasks, with the direction that is better marked.

  resolved      tasks whose tests pass on the main line at the end, of all tasks
  clean merges  merges that went in without a conflict or a refusal, of all attempted
  time          wall-clock seconds from the request to the last merge, mean per task
  cost          what the agents cost in US dollars, mean per task (runs with a model)

It writes `leaderboard.json` beside the results for the page, and prints the same
table as Markdown.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SYSTEMS = {"quilt": "quilt", "worktree": "git worktree"}
RUNS = {"results-live.json": True, "results.json": False}


def row(run: dict, arm: str, live: bool) -> dict:
    results = [scenario[arm] for scenario in run["scenarios"]]
    merges = [s for r in results for s in r["steps"] if s["phase"] == "merge"]
    model = next((s["model"] for r in results for s in r["steps"] if s.get("model")), None)
    versions = run.get("versions", {})
    return {
        "system": SYSTEMS[arm],
        "arm": arm,
        "version": (versions.get(arm if arm == "quilt" else "git") or "").split(" ")[0],
        "model": model if live else None,
        "agent": versions.get("agent") if live else None,
        "tasks": len(results),
        "resolved": sum(1 for r in results if r["main_passes"]),
        "merges": len(merges),
        "clean": sum(1 for s in merges if s["ok"]),
        "seconds": sum(r["wall_seconds"] for r in results) / len(results),
        "dollars": sum(r.get("cost_usd") or 0 for r in results) / len(results) if live else None,
    }


def table(folder: Path) -> dict:
    rows, about = [], {}
    for name, live in RUNS.items():
        path = folder / name
        if not path.exists():
            continue
        run = json.loads(path.read_text())
        rows += [row(run, arm, live) for arm in SYSTEMS]
        about = about or {
            "repository": run.get("repository"),
            "commit": run.get("commit"),
            "date": run.get("versions", {}).get("date"),
            "agents": len(run["scenarios"][0]["agents"]),
        }
    return {"about": about, "rows": rows}


def markdown(board: dict) -> str:
    lines = [
        "| System | Model | Resolved ↑ | Clean merges ↑ | Time ↓ | Cost ↓ |",
        "|---|---|---|---|---|---|",
    ]
    for r in board["rows"]:
        cost = f"${r['dollars']:.2f}" if r["dollars"] is not None else "n/a"
        lines.append(
            f"| {r['system']} {r['version']} | {r['model'] or 'none (scripted edits)'} "
            f"| {r['resolved']}/{r['tasks']} | {r['clean']}/{r['merges']} "
            f"| {r['seconds']:.1f} s | {cost} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    board = table(out)
    (out / "leaderboard.json").write_text(json.dumps(board, indent=1) + "\n")
    print(markdown(board))
