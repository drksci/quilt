"""The one palette. Every picture and the replay page take their colours from here.

    uv run python scripts/tokens.py docs/pages/tokens.css

A colour has one meaning everywhere it appears. Each has a step for a light
page and a step for a dark one. The set passes the colour-vision checks in
both, in the order the charts place them side by side; where two meet, a
label says which is which, so colour is never the only signal.
"""

from __future__ import annotations

import sys
from pathlib import Path

# role: (light, dark). These are GitHub's colours (Primer), so the page and the README's
# pictures sit in a GitHub page as if they belonged to it. Only the quilt mark has its own.
ROLES = {
    # what an agent is doing
    "model": ("#8250df", "#ab7df8"),  # a turn of the model (done, purple)
    "read": ("#9a6700", "#bb8009"),  # reading and searching (attention)
    "edit": ("#0969da", "#4493f8"),  # editing; also quilt itself, where two tools are compared
    "run": ("#bc4c00", "#db6d28"),  # running a command; setting up; git worktree (severe)
    # how it ended
    "merge": ("#1a7f37", "#3fb950"),  # landed; filled (success)
    "bad": ("#d1242f", "#f85149"),  # a conflict, a refusal, a failing test (danger)
    "good": ("#1a7f37", "#3fb950"),  # a passing test; only ever beside the word
    # the page
    "text": ("#1f2328", "#f0f6fc"),
    "soft": ("#59636e", "#9198a1"),
    "grid": ("#d1d9e0", "#3d444d"),
    "panel": ("#f6f8fa", "#151b23"),
    "surface": ("#ffffff", "#0d1117"),
    "mark": ("#fff8c5", "#3a2d00"),
    # quilt's own colours, from its mark, in shades that read as text. They are for pictures of
    # what quilt does. Panels, tables, badges and links keep GitHub's colours above.
    "quilt": ("#7c3aed", "#a78bfa"),  # a view, a patch, an agent's layer (the purple thread)
    "thread": ("#0e7490", "#19c8e6"),  # work in progress on a patch (the cyan thread)
    "stitch": ("#d6247f", "#ff4fa3"),  # the quilt:patch comment itself (the pink thread)
}
# older names still used by some drawings
ALIAS = {"work": "edit", "setup": "run", "rest": "run"}
INK = {
    mode: {
        **{role: steps[i] for role, steps in ROLES.items()},
        **{old: ROLES[new][i] for old, new in ALIAS.items()},
    }
    for i, mode in enumerate(("light", "dark"))
}


# A flame graph is coloured by depth, not by role: embers at the base, flame at the tips.
# (colour, the colour of text on it)
FLAME = [
    ("#4a1d96", "#ffffff"),
    ("#8f1fa3", "#ffffff"),
    ("#c21f6b", "#ffffff"),
    ("#e0432f", "#ffffff"),
    ("#ef7f1a", "#17143a"),
    ("#f5b81f", "#17143a"),
]


def css() -> str:
    def block(mode: str) -> str:
        return " ".join(f"--{role}: {value};" for role, value in INK[mode].items())

    return (
        "/* Written by scripts/tokens.py. Change the colours there. */\n"
        f":root {{ color-scheme: light dark; {block('light')} }}\n"
        f"@media (prefers-color-scheme: dark) {{ :root {{ {block('dark')} }} }}\n"
        + ":root { "
        + " ".join(f"--mark-{i + 1}: {c};" for i, c in enumerate(MARK.values()))
        + " "
        + " ".join(f"--flame-{i}: {c}; --on-flame-{i}: {t};" for i, (c, t) in enumerate(FLAME))
        + " }\n"
    )


# The icons, drawn on a 16 by 16 grid. Each takes the colour of the text around it, so
# the place that uses one gives it a role's colour. The quilt mark alone has colours of
# its own.
STROKE = (
    'fill="none" stroke="currentColor" stroke-width="1.5" '
    'stroke-linecap="round" stroke-linejoin="round"'
)


def _line(d: str, more: str = "") -> str:
    return f'<path d="{d}" {STROKE}{more}/>'


def _dots(*at: tuple[float, float]) -> str:
    return "".join(f'<circle cx="{x}" cy="{y}" r="1.8" {STROKE}/>' for x, y in at)


_SPARK = (
    "M8 1.8c.6 3.6 2.6 5.6 6.2 6.2-3.6.6-5.6 2.6-6.2 6.2"
    "-.6-3.6-2.6-5.6-6.2-6.2 3.6-.6 5.6-2.6 6.2-6.2Z"
)
_STITCH = (
    '<path d="M5 8h6M8 5v6" fill="none" stroke="var(--surface, #fff)" '
    'stroke-width="1.2" stroke-linecap="round" stroke-dasharray="1.2 1.6"/>'
)


def _ring(x: float, y: float) -> str:
    """A hole as a point on a thread: an open, dashed knot."""
    return (
        f'<circle cx="{x}" cy="{y}" r="2" fill="none" stroke="currentColor" '
        'stroke-width="1.4" stroke-dasharray="1.6 1.3"/>'
    )


def _knots(*at: tuple[float, float]) -> str:
    return "".join(f'<circle cx="{x}" cy="{y}" r="2" fill="currentColor"/>' for x, y in at)


_JOIN = _line("M3.2 4C8.4 4 7 8 11 8M3.2 12C8.4 12 7 8 11 8") + _knots((3.2, 4), (3.2, 12))
ICONS = {
    # What quilt does, drawn as Git draws a branch or a merge: knots on threads.
    # plan: one request laid out as tasks, each a stub
    "plan": _line("M5.6 8h4.5M5.3 7.2C8 6.6 7.6 3.2 10.2 3.2M5.3 8.8C8 9.4 7.6 12.8 10.2 12.8")
    + _knots((3.4, 8))
    + _ring(12.4, 3.2)
    + _ring(12.4, 8)
    + _ring(12.4, 12.8),
    # assign: a hole given to one agent
    "assign": _ring(3.6, 8) + _line("M6 8h4.6M8.6 5.8 10.8 8l-2.2 2.2") + _knots((13, 8)),
    # join: a branch merged by quilt, with no checks needed
    "join": _JOIN + _knots((12.6, 8)),
    # tested: merged after the checks ran; the same, with the new knot ringed
    "tested": _JOIN
    + '<circle cx="12.4" cy="8" r="1.3" fill="currentColor"/>'
    + f'<circle cx="12.4" cy="8" r="3" {STROKE}/>',
    # a hole: a signature whose body is still a placeholder
    "hole": f'<rect x="2.5" y="2.5" width="11" height="11" rx="2.5" {STROKE} '
    'stroke-dasharray="2.4 2"/>',
    # a patch: a hole that has been filled
    "patch": f'<rect x="2" y="2" width="12" height="12" rx="3" fill="currentColor"/>{_STITCH}',
    # a branch leaving the line
    "branch": _line("M4.5 5.5v5M11.5 6.5c0 2.5-7 1.5-7 4")
    + _dots((4.5, 3.5), (4.5, 12.5), (11.5, 4.5)),
    # a branch joining the line
    "merge": _line("M4.5 5.5v5M4.5 5.5c0 3.5 3 4 5 4")
    + _dots((4.5, 3.5), (4.5, 12.5), (11.5, 9.5)),
    # update: an agent brings an out-of-date branch up to date
    "update": _line("M12.6 8a4.6 4.6 0 1 1-1.5-3.4M12.8 2.6v2.7h-2.7"),
    # two changes that cannot both stand
    "conflict": _line("M2.5 4.5 6 8l-3.5 3.5M13.5 4.5 10 8l3.5 3.5M8 3v10"),
    # the tests ran
    "check": f'<circle cx="8" cy="8" r="5.8" {STROKE}/>' + _line("m5.5 8.2 1.8 1.8 3.3-3.6"),
    # a note to the reader
    "info": f'<circle cx="8" cy="8" r="5.8" {STROKE}/>' + _line("M8 7.4v3.4M8 5.1v.1"),
    # playback
    "play": '<path d="M5 3.2v9.6a.6.6 0 0 0 .9.5l7.6-4.8a.6.6 0 0 0 0-1L5.9 2.7a.6.6 0 0 0-.9.5Z" '
    'fill="currentColor"/>',
    "pause": '<rect x="3.5" y="3" width="3.2" height="10" rx="1" fill="currentColor"/>'
    '<rect x="9.3" y="3" width="3.2" height="10" rx="1" fill="currentColor"/>',
    # a worker's shell
    "shell": f'<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="2" {STROKE}/>'
    + _line("M4.8 6.3 7 8l-2.2 1.7M8.6 10h2.6"),
    # an agent
    "agent": _line(_SPARK),
}


# The mark's own colours. The roles quilt, thread and stitch above are these, shaded for text.
MARK = {"warp": "#ff4fa3", "warp2": "#8b5cf6", "weft": "#19c8e6"}


def quilt_mark(ink: dict[str, str] | None = None) -> str:
    """Three branches as threads: they twist together, then part again."""

    def thread(d: str, colour: str) -> str:
        return (
            f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="1.7" '
            'stroke-linecap="round"/>'
        )

    def knots(y: float, colour: str, to: float) -> str:
        return (
            f'<circle cx="2.6" cy="{y}" r="1.8" fill="{colour}"/>'
            f'<circle cx="13.4" cy="{to}" r="1.8" fill="{colour}"/>'
        )

    return (
        thread("M3 13.2C8 13.2 8 2.8 13 2.8", MARK["weft"])
        + thread("M3 8H13", MARK["warp2"])
        + thread("M3 2.8C8 2.8 8 13.2 13 13.2", MARK["warp"])
        + knots(13.2, MARK["weft"], 2.8)
        + knots(8, MARK["warp2"], 8)
        + knots(2.8, MARK["warp"], 13.2)
    )


def sprite() -> str:
    """Every icon as a symbol, for `<svg><use href="icons.svg#name"/></svg>`."""
    roles = {role: f"var(--{role})" for role in ROLES}
    marks = {**ICONS, "quilt": quilt_mark(roles)}
    symbols = "\n".join(
        f'<symbol id="{name}" viewBox="0 0 16 16">{body}</symbol>' for name, body in marks.items()
    )
    return (
        "<!-- Written by scripts/tokens.py. Change the icons there. -->\n"
        f'<svg xmlns="http://www.w3.org/2000/svg">\n{symbols}\n</svg>\n'
    )


# The colour each icon takes when it stands alone, as a file, beside a heading.
ICON_ROLE = {
    "plan": "quilt",
    "assign": "quilt",
    "branch": "quilt",
    "hole": "stitch",
    "update": "thread",
    "patch": "merge",
    "join": "merge",
    "tested": "merge",
    "merge": "merge",
    "check": "merge",
    "conflict": "bad",
    "info": "soft",
}


def icon_files(folder: Path) -> None:
    """Each icon as its own file in each mode, for a README, where a sprite cannot be used."""
    folder.mkdir(parents=True, exist_ok=True)
    for mode, ink in INK.items():
        for name, role in ICON_ROLE.items():
            (folder / f"{name}-{mode}.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="20" '
                f'height="20" color="{ink[role]}">{ICONS[name]}</svg>\n'
            )


def logo() -> str:
    """The quilt mark on its own, for a README or a tab."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="64" height="64">'
        f"{quilt_mark(INK['light'])}</svg>\n"
    )


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.write_text(css())
    (out.parent / "icons.svg").write_text(sprite())
    (out.parent / "logo.svg").write_text(logo())
    icon_files(out.parent.parent / "img" / "icons")
