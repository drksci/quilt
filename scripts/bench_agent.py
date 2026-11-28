"""Run one agent and keep everything it emits, with the time each line arrived.

    python3 bench_agent.py OUT.jsonl -- COMMAND ...

The command's standard output is read line by line. Each line is appended to
OUT.jsonl as {"t": seconds since the command started, "event": the line parsed
as JSON, or the text}. A first line marks the start of the run, so a file
that is appended to by several runs can be split again. The exit status is
the command's.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time


def main(argv: list[str]) -> int:
    out, command = argv[0], argv[argv.index("--") + 1 :]
    started = time.time()
    with open(out, "a") as log:
        log.write(json.dumps({"t": 0.0, "run": started, "command": command[0]}) + "\n")
        log.flush()
        ran = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        for line in ran.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                event = line.rstrip("\n")
            log.write(json.dumps({"t": round(time.time() - started, 3), "event": event}) + "\n")
            log.flush()
        code = ran.wait()
        log.write(json.dumps({"t": round(time.time() - started, 3), "exit": code}) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
