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

# role: (light, dark)
ROLES = {
    # what an agent is doing
    "model": ("#6a4ce2", "#9887ef"),  # a turn of the model
    "read": ("#f2a600", "#d28e05"),  # reading and searching
    "edit": ("#257de0", "#338ced"),  # editing; also quilt itself, where two approaches are compared
    "run": (
        "#f47230",
        "#e76624",
    ),  # running a command; setting up; a worktree per agent in comparisons
    # how it ended
    "merge": ("#00b894", "#00a888"),  # merged; filled
    "bad": ("#ec4647", "#eb6263"),  # a conflict, a refusal, a failing test
    "good": ("#008a17", "#0aac23"),  # a passing test; only ever beside the word
    # the page
    "text": ("#1f2328", "#e6edf3"),
    "soft": ("#59636e", "#9198a1"),
    "grid": ("#d8dee4", "#30363d"),
    "panel": ("#f6f8fa", "#161b22"),
    "surface": ("#ffffff", "#0d1117"),
    "mark": ("#fff8c5", "#3a3000"),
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


def css() -> str:
    def block(mode: str) -> str:
        return " ".join(f"--{role}: {value};" for role, value in INK[mode].items())

    return (
        "/* Written by scripts/tokens.py. Change the colours there. */\n"
        f":root {{ color-scheme: light dark; {block('light')} }}\n"
        f"@media (prefers-color-scheme: dark) {{ :root {{ {block('dark')} }} }}\n"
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
ICONS = {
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
    # work sent back to the agent that wrote it
    "back": _line("M6 3.5 2.5 7 6 10.5M3 7h6.5a3 3 0 0 1 0 6H8"),
    # two changes that cannot both stand
    "conflict": _line("M2.5 4.5 6 8l-3.5 3.5M13.5 4.5 10 8l3.5 3.5M8 3v10"),
    # the tests ran
    "check": f'<circle cx="8" cy="8" r="5.8" {STROKE}/>' + _line("m5.5 8.2 1.8 1.8 3.3-3.6"),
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


# The mark's own colours. They are used nowhere else, so they carry no meaning in a chart.
MARK = {"warp": "#ff4fa3", "warp2": "#8b5cf6", "weft": "#19c8e6"}


def quilt_mark(ink: dict[str, str] | None = None) -> str:
    """Three branches as threads: they twist together, then part again."""

    def thread(d: str, colour: str) -> str:
        return (
            f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="1.7" '
            'stroke-linecap="round"/>'
        )

    def knots(x: float, colour: str, to: float) -> str:
        return (
            f'<circle cx="{x}" cy="2.6" r="1.8" fill="{colour}"/>'
            f'<circle cx="{to}" cy="13.4" r="1.8" fill="{colour}"/>'
        )

    return (
        thread("M13.2 3C13.2 8 2.8 8 2.8 13", MARK["weft"])
        + thread("M8 3V13", MARK["warp2"])
        + thread("M2.8 3C2.8 8 13.2 8 13.2 13", MARK["warp"])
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
