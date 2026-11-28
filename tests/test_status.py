import json
import pathlib
import subprocess

import pytest

from quilt import locks, mcp, merge, status, task
from quilt.git import GitError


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
        task.write(repo, name, "CHANGES.md", ("- first\n" + entry).encode())
        task.write(repo, name, "uv.lock", f"v = {name}\n".encode())
    task.write(repo, "one", "notes.txt", b"from one\n")
    task.write(repo, "two", "notes.txt", b"from two\n")
    task.write(repo, "one", "notes.txt", b"from one, reworded\n")
    overlaps = {o.surface: (o.kind, o.collides) for o in status.status(repo).overlaps}
    assert overlaps == {
        "CHANGES.md::<top>": ("list", False),
        "notes.txt::<top>": ("list", False),
        "uv.lock": ("derived", False),
    }
    shown = status.render(status.status(repo))
    assert "~ CHANGES.md::<top>  one, two  entries commute" in shown


def test_two_tasks_changing_one_unit_are_both_kept_and_both_told(repo):
    task.write(repo, "one", "m.py", M.format(a=10, b=2).encode())
    task.write(repo, "two", "m.py", M.format(a=11, b=2).encode())  # never refused
    overlaps = {o.surface: o.collides for o in status.status(repo).overlaps}
    assert overlaps == {"m.py::a": True}
    (said,) = status.concerns(repo, "two")
    assert "m.py::a is also changed by task 'one'. The first to merge wins" in said
    assert "! m.py::a  one, two  collide" in status.render(status.status(repo))


def test_a_lock_held_by_a_person_is_reported_and_stops_the_merge(repo):
    locks.take(repo, "Ada", ["CHANGES.md", "scripts"], locks.PERSON)
    task.write(repo, "one", "CHANGES.md", b"- rewritten\n")
    task.write(repo, "one", "scripts/check", b"#!/bin/sh\nexit 0\n")
    said = "\n".join(status.concerns(repo, "one"))
    assert "CHANGES.md is locked by Ada, so this task cannot merge with that change" in said
    assert "scripts/check is locked by Ada" in said and "`git quilt unlock scripts`" in said
    with pytest.raises(GitError, match="is locked by Ada"):
        merge.merge(repo, "one", checked=False)
    assert "locked by a person" in status.render(status.status(repo))
    assert "CHANGES.md  Ada" in status.render(status.status(repo))
    locks.release(repo, surface="CHANGES.md")
    locks.release(repo, surface="scripts")
    assert "Merged task 'one' into main" in merge.merge(repo, "one", checked=False)


def test_a_unit_can_be_locked_for_a_task_before_it_exists(repo):
    locks.take(repo, "one", ["m.py::c", "m.py::d"])
    with pytest.raises(GitError, match="m.py::c is reserved for task 'one'"):
        locks.take(repo, "two", ["m.py::b", "m.py::c"])
    assert "m.py::b" not in locks.held(repo)  # all or none
    grown = M.format(a=1, b=2) + "\ndef c():\n    return 3\n"
    task.write(repo, "two", "m.py", grown.encode())
    assert "m.py::c is reserved for task 'one'" in status.concerns(repo, "two")[0]
    shown = status.render(status.status(repo))
    assert "m.py::d  not declared yet, for one" in shown
    assert "m.py::c  not declared yet, for one" in shown


def test_a_hole_is_declared_with_a_stand_in_then_filled_without_a_check(repo):
    def run(*args):
        subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)

    run("config", "user.name", "t")
    run("config", "user.email", "t@example.com")
    # The check fails, to show that filling a hole does not run it.
    task.write(repo, "plan", "scripts/check", b"#!/bin/sh\nexit 1\n")
    stub = M.format(a=1, b=2) + "\ndef c(n):\n    raise NotImplementedError\n"
    task.write(repo, "plan", "m.py", stub.encode())
    assert "no signature changed" in merge.merge(repo, "plan")  # adding a unit is safe
    locks.take(repo, "fill-c", ["m.py::c"])
    assert "m.py::c  open, for fill-c" in status.render(status.status(repo))
    task.write(
        repo, "fill-c", "m.py", stub.replace("raise NotImplementedError", "return n").encode()
    )
    assert "m.py::c  being filled, for fill-c" in status.render(status.status(repo))
    assert "not checked: no signature changed" in merge.merge(repo, "fill-c")
    assert locks.held(repo) == {}  # filled, so the hole is gone
    # Changing the signature is what the check is for.
    task.write(repo, "widen", "m.py", stub.replace("def c(n):", "def c(n, m):").encode())
    assert status.status(repo).tasks[0].edges == ["m.py::c"]
    with pytest.raises(GitError, match="the check `scripts/check` then fails"):
        merge.merge(repo, "widen")


def test_a_tasks_lock_lapses_when_idle_and_a_persons_does_not(repo, monkeypatch):
    locks.take(repo, "one", ["m.py::a"])
    locks.take(repo, "Ada", ["CHANGES.md"], locks.PERSON)
    monkeypatch.setattr(locks, "IDLE", -1)
    locks.take(repo, "two", ["m.py::a"])
    assert locks.held(repo)["m.py::a"][0].holder == "two"
    with pytest.raises(GitError, match="locked by Ada"):
        locks.take(repo, "two", ["CHANGES.md"])


def test_the_briefing_names_what_the_repository_already_has(repo):
    text = status.brief(status.first_look(repo))
    assert "`AGENTS.md`" in text and "`scripts/check`" in text
    assert "Keep following the process" in text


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
    assert {
        "quilt_status",
        "quilt_show",
        "quilt_add",
        "quilt_run",
        "quilt_brief",
        "quilt_lock",
    } <= names


def test_mcp_tools_write_read_run_and_report(repo):
    assert call(repo, "quilt_add", task="one", path="CHANGES.md", content="- new\n")[1] is False
    assert call(repo, "quilt_show", task="one", path="CHANGES.md") == ("- new\n", False)
    output, failed = call(repo, "quilt_run", task="one", command="cat CHANGES.md; exit 3")
    assert (output, failed) == ("- new\n[exit status 3]", False)
    assert "one  1 edit, 1 file" in call(repo, "quilt_status")[0]


def test_mcp_errors_say_what_to_do_next(repo):
    text, failed = call(repo, "quilt_show", task="one", path="missing.txt")
    assert failed and "List its files with" in text
    text, failed = call(repo, "quilt_add", task="one")
    assert failed and "is missing. Send it and call again." in text
