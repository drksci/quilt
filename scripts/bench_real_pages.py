"""Put the runs of real tasks into the one results file the replay page reads.

    python3 scripts/bench_real_pages.py docs/pages/results-real.json RESULT.json [RESULT.json ...]

Each RESULT is what `bench_real.py` wrote for one task: one repository, one scenario. The
page shows every scenario in one list, so the file gathers them, and gives each scenario what the
page needs beside the run itself: its repository and the commit the agents started from, the
language, how much the agents' work overlapped, and how the withheld tests judged each tool.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LANGUAGES = {".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".go": "Go", ".rs": "Rust"}
KINDS = ("depend", "function", "file")
WORDS = {"depend": "dependent", "function": "same function", "file": "same file"}


def kind_of(overlap: dict) -> str:
    """The overlap of a task in two words: the closest way any two of its agents met."""
    return next((WORDS[k] for k in KINDS if overlap.get(k)), "independent")


def judged(arm: dict) -> dict:
    """How the withheld tests judged the main line: counts from the judge's own output."""
    final = arm["steps"][-1]
    lines = final["output"].splitlines()
    counts = {}
    for line in lines:
        if line.startswith("{"):
            counts = json.loads(line)
    done = counts.get("passed", 0), counts.get("failed", 0) + counts.get("errors", 0)
    return {
        "passed": done[0],
        "failed": done[1],
        "total": sum(done),
        "ok": arm["main_passes"],
        "last": final["said"],
    }


def gather(paths: list[str]) -> dict:
    runs = [json.loads(Path(p).read_text()) for p in paths]
    out = {k: v for k, v in runs[0].items() if k not in ("scenarios", "repository", "commit")}
    out["scenarios"] = []
    for run in runs:
        sc = run["scenarios"][0]
        ext = Path(sc["focus"][0]).suffix
        sc |= {
            "repository": run["repository"],
            "commit": run["commit"],
            "language": LANGUAGES.get(ext, ext.lstrip(".")),
            "kind": kind_of(sc.get("overlap", {})),
        }
        for arm in ("quilt", "worktree"):
            sc[arm]["judged"] = judged(sc[arm])
        out["scenarios"].append(sc)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    Path(sys.argv[1]).write_text(json.dumps(gather(sys.argv[2:]), indent=1) + "\n")
