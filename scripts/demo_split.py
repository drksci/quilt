"""Draw the README's recording: one scenario replayed in two consoles on one clock.

    uv run python scripts/demo_split.py docs/pages/results-live.json docs/img/demo.svg

The left console is quilt and the right is a worktree per agent. Every line is
taken from the logged steps of a real run and appears when its step finished.
While the agents work at the same time, each console splits into one per
agent, showing that agent's own tool calls, and becomes one again for the merges.
Under each console, a caption says what is happening and a flame graph shows
where the agents' time went: by phase, by agent, by activity and by tool,
on one scale for both consoles. Nothing is typed in by hand.
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

from tokens import INK as TOKENS

W, PANE, GAP, PAD, LINE = 1000, 492, 16, 14, 17
INKS = {
    mode: {
        **ink,
        "bg": ink["panel"] if mode == "light" else ink["surface"],
        "bar": ink["grid"] if mode == "light" else ink["panel"],
        "dim": ink["soft"],
    }
    for mode, ink in TOKENS.items()
}
INK = INKS["dark"]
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


PHASE = {
    "workspace": ("set up", "setup"),
    "fill": ("work", "edit"),
    "replan": ("sent back", "run"),
    "settle": ("settling conflicts", "bad"),
    "merge": ("merge", "merge"),
}


def flame(
    steps: list[dict], agents: list[str]
) -> tuple[list[tuple[int, float, float, str, str]], float]:
    """The agents' time as nested frames: (level, from, to, name, kind), and the total in seconds.

    Level 0 is everything. Above it: the phase, then the agent, then what it was doing (waiting
    on the model, reading, editing, running a command), then the individual tool. Frames are
    sorted and merged, as in a flame graph, so the widths are totals and not moments.
    """
    tree: dict = {}

    def add(path: list[tuple[str, str]], seconds: float) -> None:
        node = tree
        for name, kind in path:
            node = node.setdefault(name, {"kind": kind, "seconds": 0.0, "under": {}})
            node["seconds"] += seconds
            node = node["under"]

    for s in steps:
        if s["phase"] not in PHASE or s["who"] not in agents:
            continue
        phase = PHASE[s["phase"]]
        who = (s["who"], phase[1])
        trace = s.get("trace") or []
        add(
            [phase, who],
            max(
                0.0,
                s["seconds"]
                - sum(t["end"] - t["start"] for t in trace)
                - sum(tool["end"] - tool["start"] for t in trace for tool in t["tools"]),
            ),
        )
        for turn in trace:
            add([phase, who, ("model", "model")], turn["end"] - turn["start"])
            for tool in turn["tools"]:
                kind = KIND.get(tool["name"], "run")
                detail = tool["detail"]
                name = next(
                    (
                        w
                        for w in (
                            "pytest",
                            "git commit",
                            "git merge",
                            "git add",
                            "git status",
                            "git diff",
                        )
                        if w in detail
                    ),
                    tool["name"] if kind != "run" else " ".join(detail.split()[:1]),
                )
                add([phase, who, (kind, kind), (name, kind)], tool["end"] - tool["start"])

    frames: list[tuple[int, float, float, str, str]] = []
    order = [v[0] for v in PHASE.values()] + agents + ["model", "read", "edit", "run"]

    def lay(under: dict, level: int, x: float) -> float:
        names = sorted(
            under, key=lambda n: (order.index(n) if n in order else 99, -under[n]["seconds"])
        )
        for name in names:
            node = under[name]
            frames.append((level, x, x + node["seconds"], name, node["kind"]))
            lay(node["under"], level + 1, x)
            x += node["seconds"]
        return x

    total = lay(tree, 1, 0.0)
    frames.insert(0, (0, 0.0, total, "all agent time", "soft"))
    return frames, total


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


def draw(scenario: dict, mode: str = "dark") -> str:
    global INK
    INK = INKS[mode]
    arms = (("quilt", "quilt"), ("worktree", "a worktree per agent"))
    agents = [a["branch"] for a in scenario["agents"]]
    longest = max(scenario[a]["wall_seconds"] for a, _ in arms)
    span = longest * 1.02
    speed = max(1.0, longest / 11)
    cycle = span + 3.0 * speed  # in seconds of the run; played `speed` times faster
    shown = {a: lines(a, scenario[a]["steps"], scenario.get("plan")) for a, _ in arms}
    rows = max(11, max(len(v) for v in shown.values()) - len(agents))
    body, foot = 44 + rows * LINE + 8, 120
    widest = max(flame(scenario[a]["steps"], agents)[1] for a, _ in arms)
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
        # Three stages on one clock: one console to start, one per agent while they work
        # at the same time, and one again for the merges.
        fills = [s for s in scenario[arm]["steps"] if s["phase"] == "fill"]
        t1, t2 = min(s["start"] for s in fills), max(end(s) for s in fills)
        fade = 0.06 * speed

        def stage(name: str, a: float, b: float, fade: float = fade) -> None:
            start = f"0%,{pct(a)}{{opacity:0}}" if a > 0 else "0%{opacity:1}"
            play(
                name,
                f"{start}{pct(a + fade)},{pct(b - fade)}{{opacity:1}}{pct(b)},100%{{opacity:0}}",
            )

        def console(
            lines_: list[tuple[float, str, str]],
            tag: str,
            p: int = p,
            ox: float = ox,
            fade: float = fade,
        ) -> None:
            for i, (when, line, colour) in enumerate(lines_):
                name = f"l{p}{tag}{i}"
                play(name, f"0%,{pct(when)}{{opacity:0}}{pct(when + fade)},100%{{opacity:1}}")
                out.append(
                    f'<text id="{name}" x="{ox + PAD}" y="{56 + i * LINE}" fill="{INK[colour]}" font-size="12" xml:space="preserve" {MONO}>{escape(line[:62])}</text>'
                )

        before = [x for x in shown[arm] if x[0] < t1]
        after = [
            x
            for x in shown[arm]
            if x[0] >= t2 and "fill   " not in x[1] and "  agent    f" not in x[1]
        ]
        stage(f"s{p}a", 0, t1)
        out.append(f'<g id="s{p}a">')
        console(before or [(0.0, shown[arm][0][1], "text")], "a")
        out.append("</g>")
        stage(f"s{p}b", t1, t2)
        out.append(f'<g id="s{p}b">')
        qw, qh = (PANE - 2 * PAD - 8) / 2, (body - 44 - 16) / 2
        for n, step in enumerate(sorted(fills, key=lambda s: agents.index(s["who"]))):
            qx, qy = ox + PAD + (n % 2) * (qw + 8), 44 + (n // 2) * (qh + 8)
            out.append(
                f'<rect x="{qx}" y="{qy}" width="{qw}" height="{qh}" rx="6" fill="{INK["bar"]}"/>'
            )
            where = f"wt/{step['who']}" if arm == "worktree" else f"view of {step['who']}"
            out.append(
                f'<text x="{qx + 8}" y="{qy + 15}" fill="{INK["dim"]}" font-size="10" {MONO}>{escape(where)}</text>'
            )
            trace = step.get("trace") or []
            offset = (
                step["start"] + max(0.0, step["seconds"] - (trace[-1]["end"] if trace else 0)) / 2
            )
            tools = [(offset + tool["start"], tool) for turn in trace for tool in turn["tools"]]
            room = max(1, int((qh - 24) // 13) - 1)
            for i, (when, tool) in enumerate(tools[:room]):
                target = (
                    tool["detail"].split("/")[-1]
                    if tool["name"] != "Bash"
                    else next(
                        (
                            w
                            for w in ("pytest", "git commit", "git add", "git status", "git diff")
                            if w in tool["detail"]
                        ),
                        " ".join(tool["detail"].split()[:2]),
                    )
                )
                name = f"q{p}_{n}_{i}"
                play(name, f"0%,{pct(when)}{{opacity:0}}{pct(when + fade)},100%{{opacity:1}}")
                kind = KIND.get(tool["name"], "run")
                out.append(
                    f'<g id="{name}"><circle cx="{qx + 12}" cy="{qy + 26 + i * 13}" r="2.5" fill="{INK[kind]}"/>'
                    f'<text x="{qx + 20}" y="{qy + 30 + i * 13}" fill="{INK["text"]}" font-size="10.5" {MONO}>{escape((tool["name"] + "(" + target + ")")[:34])}</text></g>'
                )
            name = f"q{p}_{n}_d"
            play(name, f"0%,{pct(end(step))}{{opacity:0}}{pct(end(step) + fade)},100%{{opacity:1}}")
            turns = f" · {step['turns']} turns" if step.get("turns") else ""
            out.append(
                f'<text id="{name}" x="{qx + 8}" y="{qy + qh - 8}" fill="{INK["good"]}" font-size="10.5" {MONO}>done in {step["seconds"]:.1f}s{turns}</text>'
            )
        out.append("</g>")
        stage(f"s{p}c", t2, cycle)
        out.append(f'<g id="s{p}c">')
        console(after, "c")
        out.append("</g>")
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
        # a flame graph of the agents' time: widest at the bottom, one level per question
        frames, total = flame(scenario[arm]["steps"], agents)
        sx, sw, base_y, fh = ox + PAD, PANE - 2 * PAD, height - 34, 12
        scale = sw / widest
        grow = f"f{p}"
        play(grow, f"0%,{pct(0.02 * span)}{{opacity:0}}{pct(0.1 * span)},100%{{opacity:1}}")
        out.append(f'<g id="{grow}">')
        for level, x0, x1, name, kind in frames:
            w = (x1 - x0) * scale
            if w < 0.6:
                continue
            y = base_y - level * (fh + 1)
            out.append(
                f'<rect x="{sx + x0 * scale:.1f}" y="{y}" width="{max(0.6, w - 0.6):.1f}" height="{fh}" rx="1.5" fill="{INK[kind]}"><title>{escape(name)} · {x1 - x0:.1f} s</title></rect>'
            )
            if w > len(name) * 5.2 + 8:
                tint = (
                    "#ffffff" if kind in ("bad", "merge", "edit", "read", "setup") else INK["text"]
                )
                out.append(
                    f'<text x="{sx + x0 * scale + 4:.1f}" y="{y + 9}" fill="{tint}" font-size="8.5" {SANS}>{escape(name)}</text>'
                )
        out.append("</g>")
        out.append(
            f'<text x="{sx}" y="{height - 6}" fill="{INK["dim"]}" font-size="9" {SANS}>agent time, {total:.0f} s in all: phase, agent, activity, tool</text>'
        )
    css.append("@media (prefers-reduced-motion: reduce){*{animation:none!important}}")
    label = f"{scenario['title']}: the same run replayed in two consoles, quilt on the left and a worktree per agent on the right"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" role="img" aria-label="{escape(label)}">'
        f"<style>{''.join(css)}</style>{''.join(out)}</svg>\n"
    )


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    key = sys.argv[3] if len(sys.argv) > 3 else "fills"
    scenario = next(s for s in data["scenarios"] if s["key"] == key)
    for mode in INKS:
        Path(sys.argv[2]).with_name(f"{Path(sys.argv[2]).stem}-{mode}.svg").write_text(
            draw(scenario, mode)
        )
