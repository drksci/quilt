"""Draw the shape of a repository under a worktree per agent, and under quilt.

    uv run python scripts/demo_topology.py docs/img

A picture of the idea, not of data: with worktrees every agent has a full copy
of the code and the dependencies, and the copies meet at merge. With quilt
there is one copy, and each agent is a thin layer over it. It loops, and is
drawn complete and still where the reader has asked for reduced motion.
"""

from __future__ import annotations

import sys
from pathlib import Path

from bench_charts import FONT, INK, text

W, H, CYCLE = 880, 318, 11.0


def box(x, y, w, h, fill, stroke="none", extra="") -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{fill}" stroke="{stroke}" {extra}/>'


def draw(mode: str) -> str:
    ink = INK[mode]
    surface = "#ffffff" if mode == "light" else "#0d1117"
    soft_fill = "#f3f3f3" if mode == "light" else "#1b1f26"
    out, css = [], []

    def at(name: str, frames: str) -> None:
        css.append(
            f"@keyframes {name}{{{frames}}}.{name}{{animation:{name} {CYCLE}s ease-in-out infinite}}"
        )

    def pct(seconds: float) -> str:
        return f"{100 * seconds / CYCLE:.1f}%"

    def base(ox: int) -> None:
        out.append(box(ox, 214, 400, 66, soft_fill, ink["grid"]))
        out.append(box(ox + 10, 224, 180, 46, surface, ink["grid"]))
        out.append(text(ox + 20, 252, "code", ink["text"], 12))
        out.append(box(ox + 200, 224, 190, 46, ink["setup"], "none", 'opacity="0.28"'))
        out.append(text(ox + 210, 252, "dependencies", ink["text"], 12))
        out.append(text(ox, 300, "the repository", ink["soft"], 11))

    # ---- left: a worktree per agent
    out.append(text(0, 16, "A worktree per agent", ink["text"], 14, weight="600"))
    base(0)
    for i in range(4):
        x = i * 102
        grow = f"w{i}"
        start = 0.4 + i * 0.8
        at(
            grow,
            f"0%,{pct(start)}{{transform:scaleY(0)}}{pct(start + 1.4)},100%{{transform:scaleY(1)}}",
        )
        out.append(text(x, 46, f"agent {i + 1}", ink["soft"], 11))
        out.append(f'<g class="{grow} up">')
        out.append(box(x, 54, 94, 112, soft_fill, ink["grid"]))
        out.append(box(x + 8, 62, 78, 44, surface, ink["grid"]))
        out.append(text(x + 16, 88, "code", ink["text"], 11))
        out.append(box(x + 8, 112, 78, 46, ink["setup"], "none", 'opacity="0.28"'))
        out.append(text(x + 16, 139, "dependencies", ink["text"], 10))
        out.append("</g>")
        # the way back to the repository
        line = f"m{i}"
        at(line, f"0%,{pct(5.2 + i * 0.5)}{{opacity:0}}{pct(5.5 + i * 0.5)},100%{{opacity:1}}")
        bad = i > 0
        out.append(
            f'<g class="{line}"><line x1="{x + 47}" x2="{x + 47}" y1="168" y2="212" stroke="{ink["bad"] if bad else ink["merge"]}" stroke-width="2"/>'
        )
        if bad:
            out.append(text(x + 54, 195, "× conflict", ink["bad"], 11, weight="600"))
        out.append("</g>")
    out.append(
        text(400, 300, "5 copies of the code · 5 of the dependencies", ink["soft"], 11, "end")
    )

    # ---- right: quilt
    ox = 480
    out.append(text(ox, 16, "quilt", ink["text"], 14, weight="600"))
    base(ox)
    for i in range(4):
        x = ox + i * 102
        show = f"q{i}"
        at(show, f"0%,{pct(0.4)}{{opacity:0}}{pct(0.7)},100%{{opacity:1}}")
        land = f"d{i}"
        at(
            land,
            f"0%,{pct(5.2 + i * 0.3)}{{transform:translateY(0);opacity:1}}{pct(6.0 + i * 0.3)},100%{{transform:translateY(96px);opacity:0}}",
        )
        out.append(text(x, 46, f"agent {i + 1}", ink["soft"], 11))
        out.append(f'<g class="{show}">')
        # what the agent sees: the one repository, through its own thin layer
        out.append(
            f'<rect x="{x}" y="70" width="94" height="96" rx="5" fill="none" stroke="{ink["soft"]}" stroke-dasharray="3 3" opacity="0.7"/>'
        )
        out.append(text(x + 47, 124, "sees the", ink["soft"], 10, "middle"))
        out.append(text(x + 47, 138, "repository", ink["soft"], 10, "middle"))
        out.append(
            f'<line x1="{x + 47}" x2="{x + 47}" y1="168" y2="212" stroke="{ink["soft"]}" stroke-dasharray="3 3" opacity="0.7"/>'
        )
        out.append(
            f'<g class="{land}">'
            + box(x, 54, 94, 14, ink["work"])
            + text(x + 47, 65, "its changes", "#ffffff", 10, "middle")
            + "</g>"
        )
        out.append("</g>")
    done = "ok"
    at(done, f"0%,{pct(6.9)}{{opacity:0}}{pct(7.3)},100%{{opacity:1}}")
    out.append(
        f'<g class="{done}">'
        + box(ox + 10, 224, 180, 46, ink["merge"])
        + text(ox + 20, 252, "code, with all four changes", "#ffffff", 12)
        + "</g>"
    )
    out.append(text(ox + 400, 300, "1 copy of each · 4 thin layers", ink["soft"], 11, "end"))

    css.append(
        ".up{transform-box:fill-box;transform-origin:center bottom}"
        "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" {FONT} role="img" '
        f'aria-label="The shape of a repository with a worktree per agent, and with quilt">'
        f"<style>{''.join(css)}</style>{''.join(out)}</svg>\n"
    )


if __name__ == "__main__":
    for mode in INK:
        (Path(sys.argv[1]) / f"topology-{mode}.svg").write_text(draw(mode))
