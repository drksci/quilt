"""Draw a terminal recording as an animated SVG.

    uv run python scripts/demo_cast.py cast.json out.svg

The cast is a list of screens. Each has the command that was typed, the lines
it printed, and how long to hold the result. The commands and their output are
recorded from a real session by `scripts/demo`; nothing here invents text.
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

W, PAD, LINE, SIZE = 860, 18, 19, 13
INK = {
    "bg": "#0d1117",
    "bar": "#161b22",
    "text": "#c9d1d9",
    "dim": "#8b949e",
    "prompt": "#3fb950",
    "good": "#3fb950",
    "bad": "#f85149",
    "mark": "#58a6ff",
}


def colour(line: str) -> str:
    if line.lstrip().startswith(("!", "x ")) or "FAIL" in line or "refused" in line:
        return INK["bad"]
    if "Merged" in line or "succeeded" in line or "passed" in line:
        return INK["good"]
    if line.lstrip().startswith(("~", "├", "└", "│")):
        return INK["text"]
    return INK["dim"]


def draw(screens: list[dict]) -> str:
    rows = max(len(s["out"]) for s in screens) + 2
    height = PAD * 2 + 30 + rows * LINE
    total = sum(s["type"] + s["run"] + s["hold"] for s in screens)
    out, styles, at = [], [], 0.0
    for n, screen in enumerate(screens):
        a, typed, shown = at, at + screen["type"], at + screen["type"] + screen["run"]
        end = shown + screen["hold"]

        def pct(t: float) -> str:
            return f"{100 * t / total:.2f}%"

        styles.append(
            f"@keyframes s{n}{{0%,{pct(a)}{{opacity:0}}{pct(a + 0.01)},{pct(end - 0.3)}{{opacity:1}}"
            f"{pct(end)},100%{{opacity:0}}}}#s{n}{{animation:s{n} {total:.1f}s linear infinite}}"
        )
        chars = len(screen["cmd"])
        styles.append(
            f"@keyframes t{n}{{0%,{pct(a)}{{width:0}}{pct(typed)},100%{{width:{chars * 7.9 + 4:.0f}px}}}}"
            f"#t{n} rect{{animation:t{n} {total:.1f}s steps({max(chars, 1)}) infinite}}"
        )
        y = PAD + 30 + LINE
        body = [
            f'<text x="{PAD}" y="{y}" fill="{INK["prompt"]}">$</text>',
            f'<clipPath id="t{n}"><rect x="{PAD + 14}" y="{y - 14}" height="{LINE}" width="0"/></clipPath>',
            f'<text x="{PAD + 16}" y="{y}" fill="{INK["text"]}" clip-path="url(#t{n})">{escape(screen["cmd"])}</text>',
        ]
        lines = screen["out"]
        for i, line in enumerate(lines):
            when = (
                typed + screen["run"] * (i + 1) / (len(lines) + 1)
                if screen.get("stream")
                else shown
            )
            styles.append(
                f"@keyframes l{n}_{i}{{0%,{pct(when)}{{opacity:0}}{pct(when + 0.02)},100%{{opacity:1}}}}"
                f"#l{n}_{i}{{animation:l{n}_{i} {total:.1f}s linear infinite}}"
            )
            body.append(
                f'<text id="l{n}_{i}" x="{PAD}" y="{y + (i + 1) * LINE}" fill="{colour(line)}" '
                f'xml:space="preserve">{escape(line)}</text>'
            )
        out.append(f'<g id="s{n}">{"".join(body)}</g>')
        at = end
    dots = "".join(
        f'<circle cx="{PAD + 6 + i * 18}" cy="19" r="5.5" fill="{c}"/>'
        for i, c in enumerate(("#ff5f56", "#ffbd2e", "#27c93f"))
    )
    styles.append(
        "@media (prefers-reduced-motion: reduce){*{animation:none!important}g[id^=s]:not(#s0){display:none}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" role="img" '
        f'aria-label="Terminal recording of quilt running a plan with four agents" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="{SIZE}">'
        f"<style>{''.join(styles)}</style>"
        f'<rect width="{W}" height="{height}" rx="10" fill="{INK["bg"]}"/>'
        f'<rect width="{W}" height="38" rx="10" fill="{INK["bar"]}"/><rect y="28" width="{W}" height="10" fill="{INK["bar"]}"/>'
        f'{dots}<text x="{W / 2}" y="24" fill="{INK["dim"]}" text-anchor="middle" font-size="12">flask — git quilt</text>'
        f"{''.join(out)}</svg>\n"
    )


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(draw(json.loads(Path(sys.argv[1]).read_text())))
