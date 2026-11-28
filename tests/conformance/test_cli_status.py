"""status: the branches in flight, what each touches, and where two of them overlap."""

import re
from pathlib import Path

from conftest import without_notice

SIGNATURES = [
    ("lib.py", "def alpha(x)", "def alpha(x, y)", "lib.py::alpha"),
    ("app.js", "function greet(name)", "function greet(name, other)", "app.js::greet"),
    ("src/lib.rs", "pub fn add(a: i32, b: i32)", "pub fn add(a: i32, c: i64)", "src/lib.rs::add"),
]
BODIES = [
    ("lib.py", "x + 1", "x + 11", "lib.py::alpha"),
    ("app.js", "'hi ' + name", "'hello ' + name", "app.js::greet"),
    ("src/lib.rs", "a + b", "a + b + 1", "src/lib.rs::add"),
]


def test_with_no_branches_status_says_how_to_start_one(repo):
    done = repo.quilt("status")
    assert done.code == 0
    assert re.match(r"main  [0-9a-f]{8}\n", done.out)
    assert "no branches in flight. Start one with `git quilt switch BRANCH`." in done.out


def test_status_json_with_no_branches_has_the_full_shape(repo):
    found = repo.json("status", "--json")
    assert found["head"] == repo.git("rev-parse", "HEAD") and found["branch"] == "main"
    assert (found["tasks"], found["overlaps"], found["locks"], found["holes"]) == ([], [], [], {})


def test_status_shows_each_branch_with_its_edits_files_and_view(repo):
    repo.edit("one", "echo a >> notes.txt; echo b >> CHANGES.md; git commit -qam mine")
    repo.edit("one", "echo c > extra.txt")
    done = repo.quilt("status")
    assert re.search(r"one  2 edits, 3 files, idle \d+ s, view: \w+", done.out)
    assert "no two branches change the same file or function" in done.out


def test_status_json_describes_each_branch(repo):
    repo.edit("one", "echo a >> notes.txt; echo b > extra.txt")
    found = repo.task("one")
    assert re.fullmatch(r"[0-9a-f]{40}", found["commit"])
    assert found["commit"] == repo.git("rev-parse", "one")
    assert (found["edits"], found["behind"], found["onto"]) == (1, 0, "main")
    assert found["files"] == ["extra.txt", "notes.txt"]
    assert found["surfaces"] == {"extra.txt::<top>": "list", "notes.txt::<top>": "list"}
    assert found["edges"] == [] and found["patches"] == []
    assert isinstance(found["idle_seconds"], int) and found["view"] in ("overlay", "copy", "clone")


def test_a_body_change_is_a_code_surface_with_no_signature_edge(repo):
    repo.change_all("b", [(path, old, new) for path, old, new, _ in BODIES])
    found = repo.task("b")
    assert found["surfaces"] == {surface: "code" for *_, surface in BODIES} and found["edges"] == []
    out = repo.quilt("status").out
    for *_, surface in BODIES:
        assert re.search(rf"code\s+{re.escape(surface)}\n", out)


def test_a_signature_change_is_listed_as_an_edge_in_each_language(repo):
    repo.change_all("b", [(path, old, new) for path, old, new, _ in SIGNATURES])
    found = repo.task("b")
    surfaces = sorted(surface for *_, surface in SIGNATURES)
    assert found["edges"] == surfaces == sorted(found["surfaces"])


def test_a_file_with_no_grammar_is_one_list_surface(repo):
    repo.edit("b", "echo more >> notes.txt")
    assert repo.task("b")["surfaces"] == {"notes.txt::<top>": "list"}


def test_a_binary_file_is_an_opaque_surface_and_two_changes_to_it_collide(repo):
    for name in ("one", "two"):
        repo.edit(name, f"printf '\\000{name}' > blob.bin")
    assert repo.task("one")["surfaces"] == {"blob.bin": "opaque"}
    found = repo.overlaps()["blob.bin"]
    assert found["kind"] == "opaque" and found["collides"] is True


def test_a_lockfile_is_a_derived_surface_that_never_collides(repo):
    for name in ("one", "two"):
        repo.edit(name, f"echo '{name}' > package-lock.json")
    found = repo.overlaps()["package-lock.json"]
    assert found["kind"] == "derived" and found["collides"] is False
    done = repo.quilt("status").out
    assert re.search(r"~ package-lock.json  one, two  regenerated, not merged", done)


def test_two_branches_changing_one_function_are_flagged_as_colliding(repo):
    repo.change_all("one", [(path, old, new) for path, old, new, _ in BODIES])
    repo.change_all("two", [(path, old, new + " ") for path, old, new, _ in BODIES])
    found = repo.overlaps()
    out = repo.quilt("status").out
    for *_, surface in BODIES:
        assert found[surface]["tasks"] == ["one", "two"] and found[surface]["collides"] is True
        assert re.search(rf"^\s+! {re.escape(surface)}  one, two  collide$", out, re.M)
        assert re.search(rf"! code\s+{re.escape(surface)}", out)


def test_two_branches_changing_different_functions_of_one_file_do_not_overlap(repo):
    repo.change("one", "lib.py", "x + 1", "x + 11")
    repo.change("two", "lib.py", "x * 2", "x * 22")
    assert repo.overlaps() == {}
    assert "no two branches change the same file or function" in repo.quilt("status").out


def test_two_branches_adding_to_one_list_overlap_but_both_stand(repo):
    repo.edit("one", "echo '- one' >> CHANGES.md")
    repo.edit("two", "echo '- two' >> CHANGES.md")
    found = repo.overlaps()["CHANGES.md::<top>"]
    assert found["kind"] == "list" and found["collides"] is False
    assert "~ CHANGES.md::<top>  one, two  entries commute" in repo.quilt("status").out


def test_a_branch_and_the_branch_it_started_from_are_one_line_of_work(repo):
    repo.change("parent", "lib.py", "x + 1", "x + 11")
    repo.edit("child", "echo '# c' >> lib.py", "--from", "parent")
    assert repo.overlaps() == {}
    assert "child (onto parent)" in repo.quilt("status").out


def test_a_branch_the_main_line_has_moved_past_is_reported_as_behind(repo):
    repo.edit("old", "echo a >> notes.txt")
    repo.edit("new", "echo b >> CHANGES.md")
    repo.quilt("merge", "new")
    assert repo.task("old")["behind"] >= 1
    assert re.search(r"old  1 edit, 1 file, idle \d+ s, \d+ behind", repo.quilt("status").out)


def test_a_merged_branch_is_no_longer_in_flight(repo):
    repo.edit("one", "echo a >> notes.txt")
    repo.quilt("merge", "one")
    assert repo.json("status", "--json")["tasks"] == []


def test_a_person_lock_is_listed_under_its_own_heading(repo):
    repo.quilt("lock", "tests/")
    done = repo.quilt("status")
    assert re.search(r"locked by a person\n\s+tests  Pat, \d+ s", done.out)
    assert repo.json("status", "--json")["locks"][0]["surface"] == "tests"


def test_a_function_assigned_to_a_branch_is_a_patch_that_goes_from_not_written_to_open(repo):
    repo.quilt("assign", "--for", "filler", "lib.py::gamma")
    assert "lib.py::gamma  not written yet, for filler" in repo.quilt("status").out
    assert repo.json("status", "--json")["holes"] == {"lib.py::gamma": "not written yet"}
    repo.quilt("unlock", "--for", "filler")
    repo.quilt("assign", "--for", "filler", "lib.py::beta")
    assert "lib.py::beta  open, for filler" in repo.quilt("status").out
    repo.change("filler", "lib.py", "x * 2", "x * 4")
    assert "lib.py::beta  being filled, for filler" in repo.quilt("status").out
    assert repo.json("status", "--json")["holes"] == {"lib.py::beta": "being filled"}


def test_a_main_checkout_off_any_branch_is_reported_as_detached(repo):
    repo.git("checkout", "-q", "--detach")
    repo.edit("one", "echo a >> notes.txt")
    out = repo.quilt("status").out
    assert re.match(r"detached  [0-9a-f]{8}\n", out)
    assert repo.json("status", "--json")["branch"] == "detached"


def test_a_command_in_a_view_warns_when_the_branch_will_not_merge_cleanly(repo):
    repo.change("first", "lib.py", "x + 1", "x + 11")
    repo.change("second", "lib.py", "x + 1", "x + 12")
    done = repo.sh("second", "echo '# again' >> lib.py")
    assert done.code == 0 and done.out == ""
    assert "lib.py::alpha is also changed by 'first'" in done.err
    assert "The first to merge wins" in done.err


def test_a_command_in_a_view_warns_when_it_changed_something_locked(repo):
    repo.quilt("lock", "lib.py")
    done = repo.sh("w", "echo '# c' >> lib.py")
    assert done.code == 0
    assert "locked by Pat, so this branch cannot merge with that change" in done.err
    assert "`git quilt unlock lib.py`" in done.err


OLD_WORDS = re.compile(r"\b(declare[sd]?|holes?|reserv\w*|stubs?|claim\w*)\b", re.IGNORECASE)
COMMANDS = [
    "status", "switch", "run", "alone", "clean", "assign", "lock", "locks", "unlock", "merge",
    "plan", "init", "brief", "mcp", "survey",
]  # fmt: skip


def test_status_calls_an_assigned_function_a_patch_not_a_stub(repo):
    repo.quilt("assign", "--for", "filler", "lib.py::gamma")
    shown = repo.quilt("status").out
    assert "\npatches\n  lib.py::gamma  not written yet, for filler" in shown
    assert OLD_WORDS.search(shown) is None


def test_help_and_the_pages_an_agent_reads_use_none_of_the_old_words(repo):
    shown = [repo.quilt("--help").out, repo.quilt("brief").out, repo.quilt("init").out]
    shown += [repo.quilt(command, "--help").out for command in COMMANDS]
    for text in shown:
        assert OLD_WORDS.search(text) is None, OLD_WORDS.search(text).group(0)
    root = Path(__file__).resolve().parents[2]
    for page in ("docs/llms.txt", "docs/usage.md"):
        found = OLD_WORDS.search((root / page).read_text())
        assert found is None, f"{page} still says {found.group(0)!r}"


def test_assign_and_lock_each_say_what_they_do_in_one_line(repo):
    listed = repo.quilt("--help").out
    assert re.search(r"^  assign  assign files or functions to a branch to fill", listed, re.M)
    assert re.search(r"^  lock +lock .* \(your own lock\)", listed, re.M)


def test_loose_text_two_branches_add_to_the_end_of_a_code_file_is_said_to_collide(repo):
    for name in ("one", "two"):
        more = f"\n\ndef extra_{name}(x):\n    return x\n"
        repo.edit(name, f"printf '{more}' >> lib.py")
    found = repo.overlaps()["lib.py::<top>"]
    assert found["collides"] is True and found["verdict"] == "collide"
    out = repo.quilt("status").out
    assert "! lib.py::<top>  one, two  collide" in out and "commute" not in out
    assert repo.quilt("merge", "one").code == 0
    assert repo.quilt("merge", "two").code == 1  # as status said


def test_loose_text_changed_in_two_places_of_a_code_file_is_said_to_merge_cleanly(repo):
    repo.change("one", "lib.py", "import os\n", "import os\nimport sys\n")
    repo.edit("two", "printf '\\n\\ndef extra(x):\\n    return x\\n' >> lib.py")
    found = repo.overlaps()["lib.py::<top>"]
    assert found["collides"] is False and "clean" in found["verdict"]
    assert re.search(r"~ lib.py::<top>  one, two  merge is clean", repo.quilt("status").out)
    assert repo.quilt("merge", "one").code == 0 and repo.quilt("merge", "two").code == 0
    assert "import sys" in repo.blob("main", "lib.py") and "def extra" in repo.blob(
        "main", "lib.py"
    )


def test_a_branch_made_inside_a_view_is_not_another_agent(repo):
    repo.edit(
        "agent", "echo more >> notes.txt && git add -A && git commit -qm more && git branch spare"
    )
    repo.edit("agent", "echo again >> notes.txt && git add -A && git commit -qm again")
    assert "spare" in repo.branches() and repo.overlaps() == {}
    assert "no two branches change the same file or function" in repo.quilt("status").out
    done = repo.sh("agent", "git branch other && echo third >> notes.txt")
    assert without_notice(done.err) == "" and repo.overlaps() == {}


def test_two_separate_agents_on_one_file_are_still_flagged_beside_a_side_branch(repo):
    repo.edit("one", "echo a >> lib.py && git add -A && git commit -qm a && git branch spare")
    repo.edit("two", "echo b >> lib.py")
    assert repo.overlaps()["lib.py::<top>"]["tasks"] == ["one", "two"]


def test_a_rename_and_an_edit_of_one_file_are_said_to_merge_not_to_collide(repo):
    repo.edit("rename", "git mv lib.py util.py && git commit -qm rename")
    repo.change("edit", "lib.py", "x * 2", "x * 22")
    found = repo.overlaps()
    assert found and all(not o["collides"] for o in found.values())
    assert any(o["verdict"] == "merge follows the rename" for o in found.values())
    assert "merge follows the rename" in repo.quilt("status").out
    assert repo.quilt("merge", "rename").code == 0
    done = repo.quilt("merge", "edit")
    assert done.code == 0 and "x * 22" in repo.blob("main", "util.py")


def test_a_deleted_file_that_another_branch_edits_is_still_said_to_collide(repo):
    repo.edit("delete", "git rm -q lib.py && git commit -qm delete")
    repo.change("edit", "lib.py", "x * 2", "x * 22")
    found = repo.overlaps()
    assert found and all(o["collides"] for o in found.values())
    assert repo.quilt("merge", "delete").code == 0 and repo.quilt("merge", "edit").code == 1


def test_the_status_tree_names_the_kind_of_view_so_a_newcomer_can_read_it(repo):
    repo.edit("w", "echo x >> notes.txt")
    shown = repo.quilt("status").out
    assert re.search(r"w  1 edit, 1 file, idle \d+ s, view: (overlay|clone|copy)", shown)
    assert "overlay view" not in shown
