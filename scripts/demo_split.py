"""Draw the README's recording: one scenario replayed in two consoles on one clock.

    uv run python scripts/demo_split.py docs/pages/results-live.json docs/demo.svg

The left console is quilt and the right is a worktree per agent. Every line is
taken from the logged steps of a real run and appears when its step finished.
Under each console, a caption says what is happening and a strip shows what
each agent was doing: waiting on the model, reading, editing or running a
command. Nothing is typed in by hand.
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

W, PANE, GAP, PAD, LINE = 1000, 492, 16, 14, 17
INK = {
    "bg": "#0d1117",
    "bar": "#161b22",
    "text": "#c9d1d9",
    "dim": "#8b949e",
    "good": "#3fb950",
    "bad": "#f85149",
    "model": "#4a4f57",
    "read": "#9887ef",
    "edit": "#338ced",
    "run": "#d28e05",
    "setup": "#e76624",
    "merge": "#00a888",
}
MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'
SANS = "font-family=\"-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif\""
KIND = {
    "Read": "read",
    "Grep": "read",
    "Glob": "read",
    "Edit": "edit",
    "Write": "edit",
    "NotebookEdit": "edit",
}


def end(step: dict) -> float:
    return step["start"] + step["seconds"]


def lines(arm: str, steps: list[dict], plan: str | None) -> list[tuple[float, str, str]]:
    """What a console shows, as (when, text, colour), from the logged steps."""
    steps = [s for s in steps if s["phase"] != "final check"]
    out: list[tuple[float, str, str]] = []
    agents = sum(s["phase"] == "fill" for s in steps)

    def took(s: dict) -> str:
        turns = f"  {s['turns']} turns" if s.get("turns") else ""
        return f"{s['seconds']:5.1f}s{turns}"

    if arm == "quilt":
        out.append((0.0, f"$ git quilt plan {plan or 'work'}.toml", "text"))
        for s in steps:
            if s["phase"] == "declare":
                out.append((end(s), f"  declare  {s['who']:<16} {took(s)}", "dim"))
        holes = [s for s in steps if s["phase"] == "reserve"]
        if holes:
            out.append(
                (end(holes[-1]), f"  reserve  {len(holes)} holes, one for each agent", "dim")
            )
        for s in steps:
            if s["phase"] in ("fill", "replan"):
                word = "fill   " if s["phase"] == "fill" else "again  "
                out.append((end(s), f"  {word}  {s['who']:<16} {took(s)}", "dim"))
            elif s["phase"] == "merge":
                onto = "main" if s["who"] == plan else (plan or "main")
                mark, colour = ("merged", "good") if s["ok"] else ("refused", "bad")
                out.append((end(s), f"  merge    {s['who']} -> {onto:<10} {mark}", colour))
            elif s["phase"] == "settle":
                out.append((end(s), f"  settle   {s['who']:<16} {took(s)}", "dim"))
    else:
        first = min(s["start"] for s in steps)
        out.append((first, f"$ git worktree add wt/AGENT && uv sync   # x{agents}", "text"))
        made = [s for s in steps if s["phase"] == "workspace"]
        if made:
            out.append(
                (
                    max(end(s) for s in made),
                    f"  {len(made)} worktrees, {len(made)} installs of the dependencies",
                    "dim",
                )
            )
        for s in steps:
            if s["phase"] == "fill":
                out.append((end(s), f"  agent    {s['who']:<16} {took(s)}", "dim"))
            elif s["phase"] == "merge":
                where = next(
                    (
                        ln.split(" in ")[-1]
                        for ln in s.get("output", "").splitlines()
                        if "CONFLICT" in ln
                    ),
                    "",
                )
                mark, colour = (
                    ("merged", "good") if s["ok"] else (f"CONFLICT {where}".strip(), "bad")
                )
                out.append((end(s), f"$ git merge {s['who']:<15} {mark}", colour))
            elif s["phase"] == "settle":
                out.append((end(s), f"  agent    settles the conflict {took(s)}", "dim"))
    return sorted(out, key=lambda x: x[0])


def strip(steps: list[dict], agents: list[str]) -> list[tuple[int, float, float, str]]:
    """What each agent was doing, as (row, start, end, kind)."""
    out = []
    for s in steps:
        if s["who"] not in agents:
            continue
        row = agents.index(s["who"])
        if s["phase"] == "workspace":
            out.append((row, s["start"], end(s), "setup"))
        elif s["phase"] == "merge":
            out.append(
                (row, s["start"], max(end(s), s["start"] + 0.4), "merge" if s["ok"] else "bad")
            )
        elif s["phase"] in ("fill", "replan", "settle"):
            trace = s.get("trace") or []
            if not trace:
                out.append((row, s["start"], end(s), "edit"))
            offset = s["start"] + max(0.0, s["seconds"] - (trace[-1]["end"] if trace else 0)) / 2
            for turn in trace:
                out.append((row, offset + turn["start"], offset + turn["end"], "model"))
                for tool in turn["tools"]:
                    kind = KIND.get(tool["name"], "run")
                    out.append(
                        (
                            row,
                            offset + tool["start"],
                            max(offset + tool["end"], offset + tool["start"] + 0.25),
                            kind,
                        )
                    )
            if s["phase"] == "settle":
                out.append((row, s["start"], end(s), "settling"))
    return out


def captions(arm: str, steps: list[dict], total: float) -> list[tuple[float, float, str]]:
    steps = [s for s in steps if s["phase"] != "final check"]
    fills = [s for s in steps if s["phase"] == "fill"]
    start, done = min(s["start"] for s in fills), max(end(s) for s in fills)
    finish = max(end(s) for s in steps)
    conflicts = sum(s["phase"] == "merge" and not s["ok"] for s in steps)
    if arm == "quilt":
        after = (
            f"{conflicts} merge was refused, and its agent put it right."
            if conflicts
            else "Each agent's work merges as it finishes. Nothing conflicts."
        )
        return [
            (0, start, "The plan declares the holes and reserves one for each agent."),
            (
                start,
                done,
                "The agents work at once, each in its own thin view of the one repository.",
            ),
            (done, finish, after),
            (finish, total, f"Done in {finish:.0f} s. The main line has the finished change."),
        ]
    after = (
        f"{conflicts} of {len(fills)} merges conflict. An agent is asked to settle each one."
        if conflicts
        else "The branches merge."
    )
    return [
        (0, start, "Each agent gets a worktree, and its own install of the dependencies."),
        (start, done, "The agents work at once, each in its own copy of the repository."),
        (done, finish, after),
        (finish, total, f"Done in {finish:.0f} s."),
    ]


def draw(scenario: dict) -> str:
    arms = (("quilt", "quilt"), ("worktree", "a worktree per agent"))
    agents = [a["branch"] for a in scenario["agents"]]
    longest = max(scenario[a]["wall_seconds"] for a, _ in arms)
    span = longest * 1.02
    speed = max(1.0, longest / 11)
    cycle = span + 3.0 * speed  # in seconds of the run; played `speed` times faster
    shown = {a: lines(a, scenario[a]["steps"], scenario.get("plan")) for a, _ in arms}
    rows = max(len(v) for v in shown.values())
    body, foot = 44 + rows * LINE + 8, 112
    height = body + foot
    out, css = [], []

    def pct(t: float) -> str:
        return f"{100 * min(t, cycle) / cycle:.2f}%"

    def play(name: str, frames: str, extra: str = "") -> None:
        css.append(
            f"@keyframes {name}{{{frames}}}#{name}{{animation:{name} {cycle / speed:.2f}s linear infinite{extra}}}"
        )

    for p, (arm, title) in enumerate(arms):
        ox = p * (PANE + GAP)
        out.append(f'<rect x="{ox}" width="{PANE}" height="{height}" rx="10" fill="{INK["bg"]}"/>')
        out.append(
            f'<rect x="{ox}" width="{PANE}" height="34" rx="10" fill="{INK["bar"]}"/><rect x="{ox}" y="24" width="{PANE}" height="10" fill="{INK["bar"]}"/>'
        )
        for i, c in enumerate(("#ff5f56", "#ffbd2e", "#27c93f")):
            out.append(f'<circle cx="{ox + PAD + 6 + i * 17}" cy="17" r="5" fill="{c}"/>')
        out.append(
            f'<text x="{ox + PANE / 2}" y="22" fill="{INK["dim"]}" text-anchor="middle" font-size="12" {MONO}>{escape(title)}</text>'
        )
        for i, (when, line, colour) in enumerate(shown[arm]):
            name = f"l{p}_{i}"
            play(name, f"0%,{pct(when)}{{opacity:0}}{pct(when + 0.05 * speed)},100%{{opacity:1}}")
            out.append(
                f'<text id="{name}" x="{ox + PAD}" y="{56 + i * LINE}" fill="{INK[colour]}" font-size="12" xml:space="preserve" {MONO}>{escape(line[:62])}</text>'
            )
        # the footer: a caption, and a strip of what each agent was doing
        out.append(
            f'<rect x="{ox}" y="{body}" width="{PANE}" height="{foot}" fill="{INK["bar"]}"/>'
            f'<rect x="{ox}" y="{height - 12}" width="{PANE}" height="12" rx="10" fill="{INK["bar"]}"/>'
        )
        for i, (a, b, said) in enumerate(captions(arm, scenario[arm]["steps"], cycle)):
            name = f"c{p}_{i}"
            play(
                name,
                f"0%,{pct(a)}{{opacity:0}}{pct(a + 0.05 * speed)},{pct(b - 0.05 * speed)}{{opacity:1}}{pct(b)},100%{{opacity:0}}",
            )
            out.append(
                f'<text id="{name}" x="{ox + PAD}" y="{body + 20}" fill="{INK["text"]}" font-size="12" {SANS}>{escape(said)}</text>'
            )
        sx, sw, sy = ox + PAD, PANE - 2 * PAD, body + 32
        scale = sw / span
        clip = f"k{p}"
        out.append(
            f'<clipPath id="{clip}c"><rect id="{clip}" x="{sx}" y="{sy - 2}" height="{len(agents) * 9 + 4}" width="{sw}"/></clipPath>'
        )
        css.append(
            f"@keyframes {clip}{{0%{{width:0}}{pct(span)},100%{{width:{sw}px}}}}#{clip}{{animation:{clip} {cycle / speed:.2f}s linear infinite}}"
        )
        out.append(f'<g clip-path="url(#{clip}c)">')
        for row, a, b, kind in strip(scenario[arm]["steps"], agents):
            y = sy + row * 9
            if kind == "settling":
                out.append(
                    f'<rect x="{sx + a * scale:.1f}" y="{y + 7}" width="{max(1.5, (b - a) * scale):.1f}" height="1.5" fill="{INK["bad"]}"/>'
                )
            else:
                out.append(
                    f'<rect x="{sx + a * scale:.1f}" y="{y}" width="{max(1.5, (b - a) * scale - 0.4):.1f}" height="6" rx="1" fill="{INK[kind if kind != "bad" else "bad"]}"/>'
                )
        out.append("</g>")
        axis = sy + len(agents) * 9 + 2
        step = 10 if longest > 25 else 5 if longest > 12 else 2
        for tick in range(0, int(longest) + 1, step):
            out.append(
                f'<text x="{sx + tick * scale:.1f}" y="{axis + 11}" fill="{INK["dim"]}" font-size="9" text-anchor="{"start" if tick == 0 else "middle"}" {SANS}>{tick} s</text>'
            )
        if p == 0:
            lx = sx
            for kind, label in (
                ("model", "model"),
                ("read", "read"),
                ("edit", "edit"),
                ("run", "run"),
                ("setup", "set up"),
                ("merge", "merge"),
                ("bad", "conflict"),
            ):
                out.append(
                    f'<rect x="{lx}" y="{axis + 19}" width="8" height="6" rx="1" fill="{INK[kind]}"/>'
                )
                out.append(
                    f'<text x="{lx + 11}" y="{axis + 25}" fill="{INK["dim"]}" font-size="9" {SANS}>{label}</text>'
                )
                lx += 22 + len(label) * 5.2
    css.append("@media (prefers-reduced-motion: reduce){*{animation:none!important}}")
    label = f"{scenario['title']}: the same run replayed in two consoles, quilt on the left and a worktree per agent on the right"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" role="img" aria-label="{escape(label)}">'
        f"<style>{''.join(css)}</style>{''.join(out)}</svg>\n"
    )


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    key = sys.argv[3] if len(sys.argv) > 3 else "fills"
    Path(sys.argv[2]).write_text(draw(next(s for s in data["scenarios"] if s["key"] == key)))
