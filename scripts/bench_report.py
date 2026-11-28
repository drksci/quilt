"""Draw the README's pictures from the benchmark's results. Run through scripts/bench.

The results are JSON under docs/pages/, and the page there draws everything
else from them in the browser. Only the README needs pictures made ahead of
time, because a README cannot run a script: three of them, in a light and a
dark version, taken from the runs with real agents when there are any.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bench_charts


def main(pages: str, images: str) -> None:
    live, scripted = Path(pages) / "results-live.json", Path(pages) / "results.json"
    source = live if live.exists() else scripted
    data = json.loads(source.read_text())
    scenarios = data["scenarios"]
    fills = next(s for s in scenarios if s["key"] == "fills")
    title = f"Four agents on flask, at once ({data['agents']})"
    measures = bench_charts.LIVE if source == live else bench_charts.SCRIPTED
    folder = Path(images)
    folder.mkdir(parents=True, exist_ok=True)
    for mode in bench_charts.INK:
        (folder / f"summary-{mode}.svg").write_text(
            bench_charts.summary(scenarios, mode, title, measures)
        )
        (folder / f"views-{mode}.svg").write_text(bench_charts.views(fills, mode))
        (folder / f"replay-{mode}.svg").write_text(bench_charts.timeline(fills, mode))
    print(f"drew the README's pictures in {images} from {source.name}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
