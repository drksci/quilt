"""Run each scenario two ways and log every step: a worktree per agent, and quilt.

    scripts/bench            # clones flask, installs it, runs everything, writes the report

The "agents" are small scripts, one per agent, that make a fixed edit. So
this measures the mechanics around an agent (workspace, isolation, merging)
and nothing about a model. Put a real agent's command in a scenario's `work`
to measure one.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUILT = str(HERE.parent / ".venv" / "bin" / "git-quilt")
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
        "settle": "git checkout --ours src/flask/demo_helpers.py 2>/dev/null; sed -i -e '/^<<<<<<< /d' -e '/^=======$/d' -e '/^>>>>>>> /d' CHANGES.rst; git add -A; git commit -qm 'Settle the merge'",
    },
    {
        "key": "signature",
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
        "settle": "git merge -q --no-edit main; sed -i 's/clamp(9, 0, 5)/clamp(9, low=0, high=5)/' tests/test_demo_helpers.py; git add -A; git commit -qm 'Call clamp with keywords' 2>/dev/null; true",
    },
]


class Arm:
    def __init__(self, repo: str):
        self.repo, self.steps, self.zero = repo, [], time.perf_counter()

    def step(self, phase: str, who: str, command: str, cwd: str | None = None) -> bool:
        started = time.perf_counter()
        done = subprocess.run(
            command, shell=True, cwd=cwd or self.repo, capture_output=True, text=True, check=False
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
        self.steps.append(entry)
        return done.returncode == 0

    def absorb(self, log: str) -> None:
        """Take the steps `git quilt plan` logged, shifted to this arm's clock."""
        shift = self.steps[-1]["start"] if self.steps else 0.0
        for line in Path(log).read_text().splitlines():
            entry = json.loads(line)
            entry["start"] = round(entry["start"] + shift, 3)
            entry["said"] = entry["said"][:200]
            entry.setdefault("command", "")
            self.steps.append(entry)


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


def scripts(scenario: dict, scratch: Path) -> dict[str, str]:
    """Write each agent's work, and the plan's declaration, as files. Returns their commands."""
    out = {}
    for agent in scenario["agents"]:
        path = scratch / f"{scenario['key']}-{agent['branch']}.py"
        path.write_text(agent["work"])
        out[agent["branch"]] = f"python3 {path} && {TESTS}"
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
    arm, run = Arm(repo), scripts(scenario, scratch)
    trees = scratch / f"wt-{scenario['key']}"
    plan = scenario.get("plan")
    if plan:
        arm.step(
            "declare",
            plan,
            f"git worktree add -q {trees}/{plan} -b {plan} && cd {trees}/{plan} && {run['declare']} && git add -A && git commit -qm 'Declare'",
        )

    def work(agent: dict) -> None:
        tree = f"{trees}/{agent['branch']}"
        arm.step(
            "workspace",
            agent["branch"],
            f"git worktree add -q {tree} -b {agent['branch']} {plan or ''} && cd {tree} && uv sync -q",
        )
        arm.step(
            "fill",
            agent["branch"],
            f"{run[agent['branch']]}; git add -A && git commit -qm 'Work'",
            cwd=tree,
        )

    with ThreadPoolExecutor(len(scenario["agents"])) as pool:
        list(pool.map(work, scenario["agents"]))
    disk = megabytes(str(trees))
    if plan:
        arm.step("merge", plan, f"git merge -q --no-edit {plan}")
    for agent in scenario["agents"]:
        if not arm.step("merge", agent["branch"], f"git merge -q --no-edit {agent['branch']}"):
            # Markers are removed from the changelog, and the incoming side kept elsewhere.
            arm.step(
                "settle",
                agent["branch"],
                "git checkout --theirs src 2>/dev/null; sed -i -e '/^<<<<<<< /d' -e '/^=======$/d' -e '/^>>>>>>> /d' CHANGES.rst; git add -A; git commit -qm 'Settle the merge'",
            )
    out = finish(arm, scenario, disk)
    subprocess.run(
        f"git worktree list --porcelain | grep -o '{trees}/[^ ]*' | xargs -r -n1 git worktree remove --force; git branch --list | grep -v '\\*' | xargs -r git branch -qD",
        shell=True,
        cwd=repo,
        capture_output=True,
    )
    return out


def quilt_arm(scenario: dict, repo: str, scratch: Path) -> dict:
    arm, run = Arm(repo), scripts(scenario, scratch)
    plan = scratch / f"{scenario['key']}.toml"
    lines = [f"check = {CHECK!r}"]
    if scenario.get("plan"):
        lines += [f"name = {scenario['plan']!r}", f"declare = {run['declare']!r}"]
    for agent in scenario["agents"]:
        lines += [
            "",
            "[[fill]]",
            f"branch = {agent['branch']!r}",
            f"run = {run[agent['branch']]!r}",
        ]
        if agent.get("holes"):
            lines.append(f"holes = {json.dumps(agent['holes'])}")
    plan.write_text("\n".join(lines) + "\n")
    log = scratch / f"{scenario['key']}.jsonl"
    subprocess.run(
        [QUILT, "-C", repo, "plan", str(plan), "--log", str(log)], capture_output=True, check=False
    )
    arm.absorb(str(log))
    arm.zero = time.perf_counter() - (arm.steps[-1]["start"] + arm.steps[-1]["seconds"])
    disk = megabytes(f"{repo}/.git/quilt")
    for step in [s for s in arm.steps if s["phase"] == "merge" and not s["ok"]]:
        arm.step(
            "settle",
            step["who"],
            f'{QUILT} run {step["who"]} -- sh -c "git merge -q --no-edit main; {scenario["settle"]}"',
        )
        arm.step("merge", step["who"], f"{QUILT} merge {step['who']} --check '{CHECK}'")
    return finish(arm, scenario, disk)


def main(repo: str, out: str) -> None:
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
        "repository": "pallets/flask",
        "commit": base[:8],
        "system": f"{platform.system()} {platform.release().split('-')[0]}, {cpu}",
        "scenarios": [],
    }
    for scenario in SCENARIOS:
        entry = {k: scenario[k] for k in ("key", "title", "about", "units", "touches")}
        entry.update(
            {k: scenario[k] for k in ("holes", "signature", "uses", "plan") if k in scenario}
        )
        entry["agents"] = [{"branch": a["branch"], "told": a["told"]} for a in scenario["agents"]]
        for name, arm in (("worktree", worktree_arm), ("quilt", quilt_arm)):
            start(scenario, repo, base, scratch)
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
    start({"key": "end"}, repo, base, scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    Path(out).write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
