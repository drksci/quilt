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


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(css())
