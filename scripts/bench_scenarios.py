"""Run each scenario two ways and log every step: a worktree per agent, and quilt.

    scripts/bench            # clones flask, installs it, runs everything, writes the report

The "agents" are small scripts, one per agent, that make a fixed edit. So
this measures the mechanics around an agent (workspace, isolation, merging)
and nothing about a model. Put a real agent's command in a scenario's `work`
to measure one.
"""

from __future__ import annotations

import functools
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


@functools.cache
def quilt_bin() -> str:
    """The release build of git-quilt, built first (by scripts/quilt-bin) when it is missing."""
    done = subprocess.run([str(HERE / "quilt-bin")], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(done.stderr.strip() or "git-quilt could not be built.")
    return done.stdout.strip()


TESTS = ".venv/bin/python -m pytest -q -x 2>&1 | tail -1"  # what each agent runs, to see it
CHECK = ".venv/bin/python -m pytest -q -x"  # the repository's check; its exit status counts
MODULE = "src/flask/demo_helpers.py"
BODIES = {
    "slugify": ("text", 'return "-".join(text.lower().split())'),
    "initials": ("name", 'return "".join(part[0].upper() for part in name.split())'),
    "clamp": ("value, low, high", "return max(low, min(high, value))"),
    "chunks": ("items, size", "return [items[i : i + size] for i in range(0, len(items), size)]"),
}


def module(filled: bool) -> str:
    text = '"""Helpers used to demonstrate parallel work."""\n'
    for name, (args, body) in BODIES.items():
        text += f"\n\ndef {name}({args}):\n    {body if filled else 'raise NotImplementedError'}\n"
    return text


# Each agent's work is a Python script run in its workspace. These are the pieces.
def write(path: str, text: str) -> str:
    return f"import pathlib\npathlib.Path({path!r}).parent.mkdir(parents=True, exist_ok=True)\npathlib.Path({path!r}).write_text({text!r})\n"


def replace(path: str, old: str, new: str) -> str:
    return f"import pathlib\np = pathlib.Path({path!r})\nt = p.read_text()\nassert {old!r} in t, 'nothing to change'\np.write_text(t.replace({old!r}, {new!r}, 1))\n"


def append(path: str, text: str) -> str:
    return f"import pathlib\np = pathlib.Path({path!r})\np.write_text(p.read_text() + {text!r})\n"


def changelog(entry: str) -> str:
    return (
        "import pathlib\np = pathlib.Path('CHANGES.rst')\nlog = p.read_text().split('\\n')\n"
        "at = next(i for i, line in enumerate(log) if line.startswith('-   '))\n"
        f"log.insert(at, {('-   ' + entry)!r})\np.write_text('\\n'.join(log))\n"
    )


def fill(name: str) -> str:
    args, body = BODIES[name]
    stub = f"def {name}({args}):\n    raise NotImplementedError"
    return replace(MODULE, stub, f"def {name}({args}):\n    {body}")


SCENARIOS = [
    {
        "key": "disjoint",
        "focus": ["src/flask/signals.py"],
        "units": [
            {"name": n, "kind": "code"}
            for n in ("helpers.py", "config.py", "signals.py", "logging.py")
        ],
        "touches": {
            "add-1": ["helpers.py"],
            "add-2": ["config.py"],
            "add-3": ["signals.py"],
            "add-4": ["logging.py"],
        },
        "title": "Disjoint work",
        "about": "Four agents each add a function to a different file. Nothing is shared.",
        "agents": [
            {
                "branch": f"add-{i}",
                "told": f"Add `_demo_{i}()` to `{path}`.",
                "work": append(path, f"\n\ndef _demo_{i}():\n    return {i}\n"),
            }
            for i, path in enumerate(
                [
                    "src/flask/helpers.py",
                    "src/flask/config.py",
                    "src/flask/signals.py",
                    "src/flask/logging.py",
                ],
                1,
            )
        ],
    },
    {
        "key": "fills",
        "focus": [MODULE, "CHANGES.rst"],
        "units": [{"name": n, "kind": "code"} for n in BODIES]
        + [{"name": "CHANGES.rst", "kind": "list"}],
        "holes": list(BODIES),
        "touches": {f"fill-{n}": [n, "CHANGES.rst"] for n in BODIES},
        "title": "Four holes in one file, and one changelog",
        "about": "A plan declares four functions with stand-in bodies in one new module. Four "
        "agents each fill one and add a changelog entry at the top of the same list.",
        "plan": "helpers",
        "declare": write(MODULE, module(False)),
        "agents": [
            {
                "branch": f"fill-{name}",
                "holes": [f"{MODULE}::{name}"],
                "told": f"Fill in `{name}` in `{MODULE}` and add a changelog entry.",
                "work": fill(name) + changelog(f"Add the ``{name}`` helper."),
            }
            for name in BODIES
        ],
    },
    {
        "key": "collision",
        "focus": [MODULE, "CHANGES.rst"],
        "units": [{"name": n, "kind": "code"} for n in BODIES]
        + [{"name": "CHANGES.rst", "kind": "list"}],
        "touches": {
            "clamp-swap": ["clamp", "CHANGES.rst"],
            "clamp-raise": ["clamp", "CHANGES.rst"],
            "slug-strip": ["slugify", "CHANGES.rst"],
            "chunk-guard": ["chunks", "CHANGES.rst"],
        },
        "title": "Two agents change the same function",
        "about": "The module exists. Two agents both rewrite `clamp`, differently. Two others "
        "change other functions. All add a changelog entry.",
        "setup": write(MODULE, module(True)),
        "agents": [
            {
                "branch": "clamp-swap",
                "told": "Make `clamp` tolerate low > high by swapping them.",
                "work": replace(
                    MODULE,
                    "return max(low, min(high, value))",
                    "low, high = sorted((low, high))\n    return max(low, min(high, value))",
                )
                + changelog("``clamp`` accepts bounds in either order."),
            },
            {
                "branch": "clamp-raise",
                "told": "Make `clamp` raise ValueError when low > high.",
                "work": replace(
                    MODULE,
                    "return max(low, min(high, value))",
                    "if low > high:\n        raise ValueError('low is above high')\n    return max(low, min(high, value))",
                )
                + changelog("``clamp`` rejects reversed bounds."),
            },
            {
                "branch": "slug-strip",
                "told": "Make `slugify` strip surrounding whitespace.",
                "work": replace(MODULE, "text.lower().split()", "text.strip().lower().split()")
                + changelog("``slugify`` strips whitespace."),
            },
            {
                "branch": "chunk-guard",
                "told": "Make `chunks` return [] for an empty list.",
                "work": replace(
                    MODULE,
                    "return [items[i : i + size]",
                    "if not items:\n        return []\n    return [items[i : i + size]",
                )
                + changelog("``chunks`` handles an empty list."),
            },
        ],
        # What a person or an agent does by hand when told of the conflict: keep its own
        # version of the function, and both changelog entries.
        "settle": "git checkout --ours src/flask/demo_helpers.py 2>/dev/null; perl -ni -e 'print unless /^<<<<<<< / || /^=======$/ || /^>>>>>>> /' CHANGES.rst; git add -A; git commit -qm 'Settle the merge'",
    },
    {
        "key": "signature",
        "focus": [MODULE, "tests/test_demo_helpers.py"],
        "units": [{"name": n, "kind": "code"} for n in BODIES]
        + [{"name": "test_demo_helpers.py", "kind": "code"}],
        "touches": {
            "clamp-kwonly": ["clamp"],
            "clamp-test": ["test_demo_helpers.py"],
            "slug-strip": ["slugify"],
            "chunk-guard": ["chunks"],
        },
        "signature": {"clamp-kwonly": "clamp"},
        "uses": {"clamp-test": "clamp"},
        "title": "A signature changes under another agent's code",
        "about": "One agent makes `clamp`'s bounds keyword-only. Another, working at the same "
        "time, adds a test that calls `clamp` the old way. Neither touches the other's files, "
        "so the two merge without a textual conflict.",
        "setup": write(MODULE, module(True)),
        "agents": [
            {
                "branch": "clamp-kwonly",
                "told": "Make `low` and `high` keyword-only in `clamp`.",
                "work": replace(
                    MODULE, "def clamp(value, low, high):", "def clamp(value, *, low, high):"
                ),
            },
            {
                "branch": "clamp-test",
                "told": "Add a test for `clamp`.",
                "work": write(
                    "tests/test_demo_helpers.py",
                    "from flask.demo_helpers import clamp\n\n\ndef test_clamp():\n    assert clamp(9, 0, 5) == 5\n",
                ),
            },
            {
                "branch": "slug-strip",
                "told": "Make `slugify` strip surrounding whitespace.",
                "work": replace(MODULE, "text.lower().split()", "text.strip().lower().split()"),
            },
            {
                "branch": "chunk-guard",
                "told": "Make `chunks` return [] for an empty list.",
                "work": replace(
                    MODULE,
                    "return [items[i : i + size]",
                    "if not items:\n        return []\n    return [items[i : i + size]",
                ),
            },
        ],
        "settle": "git merge -q --no-edit main; perl -pi -e 's/clamp\\(9, 0, 5\\)/clamp(9, low=0, high=5)/' tests/test_demo_helpers.py; git add -A; git commit -qm 'Call clamp with keywords' 2>/dev/null; true",
    },
]


# With real agents each one gets its instruction in plain words, and nothing about how the
# repository is shared. LIVE names the model, or is None for the scripted agents.
LIVE: str | None = None
# Every prompt ends the same way. The last sentence keeps an agent's report short enough to read
# in a replay: one or two lines, as a person would write in a pull request.
DONE = (
    " Do not change anything else. When you are done, commit your work with git."
    " Then reply in one or two short lines: what you changed and whether its tests pass."
)
SPEC = {
    "slugify": "turn text into a lower-case slug: words joined by single hyphens, surrounding whitespace ignored",
    "initials": "return the upper-case initials of a person's name, so 'ada lovelace' gives 'AL'",
    "clamp": "limit value to the range low..high inclusive",
    "chunks": "split a list into consecutive lists of at most size items; an empty list gives an empty list",
}
LOG = " Add one line about it at the top of the unreleased list in CHANGES.rst."
ASK = {
    "disjoint": {
        f"add-{i}": f"Add a function `_demo_{i}()` that returns {i} to the end of `{path}`." + DONE
        for i, path in enumerate(
            [
                "src/flask/helpers.py",
                "src/flask/config.py",
                "src/flask/signals.py",
                "src/flask/logging.py",
            ],
            1,
        )
    },
    "fills": {
        f"fill-{name}": f"In {MODULE} the function {name} is a stub that raises NotImplementedError. Implement it: {spec}. "
        f"Keep its signature exactly as it is. Add a test for it in a new file tests/test_demo_{name}.py and run that "
        f"file with .venv/bin/python -m pytest." + LOG + DONE
        for name, spec in SPEC.items()
    },
    "collision": {
        "clamp-swap": f"In {MODULE}, change clamp so that when low is above high it swaps them and carries on. Add a test in a new file tests/test_demo_clamp_swap.py and run it with .venv/bin/python -m pytest."
        + LOG
        + DONE,
        "clamp-raise": f"In {MODULE}, change clamp so that it raises ValueError when low is above high. Add a test in a new file tests/test_demo_clamp_raise.py and run it with .venv/bin/python -m pytest."
        + LOG
        + DONE,
        "slug-strip": f"In {MODULE}, make slugify ignore surrounding whitespace explicitly by stripping the text first. Add a test in a new file tests/test_demo_slug.py and run it with .venv/bin/python -m pytest."
        + LOG
        + DONE,
        "chunk-guard": f"In {MODULE}, make chunks return [] at once for an empty list. Add a test in a new file tests/test_demo_chunk.py and run it with .venv/bin/python -m pytest."
        + LOG
        + DONE,
    },
    "signature": {
        "clamp-kwonly": f"In {MODULE}, make low and high keyword-only in clamp, so its signature is clamp(value, *, low, high)."
        + DONE,
        "clamp-test": f"Add tests for clamp from {MODULE} in a new file tests/test_demo_helpers.py, calling it the way it is declared now, and run them with .venv/bin/python -m pytest."
        + DONE,
        "slug-strip": f"In {MODULE}, make slugify strip the text before splitting it. Add a test in a new file tests/test_demo_slug.py and run it with .venv/bin/python -m pytest."
        + DONE,
        "chunk-guard": f"In {MODULE}, make chunks return [] at once for an empty list. Add a test in a new file tests/test_demo_chunk.py and run it with .venv/bin/python -m pytest."
        + DONE,
    },
}


# An agent is a command line, how to ask its version, and how to read the events it emits.
# To add one, give it an entry here and a reader beside `read_claude`.
AGENTS = {
    "claude": {
        "name": "Claude Code",
        "version": ["claude", "--version"],
        "command": 'claude -p "$(cat {prompt}) $QUILT_NOTE" --model {model} --permission-mode acceptEdits '
        "--allowedTools Read,Edit,Write,Bash,Grep,Glob --output-format stream-json --verbose",
        "reader": "read_claude",
    },
}
# A method layered on the agent (BMAD, Beads, Spec Kit and the like): a command run once in the
# repository before any agent starts, and text put in front of every prompt. "default" is the agent
# on its own; others are added here.
HARNESSES = {
    "default": {"name": "default", "setup": "", "preface": ""},
    # The orchestrator also writes the shared seams, and every tool starts its agents from them.
    "outline": {"name": "outline", "setup": "", "preface": ""},
}
AGENT, HARNESS = "claude", "default"
# The page an agent is told to follow, given to every agent run after this is set (the quilt
# arm sets it): its text goes in as the agent's own instructions, and a `git-quilt` is put on its
# PATH, as the page says to use `git quilt` where that works. The orchestrator is not given it.
GUIDE: Path | None = None


def ask_agent(scratch: Path, tag: str, prompt: str, note: bool = False) -> str:
    """The command that gives one instruction to one real agent, and records every event."""
    asked = scratch / f"ask-{tag}.txt"
    asked.write_text(HARNESSES[HARNESS]["preface"] + prompt)
    command = AGENTS[AGENT]["command"].format(prompt=asked, model=LIVE)
    on_path = ""
    if GUIDE and not tag.endswith("orchestrator"):
        shim = scratch / "bin"
        shim.mkdir(exist_ok=True)
        (shim / "git-quilt").unlink(missing_ok=True)
        (shim / "git-quilt").symlink_to(quilt_bin())
        command += f' --append-system-prompt "$(cat {GUIDE})"'
        on_path = f"env PATH={shim}:$PATH "
    script = scratch / f"run-{tag}.sh"
    script.write_text(
        f"exec {on_path}python3 {HERE}/bench_agent.py {scratch}/told-{tag}.jsonl -- sh -c '{command}'\n"
    )
    return f"sh {script}"


def read_claude(events: list[dict]) -> dict:
    """One run of Claude Code, from its stream of events: each turn, its tokens and its tool calls."""
    turns, by_id, last, out = [], {}, 0.0, {"model": "", "cli": ""}
    for line in events:
        at, event = line["t"], line.get("event")
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            out["model"], out["cli"], last = (
                event.get("model", ""),
                event.get("claude_code_version", ""),
                at,
            )
        elif kind == "assistant":
            message = event.get("message", {})
            turn = by_id.get(message.get("id"))
            if turn is None:
                usage = message.get("usage", {})
                turn = {
                    "start": round(last, 2),
                    "end": round(at, 2),
                    "tools": [],
                    "said": "",
                    "tokens_in": usage.get("input_tokens", 0)
                    + usage.get("cache_creation_input_tokens", 0),
                    "tokens_cached": usage.get("cache_read_input_tokens", 0),
                    "tokens_out": usage.get("output_tokens", 0),
                }
                by_id[message.get("id")] = turn
                turns.append(turn)
            turn["end"] = round(at, 2)
            for block in message.get("content", []):
                if block.get("type") == "tool_use":
                    what = block.get("input", {})
                    detail = (
                        what.get("command") or what.get("file_path") or what.get("pattern") or ""
                    )
                    turn["tools"].append(
                        {
                            "name": block.get("name", ""),
                            "start": round(at, 2),
                            "end": None,
                            "detail": str(detail)[:120],
                        }
                    )
                elif block.get("type") == "text" and not turn["said"]:
                    turn["said"] = " ".join(block.get("text", "").split())[:200]
            last = at
        elif kind == "user":  # the results of the tools the last turn called
            for tool in turns[-1]["tools"] if turns else []:
                if tool["end"] is None:
                    tool["end"] = round(at, 2)
            last = at
        elif kind == "result":
            out.update(
                result=" ".join(str(event.get("result", "")).split())[:420],
                cost_usd=round(event.get("total_cost_usd", 0), 4),
                seconds=round(event.get("duration_ms", 0) / 1000, 1),
            )
    for turn in turns:
        for tool in turn["tools"]:
            tool["end"] = tool["end"] if tool["end"] is not None else tool["start"]
    out["turns"] = turns
    return out


def runs_of(scratch: Path, tag: str, name: str) -> list[dict]:
    """Every run an agent made under one name, read with the agent's own reader."""
    path = scratch / f"told-{tag}-{name}.jsonl"
    if not path.exists():
        return []
    runs: list[list[dict]] = []
    for line in path.read_text().splitlines():
        entry = json.loads(line)
        if "run" in entry:
            runs.append([])
        elif runs:
            runs[-1].append(entry)
    return [globals()[AGENTS[AGENT]["reader"]](run) for run in runs]


def attach(steps: list[dict], scratch: Path, tag: str) -> dict:
    """Put each agent run on the step it belongs to, turn by turn. Returns the arm's totals."""
    queues: dict[str, list[dict]] = {}
    total = {
        "agent_runs": 0,
        "turns": 0,
        "cost_usd": 0.0,
        "tokens_in": 0,
        "tokens_cached": 0,
        "tokens_out": 0,
    }
    for step in steps:
        if step["phase"] not in ("fill", "replan", "settle"):
            continue
        name = f"settle-{step['who']}" if step["phase"] == "settle" else step["who"]
        if name not in queues:
            queues[name] = runs_of(scratch, tag, name)
        asked = scratch / f"ask-{tag}-{name}.txt"
        if asked.exists():
            step["told"] = asked.read_text()[:900]
        if not queues[name]:
            continue
        run = queues[name].pop(0)
        step.update(
            said=run.get("result", ""),
            turns=len(run["turns"]),
            cost_usd=run.get("cost_usd", 0),
            model=run["model"],
        )
        step["trace"] = run["turns"]
        for key in ("tokens_in", "tokens_cached", "tokens_out"):
            step[key] = sum(turn[key] for turn in run["turns"])
            total[key] += step[key]
        total["agent_runs"] += 1
        total["turns"] += step["turns"]
        total["cost_usd"] = round(total["cost_usd"] + step["cost_usd"], 4)
    return total


def stamp(repo: str, model: str | None) -> dict:
    """What produced these results: the versions of everything involved."""

    def said(*command: str, cwd: str | None = None) -> str:
        done = subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd)
        return done.stdout.strip().splitlines()[0] if done.stdout.strip() else ""

    here = str(HERE.parent)
    dirty = bool(said("git", "status", "--porcelain", "--", "src", cwd=here))
    made = {
        "quilt": f"{said(quilt_bin(), '--version')} at {said('git', 'rev-parse', '--short', 'HEAD', cwd=here)}"
        + (" with uncommitted changes" if dirty else ""),
        "git": said("git", "--version").removeprefix("git version "),
        "python": platform.python_version(),
        "date": time.strftime("%Y-%m-%d"),
        "harness": HARNESSES[HARNESS]["name"],
    }
    if model:
        made["agent"] = f"{AGENTS[AGENT]['name']} {said(*AGENTS[AGENT]['version'])}"
        made["model"] = model
    return made


class Arm:
    def __init__(self, repo: str, focus: list[str] | None = None):
        self.repo, self.steps, self.zero = repo, [], time.perf_counter()
        self.focus = focus or []

    def step(self, phase: str, who: str, command: str, cwd: str | None = None) -> bool:
        started = time.perf_counter()
        if cwd and not Path(cwd).is_dir():  # an earlier step failed to make it; say so and carry on
            done = subprocess.CompletedProcess(command, 1, "", f"{cwd} does not exist")
        else:
            done = subprocess.run(
                command,
                shell=True,
                cwd=cwd or self.repo,
                capture_output=True,
                text=True,
                check=False,
            )
        said = [line for line in (done.stdout + done.stderr).strip().splitlines() if line.strip()]
        entry = {
            "phase": phase,
            "who": who,
            "start": round(started - self.zero, 3),
            "seconds": round(time.perf_counter() - started, 3),
            "ok": done.returncode == 0,
            "said": said[-1][:200] if said else "",
            "output": "\n".join(said[-12:])[-1500:],
            "command": command[:400],
        }
        entry.update(snapshot(self.repo))
        if phase in ("merge", "settle") and cwd is None:
            # After a merge the main line's files; after a failed one, the conflict as it sits on disk.
            entry["files"] = files(self.repo, "HEAD" if entry["ok"] else None, self.focus)
        self.steps.append(entry)
        return done.returncode == 0

    def absorb(self, log: str, shift: float | None = None) -> None:
        """Take the steps `git quilt plan` logged, shifted to this arm's clock."""
        if shift is None:
            shift = self.steps[-1]["start"] if self.steps else 0.0
        for line in Path(log).read_text().splitlines():
            entry = json.loads(line)
            entry["start"] = round(entry["start"] + shift, 3)
            entry["said"] = entry["said"][:200]
            entry.setdefault("command", "")
            made = re.search(r" as ([0-9a-f]{8})", entry["said"])
            if entry["phase"] == "merge" and entry["ok"] and made:  # what the merge produced
                entry["files"] = files(self.repo, made.group(1), self.focus)
            self.steps.append(entry)
        # what the plan declared: the first merge's first parent
        first = next((s for s in self.steps if s["phase"] == "merge" and s.get("files")), None)
        declared = next((s for s in self.steps if s["phase"] == "declare"), None)
        if first and declared:
            made = re.search(r" as ([0-9a-f]{8})", first["said"])
            declared["files"] = files(self.repo, made.group(1) + "^", self.focus)


def outline(path: str, text: str) -> list[dict]:
    """The units of a file, by quilt's own rule: a name, the lines it spans, and where its body starts.

    Asked of `git quilt units`, with lines counted from 0 as the replay page counts them. A file
    quilt has no grammar for has no units here: the page marks functions, and that is one file.
    """
    with tempfile.TemporaryDirectory() as scratch:
        target = Path(scratch) / Path(path).name
        target.write_text(text)
        done = subprocess.run(
            [quilt_bin(), "units", str(target), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
    if done.returncode != 0:
        return []
    found = json.loads(done.stdout)
    if found["whole_file"]:
        return []
    return [
        {
            "name": unit["name"],
            "from": unit["first_line"] - 1,
            "to": unit["last_line"] - 1,
            "body": unit["body_line"] - 1,
        }
        for unit in found["units"]
    ]


def files(repo: str, rev: str | None, paths: list[str]) -> dict:
    """The watched files at a commit, or as they are on disk when no commit is given."""
    out = {}
    for path in paths:
        if rev is None:
            on_disk = Path(repo, path)
            text = on_disk.read_text(errors="replace") if on_disk.exists() else None
        else:
            done = subprocess.run(
                ["git", "-C", repo, "show", f"{rev}:{path}"],
                capture_output=True,
                text=True,
                check=False,
            )
            text = done.stdout if done.returncode == 0 else None
        if text is None:
            continue
        if not path.endswith(".py"):  # a changelog is long; its top is where the entries go
            text = "\n".join(text.splitlines()[:16])
        out[path] = {"text": text[:6000], "units": outline(path, text)}
    return out


def snapshot(repo: str) -> dict:
    """Where every branch stands, as `git quilt plan` logs it."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", repo, *args], capture_output=True, text=True, check=False
        ).stdout

    head = git("rev-parse", "HEAD").strip()
    names = git(
        "for-each-ref", "--no-merged", head, "--format=%(refname:short)", "refs/heads"
    ).split()
    return {
        "main": head[:8],
        "branches": {n: int(git("rev-list", "--count", f"{head}..{n}") or 0) for n in names},
    }


def megabytes(*paths: str) -> int:
    done = subprocess.run(["du", "-sm", *paths], capture_output=True, text=True, check=False)
    return sum(int(line.split()[0]) for line in done.stdout.splitlines())


def scripts(scenario: dict, scratch: Path, arm: str = "") -> dict[str, str]:
    """Write each agent's work, and the plan's declaration, as files. Returns their commands."""
    out = {}
    for who in scenario["agents"]:
        if LIVE:
            tag = f"{scenario['key']}-{arm}-{who['branch']}"
            out[who["branch"]] = ask_agent(
                scratch, tag, ASK[scenario["key"]][who["branch"]], arm == "quilt"
            )
            continue
        path = scratch / f"{scenario['key']}-{who['branch']}.py"
        path.write_text(who["work"])
        out[who["branch"]] = f"python3 {path} && {TESTS}"
    if scenario.get("declare"):
        path = scratch / f"{scenario['key']}-declare.py"
        path.write_text(scenario["declare"])
        out["declare"] = f"python3 {path}"
    return out


def start(scenario: dict, repo: str, base: str, scratch: Path) -> None:
    """Put the repository at the scenario's starting point, the same for both arms."""
    for clean in (["reset", "-q", "--hard", base], ["clean", "-qfd", "src", "tests"]):
        subprocess.run(["git", "-C", repo, *clean], check=True)
    if scenario.get("setup"):
        path = scratch / f"{scenario['key']}-setup.py"
        path.write_text(scenario["setup"])
        subprocess.run(
            f"python3 {path} && git add -A && git commit -qm 'Set up the scenario'",
            shell=True,
            cwd=repo,
            check=True,
        )


def finish(arm: Arm, scenario: dict, disk: int) -> dict:
    arm.step("final check", "main", TESTS)
    passed = "passed" in arm.steps[-1]["said"] and "failed" not in arm.steps[-1]["said"]
    merges = [s for s in arm.steps if s["phase"] == "merge"]
    return {
        "steps": arm.steps,
        "wall_seconds": round(
            max(s["start"] + s["seconds"] for s in arm.steps if s["phase"] != "final check"), 2
        ),
        "disk_mb": disk,
        "merges_refused": sum(not s["ok"] for s in merges),
        "settled_by_hand": sum(s["phase"] == "settle" for s in arm.steps),
        "main_passes": passed,
        "final": arm.steps[-1]["said"],
    }


def worktree_arm(scenario: dict, repo: str, scratch: Path) -> dict:
    arm, run = Arm(repo, scenario.get("focus")), scripts(scenario, scratch, "worktree")
    trees = scratch / f"wt-{scenario['key']}"
    plan = scenario.get("plan")
    if plan:
        arm.step(
            "declare",
            plan,
            f"git worktree add -q {trees}/{plan} -b {plan} && cd {trees}/{plan} && {run['declare']} && git add -A && git commit -qm 'Declare'",
        )
        arm.steps[-1]["files"] = files(repo, plan, scenario.get("focus", []))

    def work(agent: dict) -> None:
        tree = f"{trees}/{agent['branch']}"
        arm.step(
            "workspace",
            agent["branch"],
            f"for n in 1 2 3 4 5; do git worktree add -q {tree} -b {agent['branch']} {plan or ''} 2>/dev/null && break; git branch -qD {agent['branch']} 2>/dev/null; sleep 0.2; done; cd {tree} && uv sync -q",
        )
        arm.step(
            "fill",
            agent["branch"],
            f"{run[agent['branch']]}; git add -A; git commit -qm 'Work' >/dev/null 2>&1; true",
            cwd=tree,
        )

    with ThreadPoolExecutor(len(scenario["agents"])) as pool:
        list(pool.map(work, scenario["agents"]))
    disk = megabytes(str(trees))
    if plan:
        arm.step("merge", plan, f"git merge -q --no-edit {plan}")
    for agent in scenario["agents"]:
        if not arm.step("merge", agent["branch"], f"git merge -q --no-edit {agent['branch']}"):
            if LIVE:  # a real agent is asked to settle it, in the main checkout
                tag = f"{scenario['key']}-worktree-settle-{agent['branch']}"
                ask = (
                    f"`git merge {agent['branch']}` has just stopped with conflicts in this checkout. Resolve them, "
                    "keeping what both sides intended wherever they do not contradict each other, and every changelog "
                    "entry. Run the tests for the files you touched with .venv/bin/python -m pytest, then finish the "
                    "merge with a commit."
                )
                arm.step("settle", agent["branch"], ask_agent(scratch, tag, ask))
                continue
            # Markers are removed from the changelog, and the incoming side kept elsewhere.
            arm.step(
                "settle",
                agent["branch"],
                "git checkout --theirs src 2>/dev/null; perl -ni -e 'print unless /^<<<<<<< / || /^=======$/ || /^>>>>>>> /' CHANGES.rst; git add -A; git commit -qm 'Settle the merge'",
            )
    out = finish(arm, scenario, disk)
    if LIVE:
        out.update(attach(out["steps"], scratch, f"{scenario['key']}-worktree"))
    subprocess.run(
        f"git worktree list --porcelain | grep -o '{trees}/[^ ]*' | xargs -r -n1 git worktree remove --force; git branch --list | grep -v '\\*' | xargs -r git branch -qD",
        shell=True,
        cwd=repo,
        capture_output=True,
    )
    return out


def quilt_arm(scenario: dict, repo: str, scratch: Path) -> dict:
    arm, run = Arm(repo, scenario.get("focus")), scripts(scenario, scratch, "quilt")
    plan = scratch / f"{scenario['key']}.toml"
    lines = [f"check = {CHECK!r}"]
    if scenario.get("plan"):
        lines += [f"name = {scenario['plan']!r}", f"declare = {run['declare']!r}"]
    for agent in scenario["agents"]:
        lines += [
            "",
            "[[fill]]",
            f"branch = {agent['branch']!r}",
            f"run = '''{run[agent['branch']]}'''",
        ]
        if agent.get("holes"):
            lines.append(f"holes = {json.dumps(agent['holes'])}")
    plan.write_text("\n".join(lines) + "\n")
    log = scratch / f"{scenario['key']}.jsonl"
    # A merge removes the branch's view, so the disk is read while the plan runs and the most seen
    # is kept. The worktrees are read once, when all four are there.
    disk = 0
    with subprocess.Popen(
        [quilt_bin(), "-C", repo, "plan", str(plan), "--log", str(log)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as running:
        while running.poll() is None:
            disk = max(disk, megabytes(f"{repo}/.git/quilt"))
            time.sleep(0.2)
    arm.absorb(str(log))
    arm.zero = time.perf_counter() - (arm.steps[-1]["start"] + arm.steps[-1]["seconds"])
    disk = max(disk, megabytes(f"{repo}/.git/quilt"))
    for step in [s for s in arm.steps if s["phase"] == "merge" and not s["ok"]]:
        if LIVE:  # the agent is handed quilt's own refusal, and nothing else
            tag = f"{scenario['key']}-quilt-settle-{step['who']}"
            ask = (
                "Your branch could not be merged into main. This is what the merge said:\n\n"
                f"{step['output']}\n\nYou are on that branch now. Run `git merge main`, put right whatever is "
                "needed, run the tests for the files you touched with .venv/bin/python -m pytest, and commit."
            )
            arm.step(
                "settle",
                step["who"],
                f"{quilt_bin()} run {step['who']} -- {ask_agent(scratch, tag, ask)}",
            )
        else:
            arm.step(
                "settle",
                step["who"],
                f'{quilt_bin()} run {step["who"]} -- sh -c "git merge -q --no-edit main; {scenario["settle"]}"',
            )
        arm.step("merge", step["who"], f"{quilt_bin()} merge {step['who']} --check '{CHECK}'")
    out = finish(arm, scenario, disk)
    if LIVE:
        out.update(attach(out["steps"], scratch, f"{scenario['key']}-quilt"))
    return out


# A tool keeps the agents apart and brings their work together. Each is a function that runs one
# scenario and returns what happened, and the key its result is stored under. To add one (another
# worktree manager, Jujutsu workspaces, virtual branches), write its function and name it here.
TOOLS = {"git-worktree": ("worktree", worktree_arm), "quilt": ("quilt", quilt_arm)}


def main(repo: str, out: str, model: str | None, only: str, tools: list[str]) -> None:
    global LIVE
    LIVE = model
    repo = str(Path(repo).resolve())
    base = subprocess.run(
        ["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    scratch = Path(repo).parent / "bench-scratch"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir()
    cpu = (
        next(
            (
                line.split(":")[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            platform.processor(),
        )
        if Path("/proc/cpuinfo").exists()
        else platform.processor()
    )
    result = {
        "agents": f"{AGENTS[AGENT]['name']}, {model}, headless" if model else "scripts",
        "versions": stamp(repo, model),
        "repository": "pallets/flask",
        "commit": base[:8],
        "system": f"{platform.system()} {platform.release().split('-')[0]}, {cpu}",
        "scenarios": [],
    }
    for scenario in [x for x in SCENARIOS if only in ("all", x["key"])]:
        entry = {k: scenario[k] for k in ("key", "title", "about", "units", "touches", "focus")}
        entry.update(
            {k: scenario[k] for k in ("holes", "signature", "uses", "plan") if k in scenario}
        )
        asked = ASK[scenario["key"]] if model else {}
        entry["agents"] = [
            {"branch": a["branch"], "told": asked.get(a["branch"], a["told"])}
            for a in scenario["agents"]
        ]
        for name, arm in (TOOLS[tool] for tool in tools):
            start(scenario, repo, base, scratch)
            entry["start_files"] = files(repo, "HEAD", scenario.get("focus", []))
            entry[name] = arm(scenario, repo, scratch)
            subprocess.run(
                "git branch --list | grep -v '\\*' | xargs -r git branch -qD; git for-each-ref --format='%(refname)' refs/quilt | xargs -r -n1 git update-ref -d; rm -rf .git/quilt; git worktree prune",
                shell=True,
                cwd=repo,
                capture_output=True,
            )
            print(
                f"{scenario['key']:<10} {name:<9} {entry[name]['wall_seconds']:5.1f} s  {entry[name]['disk_mb']:4d} MB  refused {entry[name]['merges_refused']}  main passes: {entry[name]['main_passes']}",
                file=sys.stderr,
            )
        result["scenarios"].append(entry)
        Path(out).write_text(json.dumps(result, indent=1) + "\n")
    start({"key": "end"}, repo, base, scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    Path(out).write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", help="a flask checkout with its dependencies installed")
    parser.add_argument("out", help="where to write the results, as JSON")
    parser.add_argument(
        "--agent", choices=sorted(AGENTS), help="run real agents with this command line tool"
    )
    parser.add_argument(
        "--model", default="sonnet", help="the model the agents use (default: sonnet)"
    )
    parser.add_argument(
        "--method",
        "--harness",
        dest="harness",
        choices=sorted(HARNESSES),
        default="default",
        help="a method layered on the agent, such as Spec Kit (default: the agent on its own)",
    )
    parser.add_argument(
        "--tool",
        action="append",
        choices=sorted(TOOLS),
        help="a tool to run; give it more than once (default: all)",
    )
    parser.add_argument("--scenario", default="all", help="one scenario by its key, or all")
    given = parser.parse_args()
    AGENT, HARNESS = given.agent or AGENT, given.harness
    main(
        given.repo,
        given.out,
        given.model if given.agent else None,
        given.scenario,
        given.tool or sorted(TOOLS),
    )
