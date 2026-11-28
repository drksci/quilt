"""lock, assign, locks and unlock: who may change a file or function, and what that blocks."""

import re

import pytest


def test_lock_keeps_a_path_from_every_branch_and_names_the_person_holding_it(repo):
    done = repo.quilt("lock", "tests/")
    assert done.code == 0 and done.out == "Locked tests/ for Pat.\n"
    listed = repo.quilt("locks")
    assert re.fullmatch(r"  tests  Pat, \d+ s\n", listed.out)
    assert len(repo.lock_refs()) == 1  # the ref under refs/quilt/locks/ is the lock


def test_lock_takes_several_surfaces_at_once(repo):
    done = repo.quilt("lock", "tests/", "lib.py::alpha", "app.js")
    assert done.out.splitlines() == [
        "Locked tests/ for Pat.",
        "Locked lib.py::alpha for Pat.",
        "Locked app.js for Pat.",
    ]
    assert len(repo.lock_refs()) == 3


@pytest.mark.parametrize("word", ["lock", "assign"])
def test_lock_for_and_assign_for_are_one_command_that_gives_a_surface_to_a_branch(repo, word):
    done = repo.quilt(word, "--for", "owner", "lib.py::alpha", "src/lib.rs::add")
    assert done.code == 0
    assert done.out.splitlines() == [
        "Assigned lib.py::alpha to owner.",
        "Assigned src/lib.rs::add to owner.",
    ]
    listed = repo.quilt("locks").out
    assert re.search(r"lib.py::alpha  for owner, \d+ s", listed)
    assert re.search(r"src/lib.rs::add  for owner, \d+ s", listed)


def test_an_assignment_need_not_name_something_that_exists_yet(repo):
    assert repo.quilt("assign", "--for", "owner", "lib.py::gamma", "new/file.py").code == 0


def test_locks_with_none_says_so(repo):
    assert repo.quilt("locks").out == "no locks\n"
    assert repo.json("locks", "--json") == []


def test_locks_json_gives_the_surface_the_holder_and_who_holds_it(repo):
    repo.quilt("lock", "tests/")
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    found = {lock["surface"]: lock for lock in repo.json("locks", "--json")}
    assert found["tests"]["holder"] == "Pat" and found["tests"]["by"] == "person"
    assert found["lib.py::alpha"]["holder"] == "owner" and found["lib.py::alpha"]["by"] == "task"
    assert isinstance(found["tests"]["since"], int)
    assert {lock["surface"] for lock in repo.json("status", "--json")["locks"]} == set(found)


def test_unlock_releases_a_lock_and_names_who_held_it(repo):
    repo.quilt("lock", "tests/")
    done = repo.quilt("unlock", "tests")
    assert done.code == 0 and done.out == "Unlocked tests, held by Pat.\n"
    assert repo.lock_refs() == [] and repo.quilt("locks").out == "no locks\n"


def test_unlock_accepts_the_surface_as_it_was_locked_with_a_trailing_slash(repo):
    repo.quilt("lock", "tests/")
    assert repo.quilt("unlock", "tests/").code == 0 and repo.lock_refs() == []


def test_unlock_for_releases_everything_assigned_to_a_branch_and_only_that(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha", "lib.py::beta")
    repo.quilt("assign", "--for", "other", "app.js::greet")
    repo.quilt("lock", "tests/")
    done = repo.quilt("unlock", "--for", "owner")
    assert sorted(done.out.splitlines()) == [
        "Released lib.py::alpha, assigned to owner.",
        "Released lib.py::beta, assigned to owner.",
    ]
    assert {lock["surface"] for lock in repo.json("locks", "--json")} == {"app.js::greet", "tests"}


def test_unlock_with_nothing_named_says_what_to_name(repo):
    done = repo.quilt("unlock")
    assert done.code == 1
    assert "name what to unlock" in done.err and "`git quilt unlock SURFACE`" in done.err
    assert "--for BRANCH" in done.err


def test_unlock_of_something_not_locked_says_how_to_list_the_locks(repo):
    done = repo.quilt("unlock", "lib.py")
    assert done.code == 1
    assert "nothing matching is locked" in done.err and "`git quilt locks`" in done.err


def test_a_branch_name_quilt_cannot_use_is_refused_for_an_assignment(repo):
    done = repo.quilt("assign", "--for", "bad name", "lib.py")
    assert done.code == 1 and "cannot name a branch" in done.err and repo.lock_refs() == []


def test_assigning_what_another_branch_holds_is_refused_with_how_to_see_its_version(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    done = repo.quilt("assign", "--for", "intruder", "lib.py::alpha")
    assert done.code == 1
    assert "lib.py::alpha is assigned to 'owner'" in done.err
    assert "`git show owner:lib.py`" in done.err
    assert [lock["holder"] for lock in repo.json("locks", "--json")] == ["owner"]


def test_locking_a_file_that_has_a_function_assigned_inside_it_is_refused(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    done = repo.quilt("lock", "lib.py")
    assert done.code == 1
    assert "lib.py cannot be locked as a whole: lib.py::alpha in it is assigned to" in done.err
    assert "'owner'" in done.err and "`git quilt unlock lib.py::alpha`" in done.err


def test_a_lock_on_a_directory_covers_the_files_under_it(repo):
    repo.quilt("lock", "src/")
    done = repo.quilt("assign", "--for", "owner", "src/lib.rs::add")
    assert done.code == 1 and "locked by Pat" in done.err and "`git quilt unlock src`" in done.err


def test_several_surfaces_are_locked_all_or_none(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::beta")
    done = repo.quilt("assign", "--for", "other", "app.js::greet", "lib.py::beta")
    assert done.code == 1
    assert [lock["surface"] for lock in repo.json("locks", "--json")] == ["lib.py::beta"]
    assert len(repo.lock_refs()) == 1


def test_lock_with_no_surface_is_a_usage_error(repo):
    assert repo.quilt("lock").code == 2 and repo.quilt("lock", "--for", "owner").code == 2


@pytest.mark.parametrize(
    ("surface", "old", "new", "path"),
    [
        ("lib.py", "x + 1", "x + 11", "lib.py"),
        ("lib.py::alpha", "x + 1", "x + 11", "lib.py::alpha"),
        ("app.js::greet", "'hi ' + name", "'yo ' + name", "app.js::greet"),
        ("src", "a - b", "a - b - 0", "src/lib.rs::sub"),
    ],
)
def test_a_person_lock_on_a_file_a_function_or_a_directory_stops_a_merge(
    repo, surface, old, new, path
):
    head = repo.git("rev-parse", "main")
    repo.quilt("lock", surface)
    target = path.split("::")[0]
    repo.change("w", target, old, new)
    done = repo.quilt("merge", "w")
    assert done.code == 1 and done.out == ""
    assert "locked by Pat, so this branch cannot merge with that change" in done.err
    assert f"`git quilt unlock {surface}`" in done.err
    assert path in done.err and repo.git("rev-parse", "main") == head
    assert repo.quilt("unlock", surface).code == 0
    assert repo.quilt("merge", "w").code == 0 and new in repo.blob("main", target)


def test_a_function_lock_leaves_the_other_functions_of_the_file_free(repo):
    repo.quilt("lock", "lib.py::alpha")
    repo.change("w", "lib.py", "x * 2", "x * 22")
    assert repo.quilt("merge", "w").code == 0


def test_a_lock_does_not_stand_in_the_way_of_the_edit_only_of_the_merge(repo):
    repo.quilt("lock", "lib.py")
    done = repo.sh("w", "echo '# c' >> lib.py")
    assert done.code == 0 and "locked by Pat" in done.err
    assert "# c" in repo.show("w", "lib.py")


def test_an_assignment_stops_another_branch_from_merging_a_change_to_it(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    repo.change("intruder", "lib.py", "x + 1", "x + 5")
    done = repo.quilt("merge", "intruder")
    assert done.code == 1
    assert "lib.py::alpha is assigned to 'owner', so this branch cannot merge" in done.err
    assert "`git quilt unlock lib.py::alpha`" in done.err
    assert "x + 5" not in repo.blob("main", "lib.py")


def test_the_branch_an_assignment_names_merges_it_and_the_assignment_is_released(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    repo.change("owner", "lib.py", "x + 1", "x + 7")
    done = repo.quilt("merge", "owner")
    assert done.code == 0 and "Merged 'owner' into main" in done.out
    assert repo.quilt("locks").out == "no locks\n" and repo.lock_refs() == []


def test_a_branch_that_did_not_change_what_it_was_assigned_is_refused_at_merge(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    repo.edit("owner", "echo x >> notes.txt")
    done = repo.quilt("merge", "owner")
    assert done.code == 1
    assert "'owner' was to fill lib.py::alpha and has not changed it" in done.err
    assert "`git quilt unlock --for owner`" in done.err


def test_releasing_the_assignment_lets_the_unchanged_branch_merge(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    repo.edit("owner", "echo x >> notes.txt")
    repo.quilt("unlock", "--for", "owner")
    assert repo.quilt("merge", "owner").code == 0


def test_a_branch_started_from_another_may_not_merge_while_a_function_for_a_fill_is_open(repo):
    stub = "\n\ndef gamma(x):\n    return x\n"
    repo.put("base", {"lib.py": repo.blob("main", "lib.py") + stub})
    repo.quilt("assign", "--for", "filler", "lib.py::gamma")
    assert "lib.py::gamma  not declared yet, for filler" in repo.quilt("status").out
    repo.edit("filler", "echo started > extra.txt", "--from", "base")
    assert "lib.py::gamma  open, for filler" in repo.quilt("status").out
    done = repo.quilt("merge", "base")
    assert done.code == 1
    assert "'base' still has patches that are not filled: lib.py::gamma (for filler)" in done.err
    assert "`git quilt unlock --for BRANCH`" in done.err
    repo.change("filler", "lib.py", "return x\n", "return x + 1\n", base="base")
    assert repo.quilt("merge", "filler").code == 0
    assert repo.quilt("merge", "base").code == 0
    assert repo.lock_refs() == [] and "return x + 1" in repo.blob("main", "lib.py")


def test_merging_a_branch_releases_the_assignments_it_held(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha", "app.js::greet")
    repo.change_all("owner", [("lib.py", "x + 1", "x + 2"), ("app.js", "'hi '", "'yo '")])
    repo.quilt("merge", "owner")
    assert repo.lock_refs() == []


def test_a_whole_file_assigned_to_a_branch_is_filled_by_a_change_anywhere_in_it(repo):
    repo.quilt("assign", "--for", "owner", "lib.py")
    repo.change("owner", "lib.py", "x * 2", "x * 22")
    done = repo.quilt("merge", "owner")
    assert done.code == 0 and "has not changed" not in done.err, done.both
    assert "x * 22" in repo.blob("main", "lib.py") and repo.lock_refs() == []


def test_a_directory_assigned_to_a_branch_is_filled_by_a_change_in_a_file_under_it(repo):
    repo.quilt("assign", "--for", "owner", "src")
    repo.edit("owner", "echo x >> notes.txt")
    refused = repo.quilt("merge", "owner")
    assert refused.code == 1 and "'owner' was to fill src and has not changed it" in refused.err
    repo.change("owner", "src/lib.rs", "a - b", "a - b - 0")
    assert repo.quilt("merge", "owner").code == 0


def test_a_file_assigned_and_a_function_in_it_are_refused_whichever_comes_first(repo):
    repo.quilt("assign", "--for", "one", "lib.py")
    inside = repo.quilt("assign", "--for", "two", "lib.py::beta")
    assert inside.code == 1 and "lib.py::beta (inside lib.py) is assigned to 'one'" in inside.err
    repo.quilt("unlock", "--for", "one")
    repo.quilt("assign", "--for", "two", "lib.py::beta")
    whole = repo.quilt("assign", "--for", "one", "lib.py")
    assert whole.code == 1
    assert "lib.py cannot be assigned as a whole: lib.py::beta in it is assigned to 'two'" in (
        whole.err
    )
    assert "`git quilt unlock lib.py::beta`" in whole.err and "assign lib.py" in whole.err
    assert [lock["surface"] for lock in repo.json("locks", "--json")] == ["lib.py::beta"]


LAPSED = {"QUILT_LOCK_IDLE": "-1"}  # every assignment has been idle for longer than this


def test_locks_marks_an_assignment_that_has_lapsed_and_says_what_takes_it_over(repo):
    repo.quilt("assign", "--for", "gone", "lib.py::alpha")
    assert "lapsed" not in repo.quilt("locks").out
    shown = repo.quilt("locks", env=LAPSED).out
    assert re.search(r"lib.py::alpha  for gone, \d+ s, lapsed", shown)
    assert "`git quilt assign --for BRANCH lib.py::alpha` takes it over" in shown
    repo.quilt("lock", "tests/")  # a person's lock does not lapse
    line = next(x for x in repo.quilt("locks", env=LAPSED).out.splitlines() if "  tests" in x)
    assert "lapsed" not in line


def test_a_lapsed_assignment_still_blocks_a_merge_and_the_refusal_says_to_take_it_over(repo):
    repo.quilt("assign", "--for", "gone", "lib.py::alpha")
    repo.change("heir", "lib.py", "x + 1", "x + 5")
    done = repo.quilt("merge", "heir", env=LAPSED)
    assert done.code == 1 and "lib.py::alpha is assigned to 'gone'" in done.err
    assert "The assignment has lapsed" in done.err
    assert "`git quilt assign --for heir lib.py::alpha`" in done.err
    assert "x + 5" not in repo.blob("main", "lib.py")
    assert repo.quilt("assign", "--for", "heir", "lib.py::alpha", env=LAPSED).code == 0
    assert repo.quilt("merge", "heir", env=LAPSED).code == 0
    assert "x + 5" in repo.blob("main", "lib.py")


def test_a_refusal_for_an_assignment_that_has_not_lapsed_does_not_offer_a_takeover(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    repo.change("intruder", "lib.py", "x + 1", "x + 5")
    done = repo.quilt("merge", "intruder")
    assert done.code == 1 and "lapsed" not in done.err
