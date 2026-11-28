"""Pinning: a function is assigned to the first branch that changes it, from the edit itself."""

import json

import pytest

CODE = "import os\n\n\ndef get(k):\n    return 1\n\n\ndef put(k, v):\n    return 2\n"


@pytest.fixture
def code(repo):
    repo.write("store.py", CODE)
    repo.commit("store")
    return repo


def held(repo) -> dict[str, str]:
    return {lock["surface"]: lock["holder"] for lock in repo.json("locks", "--json")}


def edit_and(repo, branch: str, old: str, new: str, then: str):
    """Change store.py in the branch's view, run `then` there, and print its exit status."""
    script = f"sed 's/{old}/{new}/' store.py > s && mv s store.py; {then}; echo status=$?"
    return repo.sh(branch, script)


def test_the_first_branch_to_change_a_function_is_assigned_it(code):
    done = edit_and(code, "a", "return 2", "return 22", f"{code.binary} pin store.py")
    assert "Assigned store.py::put to a." in done.out and "status=0" in done.out
    assert held(code) == {"store.py::put": "a"}  # get() was not changed, so it is not pinned


def test_branches_changing_different_functions_of_one_file_do_not_clash(code):
    edit_and(code, "a", "return 2", "return 22", f"{code.binary} pin store.py")
    done = edit_and(code, "b", "return 1", "return 11", f"{code.binary} pin store.py")
    assert "status=0" in done.out
    assert held(code) == {"store.py::put": "a", "store.py::get": "b"}


def test_a_second_branch_changing_the_same_function_is_told_at_its_edit(code):
    edit_and(code, "a", "return 2", "return 22", f"{code.binary} pin store.py")
    done = edit_and(code, "c", "return 2", "return 23", f"{code.binary} pin store.py")
    assert "status=2" in done.out
    assert "store.py::put ('a' has it)" in done.err
    assert "tell whoever gave you this task" in done.err and "git quilt unlock" in done.err
    assert held(code) == {"store.py::put": "a"}


def test_the_hook_reads_the_edited_file_from_an_agents_tool_and_answers_with_status_2(code):
    edit_and(code, "a", "return 2", "return 22", f"{code.binary} pin store.py")
    said = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": "PWD/store.py"}})
    hook = f"echo '{said}' | sed \"s#PWD#$PWD#\" | {code.binary} hook"
    first = edit_and(code, "b", "return 1", "return 11", hook)
    assert "status=0" in first.out and held(code)["store.py::get"] == "b"
    clash = edit_and(code, "c", "return 2", "return 23", hook)
    assert "status=2" in clash.out and "store.py::put ('a' has it)" in clash.err


def test_pinning_again_and_text_outside_any_function_change_nothing(code):
    edit_and(code, "a", "return 2", "return 22", f"{code.binary} pin store.py")
    again = edit_and(code, "a", "return 22", "return 222", f"{code.binary} pin store.py")
    assert "status=0" in again.out and "Assigned" not in again.out
    loose = edit_and(code, "b", "import os", "import sys", f"{code.binary} pin store.py")
    assert "status=0" in loose.out
    notes = code.sh("b", f"echo more >> notes.txt; {code.binary} pin notes.txt; echo status=$?")
    assert "status=0" in notes.out
    assert held(code) == {"store.py::put": "a"}


def test_a_pin_is_released_when_its_branch_merges(code):
    edit_and(code, "a", "return 2", "return 22", f"{code.binary} pin store.py")
    assert code.quilt("merge", "a").code == 0
    assert held(code) == {}
    done = edit_and(code, "c", "return 22", "return 23", f"{code.binary} pin store.py")
    assert "Assigned store.py::put to c." in done.out


def test_outside_a_view_pin_says_where_to_run_it_and_the_hook_does_nothing(code):
    done = code.quilt("pin", "store.py")
    assert done.code == 1 and "git quilt run BRANCH -- git quilt pin FILE" in done.err
    hook = code.quilt("hook", stdin='{"tool_input":{"file_path":"store.py"}}')
    assert hook.code == 0 and hook.out == "" and held(code) == {}
