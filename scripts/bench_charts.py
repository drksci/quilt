"""Draw the benchmark's charts as SVG, in a light and a dark version.

The timelines are replays: each bar grows when its step happened and for as
long as it took, at real speed, on a loop. Where the reader has asked for
reduced motion, they are drawn complete and still.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

INK = {
    "light": {
        "text": "#191919",
        "soft": "#666666",
        "grid": "#e7e7e7",
        "rest": "#b9b9b9",
        "setup": "#f47230",
        "work": "#257de0",
        "merge": "#00b894",
        "bad": "#dc3c3d",
        "good": "#0aac23",
    },
    "dark": {
        "text": "#efefef",
        "soft": "#9c9c9c",
        "grid": "#303030",
        "rest": "#6b6b6b",
        "setup": "#e76624",
        "work": "#338ced",
        "merge": "#00a888",
        "bad": "#dc3c3d",
        "good": "#0aac23",
    },
}
KIND = {
    "workspace": "setup",
    "declare": "work",
    "fill": "work",
    "merge": "merge",
    "reserve": "rest",
    "settle": "bad",
}
LEGEND = [
    ("setup", "set up the workspace"),
    ("work", "edit and run the tests"),
    ("merge", "merge"),
    ("bad", "× refused, or settled by hand"),
]
ARMS = (("worktree", "A worktree per agent"), ("quilt", "quilt"))
FONT = "font-family=\"-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif\""


def text(x, y, body, ink, size=12, anchor="start", weight="400") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{ink}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}">{escape(str(body))}</text>'
    )


def timeline(scenario: dict, mode: str) -> str:
    ink = INK[mode]
    left, width, right, row = 132, 640, 88, 20
    longest = max(scenario[a]["wall_seconds"] for a, _ in ARMS)
    scale = width / (longest * 1.04)
    cycle = longest + 2.5  # seconds for one replay, with a pause at the end
    out, styles, y = [], [], 76
    out.append(text(0, 15, scenario["title"], ink["text"], 14, weight="600"))
    for x, (kind, label) in zip((0, 160, 325, 395), LEGEND, strict=True):
        out.append(f'<rect x="{x}" y="30" width="10" height="10" rx="2" fill="{ink[kind]}"/>')
        out.append(text(x + 15, 39, label, ink["soft"], 11))
    n = 0
    for arm, label in ARMS:
        steps = [s for s in scenario[arm]["steps"] if s["phase"] in KIND]
        agents = [a["branch"] for a in scenario["agents"]]
        lanes = sorted(
            {s["who"] for s in steps}, key=lambda who: agents.index(who) if who in agents else -1
        )
        out.append(text(0, y, label, ink["text"], 12, weight="600"))
        end = scenario[arm]["wall_seconds"]
        verdict = "main line passes" if scenario[arm]["main_passes"] else "main line FAILS"
        out.append(
            text(
                left + width + right,
                y,
                f"{end:.1f} s · {verdict}",
                ink["text"] if scenario[arm]["main_passes"] else ink["bad"],
                12,
                "end",
                "600",
            )
        )
        y += 8
        for lane in lanes:
            out.append(
                f'<line x1="{left}" x2="{left + width}" y1="{y + row / 2}" y2="{y + row / 2}" stroke="{ink["grid"]}"/>'
            )
            out.append(text(left - 10, y + row / 2 + 4, lane, ink["soft"], 11, "end"))
            for s in (s for s in steps if s["who"] == lane):
                bad = not s["ok"] or s["phase"] == "settle"
                x = left + s["start"] * scale
                w = max(5.0, s["seconds"] * scale - 2)  # the gap of 2 keeps touching bars apart
                a, b = (
                    100 * s["start"] / cycle,
                    100 * (s["start"] + max(s["seconds"], 0.08)) / cycle,
                )
                n += 1
                styles.append(
                    f"@keyframes k{n}{{0%,{a:.2f}%{{transform:scaleX(0)}}{b:.2f}%,100%{{transform:scaleX(1)}}}}"
                    f"#b{n}{{animation:k{n} {cycle:.2f}s linear infinite}}"
                )
                out.append(
                    f'<rect id="b{n}" class="bar" x="{x:.1f}" y="{y + 4}" width="{w:.1f}" height="{row - 8}" '
                    f'rx="3" fill="{ink["bad"] if bad else ink[KIND[s["phase"]]]}"/>'
                )
                if bad:  # the mark appears with its bar
                    styles.append(
                        f"@keyframes x{n}{{0%,{a:.2f}%{{opacity:0}}{b:.2f}%,100%{{opacity:1}}}}"
                        f"#x{n}{{animation:x{n} {cycle:.2f}s linear infinite}}"
                    )
                    mark = text(x + w / 2, y + 2, "×", ink["bad"], 11, "middle", "700")
                    out.append(mark.replace("<text ", f'<text id="x{n}" class="mark" '))
            y += row
        y += 26
    axis = y - 14
    for tick in range(0, int(longest) + 1):
        x = left + tick * scale
        out.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{axis - 4}" y2="{axis}" stroke="{ink["soft"]}"/>'
        )
        out.append(text(x, axis + 13, f"{tick} s", ink["soft"], 10, "middle"))
    out.append(
        f'<line x1="{left}" x2="{left + width}" y1="{axis}" y2="{axis}" stroke="{ink["grid"]}"/>'
    )
    sweep = 100 * longest / cycle
    styles.append(
        f"@keyframes now{{0%{{transform:translateX(0)}}{sweep:.2f}%,100%{{transform:translateX({longest * scale:.1f}px)}}}}"
        f"#now{{animation:now {cycle:.2f}s linear infinite}}"
    )
    out.append(
        f'<line id="now" x1="{left}" x2="{left}" y1="60" y2="{axis}" stroke="{ink["soft"]}" stroke-width="1"/>'
    )
    styles.append(
        ".bar{transform-box:fill-box;transform-origin:left center}"
        "@media (prefers-reduced-motion: reduce){.bar,.mark,#now{animation:none!important}#now{display:none}}"
    )
    total = left + width + right
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {axis + 22}" width="{total}" {FONT} role="img" '
        f'aria-label="{escape(scenario["title"])}: replay of every step, a worktree per agent above and quilt below">'
        f"<style>{''.join(styles)}</style>{''.join(out)}</svg>\n"
    )


def summary(scenarios: list[dict], mode: str) -> str:
    ink = INK[mode]
    measures = [
        ("wall_seconds", "Time to all merged", "{:.1f} s"),
        ("disk_mb", "Disk for workspaces", "{} MB"),
        ("merges_refused", "Conflicting or refused merges", "{}"),
    ]
    left, col, gap, row = 218, 150, 44, 56
    out = [text(0, 16, "Four agents on flask, at once", ink["text"], 13, weight="600")]
    for x, (kind, label) in zip(
        (left + 300, left + 470), (("rest", "a worktree per agent"), ("work", "quilt")), strict=True
    ):
        out.append(f'<rect x="{x}" y="7" width="10" height="10" rx="2" fill="{ink[kind]}"/>')
        out.append(text(x + 15, 16, label, ink["soft"], 11))
    for i, (_, label, _) in enumerate(measures):
        out.append(text(left + i * (col + gap), 46, label, ink["soft"], 11))
    out.append(text(left + 3 * (col + gap), 46, "Main line at the end", ink["soft"], 11))
    for r, s in enumerate(scenarios):
        y = 62 + r * row
        out.append(
            f'<line x1="0" x2="{left + 3 * (col + gap) + 130}" y1="{y - 6}" y2="{y - 6}" stroke="{ink["grid"]}"/>'
        )
        words, lines, line = s["title"].split(), [], ""
        for word in words:
            if len(line) + len(word) > 28:
                lines.append(line.strip())
                line = ""
            line += word + " "
        lines.append(line.strip())
        for j, part in enumerate(lines[:3]):
            out.append(text(0, y + 12 + j * 14, part, ink["text"], 12))
        for i, (field, _, shape) in enumerate(measures):
            top = max(max(sc[a][field] for a, _ in ARMS) for sc in scenarios) or 1
            for k, (arm, kind) in enumerate((("worktree", "rest"), ("quilt", "work"))):
                value = s[arm][field]
                w = max(2.0, (col - 52) * value / top)
                x, by = left + i * (col + gap), y + 2 + k * 18
                out.append(
                    f'<rect class="grow" x="{x}" y="{by}" width="{w:.1f}" height="12" rx="3" fill="{ink[kind]}"/>'
                )
                out.append(text(x + w + 6, by + 10, shape.format(value), ink["text"], 11))
        for k, (arm, _) in enumerate(ARMS):
            ok = s[arm]["main_passes"]
            x, by = left + 3 * (col + gap), y + 12 + k * 18
            out.append(
                text(x, by, "✓" if ok else "×", ink["good"] if ok else ink["bad"], 13, weight="700")
            )
            out.append(
                text(
                    x + 16,
                    by,
                    "tests pass" if ok else "tests fail",
                    ink["text"],
                    11,
                    weight="400" if ok else "600",
                )
            )
    total, height = left + 3 * (col + gap) + 130, 62 + len(scenarios) * row
    style = (
        ".grow{transform-box:fill-box;transform-origin:left center;animation:grow 1.2s ease-out both}"
        "@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
        "@media (prefers-reduced-motion: reduce){.grow{animation:none}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {height}" width="{total}" {FONT} role="img" '
        f'aria-label="Summary of four scenarios: time, disk, conflicting merges and whether the main line passes, '
        f'for a worktree per agent and for quilt">'
        f"<style>{style}</style>{''.join(out)}</svg>\n"
    )


def write(scenarios: list[dict], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for mode in INK:
        (folder / f"summary-{mode}.svg").write_text(summary(scenarios, mode))
        for s in scenarios:
            (folder / f"{s['key']}-{mode}.svg").write_text(timeline(s, mode))


def picture(name: str, alt: str, base: str) -> str:
    """Markup that shows the light or the dark drawing to suit the reader's theme."""
    return (
        f'<picture><source media="(prefers-color-scheme: dark)" srcset="{base}/{name}-dark.svg">'
        f'<img alt="{escape(alt)}" src="{base}/{name}-light.svg"></picture>'
    )
