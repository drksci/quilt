"""Black-box fixtures: the tool is only ever run as a command, never imported.

The binary comes from QUILT_BIN (a path to an executable that takes the subcommand as its
first argument, as `git-quilt` does). It defaults to the repository's own virtual environment.
"""

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BIN = ROOT / ".venv" / "bin" / "git-quilt"

PY = "import os\n\n\ndef alpha(x):\n    return x + 1\n\n\ndef beta(x):\n    return x * 2\n"
JS = "function greet(name) {\n  return 'hi ' + name;\n}\n\nfunction shout(text) {\n  return text;\n}\n"
RS = "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n\npub fn sub(a: i32, b: i32) -> i32 {\n    a - b\n}\n"
FILES = {
    "lib.py": PY,
    "app.js": JS,
    "src/lib.rs": RS,
    "notes.txt": "one\n",
    "CHANGES.md": "# Changes\n\n- first\n",
    ".gitignore": ".venv/\nnode_modules/\n",
}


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
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        SHELL="/bin/sh",
        LC_ALL="C",
    )
    env.update(extra or {})
    return env


@pytest.fixture(scope="session")
def quilt_bin() -> str:
    path = Path(os.environ.get("QUILT_BIN") or DEFAULT_BIN)
    if not path.is_file() or not os.access(path, os.X_OK):
        pytest.exit(f"QUILT_BIN {path} is not an executable file. Set QUILT_BIN to the binary.")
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
            input=stdin if stdin is not None else "",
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
        """Run a shell script on a branch, from outside, as a person or an agent would."""
        return self.quilt("run", branch, *flags, "--", "sh", "-c", script)

    def edit(self, branch: str, script: str) -> None:
        done = self.sh(branch, script)
        assert done.code == 0, done.both

    def show(self, rev: str, name: str) -> str:
        return self.git("show", f"{rev}:{name}")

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

    def overlaps(self) -> dict[str, dict]:
        return {o["surface"]: o for o in self.json("status", "--json")["overlaps"]}

    def task(self, name: str) -> dict:
        return next(t for t in self.json("status", "--json")["tasks"] if t["name"] == name)


@pytest.fixture
def repo(tmp_path, quilt_bin) -> Repo:
    """A repository on `main` with Python, JavaScript, Rust, a changelog and a plain note."""
    made = Repo(tmp_path / "repo", quilt_bin)
    made.home.mkdir()
    made.path.mkdir()
    made.git("init", "-q", "-b", "main")
    made.git("config", "user.name", "Pat")
    made.git("config", "user.email", "pat@example.com")
    for name, text in FILES.items():
        made.write(name, text)
    made.commit("first")
    # Installed dependencies: untracked, ignored, and so not on any branch.
    made.write(".venv/lib/site.py", "installed\n")
    made.write("node_modules/dep/index.js", "module.exports = 1;\n")
    return made


@pytest.fixture
def quilt(repo):
    """Run the binary in the scratch repository: quilt(*args) returns code, out and err."""
    return repo.quilt
