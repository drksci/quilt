"""Where the time and the cost went, by phase, for each tool, from the benchmark's results.

    scripts/bench_phases.py docs/pages/results-real.json docs/pages/results-live.json

Prints a Markdown table. Each figure is the sum over the steps of that phase, so steps that ran at
once add up to more than the wall time. Cost is only on steps an agent ran.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PHASES = [
    ("orchestrate", ("orchestrate",)),
    ("workspace or view", ("workspace",)),
    ("outline and its check", ("declare", "patches", "outline", "check", "update", "reserve")),
    ("fill", ("fill", "replan")),
    ("merge, with its check", ("merge", "park")),
    ("settle", ("settle",)),
    ("final check", ("final check",)),
]
TOOLS = {"worktree": "git worktree", "quilt": "quilt"}


def table(paths: list[str], only: list[str] | None = None) -> str:
    """One row per run and tool: seconds and dollars in each phase."""
    head = ["Run", "Tool", "Wall"] + [name for name, _ in PHASES] + ["Cost"]
    rows, seen = [], set()
    for path in paths:
        for scenario in json.loads(Path(path).read_text())["scenarios"]:
            if (only and scenario["key"] not in only) or scenario["key"] in seen:
                continue  # a run that two files both hold is counted once, from the first
            seen.add(scenario["key"])
            for key, label in TOOLS.items():
                arm = scenario.get(key)
                if not arm:
                    continue
                cells = []
                for _, names in PHASES:
                    steps = [s for s in arm["steps"] if s["phase"] in names]
                    seconds, cost = (
                        sum(s["seconds"] for s in steps),
                        sum(s.get("cost_usd", 0) for s in steps),
                    )
                    cells.append(
                        "-"
                        if not steps
                        else f"{seconds:.0f} s" + (f", ${cost:.2f}" if cost else "")
                    )
                total = arm.get("cost_usd")
                rows.append(
                    [scenario["key"], label, f"{arm['wall_seconds']:.0f} s"]
                    + cells
                    + [f"${total:.2f}" if total else "-"]
                )
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(row) + " |" for row in rows])


if __name__ == "__main__":
    print(table(sys.argv[1:] or ["docs/pages/results-real.json", "docs/pages/results-live.json"]))
