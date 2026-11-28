import json
import pathlib
import subprocess

import pytest

from quilt import mcp, status, task


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    (tmp_path / "m.py").write_text(
        "import os\n\ndef a():\n    return 1\n\ndef b():\n    return 2\n"
    )
    (tmp_path / "CHANGES.md").write_text("- first\n")
    (tmp_path / "uv.lock").write_text("v = 1\n")
    (tmp_path / "AGENTS.md").write_text("Run `scripts/check --all` before every commit.\n")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "check").write_text("#!/bin/sh\n")
    (tmp_path / "scripts" / "check").chmod(0o755)
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "first")
    return str(tmp_path)


M = "import os\n\ndef a():\n    return {a}\n\ndef b():\n    return {b}\n"


def test_status_shows_each_task_and_what_it_touches(repo):
    task.write(repo, "one", "m.py", M.format(a=10, b=2).encode())
    task.write(repo, "two", "m.py", M.format(a=1, b=20).encode())
    found = status.status(repo)
    assert [(t.name, t.edits, t.files) for t in found.tasks] == [
        ("one", 1, ["m.py"]),
        ("two", 1, ["m.py"]),
    ]
    assert found.tasks[0].surfaces == {"m.py::a": "code"}
    assert found.overlaps == []  # the same file, and different units
    assert "no two tasks touch the same surface" in status.render(found)


def test_status_tells_a_collision_from_an_overlap_that_stands(repo):
    for name, entry in (("one", "- from one\n"), ("two", "- from two\n")):
        task.write(repo, name, "m.py", M.format(a=name == "one" and 10 or 11, b=2).encode())
        task.write(repo, name, "CHANGES.md", ("- first\n" + entry).encode())
        task.write(repo, name, "uv.lock", f"v = {name}\n".encode())
    overlaps = {o.surface: (o.kind, o.collides) for o in status.status(repo).overlaps}
    assert overlaps == {
        "m.py::a": ("code", True),
        "CHANGES.md::<top>": ("list", False),
        "uv.lock": ("derived", False),
    }
    shown = status.render(status.status(repo))
    assert "! m.py::a  one, two  collide" in shown
    assert "~ CHANGES.md::<top>  one, two  entries commute" in shown


def test_first_look_reads_the_repository_and_writes_nothing(repo):
    before = subprocess.run(
        ["git", "-C", repo, "status", "--porcelain", "--ignored"], capture_output=True, text=True
    ).stdout
    found = status.first_look(repo)
    assert found["check_commands"] == ["scripts/check", "scripts/check --all"]
    assert found["rule_files"] == ["AGENTS.md"]
    assert found["view"] in ("overlay", "clone", "checkout")
    assert "Nothing was written" in status.render_first_look(found)
    after = subprocess.run(
        ["git", "-C", repo, "status", "--porcelain", "--ignored"], capture_output=True, text=True
    ).stdout
    assert after == before == ""
    assert not (pathlib.Path(repo) / ".git" / "quilt").exists()


def talk(repo, *messages):
    out = []
    mcp.serve(repo, [json.dumps(m) for m in messages], lambda text: out.append(json.loads(text)))
    return out


def call(repo, name, **arguments):
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
    answer = talk(repo, request | {"params": {"name": name, "arguments": arguments}})[0]["result"]
    return answer["content"][0]["text"], answer["isError"]


def test_mcp_handshake_and_tool_list(repo):
    hello, listed = talk(
        repo,
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "x"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert hello["result"]["serverInfo"]["name"] == "quilt"
    assert hello["result"]["protocolVersion"] == mcp.PROTOCOLS[0]
    names = {tool["name"] for tool in listed["result"]["tools"]}
    assert {"quilt_status", "quilt_read", "quilt_write", "quilt_run", "quilt_init"} <= names


def test_mcp_tools_write_read_run_and_report(repo):
    assert call(repo, "quilt_write", task="one", path="CHANGES.md", content="- new\n")[1] is False
    assert call(repo, "quilt_read", task="one", path="CHANGES.md") == ("- new\n", False)
    output, failed = call(repo, "quilt_run", task="one", command="cat CHANGES.md; exit 3")
    assert (output, failed) == ("- new\n[exit status 3]", False)
    assert "one  1 edit, 1 file" in call(repo, "quilt_status")[0]


def test_mcp_errors_say_what_to_do_next(repo):
    text, failed = call(repo, "quilt_read", task="one", path="missing.txt")
    assert failed and "List its files with" in text
    text, failed = call(repo, "quilt_write", task="one")
    assert failed and "is missing. Send it and call again." in text
