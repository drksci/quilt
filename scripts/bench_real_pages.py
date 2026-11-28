"""Put the runs of real tasks into the one results file the replay page reads.

    python3 scripts/bench_real_pages.py docs/pages/results-real.json RESULT.json [RESULT.json ...]
        [--also OLDER.json --keys KEY,KEY]

Each RESULT is what `bench_real.py` wrote for one task: one repository, one scenario. The
page shows every scenario in one list, so the file gathers them, and gives each scenario what the
page needs beside the run itself: its repository and the commit the agents started from, the
language, how much the agents' work overlapped, and how the withheld tests judged each tool.

`--also` keeps scenarios from an older results file, from the toy tasks on flask, for a task
that has not been run for real yet. They are replayed by the page and left out of the table,
which counts only tasks that withheld tests judge.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

LANGUAGES = {".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".go": "Go", ".rs": "Rust"}
KINDS = ("depend", "function", "file")
WORDS = {"depend": "dependent", "function": "same function", "file": "same file"}
OLDER = {
    "disjoint": "independent",
    "fills": "same file",
    "collision": "same function",
    "signature": "dependent",
}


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
        # resolved only if every part merged too; older files have no such field
        "ok": arm.get("resolved", arm["main_passes"]),
        "unmerged": arm.get("unmerged", []),
        "last": final["said"],
    }


def gather(paths: list[str], older: str | None = None, keys: list[str] | None = None) -> dict:
    runs = [json.loads(Path(p).read_text()) for p in paths]
    out = {k: v for k, v in runs[0].items() if k not in ("scenarios", "repository", "commit")}
    out["scenarios"] = []
    for run in runs:
        sc = run["scenarios"][0]
        ext = Path(sc["focus"][0]).suffix
        sc |= {
            "repository": run["repository"],
            "commit": run["commit"],
            "versions": run["versions"],
            "language": LANGUAGES.get(ext, ext.lstrip(".")),
            "kind": kind_of(sc.get("overlap", {})),
        }
        for arm in ("quilt", "worktree"):
            sc[arm]["judged"] = judged(sc[arm])
        out["scenarios"].append(sc)
    if older:
        run = json.loads(Path(older).read_text())
        for sc in run["scenarios"]:
            if sc["key"] in (keys or []):
                out["scenarios"].append(
                    sc
                    | {
                        "repository": run["repository"],
                        "commit": run["commit"],
                        "versions": run["versions"],
                        "language": "Python",
                        "kind": OLDER.get(sc["key"], ""),
                    }
                )
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", help="the results file to write")
    parser.add_argument("results", nargs="+", help="what bench_real.py wrote, one file per task")
    parser.add_argument("--also", help="an older results file to keep scenarios from")
    parser.add_argument("--keys", default="", help="the scenarios to keep from it, comma-separated")
    given = parser.parse_args()
    keys = [k for k in given.keys.split(",") if k]
    Path(given.out).write_text(json.dumps(gather(given.results, given.also, keys), indent=1) + "\n")
