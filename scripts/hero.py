"""Draw the animated picture at the top of the README, from one recorded run.

One console screen tells the story in order: the request and the parts it was split into, a
picture of a view each over the one repository, a picture of the change laid out as patches
and each merging when done, a fast replay of the same request run both ways, and last the
figures side by side. Every name and figure is read from the run's log.

    python hero.py ../docs/img     writes hero-{light,dark}.svg and hero-tall-{light,dark}.svg
"""

from __future__ import annotations

import json
import sys
import textwrap
from contextlib import contextmanager
from html import escape
from pathlib import Path

from bench_charts import FONT, INK, text

MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'
RUN = "httpx-proxy"
LOOP = 36.0  # seconds for one pass
FADE = 35.5  # everything fades here, then the story starts again

# When each scene starts, in seconds, and its name in the bar at the bottom.
ASK, VIEW, LAY, MERGE, REPLAY, FIGURES = 0.4, 4.0, 9.0, 14.0, 19.5, 26.0
SCENES = [
    (ASK, "request"),
    (VIEW, "a view each"),
    (LAY, "patches"),
    (MERGE, "merge"),
    (REPLAY, "replay"),
    (FIGURES, "figures"),
]
PHASES = {"orchestrate": "model", "workspace": "setup", "fill": "work", "merge": "merge"}
KEY = [("model", "plan"), ("setup", "install"), ("work", "work"), ("merge", "merge")]


def facts(data: dict) -> dict:
    """What the picture shows, each item taken from the run's log."""
    run = next(s for s in data["scenarios"] if s["key"] == RUN)
    request = run["request"].replace("`", "")
    for cut in ("simple ", " for the common single-proxy case", " today"):
        request = request.replace(cut, "")
    blocks: dict[str, list[dict]] = {}
    for n, agent in enumerate(run["agents"], 1):
        branch = agent["branch"]
        named = [f.split("::") for f in run["changes"].get(branch, {}).get("functions", [])]
        pieces = [(path, name.split(".")[-1], True) for path, name in named]
        coded = {path for path, _, _ in pieces}
        pieces += [(p, Path(p).name, False) for p in run["touches"][branch] if p not in coded]
        for path, name, code in pieces:
            file = Path(path).name if code else "docs and changelog"
            blocks.setdefault(file, []).append(
                {
                    "name": name,
                    "agent": n,
                    # The outline marked this piece as a patch if its agent was told to
                    # remove the marker.
                    "patch": code and "quilt:patch" in agent.get("told", "") and len(named) == 1,
                }
            )
    order = [s["who"] for s in run["quilt"]["steps"] if s["phase"] == "merge"]
    branches = [a["branch"] for a in run["agents"]]
    installs = [s["seconds"] for s in run["worktree"]["steps"] if s["phase"] == "workspace"]
    judged = (run["quilt"]["judged"], run["worktree"]["judged"])
    return {
        "request": request,
        "repository": run["repository"],
        "blocks": blocks,
        "agents": len(branches),
        "merged": {
            branches.index(b) + 1: i for i, b in enumerate(b for b in order if b in branches)
        },
        "disk": (run["quilt"]["disk_mb"], run["worktree"]["disk_mb"]),
        "installs": installs if len(installs) == len(branches) else [],
        "accepted": run["quilt"]["merges_refused"] == 0 and run["worktree"]["merges_refused"] == 0,
        "tests": judged[0]["passed"] if judged[0]["passed"] == judged[1]["passed"] else None,
        "total": judged[0]["total"],
        "checked": any(s["phase"] == "check" and s["ok"] for s in run["quilt"]["steps"]),
        "told": [" ".join(a["told"].replace("`", "").split()) for a in run["agents"]],
        "files": [len(run["touches"].get(b, [])) for b in branches],
        "branches": branches,
        "arms": {"git worktree": run["worktree"], "quilt": run["quilt"]},
    }


class Reel:
    """The marks of the picture, each with the moment it appears and, for some, goes."""

    def __init__(self, mode: str) -> None:
        self.ink, self.out, self.frames, self.css = INK[mode], [], {}, []

    def at(self, start: float, body: str, until: float | None = None) -> None:
        """Show `body` from `start`. With `until` it goes again; otherwise it stays to the end."""
        key = (round(start, 2), None if until is None else round(until, 2))
        name = self.frames.setdefault(key, f"k{len(self.frames)}")
        kind = "tr" if until is not None else "fin"
        self.out.append(f'<g class="{name} {kind}">{body}</g>')

    def always(self, body: str) -> None:
        self.out.append(body)

    @contextmanager
    def scene(self, start: float, until: float | None = None):
        """Everything drawn inside shares the screen from `start` to `until`."""
        outer, self.out = self.out, []
        yield
        inner, self.out = "".join(self.out), outer
        self.at(start, inner, until)

    def sweep(self, start: float, seconds: float, cover: str) -> None:
        """Uncover what is under `cover` from left to right, as a replay."""
        name = f"s{len(self.css)}"
        a, b = 100 * start / LOOP, 100 * (start + seconds) / LOOP
        self.css.append(
            f"@keyframes {name}{{0%,{a:.2f}%{{transform:scaleX(1)}}{b:.2f}%,100%"
            f"{{transform:scaleX(0)}}}}.{name}{{transform-box:fill-box;transform-origin:right;"
            f"animation:{name} {LOOP}s linear infinite}}"
        )
        self.out.append(f'<g class="{name}">{cover}</g>')

    def style(self) -> str:
        """The motion. Without it the picture is its last frame, with what passes left out."""
        frames, moving = [], []
        for (start, until), name in self.frames.items():
            a = 100 * start / LOOP
            b = 100 * (FADE if until is None else until) / LOOP
            frames.append(
                f"@keyframes {name}{{0%,{a:.2f}%{{opacity:0}}{a + 1.6:.2f}%,{b:.2f}%{{opacity:1}}"
                f"{min(b + 1.6, 100):.2f}%,100%{{opacity:0}}}}"
            )
            moving.append(f".{name}{{opacity:0;animation:{name} {LOOP}s linear infinite}}")
        still = ".fin{opacity:1}.tr{opacity:0}"
        wanted = "@media (prefers-reduced-motion:no-preference)"
        sweeps = "".join(self.css)
        return f"<style>{still}{''.join(frames)}{wanted}{{{''.join(moving)}{sweeps}}}</style>"

    def svg(self, w: int, h: int, label: str) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" {FONT} '
            f'role="img" aria-label="{escape(label)}">{self.style()}{"".join(self.out)}</svg>\n'
        )


def box(x, y, w, h, stroke, fill="none", r=5, dash="", opacity=1.0, width=1.0) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{fill}" '
        f'fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{width}"{d}/>'
    )


def code(x, y, body, ink, size=10.5, weight="400", anchor="start") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{ink}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" {MONO}>{escape(body)}</text>'
    )


def badge(x, y, n, fill, ink) -> str:
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7.5" fill="{fill}"/>' + text(
        x, y + 3.6, n, ink, 10, "middle", "700"
    )


def layout(f: dict, x0: float, y0: float, room: float, tall: bool) -> tuple[list[dict], float]:
    """Where each block's label and tiles go. Returns the tiles and the bottom of the last one."""
    tiles, gap, h = [], 6, 30
    code_blocks = [(k, v) for k, v in f["blocks"].items() if k != "docs and changelog"]
    other = [(k, v) for k, v in f["blocks"].items() if k == "docs and changelog"]

    def place(name, pieces, x, y, cols, w):
        for i, piece in enumerate(pieces):
            tiles.append(
                {
                    **piece,
                    "x": x + (i % cols) * (w + gap),
                    "y": y + 14 + (i // cols) * (h + gap),
                    "w": w,
                    "h": h,
                    "block": name if i == 0 else None,
                    "bx": x,
                    "by": y + 6,
                }
            )
        return y + 14 + ((len(pieces) - 1) // cols + 1) * (h + gap)

    if tall:
        y = y0
        for name, pieces in code_blocks + other:
            long = max(len(p["name"]) for p in pieces) > 13
            cols = 2 if long else 3
            y = place(name, pieces, x0, y, cols, (room - (cols - 1) * gap) / cols) + 8
        return tiles, y - 8
    # Wide: the code blocks side by side, a block of many small pieces three across.
    widths = [3 * 72 + 2 * gap if len(p) > 4 else 140 for _, p in code_blocks]
    spare = (room - sum(widths)) / max(len(widths) - 1, 1)
    x, bottom = x0, y0
    for (name, pieces), w in zip(code_blocks, widths, strict=True):
        many = len(pieces) > 4
        bottom = max(bottom, place(name, pieces, x, y0, 3 if many else 1, 72 if many else 140))
        x += w + spare
    for name, pieces in other:
        cols = len(pieces)
        bottom = place(name, pieces, x0, bottom + 6, cols, (room - (cols - 1) * 8) / cols)
    return tiles, bottom


def cloth(reel: Reel, f: dict, tiles: list[dict]) -> None:
    """The pieces of the change, and what happens to each."""
    ink = reel.ink
    for i, t in enumerate(tiles):
        x, y, w, h, k = t["x"], t["y"], t["w"], t["h"], t["agent"]
        lay = LAY + 0.5 + 0.05 * i
        given = LAY + 2.2 + (k - 1) * 0.5
        done = MERGE + 1.6 + f["merged"].get(k, k - 1) * 0.7
        if t["block"]:
            reel.at(lay, code(t["bx"], t["by"], t["block"], ink["soft"], 10))
        small = w < 100
        name = code(x + (6 if small else 8), y + 19, t["name"], ink["text"], 10 if small else 10.5)
        reel.at(lay, box(x, y, w, h, ink["soft"], ink["surface"], dash="3 3") + name)
        if t["patch"]:  # the stitch: this piece is marked in the source until it is filled
            reel.at(
                lay + 0.3,
                box(x - 3, y - 3, w + 6, h + 6, ink["stitch"], r=7, dash="2 3", width=1.5),
                done,
            )
        mark = (x + w - 13, y + h / 2)
        under = box(x - 0.5, y - 0.5, w + 1, h + 1, ink["surface"], ink["surface"])
        # Each state covers the one before, so a tile is one colour at a time.
        for when, tone, tint, until in (
            (given, "quilt", 0.1, None),
            (MERGE + 0.3, "thread", 0.2, done),
            (done, "merge", 0.16, None),
        ):
            body = under + box(x, y, w, h, ink[tone], ink[tone], opacity=tint) + name
            reel.at(when, body + badge(*mark, k, ink[tone], ink["surface"]), until)


def heading(reel: Reel, x, y, small: str, words: str) -> None:
    ink = reel.ink
    reel.always(
        text(x, y, small, ink["soft"], 11) + text(x, y + 20, words, ink["text"], 15, weight="600")
    )


def ask(reel: Reel, f: dict, x, y, w) -> None:
    """Scene 1: the console splits the request into parts, one for each agent."""
    ink, chars = reel.ink, int((w - 86) / 6.4)
    heading(reel, x, y, "Console", f"One request, {f['agents']} agents")
    for n, told in enumerate(f["told"], 1):
        cy = y + 44 + (n - 1) * 30
        row = box(x, cy, w, 24, ink["grid"], ink["surface"], r=12)
        row += badge(x + 14, cy + 12, n, ink["quilt"], ink["surface"])
        row += text(x + 28, cy + 16, f"Agent {n}", ink["text"], 11, weight="600")
        row += code(
            x + 80, cy + 16, textwrap.shorten(told, chars, placeholder="…"), ink["soft"], 10
        )
        reel.at(ASK + 0.6 + 0.5 * n, row)


def views(reel: Reel, f: dict, x, y, w, cols) -> float:
    """Scene 2: a thin layer for each agent over the one repository."""
    ink, n = reel.ink, f["agents"]
    heading(reel, x, y, "How it works · 1 of 3", "A view each, over the one repository")
    rows = (n - 1) // cols + 1
    cw = (w - (cols - 1) * 8) / cols
    for i in range(n):
        vx, vy = x + (i % cols) * (cw + 8), y + 40 + (i // cols) * 44
        body = box(vx, vy, cw, 38, ink["quilt"], ink["quilt"], r=6, opacity=0.1)
        body += badge(vx + 14, vy + 19, i + 1, ink["quilt"], ink["surface"])
        body += text(vx + 28, vy + 16, f"Agent {i + 1}", ink["text"], 11, weight="600")
        files = f["files"][i]
        body += text(
            vx + 28, vy + 30, f"its own {files} file{'s' if files != 1 else ''}", ink["soft"], 10
        )
        reel.at(VIEW + 1.4 + 0.35 * i, body)
    by = y + 40 + rows * 44 + 2
    base = box(x, by, w, 46, ink["soft"], ink["surface"], r=6)
    base += text(
        x + w / 2, by + 20, f"one repository · {f['repository']}", ink["text"], 12, "middle", "600"
    )
    base += text(
        x + w / 2,
        by + 36,
        "checked out once, dependencies installed once",
        ink["soft"],
        10,
        "middle",
    )
    reel.at(VIEW + 0.6, base)
    ours, theirs = f["disk"]
    line = text(x, by + 70, f"{ours} MB added for {n} agents.", ink["quilt"], 13, weight="700")
    line += text(
        x, by + 88, f"A git worktree each added {theirs} MB: {n} full copies.", ink["soft"], 11
    )
    reel.at(VIEW + 3.2, line)
    return by + 92


def rule(reel: Reel, x, y) -> None:
    """Scene 4, under the cloth: the two cases of the merge rule."""
    ink = reel.ink
    for i, (tone, words) in enumerate(
        (
            ("merge", "A body filled in merges at once."),
            ("stitch", "A changed signature runs the checks first."),
        )
    ):
        dot = f'<circle cx="{x + 5}" cy="{y + 18 * i - 4}" r="4" fill="{ink[tone]}"/>'
        reel.at(MERGE + 2.2 + 0.8 * i, dot + text(x + 16, y + 18 * i, words, ink["text"], 11))


def gantt(reel: Reel, f: dict, name: str, x, y, w, longest: float) -> float:
    """One tool's run as bars over time, on the scale both tools share."""
    ink, arm = reel.ink, f["arms"][name]
    rows = ["plan"] + f["branches"]
    left, top = 54, 20
    scale = (w - left - 44) / longest
    out = [text(x, y + 10, name, ink["text"], 12, weight="600")]
    for i in range(len(rows)):
        ry = y + top + i * 16
        out.append(text(x, ry + 10, "plan" if i == 0 else f"Agent {i}", ink["soft"], 10))
        out.append(box(x + left, ry + 2, w - left - 44, 10, "none", ink["grid"], r=2, opacity=0.5))
    for s in arm["steps"]:
        tone = PHASES.get(s["phase"])
        if tone is None:
            continue
        i = rows.index(s["who"]) if s["who"] in rows else 0
        bx = x + left + s["start"] * scale
        out.append(
            box(bx, y + top + i * 16 + 2, max(s["seconds"] * scale, 2), 10, "none", ink[tone], r=2)
        )
    bottom = y + top + len(rows) * 16
    reel.always("".join(out))
    cover = box(x + left - 1, y + top, w - left - 43, len(rows) * 16, "none", ink["panel"], r=0)
    reel.sweep(REPLAY + 0.8, 3.6, cover)
    end = x + left + arm["wall_seconds"] * scale + 6
    reel.at(
        REPLAY + 4.4,
        text(end, y + top + 12, f"{arm['wall_seconds']:.0f} s", ink["text"], 11, weight="700"),
    )
    return bottom


def replay(reel: Reel, f: dict, x, y, w, cols) -> None:
    """Scene 5: the same request run both ways, played fast."""
    ink = reel.ink
    heading(reel, x, y, "Replay", "The same request, both ways")
    longest = max(a["wall_seconds"] for a in f["arms"].values())
    cw = (w - (cols - 1) * 28) / cols
    bottom = y
    for i, name in enumerate(f["arms"]):
        gx = x + (i % cols) * (cw + 28)
        gy = y + 42 + (i // cols) * (40 + 16 * (f["agents"] + 1))
        bottom = max(bottom, gantt(reel, f, name, gx, gy, cw, longest))
    kx = x
    for tone, words in KEY:
        reel.always(
            box(kx, bottom + 12, 10, 10, "none", ink[tone], r=2)
            + text(kx + 15, bottom + 21, words, ink["soft"], 10)
        )
        kx += 26 + 6.2 * len(words)


def rows(f: dict) -> list[tuple[str, str, str]]:
    """The figures the log holds for both tools, in the order a reader asks for them."""
    w, q = f["arms"]["git worktree"], f["arms"]["quilt"]
    n = len(f["installs"])
    out = [
        (
            "Withheld tests passing",
            *(f"{a['judged']['passed']} of {a['judged']['total']}" for a in (w, q)),
        ),
        ("Merges refused", str(w["merges_refused"]), str(q["merges_refused"])),
    ]
    if n:
        out.append(("Dependencies installed", f"{n} times", "never"))
    out.append(("Disk added", f"{w['disk_mb']} MB", f"{q['disk_mb']} MB"))
    out.append(("Wall time", f"{w['wall_seconds']:.0f} s", f"{q['wall_seconds']:.0f} s"))
    if w.get("cost_usd") and q.get("cost_usd"):
        out.append(("Model cost", f"${w['cost_usd']:.2f}", f"${q['cost_usd']:.2f}"))
    return out


def figures(reel: Reel, f: dict, x, y, w) -> float:
    """Scene 6, and the picture when nothing moves: the figures side by side."""
    ink = reel.ink
    heading(reel, x, y, f"{f['repository']} · {f['agents']} agents", "Side by side")
    c1, c2 = x + w * 0.62, x + w * 0.86
    top = y + 46
    reel.always(
        text(c1, top, "git worktree", ink["soft"], 11, "middle", "600")
        + text(c2, top, "quilt", ink["quilt"], 11, "middle", "700")
    )
    for i, (what, theirs, ours) in enumerate(rows(f)):
        ry = top + 12 + i * 28
        line = f'<line x1="{x}" x2="{x + w}" y1="{ry}" y2="{ry}" stroke="{ink["grid"]}"/>'
        line += text(x, ry + 19, what, ink["text"], 12)
        line += text(c1, ry + 19, theirs, ink["text"], 13, "middle", "600")
        line += text(c2, ry + 19, ours, ink["text"], 13, "middle", "700")
        reel.at(FIGURES + 0.5 + 0.35 * i, line)
    return top + 12 + len(rows(f)) * 28


def label(f: dict) -> str:
    n = f["agents"]
    said = "; ".join(
        f"{what.lower()}: {a} with a git worktree each, {b} with quilt" for what, a, b in rows(f)
    )
    return (
        f"One request to {f['repository']}, given to {n} agents. Each agent works in a view of "
        "its own over the one repository. quilt lays the change out as patches, each agent fills "
        f"its own, and each merges when done. The same request run both ways: {said}."
    )


def hero(data: dict, mode: str, w: int = 900) -> str:
    """The whole story on one console screen, `w` wide."""
    f, reel = facts(data), Reel(mode)
    ink, wide = reel.ink, w >= 600
    pad = 22 if wide else 14
    x, room = pad, w - 2 * pad
    ask_lines = textwrap.wrap(f["request"], int((room - 16) / 6.9))[:2]
    y = 44 + 17 * len(ask_lines) + 18  # where a scene starts
    tiles, cloth_bottom = layout(f, x, y + 44, room, tall=not wide)
    high = max(
        cloth_bottom + 48 - y,
        (250 if wide else 300),
        46 + 12 + len(rows(f)) * 28 + 8,
        (42 + 20 + 16 * (f["agents"] + 1) + 34) * (1 if wide else 2) + (0 if wide else 20),
    )
    h = int(y + high + 40)
    # The console: a title bar, the request, and a bar that names the scene.
    frame = box(0.5, 0.5, w - 1, h - 1, ink["grid"], ink["panel"], r=10)
    frame += f'<line x1="0" x2="{w}" y1="30" y2="30" stroke="{ink["grid"]}"/>'
    frame += "".join(
        f'<circle cx="{16 + 14 * i}" cy="15" r="4" fill="{ink["grid"]}"/>' for i in range(3)
    )
    frame += text(w / 2, 19, f"quilt · {f['repository']}", ink["soft"], 11, "middle")
    frame += code(x, 52, ">", ink["quilt"], 12, "700")
    frame += "".join(
        code(x + 16, 52 + 17 * i, line, ink["text"], 11.5) for i, line in enumerate(ask_lines)
    )
    frame += f'<line x1="0" x2="{w}" y1="{h - 28}" y2="{h - 28}" stroke="{ink["grid"]}"/>'
    reel.always(frame)
    step = (room + 8) / len(SCENES)
    for i, (start, name) in enumerate(SCENES):
        sx = x + i * step
        words = name if wide else str(i + 1)
        reel.always(text(sx + (step - 8) / 2, h - 10, words, ink["soft"], 10, "middle"))
        until = SCENES[i + 1][0] if i + 1 < len(SCENES) else None
        on = box(sx, h - 23, step - 8, 18, ink["quilt"], ink["quilt"], r=9, opacity=0.12)
        reel.at(
            start,
            on + text(sx + (step - 8) / 2, h - 10, words, ink["quilt"], 10, "middle", "700"),
            until,
        )
    with reel.scene(ASK, VIEW):
        ask(reel, f, x, y + 6, room)
    with reel.scene(VIEW, LAY):
        views(reel, f, x, y + 6, room, 4 if wide else 2)
    with reel.scene(LAY, REPLAY):
        reel.at(
            LAY,
            text(x, y + 6, "How it works · 2 of 3", ink["soft"], 11)
            + text(
                x, y + 26, "The change is laid out first, as patches", ink["text"], 15, weight="600"
            ),
            MERGE,
        )
        reel.at(
            MERGE,
            text(x, y + 6, "How it works · 3 of 3", ink["soft"], 11)
            + text(
                x, y + 26, "Each piece merges as soon as it is done", ink["text"], 15, weight="600"
            ),
        )
        if any(t["patch"] for t in tiles):
            note = "┄ a stand-in with its final signature, so its callers already run"
            lines = [note] if wide else textwrap.wrap(note, 46)
            marks = "".join(
                code(x, cloth_bottom + 22 + 14 * i, line, ink["stitch"], 10)
                for i, line in enumerate(lines)
            )
            reel.at(LAY + 1.2, marks, MERGE)
        cloth(reel, f, tiles)
        rule(reel, x, cloth_bottom + 22)
    with reel.scene(REPLAY, FIGURES):
        replay(reel, f, x, y + 6, room, 2 if wide else 1)
    with reel.scene(FIGURES):
        figures(reel, f, x, y + 6, room)
    return reel.svg(w, h, label(f))


if __name__ == "__main__":
    images = Path(sys.argv[1])
    data = json.loads((images.parent / "pages" / "results-real.json").read_text())
    for mode in INK:
        (images / f"hero-{mode}.svg").write_text(hero(data, mode))
        (images / f"hero-tall-{mode}.svg").write_text(hero(data, mode, 360))
