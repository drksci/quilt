"""Draw the README's recording: one scenario replayed with quilt and with git worktree on one clock.

    uv run python scripts/demo_split.py docs/pages/results-live.json docs/img/demo.svg

The one file is drawn as its patches (dashed). As each of four agents finishes, its patch
turns into a merged body. quilt is on the left and git worktree on the right, both on the
clock along the top, which counts the real seconds of the logged run and says how much faster
than life it plays. Each side shows the command it ran, as a console. On the right the
conflicts in CHANGES.rst show up, and so does the time an agent spends settling each one.
Every line, time and name is taken from the logged steps of the run. The last frame is the
whole picture, and it is what is drawn where the reader has asked for reduced motion.
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

from bench_charts import patches
from tokens import INK as TOKENS

W, PANE, GAP, PAD, LINE = 900, 442, 16, 12, 15
TOP, BODY, ROW, FADE, CUT, HOLD = 40, 150, 38, 0.25, 0.01, 5.0
MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'
SANS = "font-family=\"-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif\""


def end(step: dict) -> float:
    return step["start"] + step["seconds"]


def clip(text: str, room: int) -> str:
    return text if len(text) <= room else text[: room - 1] + "…"


def draw(scenario: dict, mode: str = "dark") -> str:
    ink = TOKENS[mode]
    agents = [a["branch"] for a in scenario["agents"]]
    name = {branch: f"Agent {i + 1}" for i, branch in enumerate(agents)}
    plan = scenario["plan"]
    funcs = patches(scenario)
    by_agent = {a: next(f for f in funcs if f["name"] in scenario["touches"][a]) for a in agents}
    longest = max(scenario[a]["wall_seconds"] for a in ("quilt", "worktree"))
    speed = max(1, round(longest / 11))
    cycle = longest + HOLD  # seconds of the run in one loop
    css: list[str] = []
    out: list[str] = []
    count = 0

    def pct(t: float) -> str:
        return f"{100 * min(max(t, 0), cycle) / cycle:.3f}%"

    def animate(ident: str, frames: str, base: str = "") -> None:
        css.append(
            f"@keyframes {ident}{{{frames}}}#{ident}{{{base}animation:{ident} {cycle / speed:.3f}s linear infinite}}"
        )

    def between(a: float, b: float | None) -> str:
        """An id that fades in at a and shows until b (the end if b is None), and is hidden otherwise.

        It goes at b with a cut, not a fade, so a label that replaces another in the same place
        never shows over it.
        """
        nonlocal count
        count += 1
        ident = f"e{count}"
        if b is None:
            animate(ident, f"0%,{pct(a)}{{opacity:0}}{pct(a + FADE)},100%{{opacity:1}}")
        else:
            lead = "" if a <= 0 else f"0%,{pct(a)}{{opacity:0}}{pct(a + FADE)},"
            start = f"{lead}" if a > 0 else "0%,"
            animate(
                ident,
                f"{start}{pct(b)}{{opacity:1}}{pct(b + CUT)},100%{{opacity:0}}",
                base="opacity:0;",
            )
        return ident

    def group(a: float, b: float | None, body: str) -> str:
        return f'<g id="{between(a, b)}">{body}</g>'

    def rect(x, y, w, h, fill="none", stroke="none", dash="", r=4, opacity=1) -> str:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        return (
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="{r}" fill="{fill}" '
            f'fill-opacity="{opacity}" stroke="{stroke}"{d}/>'
        )

    def label(x, y, body, colour, size=11, anchor="start", weight="400", family=MONO) -> str:
        return (
            f'<text x="{x:.1f}" y="{y:.1f}" fill="{colour}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" xml:space="preserve" {family}>{escape(body)}</text>'
        )

    def box(x, y, w, h, state: str, sig: str, body: str) -> str:
        """A function: an open patch (dashed), in conflict (red), or merged (green)."""
        stroke, dash, fill, tint = {
            "patch": (ink["soft"], "4 3", "none", 1),
            "conflict": (ink["bad"], "", ink["bad"], 0.14),
            "merged": (ink["merge"], "", ink["merge"], 0.16),
        }[state]
        colour = ink["soft"] if state == "patch" else ink["text"]
        return (
            rect(x, y, w, h, fill, stroke, dash, opacity=tint)
            + label(x + 8, y + 14, clip(sig, 38), ink["text"], 10.5, weight="600")
            + label(x + 8, y + 27, clip(body, 38), colour, 10)
        )

    # ---- the clock, shared by both sides
    track_x, track_w = 78, 560
    scale = track_w / longest
    out.append(label(0, 24, "clock", ink["soft"], 11, family=SANS))
    out.append(
        f'<line x1="{track_x}" x2="{track_x + track_w}" y1="20" y2="20" stroke="{ink["grid"]}" stroke-width="2"/>'
    )
    for tick in range(0, int(longest) + 1, 10):
        x = track_x + tick * scale
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="15" y2="25" stroke="{ink["soft"]}"/>')
        out.append(label(x, 37, f"{tick} s", ink["soft"], 9, "middle", family=SANS))
    css.append(
        f"@keyframes head{{0%{{transform:translateX({-longest * scale:.1f}px)}}{pct(longest)},100%{{transform:translateX(0)}}}}"
        f"#head{{animation:head {cycle / speed:.3f}s linear infinite}}"
    )
    out.append(
        f'<line id="head" x1="{track_x + longest * scale:.1f}" x2="{track_x + longest * scale:.1f}" y1="9" y2="31" stroke="{ink["text"]}" stroke-width="2"/>'
    )
    whole = int(longest)
    # one number for each second of the run, each shown for the second it names
    css.append(
        f"@keyframes sec{{0%{{opacity:1}}{100 / cycle:.3f}%{{opacity:1}}{100 / cycle + 0.001:.3f}%,100%{{opacity:0}}}}"
        f"@keyframes last{{0%,{pct(whole)}{{opacity:0}}{pct(whole + 0.001)},100%{{opacity:1}}}}"
        ".sec{opacity:0}"
    )
    for s in range(whole + 1):
        final = s == whole
        anim = (
            f"animation:last {cycle / speed:.3f}s linear infinite"
            if final
            else f"animation:sec {cycle / speed:.3f}s linear {s / speed:.3f}s infinite"
        )
        out.append(
            f'<text class="sec" x="{track_x + track_w + 22}" y="24" fill="{ink["text"]}" font-size="14" font-weight="600" '
            f'{MONO} style="{anim}{";opacity:1" if final else ""}">{s} s</text>'
        )
    out.append(
        label(
            W,
            37,
            f"the run, played {speed}× faster",
            ink["soft"],
            10,
            "end",
            family=SANS,
        )
    )

    # ---- the two sides
    sides = (
        ("quilt", "quilt", ink["quilt"]),
        ("worktree", "git worktree", ink["run"]),
    )
    for p, (arm, title, colour) in enumerate(sides):
        ox = p * (PANE + GAP)
        steps = [s for s in scenario[arm]["steps"] if s["phase"] != "final check"]
        done = scenario[arm]["wall_seconds"]
        refused = scenario[arm]["merges_refused"]
        out.append(rect(ox, TOP, PANE, 30 + BODY + 24 + 4 * ROW + 24 + 40, ink["panel"], r=10))
        out.append(rect(ox, TOP, PANE, 4, colour, r=2))
        out.append(label(ox + PAD, TOP + 24, title, ink["text"], 14, weight="600", family=SANS))
        out.append(
            group(
                done,
                None,
                label(
                    ox + PANE - PAD,
                    TOP + 24,
                    f"done at {done:.1f} s",
                    ink["merge"],
                    12,
                    "end",
                    "600",
                    SANS,
                ),
            )
        )

        # the console
        cy = TOP + 34
        out.append(rect(ox + 6, cy, PANE - 12, BODY, ink["surface"], ink["grid"], r=6))
        rows: list[tuple[float, str, str, str, str]] = []  # when, command, colour, result, colour
        merged = [s for s in steps if s["phase"] == "merge"]
        if arm == "quilt":
            rows.append((0.0, f"$ git quilt plan {plan}.toml", "text", "", "text"))
            rows.append(
                (
                    end(next(s for s in steps if s["phase"] == "declare")),
                    f"  declared {len(funcs)} patches in demo_helpers.py",
                    "soft",
                    "",
                    "soft",
                )
            )
            reserved = [s for s in steps if s["phase"] == "reserve"]
            rows.append(
                (
                    end(reserved[-1]),
                    f"  assigned one patch to each of {len(reserved)} agents",
                    "soft",
                    "",
                    "soft",
                )
            )
            for s in merged:
                who = name.get(s["who"], s["who"])
                into = "main" if s["who"] == plan else plan
                rows.append(
                    (
                        end(s),
                        f"  {who} merged into {into}",
                        "merge" if s["ok"] else "bad",
                        "" if s["who"] != plan else ", no checks needed",
                        "soft",
                    )
                )
        else:
            made = [s for s in steps if s["phase"] == "workspace"]
            rows.append(
                (
                    max(end(s) for s in made),
                    "$ git worktree add ../agent-N && uv sync",
                    "text",
                    f"  x{len(made)}",
                    "soft",
                )
            )
            for s in merged:
                who = name.get(s["who"], s["who"])
                branch = f"agent-{who[-1]}" if s["who"] in name else s["who"]
                where = next(
                    (ln.split(" in ")[-1] for ln in s["output"].splitlines() if "CONFLICT" in ln),
                    "",
                )
                rows.append(
                    (
                        end(s),
                        f"$ git merge {branch}",
                        "text",
                        "  merged" if s["ok"] else f"  CONFLICT in {where}",
                        "merge" if s["ok"] else "bad",
                    )
                )
                for t in steps:
                    if t["phase"] == "settle" and t["who"] == s["who"]:
                        rows.append(
                            (
                                end(t),
                                f"  {who} settles the conflict, {t['seconds']:.1f} s",
                                "soft",
                                "",
                                "soft",
                            )
                        )
        rows.sort(key=lambda r: r[0])
        for i, (when, cmd, cc, res, rc) in enumerate(rows):
            line = label(ox + PAD + 4, cy + 20 + i * LINE, cmd, ink[cc], 11)
            if res:
                line = line.replace(
                    "</text>", f'<tspan fill="{ink[rc]}">{escape(res)}</tspan></text>'
                )
            out.append(group(when, None, line))

        # the file: its patches become bodies
        fy = cy + BODY + 14
        out.append(
            label(ox + PAD, fy + 4, "src/flask/demo_helpers.py", ink["text"], 11, weight="600")
        )
        fills = {s["who"]: s for s in steps if s["phase"] == "fill"}
        lands: dict[str, float] = {}
        conflicts: dict[str, tuple[float, float]] = {}
        for a in agents:
            mine = [s for s in merged if s["who"] == a]
            first_ok = next((s for s in mine if s["ok"]), None)
            bad = next((s for s in mine if not s["ok"]), None)
            settle = next((s for s in steps if s["phase"] == "settle" and s["who"] == a), None)
            if bad and settle:
                conflicts[a] = (end(bad), end(settle))
                lands[a] = end(settle)
            elif first_ok:
                lands[a] = end(first_ok)
        # quilt merges each branch into the plan, and the plan into main; the body is whole at the last
        bw = 250
        for i, a in enumerate(agents):
            y = fy + 14 + i * ROW
            fn = by_agent[a]
            out.append(rect(ox + PAD, y + 6, 58, 20, ink["surface"], ink["grid"], r=10))
            out.append(
                label(ox + PAD + 29, y + 20, name[a], ink["text"], 10, "middle", family=SANS)
            )
            bx = ox + PAD + 66
            land = lands[a]
            # the patch, then in conflict (if it was), then merged
            out.append(
                group(
                    0,
                    land if a not in conflicts else conflicts[a][0],
                    box(bx, y, bw, 32, "patch", fn["signature"] + ":", fn["standin"]),
                )
            )
            if a in conflicts:
                out.append(
                    group(
                        conflicts[a][0],
                        conflicts[a][1],
                        box(bx, y, bw, 32, "conflict", fn["signature"] + ":", fn["standin"]),
                    )
                )
            out.append(
                group(land, None, box(bx, y, bw, 32, "merged", fn["signature"] + ":", fn["body"]))
            )
            # the status column
            sx = bx + bw + 10
            fill = fills[a]
            work_to = end(fill)
            track = rect(sx, y + 12, 62, 8, ink["grid"], r=4)
            bar_id = f"p{p}{i}"
            css.append(
                f"@keyframes {bar_id}{{0%,{pct(fill['start'])}{{transform:scaleX(0)}}{pct(work_to)},100%{{transform:scaleX(1)}}}}"
                f"#{bar_id}{{transform-box:fill-box;transform-origin:left center;animation:{bar_id} {cycle / speed:.3f}s linear infinite}}"
            )
            bar = f'<rect id="{bar_id}" x="{sx}" y="{y + 12}" width="62" height="8" rx="4" fill="{colour}"/>'
            until = conflicts[a][0] if a in conflicts else land
            out.append(group(0, until, track + bar))
            out.append(
                group(0, work_to, label(sx, y + 6, "working", ink["soft"], 9.5, family=SANS))
            )
            out.append(
                group(work_to, until, label(sx, y + 6, "finished", ink["soft"], 9.5, family=SANS))
            )
            if a in conflicts:
                c0, c1 = conflicts[a]
                settle = next(s for s in steps if s["phase"] == "settle" and s["who"] == a)
                sid = f"s{p}{i}"
                css.append(
                    f"@keyframes {sid}{{0%,{pct(settle['start'])}{{transform:scaleX(0)}}{pct(c1)},100%{{transform:scaleX(1)}}}}"
                    f"#{sid}{{transform-box:fill-box;transform-origin:left center;animation:{sid} {cycle / speed:.3f}s linear infinite}}"
                )
                out.append(
                    group(
                        c0,
                        c1,
                        rect(sx, y + 12, 62, 8, ink["grid"], r=4)
                        + f'<rect id="{sid}" x="{sx}" y="{y + 12}" width="62" height="8" rx="4" fill="{ink["bad"]}"/>',
                    )
                )
                out.append(
                    group(
                        c0,
                        c1,
                        label(sx, y + 31, "× conflict", ink["bad"], 10, weight="600", family=SANS),
                    )
                )
                out.append(
                    group(c0, c1, label(sx, y + 6, "settling", ink["bad"], 9.5, family=SANS))
                )
            out.append(
                group(
                    land,
                    None,
                    label(sx, y + 18, "✓ merged", ink["merge"], 10.5, weight="600", family=SANS)
                    + (
                        label(
                            sx,
                            y + 31,
                            f"settled in {next(t for t in steps if t['phase'] == 'settle' and t['who'] == a)['seconds']:.1f} s",
                            ink["soft"],
                            9.5,
                            family=SANS,
                        )
                        if a in conflicts
                        else label(sx, y + 31, "no checks needed", ink["soft"], 9.5, family=SANS)
                        if arm == "quilt"
                        else ""
                    ),
                )
            )
        # the changelog, which every agent edits
        y = fy + 14 + 4 * ROW
        first_bad = min((c[0] for c in conflicts.values()), default=None)
        last_land = max(lands.values())
        out.append(rect(ox + PAD, y, bw + 66, 22, "none", ink["grid"], r=4))
        first_land = min(lands.values())
        out.append(
            group(
                0,
                first_bad if first_bad is not None else first_land,
                label(ox + PAD + 8, y + 15, "CHANGES.rst", ink["soft"], 10.5),
            )
        )
        if first_bad is not None:
            out.append(
                group(
                    first_bad,
                    last_land,
                    rect(ox + PAD, y, bw + 66, 22, ink["bad"], ink["bad"], r=4, opacity=0.14)
                    + label(
                        ox + PAD + 8,
                        y + 15,
                        "CHANGES.rst  <<<<<<< ======= >>>>>>>",
                        ink["text"],
                        10.5,
                    ),
                )
            )
        out.append(
            group(
                last_land if first_bad is not None else first_land,
                None,
                rect(ox + PAD, y, bw + 66, 22, ink["merge"], ink["merge"], r=4, opacity=0.16)
                + label(
                    ox + PAD + 8, y + 15, f"CHANGES.rst  +{len(agents)} lines", ink["text"], 10.5
                ),
            )
        )
        sx = ox + PAD + bw + 76
        if refused:
            times = sorted(c[0] for c in conflicts.values()) + [None]
            for k, t0 in enumerate(times[:-1]):
                word = f"{k + 1} conflict" + ("s" if k else "")
                out.append(
                    group(
                        t0,
                        times[k + 1] if k + 1 < len(conflicts) else None,
                        label(sx, y + 15, word, ink["bad"], 10.5, weight="600", family=SANS),
                    )
                )
        else:
            out.append(
                group(
                    last_land,
                    None,
                    label(sx, y + 15, "no conflict", ink["merge"], 10.5, weight="600", family=SANS),
                )
            )
        # the result
        ry = y + 46
        disk = scenario[arm]["disk_mb"]
        unit = "for four worktrees" if arm == "worktree" else "for four agents"
        out.append(
            group(
                done,
                None,
                label(
                    ox + PAD,
                    ry,
                    f"{disk} MB of disk {unit}",
                    ink["text"],
                    11,
                    weight="600",
                    family=SANS,
                ),
            )
        )
    height = TOP + 30 + BODY + 24 + 4 * ROW + 24 + 40
    css.append("@media (prefers-reduced-motion: reduce){*{animation:none!important}}")
    description = (
        f"{scenario['title']}: four agents each fill one patch of demo_helpers.py. With quilt "
        f"({scenario['quilt']['wall_seconds']:.1f} s) all four merge with no conflict. With git worktree "
        f"({scenario['worktree']['wall_seconds']:.1f} s) {scenario['worktree']['merges_refused']} merges conflict "
        "in CHANGES.rst and an agent settles each."
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" {SANS} role="img" aria-label="{escape(description)}">'
        f"<style>{''.join(css)}</style>{''.join(out)}</svg>\n"
    )


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    key = sys.argv[3] if len(sys.argv) > 3 else "fills"
    scenario = next(s for s in data["scenarios"] if s["key"] == key)
    for mode in TOKENS:
        Path(sys.argv[2]).with_name(f"{Path(sys.argv[2]).stem}-{mode}.svg").write_text(
            draw(scenario, mode)
        )
