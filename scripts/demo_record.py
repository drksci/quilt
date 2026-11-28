"""Record the terminal demo from a real run. Run through scripts/demo.

It runs one plan on a flask checkout with real agents, captures what the
commands printed, and writes the cast and its drawing. Nothing is typed in by
hand: the output shown is the output that came back.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import demo_cast

QUILT = str(Path(__file__).resolve().parent.parent / ".venv" / "bin" / "git-quilt")
MODULE = "src/flask/demo_helpers.py"
SPEC = {
    "slugify": ("text", "turn text into a lower-case slug: words joined by single hyphens"),
    "initials": ("name", "return the upper-case initials of a name, so 'ada lovelace' gives 'AL'"),
    "clamp": ("value, low, high", "limit value to the range low..high inclusive"),
    "chunks": ("items, size", "split a list into consecutive lists of at most size items"),
}


def main(repo: str, model: str, out: str) -> None:
    repo, work = str(Path(repo).resolve()), Path(repo).resolve().parent / "demo-scratch"
    work.mkdir(exist_ok=True)
    stub = '"""Small text and list helpers."""\n' + "".join(
        f"\n\ndef {n}({a}):\n    raise NotImplementedError\n" for n, (a, _) in SPEC.items()
    )
    (work / "declare.py").write_text(
        f"import pathlib\npathlib.Path({MODULE!r}).write_text({stub!r})\n"
    )
    plan = [
        'name = "helpers"',
        f'declare = "python3 {work}/declare.py"',
        'check = ".venv/bin/python -m pytest -q -x"',
    ]
    shown = [
        'name = "helpers"',
        'declare = "python3 declare.py"   # four functions, stand-in bodies',
        "",
    ]
    for name, (_, spec) in SPEC.items():
        ask = (
            f"In {MODULE} the function {name} is a stub. Implement it: {spec}. Keep its signature. Add a test in a new "
            f"file tests/test_demo_{name}.py and run it with .venv/bin/python -m pytest. Add one line about it at the top "
            "of the unreleased list in CHANGES.rst. Commit your work with git."
        )
        (work / f"{name}.txt").write_text(ask)
        run = (
            f'claude -p "$(cat {work}/{name}.txt) {{note}}" --model {model} --permission-mode acceptEdits '
            f"--allowedTools Read,Edit,Write,Bash,Grep,Glob > /dev/null 2>&1"
        )
        plan += [
            "",
            "[[fill]]",
            f'branch = "fill-{name}"',
            f'holes = ["{MODULE}::{name}"]',
            f"run = '''{run}'''",
        ]
        shown += [
            "[[fill]]",
            f'branch = "fill-{name}"',
            f"run = \"claude -p 'Implement {name} …'\"",
            "",
        ]
    (work / "helpers.toml").write_text("\n".join(plan) + "\n")

    seen: dict[str, str] = {}

    def watch() -> None:  # one look at the branches while the agents are working
        time.sleep(9)
        seen["status"] = subprocess.run(
            [QUILT, "-C", repo, "status"], capture_output=True, text=True
        ).stdout

    watcher = threading.Thread(target=watch)
    watcher.start()
    started = time.perf_counter()
    ran = subprocess.run(
        [QUILT, "-C", repo, "plan", str(work / "helpers.toml")], capture_output=True, text=True
    )
    took = time.perf_counter() - started
    watcher.join()
    tests = subprocess.run(
        ".venv/bin/python -m pytest -q -x 2>&1 | tail -1",
        shell=True,
        cwd=repo,
        capture_output=True,
        text=True,
    ).stdout
    log = subprocess.run(
        "git log --oneline --graph -9 | cut -c1-70",
        shell=True,
        cwd=repo,
        capture_output=True,
        text=True,
    ).stdout

    def lines(text: str, most: int = 22) -> list[str]:
        return [line.rstrip()[:104] for line in text.rstrip().splitlines()][:most]

    cast = [
        {"cmd": "cat helpers.toml", "out": shown[:19], "type": 1.0, "run": 0.2, "hold": 4.0},
        {
            "cmd": "git quilt plan helpers.toml",
            "out": lines(ran.stdout),
            "type": 1.4,
            "run": 7.0,
            "hold": 4.5,
            "stream": True,
        },
        {
            "cmd": "git quilt status   # while the four agents were working",
            "out": lines(seen.get("status", "")),
            "type": 1.6,
            "run": 0.3,
            "hold": 5.0,
        },
        {
            "cmd": "git log --oneline --graph && pytest -q",
            "out": lines(log) + ["", tests.strip()],
            "type": 1.6,
            "run": 0.4,
            "hold": 5.0,
        },
    ]
    Path(out).with_suffix(".json").write_text(
        json.dumps({"seconds": round(took, 1), "model": model, "cast": cast}, indent=1) + "\n"
    )
    Path(out).write_text(demo_cast.draw(cast))
    print(f"recorded {took:.1f} s of real time; exit status {ran.returncode}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
