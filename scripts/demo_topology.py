"""Draw the README's still pictures: the shape, the patches, the agents' views, the two kinds of merge, and a patch that moves.

    uv run python scripts/demo_topology.py docs/img

Each picture is one idea and does not move, because what it shows does not change over time.
quilt is on the left wherever there is a comparison. The functions, files, figures and
messages come from the logged run in docs/pages/results-live.json, found beside the images. The hero is the exception: it comes from
the WordPress run in results-wordpress.json.
"""

from __future__ import annotations

import json
import re
import sys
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


def shown(path: str) -> str:
    """A file as the pictures name it: without the project's own `src/<package>/` prefix."""
    return re.sub(r"^src/[^/]+/", "", path)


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
    path = next(k for k in s["quilt"]["steps"][0]["files"] if k.endswith(".py"))
    p.say(0, 16, shown(path), "text", 12, weight="600")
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
    """Step 1: a request arrives, as the README quotes it, from the WordPress run."""
    run = next(s for s in data["wordpress"]["scenarios"] if s["key"] == "wp-script-tag-helper")
    words = run["request"].replace("`", "")
    helper = re.search(r"\b(wp_\w+\(\))", words)
    places = re.search(r"in (\w+) places", words)
    assert helper and places, "the request no longer names its helper and places"
    n = len(run["agents"])
    p = Page(mode)
    p.box(0, 0, 440, 56, "grid", "surface", r=12, opacity=1)
    p.code(16, 24, "write one careful helper, and use it everywhere:", "text", 11)
    p.code(16, 42, helper.group(1), "text", 11, "600")
    p.arrow(452, 500, 28)
    p.say(512, 24, f"{n} parts", "text", 12, weight="600")
    p.say(
        512, 42, f"the helper, then its callers: used in {places.group(1)} places today", "soft", 11
    )
    return p.svg(
        62,
        f"A request as it arrives, to WordPress: write one careful helper, {helper.group(1)}, and use it everywhere it is hand-written today, in {places.group(1)} places. It is split into {n} parts.",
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
    moved = shown(path.rsplit("/", 1)[0] + "/text.py")
    path = shown(path)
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


def ports(data: dict, mode: str) -> str:
    """Tests that do not collide: one machine's port shared, against a localhost each."""
    p = Page(mode)
    p.say(0, 14, "With a worktree each", "soft", 12, weight="600")
    p.say(470, 14, "With quilt", "soft", 12, weight="600")
    for i, y in enumerate((30, 84)):
        p.box(0, y, 190, 44, "grid", "surface", r=8, opacity=1)
        p.say(12, y + 19, f"Agent {i + 1}", "text", 11, weight="600")
        p.code(12, y + 35, "run the tests", "soft", 10)
        p.arrow(200, 270, y + 22, "run")
    p.box(280, 48, 150, 62, "run", "run", r=8)
    p.code(355, 76, "127.0.0.1:8000", "text", 11, "600", "middle")
    p.say(355, 96, "one port, shared", "soft", 10.5, "middle")
    p.say(0, 160, "the second run waits for the first, or fails", "soft", 11)
    for i, y in enumerate((30, 84)):
        p.box(470, y, 190, 44, "grid", "surface", r=8, opacity=1)
        p.say(482, y + 19, f"Agent {i + 1}", "text", 11, weight="600")
        p.code(482, y + 35, "run the tests", "soft", 10)
        p.arrow(670, 700, y + 22, "edit")
        p.box(710, y, 190, 44, "edit", "edit", r=8)
        p.code(805, y + 20, "127.0.0.1:8000", "text", 11, "600", "middle")
        p.say(805, y + 36, "its own localhost", "soft", 10.5, "middle")
    p.say(470, 160, "git quilt alone, and every check quilt runs, works this way", "soft", 11)
    return p.svg(
        172,
        "Two agents run the same tests. With a worktree each they share one port, 127.0.0.1:8000, so the second run waits or fails. With quilt each command has a localhost of its own.",
    )


def quiet(data: dict, mode: str) -> str:
    """You will not notice it: what quilt adds to a repository, and where."""
    p = Page(mode)
    p.say(0, 14, "Your repository", "soft", 12, weight="600")
    p.say(470, 14, "Inside .git", "soft", 12, weight="600")
    p.box(0, 26, 430, 108, "grid", "surface", r=8, opacity=1)
    for i, line in enumerate(("src/", "tests/", "README.md", "no quilt file, no hook, no service")):
        p.code(14, 48 + i * 22, line, "soft" if i == 3 else "text", 11, "400" if i == 3 else "600")
    p.arrow(440, 460, 80, "soft")
    p.box(470, 26, 430, 108, "quilt", "quilt", r=8)
    for i, line in enumerate(
        (
            "refs/quilt/     assignments, plans",
            ".git/quilt/views/ one thin view per branch",
            "branches        ordinary Git branches",
            "merges          ordinary merge commits",
        )
    ):
        p.code(484, 48 + i * 22, line, "text", 10.5)
    return p.svg(
        146,
        "quilt adds no file, hook or service to the repository. Its state is in refs/quilt and .git/quilt inside .git, and its branches and merges are ordinary Git.",
    )


def wpdisk(data: dict, mode: str) -> str:
    """Disk added by four agents on each WordPress change, a worktree each against quilt."""
    rows = [
        (s["title"].removeprefix("WordPress: "), s["worktree"]["disk_mb"], s["quilt"]["disk_mb"])
        for s in data["wordpress"]["scenarios"]
    ]
    top = max(w for _, w, _ in rows)
    scale = 440 / top
    p = Page(mode)
    p.say(330, 14, "git worktree", "run", 11, weight="600")
    p.say(330 + 110, 14, "quilt", "edit", 11, weight="600")
    for i, (name, worktree, quilt) in enumerate(rows):
        y = 28 + i * 30
        p.say(0, y + 14, clip(name, 46), "text", 11)
        p.box(330, y, worktree * scale * 0.88 * 1.0, 12, "run", "run", r=2, opacity=0.9)
        p.say(330 + worktree * scale * 0.88 + 6, y + 10, f"{worktree} MB", "text", 10.5)
        p.box(330, y + 14, max(quilt * scale * 0.88, 3), 10, "edit", "edit", r=2, opacity=0.9)
        p.say(330 + max(quilt * scale * 0.88, 3) + 6, y + 23, f"{quilt} MB", "text", 10.5)
    return p.svg(
        28 + len(rows) * 30 + 6,
        "Disk added by four agents on seven WordPress changes. A worktree each adds 341 to 583 MB. quilt adds 1 MB.",
    )


PICTURES = {
    "wpdisk": wpdisk,
    "ports": ports,
    "quiet": quiet,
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
    data["wordpress"] = json.loads((images.parent / "pages" / "results-wordpress.json").read_text())
    for mode in INK:
        for name, draw in PICTURES.items():
            (images / f"{name}-{mode}.svg").write_text(draw(data, mode))
