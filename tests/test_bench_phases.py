"""The table of where the time went is computed from the results, and the one in status is that."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_phases  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def step(phase, seconds, cost=None):
    return {"phase": phase, "who": "x", "seconds": seconds, **({"cost_usd": cost} if cost else {})}


def test_each_phase_adds_up_its_seconds_and_cost(tmp_path):
    arm = {
        "wall_seconds": 30.0,
        "cost_usd": 0.5,
        "steps": [
            step("orchestrate", 10, 0.1),
            step("fill", 8, 0.2),
            step("fill", 7, 0.15),
            step("merge", 1.2),
            step("park", 0.8),
            step("settle", 4, 0.05),
            step("final check", 2),
        ],
    }
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"scenarios": [{"key": "t", "quilt": arm}]}))
    rows = bench_phases.table([str(path)]).splitlines()
    cells = [c.strip() for c in rows[2].strip("|").split("|")]
    assert cells[:3] == ["t", "quilt", "30 s"]
    assert cells[3] == "10 s, $0.10" and cells[5] == "-"
    assert cells[6] == "15 s, $0.35" and cells[7] == "2 s" and cells[8] == "4 s, $0.05"
    assert cells[-1] == "$0.50" and len(rows) == 3


def test_the_table_in_status_is_the_one_the_script_makes():
    results = [
        str(ROOT / "docs/pages" / name) for name in ("results-real.json", "results-live.json")
    ]
    assert bench_phases.table(results) in (ROOT / "docs" / "status.md").read_text()
