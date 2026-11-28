"""Draw the README's still pictures: the shape, the patches, the agents' views, the two kinds of merge, and a patch that moves.

    uv run python scripts/demo_topology.py docs/img

Each picture is one idea and does not move, because what it shows does not change over time.
quilt is on the left wherever there is a comparison. The functions, files, figures and
messages come from the logged run in docs/pages/results-live.json, found beside the images. The hero is the exception: it comes from
the httpx run in results-real.json.
"""

from __future__ import annotations

import json
import re
import sys
import textwrap
from html import escape
from pathlib import Path

from bench_charts import FONT, INK, patches, text
from tokens import ICONS

MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'
W = 900


class Page:
    """One picture's elements, with the few shapes every picture here is built from."""

    def __init__(self, mode: str) -> None:
        self.ink = INK[mode]
        self.out: list[str] = []

    def box(self, x, y, w, h, tone="grid", fill="none", dash="", r=5, opacity=0.16) -> None:
        """A rectangle. `tone` is the outline's colour; `fill` is a role to tint with, or none."""
        ink = self.ink
        d = f' stroke-dasharray="{dash}"' if dash else ""
        colour = ink[fill] if fill != "none" else "none"
        self.out.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{colour}" '
            f'fill-opacity="{opacity}" stroke="{ink[tone]}"{d}/>'
        )

    def say(self, x, y, body, tone="text", size=11, anchor="start", weight="400") -> None:
        self.out.append(text(x, y, body, self.ink[tone], size, anchor, weight))

    def code(self, x, y, body, tone="text", size=10.5, weight="400", anchor="start") -> None:
        self.out.append(
            f'<text x="{x}" y="{y}" fill="{self.ink[tone]}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" xml:space="preserve" {MONO}>{escape(body)}</text>'
        )

    def chip(self, x, y, body, w=58) -> None:
        self.box(x, y, w, 20, "grid", "surface", r=10, opacity=1)
        self.say(x + w / 2, y + 14, body, "text", 10, "middle")

    def line(self, x1, y1, x2, y2, tone="soft", dash="") -> None:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{self.ink[tone]}"{d}/>'
        )

    def arrow(self, x1, x2, y, tone="soft") -> None:
        self.out.append(
            f'<path d="M{x1} {y} L{x2 - 1} {y} m-6 -4 l6 4 l-6 4" fill="none" '
            f'stroke="{self.ink[tone]}" stroke-width="1.5"/>'
        )

    def svg(self, h: int, label: str) -> str:
        return self.svg_sized(W, h, label)

    def svg_sized(self, w: int, h: int, label: str) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" {FONT} '
            f'role="img" aria-label="{escape(label)}">{"".join(self.out)}</svg>\n'
        )


def clip(body: str, room: int) -> str:
    return body if len(body) <= room else body[: room - 1] + "…"


def pick(data: dict, key: str) -> dict:
    return next(s for s in data["scenarios"] if s["key"] == key)


def topology(data: dict, mode: str) -> str:
    """One repository with a thin layer for each agent, against a full copy for each agent."""
    s = pick(data, "fills")
    p = Page(mode)
    funcs = [f["name"] for f in patches(s)]
    agents = len(s["agents"])
    each = round(s["worktree"]["disk_mb"] / agents)
    col, gap, right = 100, 14, 458
    p.say(0, 16, "quilt", "text", 14, weight="600")
    p.say(0, 34, "one repository, and a thin layer for each agent", "soft", 11)
    p.say(right, 16, "git worktree", "text", 14, weight="600")
    p.say(right, 34, "a full copy of the repository for each agent", "soft", 11)
    files = ("demo_helpers.py", "CHANGES.rst", "uv.lock")
    for i in range(agents):
        x = i * (col + gap)
        # quilt: the layer holds one function and one changelog line
        p.box(x, 48, col, 52, "quilt", "quilt", r=6)
        p.say(x + 8, 62, f"Agent {i + 1}", "soft", 10)
        p.code(x + 8, 77, f"def {funcs[i]}()", "text", 9)
        p.code(x + 8, 91, "CHANGES.rst +1", "text", 9)
        p.line(x + col / 2, 100, x + col / 2, 124, "soft", "3 3")
        # git worktree: a whole copy
        x2 = right + x
        p.box(x2, 48, col, 140, "grid", "panel", r=6, opacity=1)
        p.say(x2 + 8, 62, f"Agent {i + 1}", "soft", 10)
        for j, name in enumerate((*files, f".venv/ {each} MB")):
            deps = j == 3
            p.box(
                x2 + 6,
                70 + j * 28,
                col - 12,
                22,
                "grid",
                "run" if deps else "surface",
                r=4,
                opacity=0.2 if deps else 1,
            )
            p.code(x2 + 12, 85 + j * 28, name, "text", 9)
    p.box(0, 124, 442, 64, "grid", "panel", r=6, opacity=1)
    p.say(8, 139, "the one repository", "soft", 10)
    for j, name in enumerate((*files, f".venv/ {each} MB")):
        x = j * (col + gap)
        deps = j == 3
        p.box(
            x + 6 if j == 0 else x,
            148,
            col - (6 if j == 0 else 0),
            30,
            "grid",
            "run" if deps else "surface",
            r=4,
            opacity=0.2 if deps else 1,
        )
        p.code(x + 12 if j == 0 else x + 6, 167, name, "text", 9)
    p.say(
        0, 212, f"{s['quilt']['disk_mb']} MB of disk for {agents} agents", "text", 12, weight="600"
    )
    p.say(
        right,
        212,
        f"{s['worktree']['disk_mb']} MB of disk for {agents} agents ({agents} × {each} MB)",
        "text",
        12,
        weight="600",
    )
    return p.svg(
        222,
        "quilt keeps one repository and gives each of four agents a thin layer holding one function and one changelog line. git worktree gives each agent a full copy of the repository and its .venv directory.",
    )


def task_of(told: str) -> str:
    found = re.search(r"Implement it: (.*?)\. Keep", told)
    return found.group(1) if found else told


def marker(branch: str, name: str) -> str:
    """The comment that marks a patch, as quilt reads it, in the logged run's language."""
    return f"# quilt:patch {name} for {branch}"


def patches_picture(data: dict, mode: str) -> str:
    """The file as quilt lays it out: each function a patch, marked, and each patch a task for one agent."""
    s = pick(data, "fills")
    p = Page(mode)
    funcs = patches(s)
    p.say(0, 16, "src/flask/demo_helpers.py", "text", 12, weight="600")
    p.say(480, 16, "the task for each patch", "text", 12, weight="600")
    for i, f in enumerate(funcs):
        y = 28 + i * 62
        branch = next(a["branch"] for a in s["agents"] if f["name"] in s["touches"][a["branch"]])
        p.box(0, y, 430, 54, "soft", "none", "4 3", r=5)
        p.code(10, y + 16, f["signature"] + ":", "text", 11, "600")
        p.code(10, y + 31, "    " + marker(branch, f["name"]), "stitch", 10.5)
        p.code(10, y + 46, "    " + f["standin"], "soft", 10.5)
        p.arrow(438, 472, y + 27)
        p.chip(480, y + 17, f"Agent {i + 1}")
        told = next(a["told"] for a in s["agents"] if f["name"] in s["touches"][a["branch"]])
        p.say(550, y + 31, clip(task_of(told)[0].upper() + task_of(told)[1:], 62), "text", 11.5)
    return p.svg(
        28 + len(funcs) * 62 - 8,
        "demo_helpers.py as four patches, each a function signature, a quilt:patch comment naming the branch that will fill it, and a body that raises NotImplementedError. Each patch is one task, given to one of four agents.",
    )


def views(data: dict, mode: str) -> str:
    """What each agent sees while the four work at once: its own function, and the others still open."""
    s = pick(data, "fills")
    p = Page(mode)
    funcs = patches(s)
    n = len(s["agents"])
    cw = (W - (n - 1) * 16) / n
    for i, a in enumerate(s["agents"]):
        x = i * (cw + 16)
        took = next(
            t for t in s["quilt"]["steps"] if t["phase"] == "fill" and t["who"] == a["branch"]
        )
        p.box(x, 0, cw, 196, "grid", "panel", r=8, opacity=1)
        p.chip(x + 10, 10, f"Agent {i + 1}")
        p.say(x + cw - 10, 24, "its own thin layer", "soft", 10, "end")
        for j, f in enumerate(funcs):
            y = 40 + j * 28
            mine = j == i
            p.box(
                x + 10,
                y,
                cw - 20,
                22,
                "thread" if mine else "soft",
                "thread" if mine else "none",
                "" if mine else "3 3",
                r=4,
            )
            p.code(
                x + 18,
                y + 15,
                f"def {f['name']}()",
                "text" if mine else "soft",
                10,
                "600" if mine else "400",
            )
            p.say(
                x + cw - 18,
                y + 15,
                "filling" if mine else "patch",
                "thread" if mine else "soft",
                10,
                "end",
                "600" if mine else "400",
            )
        p.box(x + 10, 40 + 4 * 28, cw - 20, 22, "quilt", "quilt", r=4)
        p.code(x + 18, 40 + 4 * 28 + 15, "CHANGES.rst", "text", 10)
        p.say(x + cw - 18, 40 + 4 * 28 + 15, "+1 line", "quilt", 10, "end", "600")
        p.say(x + 10, 188, f"finished in {took['seconds']:.1f} s", "text", 10.5, weight="600")
    return p.svg(
        196,
        "Four agents work at the same time, each in its own thin layer. Each fills one function and adds one changelog line, and sees the other three functions as open patches.",
    )


def bodies(data: dict, mode: str) -> str:
    """A branch that only fills a body merges at once, with no checks."""
    s = pick(data, "fills")
    p = Page(mode)
    f = patches(s)[0]
    said = next(
        t["said"] for t in s["quilt"]["steps"] if t["phase"] == "merge" and t["who"] == s["plan"]
    )
    note = re.search(r"\(not checked: (.*?)\)", said)
    for x, title, tone in ((0, "Agent 1's branch", "quilt"), (570, "main line", "merge")):
        p.say(x, 14, title, "soft", 11)
        p.box(x, 24, 330, 52, tone, tone, r=6)
        p.code(x + 10, 44, f["signature"] + ":", "text", 11, "600")
        p.code(x + 10, 62, "    " + f["body"], "text", 10.5)
    p.arrow(338, 562, 50, "merge")
    p.say(450, 42, "merges at once", "merge", 12, "middle", "600")
    p.say(450, 68, f"no checks: {note.group(1)}" if note else "no checks", "soft", 10.5, "middle")
    return p.svg(
        84,
        "A branch that only fills the body of slugify merges into the main line at once, with no checks, because no signature changed.",
    )


def badge(p: Page, x, y, body, tone, w=64) -> None:
    """How something ended: a word on a light tint of its colour."""
    p.box(x, y, w, 18, tone, tone, r=9)
    p.say(x + w / 2, y + 13, body, tone, 10, "middle", "600")


def conflict(data: dict, mode: str) -> str:
    """Four agents add to one file and one changelog: a worktree each conflicts, patches do not."""
    s = pick(data, "fills")
    p = Page(mode)
    wt, qu = s["worktree"], s["quilt"]
    funcs = [f["name"] for f in patches(s)]
    n = len(s["agents"])
    path = next(k for k in s["quilt"]["steps"][0]["files"] if k.endswith(".py"))
    settling = sum(t["seconds"] for t in wt["steps"] if t["phase"] == "settle")
    right, col = 462, 100
    step = (438 - col) / (n - 1)
    # the first merge is clean; each later merge conflicts in the changelog only
    refused = {t["who"] for t in wt["steps"] if t["phase"] == "merge" and not t["ok"]}
    order = [t["who"] for t in wt["steps"] if t["phase"] == "merge" and t["who"] != "helpers"]
    assert len(refused) == wt["merges_refused"] and set(order) >= refused

    p.say(0, 16, "git worktree", "text", 14, weight="600")
    p.say(0, 34, "each agent has its own copy of the file and the changelog", "soft", 11)
    p.say(right, 16, "quilt", "text", 14, weight="600")
    p.say(right, 34, "the file is laid out once, and each agent fills its own patch", "soft", 11)

    # row 1: the work
    y = 52
    p.say(0, y + 8, "each agent changes its own copy", "soft", 10.5)
    p.say(right, y + 8, "the plan assigns one patch to each agent", "soft", 10.5)
    top = y + 20
    for i in range(n):
        x = i * step
        p.box(x, top, col, 112, "grid", "panel", r=6, opacity=1)
        p.chip(x + 8, top + 8, f"Agent {i + 1}")
        p.code(x + 8, top + 48, clip(path.rsplit("/", 1)[1], 15), "soft", 9)
        p.code(x + 8, top + 66, f"def {funcs[i]}()", "text", 9.5, "600")
        p.code(x + 8, top + 94, "CHANGES.rst +1", "text", 9)
    for i, f in enumerate(patches(s)):
        yy = top + i * 28
        p.box(right, yy, 340, 24, "soft", "none", "4 3", r=4)
        p.code(right + 8, yy + 16, clip(f["signature"], 30), "text", 10, "600")
        p.code(right + 214, yy + 16, "# quilt:patch", "stitch", 10)
        p.chip(right + 358, yy + 2, f"Agent {i + 1}", 80)

    # row 2: the merges
    y = top + 112 + 22
    p.say(0, y + 8, "merge into the main line", "soft", 10.5)
    p.say(right, y + 8, "each agent fills only its own patch, then merges", "soft", 10.5)
    top = y + 20
    for i in range(n):
        x = i * step
        clash = order[i] in refused
        p.box(x, top, col, 132, "grid", "panel", r=6, opacity=1)
        p.chip(x + 8, top + 8, f"Agent {i + 1}")
        p.code(x + 8, top + 48, clip(path.rsplit("/", 1)[1], 15), "soft", 9)
        badge(p, x + 8, top + 54, "merged", "merge")
        p.code(x + 8, top + 94, "CHANGES.rst", "soft", 9)
        badge(p, x + 8, top + 100, "conflict" if clash else "merged", "bad" if clash else "merge")
    for i in range(n):
        yy = top + i * 26
        p.chip(right, yy, f"Agent {i + 1}")
        p.box(right + 66, yy, 172, 22, "thread", "thread", "4 3", r=4)
        p.code(right + 74, yy + 15, f"def {funcs[i]}()", "text", 9.5)
        p.say(right + 230, yy + 15, "filling", "thread", 10, "end", "600")
        p.arrow(right + 246, right + 270, yy + 11)
        p.box(right + 276, yy, 162, 22, "merge", "merge", r=4)
        p.code(right + 284, yy + 15, f"def {funcs[i]}()", "text", 9.5)
        p.say(right + 430, yy + 15, "merged", "merge", 10, "end", "600")
    yy = top + n * 26
    p.box(right + 66, yy, 372, 22, "merge", "merge", r=4)
    p.code(right + 74, yy + 15, "CHANGES.rst", "text", 9.5)
    p.say(right + 430, yy + 15, f"all {n} lines kept, merged", "merge", 10, "end", "600")

    # row 3: the outcome
    y = top + 132 + 16
    p.line(0, y, W, y, "grid")
    p.say(0, y + 22, "✗", "bad", 13, weight="700")
    p.say(
        18,
        y + 22,
        f"{wt['merges_refused']} merges refused, each settled by hand",
        "text",
        11.5,
        weight="600",
    )
    p.say(
        18,
        y + 40,
        f"{settling:.1f} s settling, {wt['wall_seconds']:.1f} s in all",
        "soft",
        11,
    )
    p.say(right, y + 22, "✓", "good", 13, weight="700")
    p.say(
        right + 18,
        y + 22,
        f"{qu['merges_refused']} merges refused, nothing to settle",
        "text",
        11.5,
        weight="600",
    )
    p.say(right + 18, y + 40, f"{qu['wall_seconds']:.1f} s in all", "soft", 11)
    return p.svg(
        y + 52,
        f"Four agents add to one file and one changelog. With a git worktree each, the first merge is clean and the other three conflict in CHANGES.rst: {wt['merges_refused']} merges refused, {settling:.1f} seconds settling, {wt['wall_seconds']:.1f} seconds in all. With quilt the plan lays the file out once as four patches, each agent fills only its own, every changelog line is kept, and the run took {qu['wall_seconds']:.1f} seconds.",
    )


def breaks(data: dict, mode: str) -> str:
    """A signature change: clean merges that break the main line, against checks before the merge."""
    s = pick(data, "signature")
    p = Page(mode)
    wt, qu = s["worktree"], s["quilt"]
    steps = qu["steps"]
    names = {a["branch"]: f"Agent {i + 1}" for i, a in enumerate(s["agents"])}
    first = next(t for t in steps if t["phase"] == "merge" and t["who"] == "clamp-kwonly")
    again = next(t for t in steps if t["phase"] == "replan")
    last = next(t for t in steps if t["phase"] == "merge" and t["who"] == again["who"])
    old, new = re.findall(r"`(clamp\([^`]*)`", again["said"])[:2]
    right = 462

    def checks(step: dict) -> str:
        used = re.search(r"checked with `(.*?)`", step["said"])
        command = used.group(1).replace(".venv/bin/python -m ", "") if used else "checks"
        return f"checks first: {command}, {step['seconds']:.1f} s"

    p.say(0, 16, "git worktree", "text", 14, weight="600")
    p.say(0, 34, "each agent merges with git merge, with no checks", "soft", 11)
    p.say(right, 16, "quilt", "text", 14, weight="600")
    p.say(right, 34, "the checks run before a change to a signature merges", "soft", 11)
    left_rows = [
        (
            names["clamp-kwonly"],
            f"changes clamp to {new}",
            "no checks run",
            "merged",
            "merge",
        ),
        (
            names[again["who"]],
            f"wrote tests that call {old}",
            "no conflict: different files",
            "merged",
            "merge",
        ),
        ("main line", "the tests run on the merged result", wt["final"], "failing", "bad"),
    ]
    right_rows = [
        (
            names["clamp-kwonly"],
            f"changes clamp to {new}",
            checks(first),
            "merged",
            "merge",
        ),
        (
            names[again["who"]],
            f"wrote tests that call {old}",
            "clamp changed on main since it began",
            "out of date",
            "quilt",
        ),
        (
            names[again["who"]],
            "updates its calls to pass low= and high=",
            f"{again['seconds']:.1f} s",
            "updated",
            "quilt",
        ),
        (names[last["who"]], "merges the updated tests", checks(last), "merged", "merge"),
    ]
    pitch = 46
    for x, rows in ((0, left_rows), (right, right_rows)):
        for i, (who, what, note, word, tone) in enumerate(rows):
            y = 52 + i * pitch
            if i:
                p.line(x, y, x + 438, y, "grid")
            p.chip(x, y + 12, who)
            p.say(x + 66, y + 20, clip(what, 46), "text", 11)
            p.say(x + 66, y + 36, clip(note, 46), "soft", 10)
            w = 84 if word == "out of date" else 70
            p.box(x + 438 - w, y + 12, w, 22, tone, tone, r=11)
            p.say(x + 438 - w / 2, y + 27, word, tone, 11, "middle", "600")
    y = 52 + 4 * pitch
    p.line(0, y, W, y, "grid")
    for x, arm in ((0, wt), (right, qu)):
        ok = arm["main_passes"]
        p.say(x, y + 22, "✓" if ok else "✗", "good" if ok else "bad", 13, weight="700")
        p.say(
            x + 18, y + 22, f"the main line at the end: {arm['final']}", "text", 11.5, weight="600"
        )
    return p.svg(
        y + 34,
        f"Agent 1 changes the signature of clamp and Agent 2's tests still call it the old way. With a git worktree each, both merge cleanly and the main line then fails its tests ({wt['final']}). With quilt the checks run before Agent 1 merges, Agent 2 is out of date, updates its calls and merges, and the main line ends with {qu['final']}.",
    )


def icon(p: Page, name: str, x, y, size=22, tone="edit") -> None:
    """One of the project's icons (scripts/tokens.py), inline, in a role's colour."""
    p.out.append(
        f'<g transform="translate({x} {y}) scale({size / 16:.4f})" color="{p.ink[tone]}">'
        f"{ICONS[name]}</g>"
    )


def flow_steps(data: dict) -> list[dict]:
    """The seven steps, in the words the README and the pages use."""
    s = pick(data, "fills")
    again = next(t for t in pick(data, "signature")["quilt"]["steps"] if t["phase"] == "replan")
    changed = re.findall(r"`(clamp\([^`]*)`", again["said"])[1]
    return [
        dict(
            n=1,
            icon="info",
            tone="soft",
            lines=["A request", "arrives"],
            note="add proxy=",
            mono=True,
        ),
        dict(
            n=2,
            icon="plan",
            tone="edit",
            lines=["Outline the", "shared patches"],
            note="# quilt:patch",
            tone2="stitch",
            mono=True,
        ),
        dict(
            n=3,
            icon="branch",
            tone="edit",
            lines=["Branch out,", "a view each"],
            note="Agent 1 to 4",
        ),
        dict(
            n=4,
            icon="patch",
            tone="merge",
            lines=["Each agent", "fills its patch"],
            note=f"def {patches(s)[0]['name']}()",
            mono=True,
        ),
        dict(
            n=5,
            icon="join",
            tone="merge",
            lines=["Merge each fill,", "no checks"],
            note="CHANGES.rst kept",
            mono=True,
        ),
        dict(
            n=6,
            icon="update",
            tone="edit",
            lines=["Checks run,", "callers update"],
            note="clamp(" + changed.split("*, ")[-1].split(")")[0] + ")",
            mono=True,
        ),
        dict(
            n=7,
            icon="merge",
            tone="merge",
            lines=["Plan merges as", "one change"],
            note="no stand-in left",
        ),
    ]


def fork_arrow(p: Page, x, y1, y2, tone="edit") -> None:
    """A vertical arrow, with its head at y2 (down if y2 is below y1)."""
    d = 1 if y2 > y1 else -1
    p.out.append(
        f'<path d="M{x} {y1} L{x} {y2 - d} m-4 {-6 * d} l4 {6 * d} l4 {-6 * d}" fill="none" '
        f'stroke="{p.ink[tone]}" stroke-width="1.5"/>'
    )


WORKTREE = (
    (1, ["no outline:", "each agent", "guesses the shape"]),
    (2, ["a full copy each,", "dependencies", "installed again"]),
)


def flow(data: dict, mode: str) -> str:
    """The seven steps from a request to the main line, left to right, with the update loop below step 5."""
    steps = flow_steps(data)
    p = Page(mode)
    w, h, gap = 130, 100, 24
    main = [0, 1, 2, 3, 4, 6]  # step 6 hangs below step 5, not in the row

    def card(x, y, st, dashed=False) -> None:
        p.box(
            x,
            y,
            w,
            h,
            "soft" if dashed else "grid",
            "panel",
            "4 3" if dashed else "",
            r=8,
            opacity=1,
        )
        icon(p, st["icon"], x + 10, y + 10, 22, st["tone"])
        p.say(x + w - 10, y + 26, str(st["n"]), "soft", 12, "end", "600")
        for j, line in enumerate(st["lines"]):
            p.say(x + 10, y + 52 + j * 15, line, "text", 12.5, weight="600")
        if st.get("mono"):
            p.code(x + 10, y + h - 10, st["note"], st.get("tone2", "soft"), 9)
        else:
            p.say(x + 10, y + h - 10, st["note"], "soft", 9.5)

    for k, i in enumerate(main):
        x = k * (w + gap)
        card(x, 0, steps[i])
        if k:
            p.arrow(x - gap + 3, x - 2, h / 2)
    # step 6 below step 5: out and back, drawn as a loop
    x5 = 4 * (w + gap)
    y6 = 158
    card(x5, y6, steps[5], dashed=True)
    fork_arrow(p, x5 + 36, h, y6 - 1)
    fork_arrow(p, x5 + w - 36, y6, h + 1)
    p.say(x5 - 10, y6 + 44, "only if a signature", "soft", 10.5, "end")
    p.say(x5 - 10, y6 + 58, "changes: checks run first", "soft", 10.5, "end")
    # what a worktree per agent does at steps 2 and 3
    p.say(0, 136, "with a worktree each:", "run", 11, weight="600")
    for i, lines in WORKTREE:
        x = i * (w + gap)
        p.line(x + w / 2, h + 2, x + w / 2, 142, "run", "3 3")
        p.box(x, 142, w, 54, "run", "run", r=6, opacity=0.1)
        for j, line in enumerate(lines):
            p.say(x + 10, 158 + j * 13, line, "text", 10.5)
    return p.svg(
        y6 + h + 8,
        "How a request flows, in seven steps. 1: a request arrives. 2: outline the shared patches. 3: branch out, a view each. 4: each agent fills its patch. 5: merge each fill, with no checks. 6, only if a signature changes: checks run and callers update, then back to merging. 7: the plan merges as one change. With a worktree each, there is no outline, so each agent guesses the shape, and each gets a full copy with its dependencies installed again.",
    )


def flow_tall(data: dict, mode: str) -> str:
    """The same seven steps, top to bottom, for a phone: 360 units wide, so text stays readable."""
    steps = flow_steps(data)
    p = Page(mode)
    w, h = 316, 60
    one = {
        1: "A request arrives",
        2: "Outline the shared patches",
        3: "Branch out, a view each",
        4: "Each agent fills its patch",
        5: "Merge each fill, no checks",
        6: "Checks run, callers update",
        7: "Plan merges as one change",
    }
    y = 0
    ys: dict[int, float] = {}
    notes = {2: WORKTREE[0][1], 3: WORKTREE[1][1]}
    for st in steps:
        n = st["n"]
        x = 48 if n == 6 else 0
        cw = w - 48 if n == 6 else w
        ys[n] = y
        p.box(
            x,
            y,
            cw,
            h,
            "soft" if n == 6 else "grid",
            "panel",
            "4 3" if n == 6 else "",
            r=8,
            opacity=1,
        )
        icon(p, st["icon"], x + 12, y + 19, 22, st["tone"])
        p.say(x + 48, y + 25, f"{n}  {one[n]}", "text", 13, weight="600")
        if n == 6:
            p.say(x + 48, y + 44, "only if a signature changes", "soft", 10.5)
        elif st.get("mono"):
            p.code(x + 48, y + 44, st["note"], st.get("tone2", "soft"), 10)
        else:
            p.say(x + 48, y + 44, st["note"], "soft", 10.5)
        y += h
        if n in notes:
            p.box(48, y + 4, w - 48, 36, "run", "run", r=6, opacity=0.1)
            p.say(58, y + 19, "with a worktree each:", "run", 10.5, weight="600")
            p.say(58, y + 33, " ".join(notes[n]), "text", 10.5)
            y += 44
        y += 22
    for a, b in ((1, 2), (2, 3), (3, 4), (4, 5)):
        fork_arrow(p, 24, ys[a] + h, ys[b] - 1, "soft")
    fork_arrow(p, 24, ys[5] + h, ys[7] - 1, "soft")
    mid6 = ys[6] + h / 2
    mid5 = ys[5] + h / 2
    edit = p.ink["edit"]
    p.out.append(
        f'<path d="M24 {mid6} L47 {mid6} m-6 -4 l6 4 l-6 4" fill="none" stroke="{edit}" stroke-width="1.5"/>'
    )
    p.out.append(
        f'<path d="M{w} {mid6} L{w + 22} {mid6} L{w + 22} {mid5} L{w + 2} {mid5} m6 -4 l-6 4 l6 4" '
        f'fill="none" stroke="{edit}" stroke-width="1.5"/>'
    )
    return p.svg_sized(
        360,
        ys[7] + h + 2,
        "How a request flows, in seven steps, top to bottom: a request arrives; outline the shared patches; branch out, a view each; each agent fills its patch; merge each fill with no checks; only if a signature changes, checks run and callers update, then back to merging; the plan merges as one change. With a worktree each there is no outline and each agent gets a full copy.",
    )


def request(data: dict, mode: str) -> str:
    """Step 1: a request arrives, as the README quotes it."""
    p = Page(mode)
    p.box(0, 0, 440, 56, "grid", "surface", r=12, opacity=1)
    p.code(16, 24, "add a `proxy=` argument everywhere", "text", 12)
    p.code(16, 42, "`proxies=` is accepted, and deprecate `proxies`", "text", 12)
    p.arrow(452, 500, 28)
    p.say(512, 24, "four parts", "text", 12, weight="600")
    p.say(512, 42, "the client, the top-level functions, the command line, the docs", "soft", 11)
    return p.svg(
        62,
        "A request as it arrives: add a proxy= argument everywhere proxies= is accepted, and deprecate proxies. It has four parts: the client, the top-level functions, the command line and the docs.",
    )


def done(data: dict, mode: str) -> str:
    """Step 7: with no patch open, the plan branch merges into the main line once."""
    s = pick(data, "fills")
    p = Page(mode)
    names = [f["name"] for f in patches(s)]
    box_h = 20 + 22 * len(names)
    for x, title, tone in ((0, "plan branch", "quilt"), (570, "main line", "merge")):
        p.say(x, 14, title, "soft", 11)
        p.box(x, 24, 330, box_h, tone, tone, r=6)
        for j, n in enumerate(names):
            p.code(x + 12, 46 + j * 22, f"def {n}()", "text", 10.5)
            p.say(x + 318, 46 + j * 22, "filled", "merge", 10.5, "end", "600")
    mid = 24 + box_h / 2
    p.arrow(338, 562, mid, "merge")
    p.say(450, mid - 8, "merges as one change", "merge", 12, "middle", "600")
    p.say(450, mid + 14, "no patch open", "soft", 10.5, "middle")
    y = 24 + box_h + 24
    p.say(0, y, "✓", "good", 13, weight="700")
    p.say(
        18,
        y,
        "no quilt:patch comment and no stand-in reaches the main line",
        "text",
        11.5,
        weight="600",
    )
    return p.svg(
        y + 10,
        "With no patch open, the plan branch merges into the main line as one change. The four functions are filled, and no quilt:patch comment or stand-in reaches the main line.",
    )


def tracked(data: dict, mode: str) -> str:
    """One patch before and after its function is renamed and moved: the marker goes with it."""
    s = pick(data, "fills")
    p = Page(mode)
    f = patches(s)[0]
    branch = next(a["branch"] for a in s["agents"] if f["name"] in s["touches"][a["branch"]])
    path = next(k for k in s["quilt"]["steps"][0]["files"] if k.endswith(".py"))
    moved = path.rsplit("/", 1)[0] + "/text.py"
    new = "make_slug"
    mark = marker(branch, f["name"])
    panels = (
        (0, "before", path, f["signature"] + ":", f["name"]),
        (
            500,
            "after: renamed, moved to another file, new signature",
            moved,
            f"def {new}(text, sep):",
            new,
        ),
    )
    for x, title, where, head, fn in panels:
        p.say(x, 14, title, "soft", 11)
        p.code(x, 40, where, "text", 11, "600")
        p.box(x, 50, 400, 68, "soft", "none", "4 3", r=5)
        p.code(x + 10, 70, head, "text", 11, "600")
        p.code(x + 10, 88, "    " + mark, "stitch", 10.5)
        p.code(x + 10, 106, "    " + f["standin"], "soft", 10.5)
        p.code(x, 144, f"patch   {f['name']}  {where}::{fn}, for {branch}", "text", 10.5)
        p.chip(x, 156, "Agent 1")
        p.say(x + 66, 170, "still open, still assigned", "quilt", 11, weight="600")
    p.arrow(410, 490, 84)
    return p.svg(
        196,
        "One patch before and after its function is renamed from slugify to make_slug and moved to another file. The quilt:patch comment moves with it, so git quilt status still lists the same patch, still assigned to the same agent.",
    )


HERO_CYCLE, HERO_FADE, HERO_CUT = 16.4, 0.25, 0.01
# when each scene starts, in seconds of the loop; the last frame is complete from HERO_LAST
HERO_OUTLINE, HERO_BRANCH, HERO_INSTALL = 0.8, 3.2, 4.8
HERO_FILL, HERO_MERGE, HERO_STEP, HERO_LAST = 7.2, 8.8, 0.8, 12.0


def ordinal(k: int) -> str:
    return ("1st", "2nd", "3rd", "4th")[k] if k < 4 else f"{k + 1}th"


def hero_facts(data: dict) -> dict:
    """Everything the hero shows, read from the httpx run (method outline, both arms from one commit).

    A fact is None when the log does not prove it, and the picture leaves it out.
    """
    s = pick(data["real"], "httpx-proxy")
    n = len(s["agents"])
    wt, qu = s["worktree"], s["quilt"]

    def index(who: str) -> int:
        return int(re.search(r"\d+$", who).group()) - 1

    def merged(arm: dict) -> list[int]:
        return [
            index(t["who"])
            for t in arm["steps"]
            if t["phase"] == "merge" and re.search(r"\d+$", t["who"])
        ]

    def task(branch: str) -> str:
        files = s["touches"][branch]
        funcs = [x.split("::")[1] for x in s["changes"][branch]["functions"]]
        code = [u["name"] for u in s["units"] if u["kind"] == "code" and u["name"] in files]
        if len(files) > 1:
            return f"{code[0].rsplit('/', 1)[-1]} +{len(files) - 1}"
        if len(funcs) <= 2:
            return min(funcs, key=len).rsplit(".", 1)[-1]
        return files[0].rsplit("/", 1)[-1]

    told = s["agents"][0]["told"]
    told_all = " ".join(a["told"] for a in s["agents"])
    sig = re.search(r"`((?:\w+\.)?\w+\([^`]*\))`", told)
    mark = re.search(r"`(quilt:patch [^`]+)`", told)
    ptype = re.search(r"`proxy` parameter of type `(\w+)`", told_all)
    on_clients = "`Client.__init__`" in told_all and "`AsyncClient.__init__`" in told_all
    outline = next((t for t in qu["steps"] if t["phase"] == "outline"), {})
    patches_n = re.search(r"has (\d+) patch", outline.get("said", ""))

    seconds = {
        index(t["who"]): t["seconds"]
        for t in wt["steps"]
        if t["phase"] == "workspace"
        and t.get("ok")
        and re.search(r"^\s*\+ \S+==", t.get("output", ""), re.M)
    }
    installed = len(seconds) == n
    nothing = installed and not any(t["phase"] == "workspace" for t in qu["steps"])

    first_fill = next(i for i, t in enumerate(qu["steps"]) if t["phase"] == "fill")
    checked_outline = any(t["phase"] == "check" and t["ok"] for t in qu["steps"][:first_fill])
    merges = [t for t in qu["steps"] if t["phase"] == "merge"]
    checked_merges = bool(merges) and all("Tests passed first" in t["said"] for t in merges)
    plain = not any(t["phase"] == "check" for t in wt["steps"][:-1]) and not any(
        "Tests passed first" in t["said"] for t in wt["steps"] if t["phase"] == "merge"
    )
    same = wt["judged"] == {**wt["judged"], **{k: qu["judged"][k] for k in ("passed", "total")}}
    request = re.sub(r"`", "", s["request"])
    request = re.sub(r" simple| today", "", request)
    request = re.sub(r" for the common single-proxy case,?", "", request)
    dirs = sorted(
        {p.split("/")[0] for p in [*s["touches"].get("part-4", []), *s["withheld"]] if "/" in p}
        | {p.split("/")[0] for b in s["touches"].values() for p in b if "/" in p}
    )
    return dict(
        n=n,
        request=request,
        dirs=dirs,
        tasks=[task(a["branch"]) for a in s["agents"]],
        order={"worktree": merged(wt), "quilt": merged(qu)},
        wt_mb=wt["disk_mb"],
        q_mb=qu["disk_mb"],
        seconds=[seconds.get(i) for i in range(n)] if installed else None,
        install=installed,
        nothing=nothing,
        signature=sig.group(1) if sig else None,
        marker=mark.group(1) if mark else None,
        ptype=ptype.group(1) if ptype and on_clients else None,
        patches=int(patches_n.group(1)) if patches_n else None,
        checks=checked_outline and checked_merges and plain,
        accepted=wt["merges_refused"] == 0 and qu["merges_refused"] == 0,
        passed=(qu["judged"]["passed"], qu["judged"]["total"]) if same else None,
    )


class Reel:
    """A picture whose parts appear at set times in a looping CSS timeline, and sit complete when motion is off."""

    def __init__(self, p: Page) -> None:
        self.p, self.css, self.count = p, [], 0

    def pct(self, t: float) -> str:
        return f"{100 * min(max(t, 0), HERO_CYCLE) / HERO_CYCLE:.3f}%"

    def layer(self, a: float, b: float | None, draw, fade: float = HERO_FADE) -> None:
        """What `draw` adds, shown from a. With b it is hidden again at b; without, it stays."""
        p, pct = self.p, self.pct
        start = len(p.out)
        draw()
        items = p.out[start:]
        del p.out[start:]
        self.count += 1
        ident = f"h{self.count}"
        if b is None:
            frames = f"0%,{pct(a)}{{opacity:0}}{pct(a + fade)},100%{{opacity:1}}"
            base = ""
        else:
            frames = (
                f"0%,{pct(a)}{{opacity:0}}{pct(a + fade)},{pct(b)}{{opacity:1}}"
                f"{pct(b + HERO_CUT)},100%{{opacity:0}}"
            )
            base = "opacity:0;"
        self.css.append(
            f"@keyframes {ident}{{{frames}}}"
            f"#{ident}{{{base}animation:{ident} {HERO_CYCLE}s linear infinite}}"
        )
        p.out.append(f'<g id="{ident}">{"".join(items)}</g>')

    def grow(self, a: float, b: float, x, y, w, h, tone: str) -> None:
        """A bar that lengthens from its left end between a and b and stays."""
        self.count += 1
        ident = f"h{self.count}"
        self.css.append(
            f"@keyframes {ident}{{0%,{self.pct(a)}{{transform:scaleX(0)}}"
            f"{self.pct(b)},100%{{transform:scaleX(1)}}}}"
            f"#{ident}{{transform-box:fill-box;transform-origin:0 50%;"
            f"animation:{ident} {HERO_CYCLE}s linear infinite}}"
        )
        self.p.out.append(
            f'<rect id="{ident}" x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="{h / 2}" '
            f'fill="{self.p.ink[tone]}"/>'
        )

    def counter(self, a: float, b: float, mb: int, draw) -> None:
        """A figure that counts up to mb in steps between a and b and stays."""
        steps = max(1, min(10, mb))
        values = list(dict.fromkeys([0] + [round(mb * (j + 1) / steps) for j in range(steps)]))
        times = [a + (b - a) * j / len(values) for j in range(len(values))] + [b]
        for j, v in enumerate(values):
            last = j == len(values) - 1
            self.layer(times[j], None if last else times[j + 1], lambda v=v: draw(v), 0.01)

    def finish(self, stage: int, w: int, h: int, label: str) -> str:
        """Wrap everything drawn since `stage` so the loop fades out and restarts from blank."""
        p = self.p
        items = p.out[stage:]
        del p.out[stage:]
        p.out.append(f'<g id="stage">{"".join(items)}</g>')
        self.css.append(
            f"@keyframes stage{{0%,{self.pct(HERO_CYCLE - 0.4)}{{opacity:1}}100%{{opacity:0}}}}"
            f"#stage{{animation:stage {HERO_CYCLE}s linear infinite}}"
        )
        self.css.append("@media (prefers-reduced-motion: reduce){*{animation:none!important}}")
        p.out.insert(0, f"<style>{''.join(self.css)}</style>")
        return p.svg_sized(w, h, label)


def hero_label(f: dict) -> str:
    """One sentence for the picture's alt text, with the figures from the log."""
    said = (
        f"The same request, {f['request']}, given to {f['n']} agents. "
        f"With a git worktree each, there are {f['n']} full copies"
        + (", each with its dependencies installed" if f["install"] else "")
        + f", {f['wt_mb']} MB on disk. "
        f"With quilt there is one repository and {f['n']} thin views"
        + (", nothing to install" if f["nothing"] else "")
        + f", {f['q_mb']} MB on disk. "
    )
    if f["accepted"]:
        said += "Every merge was accepted in both"
        said += (
            f", and both passed {f['passed'][0]} of {f['passed'][1]} withheld tests."
            if f["passed"]
            else "."
        )
    return said


def tag(p: Page, x, y, body: str, tone: str, w: int) -> None:
    """A badge, as `badge`, at a size that reads on a phone."""
    p.box(x, y, w, 18, tone, tone, r=9)
    p.say(x + w / 2, y + 13, body, tone, 10.5, "middle", "600")


def hero_outline(p: Page, reel: Reel, f: dict, x, y, w, h, stack: bool) -> None:
    """The outline both tools start from: drawn once, across both columns."""

    def draw() -> None:
        p.box(x, y, w, h, "soft", "none", "4 3", r=6)
        head = "The outline, written once, the same for both"
        if f["patches"]:
            head += f": {f['patches']} patch"
        p.say(x + 10, y + 17, head, "soft", 11)
        size = 10.5 if stack else 11
        row = y + 36
        if f["ptype"]:
            p.code(x + 10, row, f"proxy: {f['ptype']}", "text", size, "600")
            p.say(
                x + 18 + 0.62 * size * len(f"proxy: {f['ptype']}"),
                row,
                "on Client and AsyncClient",
                "soft",
                11,
            )
            row += 18
        if f["signature"]:
            name, args = f["signature"].split("(", 1)
            if stack:
                p.code(x + 10, row, name + "(", "text", size, "600")
                p.code(x + 10, row + 15, "    " + args, "text", size, "600")
                row += 15
            else:
                p.code(x + 10, row, f["signature"], "text", size, "600")
        if f["marker"]:
            if stack:
                p.code(x + 10, row + 17, "# " + f["marker"], "stitch", size)
            else:
                p.code(
                    x + 10 + 6.6 * (len(f["signature"] or "") + 3),
                    row,
                    "# " + f["marker"],
                    "stitch",
                    size,
                )

    reel.layer(HERO_OUTLINE, None, draw)


def hero_states(p, reel, f, arm: str, i: int, task_row, badge_at) -> None:
    """The three states of one agent's part: filling from HERO_FILL, merged at its turn in the order."""
    done = HERO_MERGE + HERO_STEP * f["order"][arm].index(i)
    reel.layer(HERO_FILL, done, lambda: task_row("thread"))
    reel.layer(done, None, lambda: task_row("merge"))
    reel.layer(HERO_FILL, done, lambda: badge_at("filling", "thread"))
    reel.layer(done, None, lambda: badge_at(f"merged {ordinal(f['order'][arm].index(i))}", "merge"))


def hero_notes(f: dict) -> list[str]:
    notes = []
    if f["accepted"] and f["passed"]:
        notes.append(
            f"Both: every merge accepted, {f['passed'][0]} of {f['passed'][1]} withheld tests pass."
        )
    if f["checks"]:
        notes.append(
            "quilt also ran its check on the outline before any agent started, "
            "and on each merge before it landed."
        )
    return notes


def hero(data: dict, mode: str) -> str:
    """The README's opening picture, wide: one request, four agents, a worktree each against quilt.

    It plays once through and loops about every 16 s: the outline, the branching out, the
    agents' parts, the merges, and a last frame held for 4 s. Every name and figure is read from
    the httpx run in results-real.json, and no time is shown but each install's. With motion off
    the picture is the last frame.
    """
    f = hero_facts(data)
    n, dirs = f["n"], f["dirs"]
    p, reel = Page(mode), None
    reel = Reel(p)
    left, right, cw, pitch, y0 = 0, 460, 102, 112, 140
    # the request, and the two columns' names: always there
    p.box(0, 0, W, 30, "grid", "surface", r=6, opacity=1)
    p.chip(8, 4, "Request", 66)
    p.code(86, 19, f["request"], "text", 11.5)
    p.chip(W - 82, 4, f"{n} agents", 74)
    p.say(left, 128, "git worktree", "text", 15, weight="600")
    p.say(right, 128, "quilt", "text", 15, weight="600")
    p.line(450, 116, 450, 400, "grid")
    stage = len(p.out)
    hero_outline(p, reel, f, 0, 40, W, 66 if f["ptype"] else 50, False)

    # --- left: a full copy each ---
    for i in range(n):
        x = left + i * pitch
        t = HERO_BRANCH + 0.35 * i

        def copy(x=x, i=i) -> None:
            p.box(x, y0, cw, 158, "grid", "panel", r=6, opacity=1)
            p.say(x + 8, y0 + 16, f"Agent {i + 1}", "soft", 11)
            names = [f["tasks"][i], *[d + "/" for d in dirs]]
            for k, name in enumerate(names):
                p.box(x + 4, y0 + 24 + 22 * k, cw - 8, 18, "grid", "surface", r=4, opacity=1)
                p.code(x + 8, y0 + 37 + 22 * k, name, "text", 10, "600" if k == 0 else "400")

        reel.layer(t, None, copy)
        if f["install"]:
            k = len(dirs) + 1

            def venv(x=x, i=i, k=k) -> None:
                p.box(x + 4, y0 + 24 + 22 * k, cw - 8, 18, "run", "run", r=4, opacity=0.2)
                p.code(x + 9, y0 + 37 + 22 * k, ".venv/", "text", 10.5)
                p.say(x + cw - 9, y0 + 37 + 22 * k, f"{f['seconds'][i]:.1f} s", "text", 10.5, "end")

            reel.layer(HERO_INSTALL + 0.3 * i, None, venv)
        hero_states(
            p,
            reel,
            f,
            "worktree",
            i,
            lambda tone, x=x: p.box(x + 4, y0 + 24, cw - 8, 18, tone, tone, r=4),
            lambda word, tone, x=x: tag(p, x + 4, y0 + 134, word, tone, cw - 8),
        )

    # --- right: one repository, a thin view each ---
    strip_h, vy = 56, 224

    def repo() -> None:
        p.box(right, y0, 442, strip_h, "grid", "panel", r=6, opacity=1)
        p.say(right + 10, y0 + 17, "one repository", "soft", 11)
        names = [d + "/" for d in dirs] + [".venv/"]
        for k, name in enumerate(names):
            p.box(right + 10 + 108 * k, y0 + 27, 100, 20, "grid", "surface", r=4, opacity=1)
            p.code(right + 18 + 108 * k, y0 + 41, name, "text", 10.5)

    reel.layer(HERO_BRANCH, None, repo)
    for i in range(n):
        x = right + i * pitch
        t = HERO_BRANCH + 0.4 + 0.35 * i
        reel.layer(
            t,
            None,
            lambda x=x: p.line(right + 221, y0 + strip_h, x + cw / 2, vy, "quilt", "3 3"),
        )

        def view(x=x, i=i) -> None:
            p.say(x + 8, vy + 16, f"Agent {i + 1}", "soft", 11)
            p.box(x + 4, vy + 24, cw - 8, 18, "grid", "surface", r=4, opacity=1)
            p.code(x + 8, vy + 37, f["tasks"][i], "text", 10, "600")

        done = HERO_MERGE + HERO_STEP * f["order"]["quilt"].index(i)
        reel.layer(t, HERO_FILL, lambda x=x: p.box(x, vy, cw, 74, "quilt", "quilt", r=6))
        reel.layer(HERO_FILL, done, lambda x=x: p.box(x, vy, cw, 74, "thread", "thread", r=6))
        reel.layer(done, None, lambda x=x: p.box(x, vy, cw, 74, "merge", "merge", r=6))
        reel.layer(t, None, view)
        hero_states(
            p,
            reel,
            f,
            "quilt",
            i,
            lambda tone, x=x: p.box(x + 4, vy + 24, cw - 8, 18, tone, tone, r=4),
            lambda word, tone, x=x: tag(p, x + 4, vy + 50, word, tone, cw - 8),
        )

    # --- captions, five words at most, in step in both columns ---
    def caption(x: float, words: str) -> None:
        p.say(x, 324, words, "text", 14, weight="600")

    for x, rows in (
        (
            left,
            [
                (HERO_BRANCH, HERO_INSTALL, f"{n} full copies" if n != 4 else "Four full copies"),
                (HERO_INSTALL, HERO_FILL, "Installing in each copy" if f["install"] else ""),
            ],
        ),
        (
            right,
            [
                (HERO_BRANCH, HERO_INSTALL, "Four thin views" if n == 4 else f"{n} thin views"),
                (HERO_INSTALL, HERO_FILL, "Nothing to install" if f["nothing"] else ""),
            ],
        ),
    ):
        for a, b, words in rows:
            if words:
                reel.layer(a, b, lambda w=words, x=x: caption(x, w))
        reel.layer(HERO_FILL, HERO_MERGE, lambda x=x: caption(x, "Each fills its part"))
        reel.layer(HERO_MERGE, HERO_LAST, lambda x=x: caption(x, "Each merges when done"))
        reel.layer(HERO_LAST, None, lambda x=x: caption(x, f"All {n} merged"))

    # --- disk: one scale for both, counting up ---
    scale = max(f["wt_mb"], f["q_mb"], 1)
    for x, mb, tone, end in (
        (left, f["wt_mb"], "run", HERO_BRANCH + 3.2),
        (right, f["q_mb"], "quilt", HERO_BRANCH + 3.2 * f["q_mb"] / scale + 0.8),
    ):

        def figure(v: int, x=x, tone=tone) -> None:
            p.say(x, 376, f"{v} MB", tone, 38, weight="700")
            p.say(x + 150, 376, f"on disk for {n} agents", "soft", 12)

        reel.layer(HERO_BRANCH, None, lambda x=x: p.box(x, 388, 442, 10, "grid", r=5))
        reel.counter(HERO_BRANCH, end, mb, figure)
        reel.grow(HERO_BRANCH, end, x, 388, 442 * mb / scale, 10, tone)

    # --- the last frame: what stays ---
    if f["install"]:
        reel.layer(
            HERO_LAST,
            None,
            lambda: p.say(left, 432, f"installed {n} times", "run", 24, weight="600"),
        )
    if f["nothing"]:
        reel.layer(
            HERO_LAST,
            None,
            lambda: p.say(right, 432, "nothing to install", "quilt", 24, weight="600"),
        )
    y = 462
    for line in hero_notes(f):
        reel.layer(
            HERO_LAST + 0.3,
            None,
            lambda line=line, y=y: p.say(450, y, line, "soft", 11.5, "middle"),
        )
        y += 18
    return reel.finish(stage, W, y - 4, hero_label(f))


def hero_tall(data: dict, mode: str) -> str:
    """The same story for a phone: 360 units wide, the two tools stacked, same timeline."""
    f = hero_facts(data)
    n, dirs = f["n"], f["dirs"]
    p = Page(mode)
    reel = Reel(p)
    w = 360
    lines = textwrap.wrap(f["request"], 50)
    p.box(0, 0, w, 30 + 15 * len(lines), "grid", "surface", r=6, opacity=1)
    p.chip(8, 5, "Request", 66)
    p.chip(w - 82, 5, f"{n} agents", 74)
    for j, line in enumerate(lines):
        p.code(10, 46 + 15 * j, line, "text", 10.5)
    top = 40 + 15 * len(lines)
    stage = len(p.out)
    oh = 46 + (18 if f["ptype"] else 0) + (15 if f["signature"] else 0) + 17
    hero_outline(p, reel, f, 0, top, w, oh, True)

    def head(y: float, name: str) -> None:
        p.say(0, y, name, "text", 15, weight="600")

    def disk(y: float, mb: int, tone: str, end: float, scale: int) -> None:
        def figure(v: int) -> None:
            p.say(0, y + 24, f"{v} MB", tone, 26, weight="700")
            p.say(100, y + 24, f"on disk for {n} agents", "soft", 11.5)

        reel.layer(HERO_BRANCH, None, lambda: p.box(0, y + 32, w, 8, "grid", r=4))
        reel.counter(HERO_BRANCH, end, mb, figure)
        reel.grow(HERO_BRANCH, end, 0, y + 32, w * mb / scale, 8, tone)

    def captions(y: float, rows: list[tuple[float, float | None, str]]) -> None:
        for a, b, words in rows:
            if words:
                reel.layer(a, b, lambda wd=words: p.say(w, y, wd, "text", 12.5, "end", "600"))

    scale = max(f["wt_mb"], f["q_mb"], 1)
    # --- git worktree ---
    y = top + oh + 22
    head(y, "git worktree")
    captions(
        y,
        [
            (HERO_BRANCH, HERO_INSTALL, "Four full copies" if n == 4 else f"{n} full copies"),
            (HERO_INSTALL, HERO_FILL, "Installing in each" if f["install"] else ""),
            (HERO_FILL, HERO_MERGE, "Each fills its part"),
            (HERO_MERGE, HERO_LAST, "Each merges when done"),
            (HERO_LAST, None, f"All {n} merged"),
        ],
    )
    row_h, pitch = 50, 56
    for i in range(n):
        ry = y + 12 + pitch * i
        t = HERO_BRANCH + 0.35 * i

        def copy(ry=ry, i=i) -> None:
            p.box(0, ry, w, row_h, "grid", "panel", r=6, opacity=1)
            p.say(8, ry + 17, f"Agent {i + 1}", "soft", 11)
            p.code(64, ry + 17, f["tasks"][i], "text", 10.5, "600")
            x = 8
            for d in dirs:
                cwid = 12 + 6.4 * (len(d) + 1)
                p.box(x, ry + 26, cwid, 18, "grid", "surface", r=4, opacity=1)
                p.code(x + 6, ry + 39, d + "/", "text", 10.5)
                x += cwid + 4

        reel.layer(t, None, copy)
        if f["install"]:
            x = 8 + sum(12 + 6.4 * (len(d) + 1) + 4 for d in dirs)

            def venv(ry=ry, i=i, x=x) -> None:
                p.box(x, ry + 26, 120, 18, "run", "run", r=4, opacity=0.2)
                p.code(x + 6, ry + 39, ".venv/", "text", 10.5)
                p.say(x + 114, ry + 39, f"{f['seconds'][i]:.1f} s", "text", 10.5, "end")

            reel.layer(HERO_INSTALL + 0.3 * i, None, venv)
        hero_states(
            p,
            reel,
            f,
            "worktree",
            i,
            lambda tone, ry=ry: p.box(0, ry, w, row_h, tone, tone, r=6),
            lambda word, tone, ry=ry: tag(p, w - 96, ry + 5, word, tone, 88),
        )
    y = y + 12 + pitch * n + 4
    disk(y, f["wt_mb"], "run", HERO_BRANCH + 3.2, scale)

    # --- quilt ---
    y += 56
    head(y, "quilt")
    captions(
        y,
        [
            (HERO_BRANCH, HERO_INSTALL, "Four thin views" if n == 4 else f"{n} thin views"),
            (HERO_INSTALL, HERO_FILL, "Nothing to install" if f["nothing"] else ""),
            (HERO_FILL, HERO_MERGE, "Each fills its part"),
            (HERO_MERGE, HERO_LAST, "Each merges when done"),
            (HERO_LAST, None, f"All {n} merged"),
        ],
    )

    def repo(ry: float = y + 12) -> None:
        p.box(0, ry, w, 54, "grid", "panel", r=6, opacity=1)
        p.say(8, ry + 17, "one repository", "soft", 11)
        cwid = (w - 16 - 6 * len(dirs)) / (len(dirs) + 1)
        for k, name in enumerate([d + "/" for d in dirs] + [".venv/"]):
            p.box(8 + (cwid + 6) * k, ry + 26, cwid, 20, "grid", "surface", r=4, opacity=1)
            p.code(14 + (cwid + 6) * k, ry + 40, name, "text", 10.5)

    reel.layer(HERO_BRANCH, None, repo)
    vy0 = y + 12 + 54 + 14
    vpitch = 36
    spine_x = 10
    reel.layer(
        HERO_BRANCH + 0.4,
        None,
        lambda: p.line(spine_x, vy0 - 14, spine_x, vy0 + vpitch * (n - 1) + 14, "quilt", "3 3"),
    )
    for i in range(n):
        vy = vy0 + vpitch * i
        t = HERO_BRANCH + 0.4 + 0.35 * i
        done = HERO_MERGE + HERO_STEP * f["order"]["quilt"].index(i)

        def view(vy=vy, i=i) -> None:
            p.line(spine_x, vy + 14, 22, vy + 14, "quilt", "3 3")
            p.say(30, vy + 19, f"Agent {i + 1}", "soft", 11)
            p.code(88, vy + 19, f["tasks"][i], "text", 10.5, "600")

        reel.layer(t, HERO_FILL, lambda vy=vy: p.box(22, vy, w - 22, 28, "quilt", "quilt", r=6))
        reel.layer(
            HERO_FILL, done, lambda vy=vy: p.box(22, vy, w - 22, 28, "thread", "thread", r=6)
        )
        reel.layer(done, None, lambda vy=vy: p.box(22, vy, w - 22, 28, "merge", "merge", r=6))
        reel.layer(t, None, view)
        hero_states(
            p,
            reel,
            f,
            "quilt",
            i,
            lambda tone: None,
            lambda word, tone, vy=vy: tag(p, w - 96, vy + 5, word, tone, 88),
        )
    y = vy0 + vpitch * n
    disk(y, f["q_mb"], "quilt", HERO_BRANCH + 3.2 * f["q_mb"] / scale + 0.8, scale)

    # --- the last frame: the two figures and what each needed, side by side ---
    y += 56
    tiles = (
        (0, "git worktree", "run", f["wt_mb"], f"installed {n} times" if f["install"] else ""),
        (186, "quilt", "quilt", f["q_mb"], "nothing to install" if f["nothing"] else ""),
    )
    for x, name, tone, mb, said in tiles:

        def tile(x=x, name=name, tone=tone, mb=mb, said=said) -> None:
            p.box(x, y, 174, 86, tone, tone, r=8, opacity=0.1)
            p.say(x + 12, y + 18, name, "soft", 11)
            p.say(x + 12, y + 52, f"{mb} MB", tone, 32, weight="700")
            p.say(x + 12, y + 74, said, tone, 14, weight="600")

        reel.layer(HERO_LAST, None, tile)
    y += 86 + 18
    for note in hero_notes(f):
        for line in textwrap.wrap(note, 56):
            reel.layer(
                HERO_LAST + 0.3,
                None,
                lambda line=line, y=y: p.say(w / 2, y, line, "soft", 11, "middle"),
            )
            y += 15
        y += 4
    return reel.finish(stage, w, y, hero_label(f))


PICTURES = {
    "hero": hero,
    "hero-tall": hero_tall,
    "request": request,
    "flow": flow,
    "flow-tall": flow_tall,
    "topology": topology,
    "patches": patches_picture,
    "views": views,
    "bodies": bodies,
    "conflict": conflict,
    "breaks": breaks,
    "tracked": tracked,
    "done": done,
}

if __name__ == "__main__":
    images = Path(sys.argv[1])
    data = json.loads((images.parent / "pages" / "results-live.json").read_text())
    data["real"] = json.loads((images.parent / "pages" / "results-real.json").read_text())
    for mode in INK:
        for name, draw in PICTURES.items():
            (images / f"{name}-{mode}.svg").write_text(draw(data, mode))
