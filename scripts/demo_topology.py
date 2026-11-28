"""Draw the shape of a repository under a worktree per agent, and under quilt.

    uv run python scripts/demo_topology.py docs/img

A picture of the idea, not of data: with worktrees every agent has a full copy
of the code and the dependencies, and the copies meet at merge. With quilt
there is one copy, and each agent is a thin layer over it. It loops, and is
drawn complete and still where the reader has asked for reduced motion.
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from bench_charts import FONT, INK, text

W, H, CYCLE = 900, 396, 12.0
FUNCS = ("slugify", "initials", "clamp", "chunks")
MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'


def draw(mode: str) -> str:
    ink = INK[mode]
    surface = "#ffffff" if mode == "light" else "#0d1117"
    panel = "#f6f6f6" if mode == "light" else "#161b22"
    out, css = [], []

    def at(name: str, frames: str) -> None:
        css.append(
            f"@keyframes {name}{{{frames}}}.{name}{{animation:{name} {CYCLE}s ease-in-out infinite}}"
        )

    def pct(seconds: float) -> str:
        return f"{100 * seconds / CYCLE:.1f}%"

    def row(x, y, w, label, look="plain", note="", size=10) -> str:
        """One line of a file listing: a file, a function, or the dependencies."""
        label, note = escape(label), escape(note)
        fill, stroke, colour, dash = surface, ink["grid"], ink["soft"], ""
        if look == "hole":
            fill, stroke, dash = "none", ink["soft"], ' stroke-dasharray="3 2"'
        elif look == "mine":
            fill, stroke, colour = ink["work"], ink["work"], "#ffffff"
        elif look == "landed":
            fill, stroke, colour = ink["merge"], ink["merge"], "#ffffff"
        elif look == "bad":
            fill, stroke, colour = ink["bad"], ink["bad"], "#ffffff"
        elif look == "deps":
            fill, stroke = ink["setup"], "none"
        opacity = ' fill-opacity="0.3"' if look == "deps" else ""
        made = f'<rect x="{x}" y="{y}" width="{w}" height="15" rx="3" fill="{fill}" stroke="{stroke}"{dash}{opacity}/>'
        made += f'<text x="{x + 5}" y="{y + 11}" fill="{ink["text"] if look == "deps" else colour}" font-size="{size}" {MONO}>{label}</text>'
        if note:
            made += f'<text x="{x + w - 5}" y="{y + 11}" fill="{ink["text"] if look == "deps" else colour}" font-size="{size}" text-anchor="end" {MONO}>{note}</text>'
        return made

    def tree(x, y, w, mine=None, holes=False, deps="67 MB") -> None:
        """A checkout: one module with four functions, the changelog, the lockfile, the dependencies."""
        out.append(text(x, y + 9, "demo_helpers.py", ink["text"], 10))
        for i, name in enumerate(FUNCS):
            look = "mine" if name == mine else "hole" if holes else "plain"
            out.append(row(x + 6, y + 15 + i * 18, w - 6, f"def {name}()", look, size=9))
        out.append(
            row(
                x,
                y + 92,
                w,
                "CHANGES.rst +1" if mine else "CHANGES.rst",
                "mine" if mine else "plain",
                size=9,
            )
        )
        out.append(row(x, y + 110, w, "uv.lock", size=9))
        out.append(row(x, y + 128, w, ".venv/", "deps", deps, size=9))

    # ---- left: a worktree per agent
    out.append(text(0, 16, "A worktree per agent", ink["text"], 14, weight="600"))
    out.append(
        text(
            0, 34, "every agent gets a copy of every file, and of the dependencies", ink["soft"], 11
        )
    )
    for i, name in enumerate(FUNCS):
        x = i * 106
        grow = f"w{i}"
        start = 0.4 + i * 0.7
        at(grow, f"0%,{pct(start)}{{opacity:0}}{pct(start + 0.9)},100%{{opacity:1}}")
        out.append(f'<g class="{grow}">')
        out.append(f'<rect x="{x}" y="46" width="100" height="168" rx="6" fill="{panel}"/>')
        out.append(text(x + 6, 60, f"agent {i + 1}", ink["soft"], 10))
        tree(x + 6, 64, 88, mine=name)
        out.append("</g>")
        line = f"m{i}"
        at(line, f"0%,{pct(5.6 + i * 0.5)}{{opacity:0}}{pct(5.9 + i * 0.5)},100%{{opacity:1}}")
        bad = i > 0
        colour = ink["bad"] if bad else ink["merge"]
        out.append(
            f'<g class="{line}"><line x1="{x + 50}" x2="{x + 50}" y1="216" y2="240" stroke="{colour}" stroke-width="2"/>'
        )
        if bad:
            out.append(text(x + 56, 232, "× conflict", ink["bad"], 10, weight="600"))
        out.append("</g>")
    out.append(f'<rect x="0" y="242" width="418" height="134" rx="6" fill="{panel}"/>')
    out.append(text(6, 256, "the main checkout", ink["soft"], 10))
    out.append(text(8, 271, "demo_helpers.py", ink["text"], 10))
    for i, name in enumerate(FUNCS):
        out.append(row(16, 277 + i * 18, 190, f"def {name}()"))
        landed = f"lm{i}"
        at(landed, f"0%,{pct(5.9 + i * 0.5)}{{opacity:0}}{pct(6.2 + i * 0.5)},100%{{opacity:1}}")
        out.append(
            f'<g class="{landed}">' + row(16, 277 + i * 18, 190, f"def {name}()", "landed") + "</g>"
        )
    out.append(row(216, 277, 194, "CHANGES.rst"))
    clash = "clash"
    at(clash, f"0%,{pct(6.4)}{{opacity:0}}{pct(6.7)},100%{{opacity:1}}")
    out.append(
        f'<g class="{clash}">'
        + row(216, 277, 194, "CHANGES.rst", "bad", "<<<<<<< 3 times")
        + "</g>"
    )
    out.append(row(216, 295, 194, "uv.lock"))
    out.append(row(216, 313, 194, ".venv/", "deps", "214 MB"))
    out.append(text(216, 346, "5 copies of every file", ink["soft"], 11))
    out.append(text(216, 361, "5 sets of dependencies", ink["soft"], 11))

    # ---- right: quilt
    ox = 482
    out.append(text(ox, 16, "quilt", ink["text"], 14, weight="600"))
    out.append(
        text(
            ox,
            34,
            "one copy; each agent is a thin layer holding only what it changed",
            ink["soft"],
            11,
        )
    )
    for i, name in enumerate(FUNCS):
        x = ox + i * 106
        show = f"q{i}"
        at(show, f"0%,{pct(0.4)}{{opacity:0}}{pct(0.7)},100%{{opacity:1}}")
        land = f"d{i}"
        at(land, f"0%,{pct(5.6 + i * 0.3)}{{opacity:1}}{pct(6.1 + i * 0.3)},100%{{opacity:0.25}}")
        out.append(f'<g class="{show}">')
        out.append(
            f'<rect x="{x}" y="46" width="100" height="168" rx="6" fill="none" stroke="{ink["soft"]}" stroke-dasharray="3 3" opacity="0.6"/>'
        )
        out.append(text(x + 6, 60, f"agent {i + 1}", ink["soft"], 10))
        out.append(
            f'<g class="{land}">'
            + row(x + 10, 79 + i * 18, 84, f"def {name}()", "mine", size=9)
            + row(x + 6, 156, 88, "CHANGES.rst +1", "mine", size=9)
            + "</g>"
        )
        out.append(text(x + 50, 196, "the rest is the", ink["soft"], 9, "middle"))
        out.append(text(x + 50, 207, "one copy below", ink["soft"], 9, "middle"))
        out.append(
            f'<line x1="{x + 50}" x2="{x + 50}" y1="216" y2="240" stroke="{ink["soft"]}" stroke-dasharray="3 3" opacity="0.7"/>'
        )
        out.append("</g>")
    out.append(f'<rect x="{ox}" y="242" width="418" height="134" rx="6" fill="{panel}"/>')
    out.append(text(ox + 6, 256, "the main checkout", ink["soft"], 10))
    out.append(text(ox + 8, 271, "demo_helpers.py", ink["text"], 10))
    for i, name in enumerate(FUNCS):
        out.append(row(ox + 16, 277 + i * 18, 190, f"def {name}()", "hole", "hole"))
        landed = f"lq{i}"
        at(landed, f"0%,{pct(6.0 + i * 0.3)}{{opacity:0}}{pct(6.4 + i * 0.3)},100%{{opacity:1}}")
        out.append(
            f'<g class="{landed}">'
            + f'<rect x="{ox + 16}" y="{277 + i * 18}" width="190" height="15" rx="3" fill="{panel}"/>'
            + row(ox + 16, 277 + i * 18, 190, f"def {name}()", "landed", "filled")
            + "</g>"
        )
    out.append(row(ox + 216, 277, 194, "CHANGES.rst"))
    union = "union"
    at(union, f"0%,{pct(7.4)}{{opacity:0}}{pct(7.8)},100%{{opacity:1}}")
    out.append(
        f'<g class="{union}">'
        + row(ox + 216, 277, 194, "CHANGES.rst", "landed", "+4 lines")
        + "</g>"
    )
    out.append(row(ox + 216, 295, 194, "uv.lock"))
    out.append(row(ox + 216, 313, 194, ".venv/", "deps", "214 MB"))
    out.append(text(ox + 216, 346, "1 copy of every file", ink["soft"], 11))
    out.append(text(ox + 216, 361, "1 set of dependencies", ink["soft"], 11))

    css.append("@media (prefers-reduced-motion: reduce){*{animation:none!important}}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" {FONT} role="img" '
        f'aria-label="A repository with a worktree per agent, and with quilt, shown as its files and functions">'
        f"<style>{''.join(css)}</style>{''.join(out)}</svg>\n"
    )


def hole(mode: str) -> str:
    """What a hole is in the code: declared with a placeholder, filled by one agent, merged."""
    ink = INK[mode]
    panel = "#f6f6f6" if mode == "light" else "#161b22"
    out, css = [], []
    cw, gap, top = 286, 21, 44

    def code(x, y, line, colour=None, weight="400", size=11.5) -> str:
        return (
            f'<text x="{x}" y="{y}" fill="{colour or ink["text"]}" font-size="{size}" font-weight="{weight}" '
            f'xml:space="preserve" {MONO}>{escape(line)}</text>'
        )

    def card(i: int, title: str, sub: str) -> int:
        x = i * (cw + gap)
        out.append(text(x, 16, title, ink["text"], 13, weight="600"))
        out.append(text(x, 33, sub, ink["soft"], 11))
        out.append(f'<rect x="{x}" y="{top}" width="{cw}" height="150" rx="8" fill="{panel}"/>')
        out.append(code(x + 12, top + 20, "# src/flask/demo_helpers.py", ink["soft"]))
        return x

    stub = "    raise NotImplementedError"
    # 1: the plan declares the functions, each with a placeholder body
    x = card(0, "1 · The plan declares the holes", "signatures now, bodies later")
    for n, (sig, y) in enumerate((("def slugify(text):", 46), ("def initials(name):", 100))):
        out.append(code(x + 12, top + y, sig, weight="600"))
        out.append(
            f'<rect x="{x + 34}" y="{top + y + 7}" width="214" height="20" rx="4" fill="none" stroke="{ink["soft"]}" stroke-dasharray="4 3"/>'
        )
        out.append(code(x + 12, top + y + 21, stub, ink["soft"]))
        out.append(text(x + cw - 10, top + y, "hole" if n else "hole", ink["soft"], 10, "end"))
    out.append(text(x, top + 172, "✓", ink["good"], 13, weight="700"))
    out.append(
        text(x + 16, top + 172, "the module imports, and all 494 of flask's tests", ink["text"], 11)
    )
    out.append(text(x + 16, top + 187, "still pass with the holes open", ink["text"], 11))

    # 2: one agent fills one hole, in its own view
    x = card(1, "2 · Each agent fills one", "at the same time, each in its own view")
    out.append(code(x + 12, top + 46, "def slugify(text):", weight="600"))
    out.append(
        f'<rect x="{x + 34}" y="{top + 53}" width="244" height="20" rx="4" fill="{ink["work"]}"/>'
    )
    out.append(
        code(x + 12, top + 67, '    return "-".join(text.lower().split())', "#ffffff", size=10)
    )
    out.append(text(x + cw - 10, top + 46, "agent 1", ink["soft"], 10, "end"))
    out.append(code(x + 12, top + 100, "def initials(name):", weight="600"))
    out.append(
        f'<rect x="{x + 34}" y="{top + 107}" width="214" height="20" rx="4" fill="none" stroke="{ink["soft"]}" stroke-dasharray="4 3"/>'
    )
    out.append(code(x + 12, top + 121, stub, ink["soft"]))
    out.append(text(x + cw - 10, top + 100, "agent 2 sees a hole", ink["soft"], 10, "end"))
    out.append(
        text(x, top + 172, "A body is all that changes. The signature others", ink["text"], 11)
    )
    out.append(text(x, top + 187, "were written against stays as it was.", ink["text"], 11))

    # 3: the fills land; the main line gets finished code
    x = card(2, "3 · They merge as they finish", "no signature changed, so nothing to check")
    for sig, body, y in (
        ("def slugify(text):", '    return "-".join(text.lower().split())', 46),
        ("def initials(name):", '    return "".join(p[0] for p in name.split()).upper()', 100),
    ):
        out.append(code(x + 12, top + y, sig, weight="600"))
        out.append(
            f'<rect x="{x + 34}" y="{top + y + 7}" width="244" height="20" rx="4" fill="{ink["merge"]}"/>'
        )
        out.append(
            f'<text x="{x + 12}" y="{top + y + 21}" fill="#ffffff" font-size="8.6" xml:space="preserve" {MONO}>{escape(body)}</text>'
        )
    out.append(text(x, top + 172, "The main line receives the module once every", ink["text"], 11))
    out.append(text(x, top + 187, "hole is filled. It never holds a placeholder.", ink["text"], 11))
    for i in (1, 2):
        ax = i * (cw + gap) - gap / 2
        out.append(
            f'<path d="M{ax - 6} {top + 75} l8 0 m-4 -4 l4 4 l-4 4" fill="none" stroke="{ink["soft"]}" stroke-width="1.5"/>'
        )
    total = 3 * cw + 2 * gap
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {top + 198}" width="{total}" {FONT} role="img" '
        f'aria-label="A hole in the code: declared with a placeholder body, filled by one agent, and merged">'
        f"<style>{''.join(css)}</style>{''.join(out)}</svg>\n"
    )


def merging(mode: str) -> str:
    """What merges at once, and what is checked first. Taken from the signature scenario."""
    ink = INK[mode]
    panel = "#f6f6f6" if mode == "light" else "#161b22"
    out = []

    def box(x, y, w, h, title, lines, colour=None, dashed=False) -> None:
        stroke = f'stroke="{colour or ink["grid"]}"' + (' stroke-dasharray="4 3"' if dashed else "")
        out.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="7" fill="{panel}" {stroke}/>'
        )
        out.append(text(x + 10, y + 17, title, ink["soft"], 10))
        for i, (line, tint, weight) in enumerate(lines):
            out.append(
                f'<text x="{x + 10}" y="{y + 36 + i * 16}" fill="{tint or ink["text"]}" font-size="11" '
                f'font-weight="{weight}" xml:space="preserve" {MONO}>{escape(line)}</text>'
            )

    def arrow(x1, y, x2, label="", colour=None) -> None:
        tint = colour or ink["soft"]
        out.append(
            f'<path d="M{x1} {y} L{x2 - 5} {y} m-5 -4 l5 4 l-5 4" fill="none" stroke="{tint}" stroke-width="1.5"/>'
        )
        if label:
            out.append(text((x1 + x2) / 2, y - 7, label, tint, 10, "middle", "600"))

    # a branch that changes a body
    out.append(text(0, 15, "A branch that changes a body", ink["text"], 13, weight="600"))
    box(
        0,
        26,
        300,
        62,
        "branch slug-strip",
        [
            ("def slugify(text):", None, "600"),
            ('    return "-".join(text.strip()…)', ink["work"], "400"),
        ],
    )
    arrow(308, 57, 590, "merges at once", ink["merge"])
    box(
        598,
        26,
        300,
        62,
        "main line",
        [
            ("def slugify(text):", None, "600"),
            ('    return "-".join(text.strip()…)', ink["merge"], "400"),
        ],
    )
    out.append(text(308, 80, "no other branch can depend on a body", ink["soft"], 10))

    # a branch that changes a signature
    y = 122
    out.append(text(0, y + 15, "A branch that changes a signature", ink["text"], 13, weight="600"))
    box(
        0,
        y + 26,
        300,
        46,
        "branch clamp-kwonly",
        [("def clamp(value, *, low, high):", ink["setup"], "600")],
    )
    arrow(308, y + 49, 440, "tests run", ink["setup"])
    box(448, y + 26, 142, 46, "the merged result", [("503 passed", ink["good"], "600")])
    arrow(598, y + 49, 640)
    box(
        648,
        y + 26,
        250,
        46,
        "main line",
        [("def clamp(value, *, low, high):", ink["merge"], "600")],
    )
    box(
        0,
        y + 84,
        300,
        46,
        "branch clamp-test, written before the change",
        [("assert clamp(9, 0, 5) == 5", ink["bad"], "400")],
        dashed=True,
    )
    arrow(308, y + 107, 440, "sent back", ink["bad"])
    box(
        448,
        y + 84,
        450,
        46,
        "its agent is run again, with a note that clamp's signature changed",
        [("assert clamp(9, low=0, high=5) == 5", ink["merge"], "400")],
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {y + 134}" width="900" {FONT} role="img" '
        f'aria-label="A branch that changes a body merges at once. A branch that changes a signature has the tests run first, '
        f'and a branch written against the old signature is sent back">'
        f"<style></style>{''.join(out)}</svg>\n"
    )


if __name__ == "__main__":
    for mode in INK:
        for name, drawn in (
            ("topology", draw(mode)),
            ("hole", hole(mode)),
            ("merging", merging(mode)),
        ):
            (Path(sys.argv[1]) / f"{name}-{mode}.svg").write_text(drawn)
