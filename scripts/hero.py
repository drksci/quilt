"""Draw the animated picture at the top of the README, from one recorded run.

It tells one story in order: a request, the change laid out piece by piece in the one
repository, each agent given its own pieces, all of them working at once, each piece merged
when done, and last what a worktree per agent does with the same request. Every name and
figure is read from the run's log. Nothing is drawn that the log does not hold, and nothing
is said about speed.

    python hero.py ../docs/img     writes hero-{light,dark}.svg and hero-tall-{light,dark}.svg
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

from bench_charts import FONT, INK, text

MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'
RUN = "httpx-proxy"
LOOP = 21.0  # seconds for one pass
FADE = 20.5  # everything fades here, then the story starts again

# When each beat starts, in seconds.
REQUEST, LAY, ASSIGN, FILL, MERGE, ONE, COPIES, FIGURES = 0.3, 1.8, 4.2, 7.8, 10.2, 13.2, 14.6, 16.0
CAPTIONS = [
    (REQUEST, "One request, four agents."),
    (LAY, "quilt lays the change out, piece by piece."),
    (ASSIGN, "Each agent gets its own pieces."),
    (FILL, "All four work at once, in the one repository."),
    (MERGE, "Each piece merges as soon as it is done."),
    (ONE, "One repository. Nothing copied, nothing installed."),
    (COPIES, "A worktree each: four copies, four installs."),
]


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
    }


class Reel:
    """The marks of the picture, each with the moment it appears and, for some, goes."""

    def __init__(self, mode: str) -> None:
        self.ink, self.out, self.frames = INK[mode], [], {}

    def at(self, start: float, body: str, until: float | None = None) -> None:
        """Show `body` from `start`. With `until` it goes again; otherwise it stays to the end."""
        key = (round(start, 2), None if until is None else round(until, 2))
        name = self.frames.setdefault(key, f"k{len(self.frames)}")
        kind = "tr" if until is not None else "fin"
        self.out.append(f'<g class="{name} {kind}">{body}</g>')

    def always(self, body: str) -> None:
        self.out.append(body)

    def style(self) -> str:
        rules = []
        for (start, until), name in self.frames.items():
            a = 100 * start / LOOP
            b = 100 * (FADE if until is None else until) / LOOP
            rules.append(
                f"@keyframes {name}{{0%,{a:.2f}%{{opacity:0}}{a + 1.6:.2f}%,{b:.2f}%{{opacity:1}}"
                f"{min(b + 1.6, 100):.2f}%,100%{{opacity:0}}}}"
                f".{name}{{opacity:0;animation:{name} {LOOP}s linear infinite}}"
            )
        # With motion switched off the picture is its last frame: what stays is shown, what
        # passes is not.
        off = "!important;animation:none!important}"
        still = ".fin{opacity:1" + off + ".tr{opacity:0" + off
        return f"<style>{''.join(rules)}@media (prefers-reduced-motion:reduce){{{still}}}</style>"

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
        lay = LAY + 0.5 + 0.06 * i
        given = ASSIGN + 0.3 + (k - 1) * 0.8
        done = MERGE + 0.4 + f["merged"].get(k, k - 1) * 0.7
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
        frame = (x, y, w, h)
        # Each state covers the one before, so a tile is one colour at a time.
        for when, tone, tint, until in (
            (given, "quilt", 0.1, None),
            (FILL + 0.2, "thread", 0.2, done),
            (done, "merge", 0.16, None),
        ):
            body = under + box(*frame, ink[tone], ink[tone], opacity=tint) + name
            reel.at(when, body + badge(*mark, k, ink[tone], ink["surface"]), until)


def copies(reel: Reel, f: dict, tiles: list[dict], frame, x0, y0, w, h, cols) -> None:
    """The same cloth once for each agent, as a worktree per agent keeps it."""
    ink = reel.ink
    left, top, wide, high = frame
    for n in range(1, f["agents"] + 1):
        i = n - 1
        x, y = x0 + (i % cols) * (w + 12), y0 + (i // cols) * (h + 10)
        inner = [
            box(x, y, w, h, ink["grid"], ink["panel"], r=6),
            text(x + 8, y + 14, f"Agent {n}", ink["soft"], 10),
        ]
        for t in tiles:
            mine = t["agent"] == n
            tx = x + 8 + (t["x"] - left) / wide * (w - 16)
            ty = y + 20 + (t["y"] - top) / high * (h - 44)
            tw, th = t["w"] / wide * (w - 16) - 1, t["h"] / high * (h - 44) - 1
            tone = ink["merge"] if mine else ink["grid"]
            inner.append(
                box(
                    tx,
                    ty,
                    tw,
                    th,
                    tone,
                    tone if mine else ink["surface"],
                    r=1.5,
                    opacity=0.5 if mine else 1,
                )
            )
        if f["installs"]:
            inner.append(
                box(x + 8, y + h - 21, w - 16, 15, ink["run"], ink["run"], r=3, opacity=0.16)
            )
            inner.append(
                code(x + 13, y + h - 10, f".venv  {f['installs'][i]:.1f} s", ink["text"], 10)
            )
        reel.at(COPIES + 0.4 + 0.25 * i, "".join(inner))


def figure(reel: Reel, when, x, y, mb, tone, line: str, wide: bool = True) -> None:
    ink = reel.ink
    big = text(x, y, f"{mb} MB", ink[tone], 30, weight="700")
    side = x + 20 * len(f"{mb} MB") + 6
    reel.at(
        when,
        big
        + text(side, y - 13, "added for 4 agents", ink["soft"], 11)
        + text(side, y + 2, line, ink[tone], 13, weight="700"),
    )


def caption_bar(reel: Reel, x, y, w) -> None:
    ink = reel.ink
    reel.always(box(x, y, w, 34, ink["grid"], ink["panel"], r=8))
    for i, (start, words) in enumerate(CAPTIONS):
        last = i == len(CAPTIONS) - 1
        mark = f'<circle cx="{x + 19}" cy="{y + 17}" r="10" fill="{ink["text"]}"/>' + text(
            x + 19, y + 21, i + 1, ink["surface"], 11, "middle", "700"
        )
        reel.at(
            start,
            mark + text(x + 38, y + 22, words, ink["text"], 14, weight="600"),
            None if last else CAPTIONS[i + 1][0],
        )


def notes(f: dict) -> list[str]:
    """What the log proves about both tools, and about quilt alone."""
    both = []
    if f["accepted"]:
        both.append("every merge accepted")
    if f["tests"] is not None:
        both.append(f"{f['tests']} of {f['total']} withheld tests pass")
    lines = ["Both: " + ", ".join(both) + "."] if both else []
    if f["checked"]:
        lines.append("quilt also ran its check on the outline before any agent started.")
    return lines


def chips(reel: Reel, f: dict, x0, y, w, cols) -> None:
    ink = reel.ink
    for n in range(1, f["agents"] + 1):
        i = n - 1
        mine = sum(t["agent"] == n for b in f["blocks"].values() for t in b)
        x, cy = x0 + (i % cols) * (w + 8), y + (i // cols) * 32
        body = box(x, cy, w, 26, ink["grid"], ink["surface"], r=13) + badge(
            x + 15, cy + 13, n, ink["quilt"], ink["surface"]
        )
        body += text(x + 28, cy + 17, f"Agent {n}", ink["text"], 11, weight="600")
        body += text(
            x + w - 10, cy + 17, f"{mine} piece{'s' if mine != 1 else ''}", ink["soft"], 10, "end"
        )
        reel.at(ASSIGN + (n - 1) * 0.8, body)


def label(f: dict) -> str:
    n, (ours, theirs) = f["agents"], f["disk"]
    return (
        f"One request to {f['repository']}, given to {n} agents. quilt lays the change out piece "
        "by piece in the one repository, each agent fills its own pieces at the same time, and "
        f"each merges when done: {ours} MB added and nothing installed. With a git worktree each, "
        f"the repository exists {n} times and is installed {n} times: {theirs} MB."
    )


def legend(reel: Reel, x, y, anchor="end") -> None:
    ink = reel.ink
    reel.at(LAY + 0.8, code(x, y, "┄ marked quilt:patch", ink["stitch"], 10, anchor=anchor), MERGE)


def hero(data: dict, mode: str) -> str:
    f, reel = facts(data), Reel(mode)
    ink = reel.ink
    # 1. the request, and under it the one line that says what is happening
    ask = box(0, 0, 660, 34, ink["grid"], ink["panel"], r=17)
    ask += box(8, 7, 62, 20, ink["grid"], ink["surface"], r=10)
    ask += text(39, 21, "Request", ink["text"], 10, "middle")
    ask += code(82, 21.5, f["request"], ink["text"], 11.5)
    ask += box(676, 4, 84, 26, ink["grid"], ink["surface"], r=13)
    ask += text(718, 21, f"{f['agents']} agents", ink["text"], 11, "middle", "600")
    reel.at(REQUEST, ask)
    caption_bar(reel, 0, 46, 900)
    # 2 to 5. the one repository, in pieces
    top = 94
    tiles, bottom = layout(f, 12, top + 30, 544, tall=False)
    title = text(12, top + 18, f"one repository · {f['repository']}", ink["soft"], 11)
    reel.at(LAY, box(0, top, 568, bottom + 8 - top, ink["grid"], ink["panel"], r=8) + title)
    if any(t["patch"] for t in tiles):
        legend(reel, 556, top + 18)
    cloth(reel, f, tiles)
    chips(reel, f, 0, bottom + 20, 136, 4)
    # 6. what it cost
    y = bottom + 90
    figure(reel, ONE, 0, y, f["disk"][0], "quilt", "nothing to install")
    # 7. the same request with a worktree each
    head = text(600, top + 14, "With a git worktree each", ink["text"], 13, weight="600")
    reel.at(COPIES, head + text(600, top + 30, "the same repository, four times", ink["soft"], 11))
    frame = (12, top + 40, 544, bottom - top - 40)
    copies(reel, f, tiles, frame, 600, top + 40, 144, (bottom + 46 - top - 40 - 10) / 2, 2)
    installed = f"installed {len(f['installs'])} times" if f["installs"] else "a full copy each"
    figure(reel, FIGURES, 600, y, f["disk"][1], "run", installed)
    for i, line in enumerate(notes(f)):
        reel.at(FIGURES + 0.6, text(450, y + 34 + 16 * i, line, ink["soft"], 11, "middle"))
    return reel.svg(900, int(y + 28 + 16 * len(notes(f))), label(f))


def hero_tall(data: dict, mode: str) -> str:
    """The same story top to bottom, for a phone."""
    f, reel = facts(data), Reel(mode)
    ink, w = reel.ink, 360
    half = f["request"].rfind(" ", 0, 46)
    ask = (
        box(0, 0, w, 50, ink["grid"], ink["panel"], r=12)
        + code(12, 20, f["request"][:half], ink["text"], 11)
        + code(12, 37, f["request"][half + 1 :], ink["text"], 11)
    )
    reel.at(REQUEST, ask)
    caption_bar(reel, 0, 60, w)
    tiles, bottom = layout(f, 10, 132, w - 20, tall=True)
    reel.at(
        LAY,
        box(0, 104, w, bottom + 8 - 104, ink["grid"], ink["panel"], r=8)
        + text(10, 121, f"one repository · {f['repository']}", ink["soft"], 11),
    )
    if any(t["patch"] for t in tiles):
        legend(reel, w - 10, 121)
    cloth(reel, f, tiles)
    chips(reel, f, 0, bottom + 20, 176, 2)
    y = bottom + 20 + 64 + 40
    figure(reel, ONE, 0, y, f["disk"][0], "quilt", "nothing to install")
    reel.at(
        COPIES,
        text(0, y + 40, "With a git worktree each", ink["text"], 13, weight="600")
        + text(0, y + 56, "the same repository, four times", ink["soft"], 11),
    )
    frame = (10, 146, w - 20, bottom - 146)
    copies(reel, f, tiles, frame, 0, y + 68, 174, 150, 2)
    y2 = y + 68 + 2 * 160 + 36
    figure(
        reel,
        FIGURES,
        0,
        y2,
        f["disk"][1],
        "run",
        f"installed {len(f['installs'])} times" if f["installs"] else "a full copy each",
    )
    for i, line in enumerate(notes(f)):
        reel.at(FIGURES + 0.6, text(0, y2 + 30 + 16 * i, line, ink["soft"], 11))
    return reel.svg(w, int(y2 + 30 + 16 * len(notes(f))), label(f))


if __name__ == "__main__":
    images = Path(sys.argv[1])
    data = json.loads((images.parent / "pages" / "results-real.json").read_text())
    for mode in INK:
        (images / f"hero-{mode}.svg").write_text(hero(data, mode))
        (images / f"hero-tall-{mode}.svg").write_text(hero_tall(data, mode))
