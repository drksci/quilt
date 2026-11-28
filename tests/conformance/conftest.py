"""Black-box fixtures: the tool is only ever run as a command, never imported.

The binary comes from QUILT_BIN (a path to an executable that takes the subcommand as its
first argument, as `git-quilt` does). It defaults to the one `cargo build` makes in this
repository, which is built here when it is missing.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BIN = ROOT / "target" / "debug" / "git-quilt"

FILES = {
    "lib.py": (
        "import os\n\n\ndef alpha(x):\n    return x + 1\n\n\ndef beta(x):\n    return x * 2\n"
    ),
    "app.js": (
        "function greet(name) {\n  return 'hi ' + name;\n}\n\n"
        "function shout(text) {\n  return text;\n}\n"
    ),
    "src/lib.rs": (
        "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n\n"
        "pub fn sub(a: i32, b: i32) -> i32 {\n    a - b\n}\n"
    ),
    "notes.txt": "one\n",
    "CHANGES.md": "# Changes\n\n- first\n",
    ".gitignore": ".venv/\nnode_modules/\n",
}


NOTICE = "git quilt: ports are shared here"


def without_notice(err: str) -> str:
    """Standard error without quilt's one-off note that ports are shared, which a machine with no
    `pasta` prints on every run, for tests that are about something else."""
    return "".join(line for line in err.splitlines(True) if not line.startswith(NOTICE))


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def both(self) -> str:
        return self.out + self.err


def clean_env(home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    """The caller's environment without Git settings, quilt's own variable, or a global config."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "QUILT_BRANCH"}
    env.update(
        HOME=str(home),
        # Grammars are downloaded once to the real cache, not once for each test's new HOME.
        XDG_CACHE_HOME=os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        SHELL="/bin/sh",
        LC_ALL="C",
    )
    env.update(extra or {})
    return env


def built_binary() -> Path:
    """The default binary, built with `cargo build` when it is not there yet."""
    if DEFAULT_BIN.is_file():
        return DEFAULT_BIN
    if shutil.which("cargo") is None:
        pytest.exit(
            f"{DEFAULT_BIN} is not built and `cargo` is not installed. Install a Rust toolchain "
            "(https://rustup.rs) and run `cargo build`, or set QUILT_BIN to a git-quilt binary."
        )
    done = subprocess.run(["cargo", "build"], cwd=ROOT, capture_output=True, text=True)
    if done.returncode != 0:
        pytest.exit(f"`cargo build` failed, so there is no binary to test:\n{done.stderr}")
    return DEFAULT_BIN


@pytest.fixture(scope="session")
def quilt_bin() -> str:
    named = os.environ.get("QUILT_BIN")
    path = Path(named) if named else built_binary()
    if not path.is_file() or not os.access(path, os.X_OK):
        pytest.exit(
            f"QUILT_BIN {path} is not an executable file. Set QUILT_BIN to the binary, "
            "or unset it to test the one `cargo build` makes."
        )
    return str(path)


class Repo:
    """A scratch repository, and the binary run inside it."""

    def __init__(self, path: Path, binary: str):
        self.path, self.binary = path, binary
        self.home = path.parent / "home"

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        return clean_env(self.home, extra)

    def git(self, *args: str, check: bool = True) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.path), *args],
            capture_output=True,
            text=True,
            env=self.env(),
            check=False,
        )
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip()

    def quilt(
        self,
        *args: str,
        cwd: Path | str | None = None,
        stdin: str | None = None,
        env: dict[str, str] | None = None,
    ) -> Result:
        done = subprocess.run(
            [self.binary, *args],
            cwd=cwd or self.path,
            input=stdin or "",
            capture_output=True,
            text=True,
            env=self.env(env),
            timeout=120,
            check=False,
        )
        return Result(done.returncode, done.stdout, done.stderr)

    def write(self, name: str, text: str, mode: int | None = None) -> Path:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        if mode:
            target.chmod(mode)
        return target

    def commit(self, message: str = "change") -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def sh(self, branch: str, script: str, *flags: str) -> Result:
        """Run a shell script on a branch from outside, as a person or an agent would."""
        return self.quilt("run", branch, *flags, "--", "sh", "-c", script)

    def edit(self, branch: str, script: str, *flags: str) -> None:
        done = self.sh(branch, script, *flags)
        assert done.code == 0, done.both

    def put(self, branch: str, files: dict[str, str | None], *flags: str) -> None:
        """Write files on a branch in one command; None removes a file."""
        lines = []
        for name, text in files.items():
            if text is None:
                lines.append(f"rm -f '{name}'")
            else:
                lines.append(f"mkdir -p \"$(dirname '{name}')\"\ncat > '{name}' <<'QUILT_EOF'")
                lines.append(f"{text}QUILT_EOF" if text.endswith("\n") else f"{text}\nQUILT_EOF")
        self.edit(branch, "\n".join(lines) + "\n", *flags)

    def show(self, rev: str, name: str) -> str:
        return self.git("show", f"{rev}:{name}")

    def blob(self, rev: str, name: str) -> str:
        """A file as committed, exactly: `show` drops the final newline."""
        done = subprocess.run(
            ["git", "-C", str(self.path), "show", f"{rev}:{name}"],
            capture_output=True,
            text=True,
            env=self.env(),
            check=True,
        )
        return done.stdout

    def change(self, branch: str, name: str, old: str, new: str, *flags: str, base: str = "main"):
        self.change_all(branch, [(name, old, new)], *flags, base=base)

    def change_all(
        self, branch: str, edits: list[tuple[str, str, str]], *flags: str, base: str = "main"
    ):
        """Replace text in files as they are on `base`, on a branch, with no shell quoting."""
        files: dict[str, str | None] = {}
        for name, old, new in edits:
            text = files.get(name) or self.blob(base, name)
            assert old in text, f"{old!r} is not in {name} on {base}"
            files[name] = text.replace(old, new)
        self.put(branch, files, *flags)

    def tracked(self, rev: str) -> list[str]:
        return self.git("ls-tree", "-r", "--name-only", rev).splitlines()

    def branches(self) -> list[str]:
        return self.git("for-each-ref", "--format=%(refname:short)", "refs/heads").split()

    def lock_refs(self) -> list[str]:
        return self.git("for-each-ref", "--format=%(refname)", "refs/quilt/locks/").split()

    def views(self) -> list[str]:
        home = self.path / ".git" / "quilt" / "views"
        return sorted(p.name for p in home.iterdir() if p.is_dir()) if home.exists() else []

    def json(self, *args: str):
        done = self.quilt(*args)
        assert done.code == 0, done.both
        return json.loads(done.out)

    def task(self, name: str) -> dict:
        return next(t for t in self.json("status", "--json")["tasks"] if t["name"] == name)

    def overlaps(self) -> dict[str, dict]:
        return {o["surface"]: o for o in self.json("status", "--json")["overlaps"]}


def make_repo(path: Path, binary: str) -> Repo:
    made = Repo(path, binary)
    made.home.mkdir(parents=True, exist_ok=True)
    made.path.mkdir(parents=True, exist_ok=True)
    made.git("init", "-q", "-b", "main")
    made.git("config", "user.name", "Pat")
    made.git("config", "user.email", "pat@example.com")
    return made


@pytest.fixture
def repo(tmp_path, quilt_bin) -> Repo:
    """A repository on `main` with Python, JavaScript, Rust, a changelog and a plain note."""
    made = make_repo(tmp_path / "repo", quilt_bin)
    for name, text in FILES.items():
        made.write(name, text)
    made.commit("first")
    # Installed dependencies: untracked, ignored, and so on no branch.
    made.write(".venv/lib/site.py", "installed\n")
    made.write("node_modules/dep/index.js", "module.exports = 1;\n")
    return made


@pytest.fixture
def empty_repo(tmp_path, quilt_bin) -> Repo:
    """A repository with no commit."""
    return make_repo(tmp_path / "empty", quilt_bin)


@pytest.fixture
def quilt(repo):
    """Run the binary in the scratch repository: quilt(*args) gives code, out and err."""
    return repo.quilt


@pytest.fixture(scope="session")
def tier_problem(tmp_path_factory, quilt_bin):
    """Why a kind of view cannot be made on this machine, or None when it can."""
    seen: dict[str, str | None] = {}

    def problem(tier: str) -> str | None:
        if tier not in seen:
            probe = make_repo(tmp_path_factory.mktemp(f"probe-{tier}") / "repo", quilt_bin)
            probe.write("a.txt", "a\n")
            probe.commit("first")
            done = probe.quilt("run", "probe", "--tier", tier, "--", "true")
            seen[tier] = None if done.code == 0 else done.err.strip().splitlines()[0]
        return seen[tier]

    return problem


@pytest.fixture
def need_tier(tier_problem):
    """Skip the test, with the reason given by the binary, when a kind of view is unavailable."""

    def need(tier: str) -> None:
        why = tier_problem(tier)
        if why:
            pytest.skip(f"no {tier} view on this machine: {why}")

    return need
