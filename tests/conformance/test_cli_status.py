"""status: the branches in flight, what each touches, and where two of them overlap."""

import re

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
    assert re.search(r"one  2 edits, 3 files, idle \d+ s, \w+ view", done.out)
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


def test_a_function_assigned_to_a_branch_is_a_stub_that_goes_from_not_declared_to_open(repo):
    repo.quilt("assign", "--for", "filler", "lib.py::gamma")
    assert "lib.py::gamma  not declared yet, for filler" in repo.quilt("status").out
    assert repo.json("status", "--json")["holes"] == {"lib.py::gamma": "not declared yet"}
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
