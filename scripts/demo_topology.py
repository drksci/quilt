"""Draw the README's still pictures: the shape, the patches, the agents' views, the two kinds of merge, and a patch that moves.

    uv run python scripts/demo_topology.py docs/img

Each picture is one idea and does not move, because what it shows does not change over time.
quilt is on the left wherever there is a comparison. The functions, files, figures and
messages come from the logged run in docs/pages/results-live.json, found beside the images.
"""

from __future__ import annotations

import json
import re
import sys
from html import escape
from pathlib import Path

from bench_charts import FONT, INK, patches, text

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
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" {FONT} '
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


PICTURES = {
    "topology": topology,
    "patches": patches_picture,
    "views": views,
    "bodies": bodies,
    "conflict": conflict,
    "breaks": breaks,
    "tracked": tracked,
}

if __name__ == "__main__":
    images = Path(sys.argv[1])
    data = json.loads((images.parent / "pages" / "results-live.json").read_text())
    for mode in INK:
        for name, draw in PICTURES.items():
            (images / f"{name}-{mode}.svg").write_text(draw(data, mode))
