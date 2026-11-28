"""Draw two console pictures from real runs of git-quilt: `status` with an overlap, and a lock.

    uv run python scripts/demo_console.py docs/img

The commands run in a throwaway repository holding one PHP file, so every line on the
pictures is what the release build printed.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from bench_charts import INK
from bench_scenarios import quilt_bin
from demo_topology import Page

PHP = """<?php
function wp_remove_surrounding_empty_script_tags( $contents ) {
	return $contents;
}

function wp_print_inline_script_tag( $data ) {
	return $data;
}
"""
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def sh(repo: str, command: str) -> str:
    done = subprocess.run(
        command,
        shell=True,
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env={
            **__import__("os").environ,
            "PATH": f"{Path(quilt_bin()).parent}:{__import__('os').environ['PATH']}",
        },
    )
    return ANSI.sub("", (done.stdout + done.stderr)).rstrip("\n")


def repository() -> str:
    repo = tempfile.mkdtemp()
    for step in (
        "git init -q -b main .",
        "git config user.email a@b && git config user.name a",
        "mkdir -p src/wp-includes tests && cp /dev/null tests/.keep",
    ):
        sh(repo, step)
    Path(repo, "src/wp-includes/script-loader.php").write_text(PHP)
    sh(repo, "git add -A && git commit -qm start")
    return repo


def shot(title: str, commands: list[tuple[str, str]], mode: str) -> str:
    rows: list[tuple[str, str]] = []
    for command, out in commands:
        rows.append(("soft", f"$ {command}"))
        for line in out.split("\n"):
            tone = "bad" if re.search(r"(^|\s)!\s|cannot merge|collide", line) else "text"
            wrapped = textwrap.wrap(line, 100, subsequent_indent="  ", replace_whitespace=False)
            rows.extend((tone, w) for w in wrapped or [""])
    p = Page(mode)
    p.box(0, 0, 900, 20 + len(rows) * 17, "grid", "surface", r=8, opacity=1)
    for n, (tone, line) in enumerate(rows):
        p.code(14, 24 + n * 17, line, tone, 11)
    return p.svg(30 + len(rows) * 17, title)


def main(images: Path) -> None:
    repo = repository()
    sh(
        repo,
        "git quilt run helper -- sh -c \"sed -i 's/return \\$contents;/return trim( \\$contents );/' src/wp-includes/script-loader.php\"",
    )
    sh(
        repo,
        "git quilt run widgets -- sh -c \"sed -i 's/return \\$contents;/return strip_tags( \\$contents );/' src/wp-includes/script-loader.php\"",
    )
    status = sh(repo, "git quilt status")
    sh(repo, "git quilt lock tests/")
    sh(repo, "git quilt run docs -- sh -c 'echo x > tests/note.txt'")
    locks = sh(repo, "git quilt locks")
    refused = sh(repo, "git quilt merge docs")
    units = sh(repo, "git quilt units src/wp-includes/script-loader.php")
    init = sh(repo, "git quilt init")
    for mode in INK:
        a = shot(
            "git quilt status with two branches changing one function: the overlap is marked as a collision.",
            [("git quilt status", status)],
            mode,
        )
        b = shot(
            "git quilt lock keeps every branch from merging a change to tests/; a merge that touches it is refused with the next step.",
            [("git quilt locks", locks), ("git quilt merge docs", refused)],
            mode,
        )
        (images / f"inflight-{mode}.svg").write_text(a)
        (images / f"locks-{mode}.svg").write_text(b)
        (images / f"units-{mode}.svg").write_text(
            shot(
                "git quilt units lists each function quilt finds in a PHP file, with its lines.",
                [("git quilt units src/wp-includes/script-loader.php", units)],
                mode,
            )
        )
        (images / f"init-{mode}.svg").write_text(
            shot(
                "git quilt init reports what quilt found in the repository and writes nothing.",
                [("git quilt init", init)],
                mode,
            )
        )
    print(status, locks, refused, sep="\n---\n", file=sys.stderr)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
