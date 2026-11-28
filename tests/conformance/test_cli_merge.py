"""merge: when the check runs, what merges by itself, what is refused and what to run next."""

import re
import shlex

import pytest
from conftest import without_notice

SIGNATURES = [
    ("lib.py", "def alpha(x)", "def alpha(x, y)", "alpha()"),
    ("app.js", "function greet(name)", "function greet(name, other)", "greet()"),
    ("src/lib.rs", "pub fn add(a: i32, b: i32)", "pub fn add(a: i32, c: i64)", "add()"),
]
BODIES = [
    ("lib.py", "x + 1", "x + 11"),
    ("app.js", "'hi ' + name", "'hello ' + name"),
    ("src/lib.rs", "a + b", "a + b + 1"),
]
MERGED = r"Merged '(\w[\w.-]*)' into (\w[\w.-]*) as [0-9a-f]{8}\."


def marker_check(tmp_path, name="ran"):
    """A check command that leaves a file outside the repository, to show that it ran."""
    mark = tmp_path / name
    return f"touch {shlex.quote(str(mark))}", mark


def merged_into_main(repo, branch):
    assert branch not in repo.branches() and branch not in repo.views()
    assert repo.git("status", "--porcelain") == ""
    assert len(repo.git("log", "-1", "--format=%P", "main").split()) == 2


def test_a_branch_that_only_changes_bodies_merges_without_the_check(repo, tmp_path):
    check, mark = marker_check(tmp_path)
    repo.change_all("body", BODIES)
    done = repo.quilt("merge", "body", "--check", check)
    assert done.code == 0
    assert re.fullmatch(MERGED + r" No tests needed: no signature changed.\n", done.out)
    assert not mark.exists()
    for path, _, new in BODIES:
        assert new in repo.blob("main", path) and new in (repo.path / path).read_text()
    merged_into_main(repo, "body")


def test_a_merge_joins_the_branch_to_the_main_line_with_a_merge_commit(repo):
    repo.edit("one", "echo a >> notes.txt")
    head = repo.git("rev-parse", "main")
    repo.quilt("merge", "one")
    parents = repo.git("log", "-1", "--format=%P", "main").split()
    assert len(parents) == 2 and parents[0] == head
    assert repo.git("log", "-1", "--format=%s", "main") == "Merge branch 'one'"
    assert repo.git("symbolic-ref", "HEAD") == "refs/heads/main"


def test_the_merge_message_names_the_commit_that_main_now_points_at(repo):
    repo.edit("one", "echo a >> notes.txt")
    done = repo.quilt("merge", "one")
    short = re.search(MERGED, done.out)
    assert short and repo.git("rev-parse", "main").startswith(done.out.split(" as ")[1][:8])


def test_branches_changing_different_functions_of_one_file_both_merge(repo):
    repo.change("one", "lib.py", "x + 1", "x + 11")
    repo.change("two", "lib.py", "x * 2", "x * 22")
    assert repo.quilt("merge", "one").code == 0
    assert repo.quilt("merge", "two").code == 0
    text = (repo.path / "lib.py").read_text()
    assert "x + 11" in text and "x * 22" in text


def test_a_signature_change_on_the_branch_runs_the_check_first(repo, tmp_path):
    check, mark = marker_check(tmp_path)
    repo.change_all("sig", [(path, old, new) for path, old, new, _ in SIGNATURES])
    done = repo.quilt("merge", "sig", "--check", check)
    assert done.code == 0 and mark.exists()
    assert f"Tests passed first (`{check}`): it changes " in done.out
    for path, _, new, name in SIGNATURES:  # the signatures of all three languages are seen
        assert name in done.out and new in repo.blob("main", path)
    merged_into_main(repo, "sig")


def test_the_check_runs_on_the_merged_result_not_on_the_branch_alone(repo, tmp_path):
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    repo.edit("other", "echo o > other.txt")
    repo.quilt("merge", "other")
    check = "test -f other.txt && grep -q 'def alpha(x, y)' lib.py && pwd > seen.txt"
    done = repo.quilt("merge", "sig", "--check", check)
    assert done.code == 0 and "Tests passed first" in done.out
    assert "seen.txt" not in repo.tracked("main")  # the check ran in a view of its own


def test_a_failing_check_merges_nothing_and_says_what_to_run_next(repo):
    head = repo.git("rev-parse", "main")
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    done = repo.quilt("merge", "sig", "--check", "echo CHECK-SAID-THIS; exit 1")
    assert done.code == 1 and done.out == ""
    assert (
        "'sig' merges cleanly, and the check `echo CHECK-SAID-THIS; exit 1` then fails" in done.err
    )
    assert "so nothing was merged" in done.err and "CHECK-SAID-THIS" in done.err
    assert "`git quilt run sig -- git merge main`" in done.err
    assert repo.git("rev-parse", "main") == head and "def alpha(x)" in repo.blob("main", "lib.py")
    assert "sig" in repo.branches() and "sig" in repo.views()
    assert repo.git("status", "--porcelain") == ""


def test_a_branch_written_against_a_signature_the_main_line_since_changed_is_checked(
    repo, tmp_path
):
    check, mark = marker_check(tmp_path)
    repo.change("late", "lib.py", "x * 2", "x * 3")  # a body only
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    repo.quilt("merge", "sig", "--check", "true")
    done = repo.quilt("merge", "late", "--check", check)
    assert done.code == 0 and mark.exists()
    assert f"Tests passed first (`{check}`): alpha() changed on main since it began." in done.out


def test_the_check_after_a_main_line_signature_change_can_still_refuse(repo):
    repo.change("late", "lib.py", "x * 2", "x * 3")
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    repo.quilt("merge", "sig", "--check", "true")
    done = repo.quilt("merge", "late", "--check", "exit 2")
    assert done.code == 1 and "nothing was merged" in done.err
    assert "x * 3" not in repo.blob("main", "lib.py")


def test_always_runs_the_check_when_no_signature_changed(repo, tmp_path):
    check, mark = marker_check(tmp_path)
    repo.edit("b", "echo x >> notes.txt")
    done = repo.quilt("merge", "b", "--always", "--check", check)
    assert done.code == 0 and mark.exists()
    assert f"Tests passed first (`{check}`): asked for." in done.out


def test_a_failing_check_stops_a_merge_that_always_asked_for(repo):
    repo.edit("b", "echo x >> notes.txt")
    done = repo.quilt("merge", "b", "--always", "--check", "false")
    assert done.code == 1 and "so nothing was merged" in done.err
    assert repo.blob("main", "notes.txt") == "one\n"


def test_no_check_merges_a_signature_change_without_running_anything(repo, tmp_path):
    check, mark = marker_check(tmp_path)
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    done = repo.quilt("merge", "sig", "--no-check", "--check", check)
    assert done.code == 0 and "Tests skipped, as asked." in done.out and not mark.exists()


def test_the_repositorys_own_check_script_is_used_when_none_is_named(repo, tmp_path):
    mark = tmp_path / "script-ran"
    repo.write("scripts/check", f"#!/bin/sh\ntouch {mark}\n", 0o755)
    repo.commit("add a check")
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    done = repo.quilt("merge", "sig")
    assert done.code == 0 and mark.exists()
    assert "Tests passed first (`scripts/check`): it changes alpha()." in done.out


def test_a_check_named_with_check_wins_over_the_one_found(repo, tmp_path):
    repo.write("scripts/check", "#!/bin/sh\nexit 1\n", 0o755)
    repo.commit("add a failing check")
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    assert repo.quilt("merge", "sig", "--check", "true").code == 0


def test_a_signature_change_with_no_check_to_run_still_merges_and_says_so(repo):
    # QUESTION: with no check command found, a signature change is merged anyway, and the only
    # sign is "Tests NOT run ... Name one with --check." in the output of a successful merge.
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    done = repo.quilt("merge", "sig")
    assert done.code == 0
    assert "Tests NOT run, though it changes alpha(): no check command was found." in done.out
    assert "Name one with --check." in done.out
    assert "def alpha(x, y)" in repo.blob("main", "lib.py")


def test_always_with_no_check_to_run_still_merges_and_says_so(repo):
    repo.edit("b", "echo x >> notes.txt")
    done = repo.quilt("merge", "b", "--always")
    assert done.code == 0 and "Tests NOT run, though asked for" in done.out


@pytest.mark.parametrize("path", ["CHANGES.md", "notes.txt"])
def test_two_branches_adding_lines_to_one_list_file_merge_as_the_union(repo, path):
    for name in ("one", "two", "three"):
        repo.edit(name, f"echo '- from {name}' >> {path}")
    for name in ("one", "two", "three"):
        done = repo.quilt("merge", name)
        assert done.code == 0, done.err
        assert "No tests needed: no signature changed." in done.out
    lines = (repo.path / path).read_text().splitlines()
    assert {"- from one", "- from two", "- from three"} <= set(lines)
    assert repo.git("status", "--porcelain") == ""


def test_a_list_that_gained_entries_beside_a_body_change_in_code_also_merges(repo):
    repo.edit("one", "echo '- one' >> CHANGES.md; echo '# one' >> notes.txt")
    repo.edit("two", "echo '- two' >> CHANGES.md; echo '# two' >> notes.txt")
    assert repo.quilt("merge", "one").code == 0 and repo.quilt("merge", "two").code == 0


def test_the_second_of_two_branches_changing_one_function_is_told_what_to_run(repo):
    repo.change_all("one", BODIES)
    repo.change_all("two", [(path, old, new + " ") for path, old, new in BODIES])
    assert repo.quilt("merge", "one").code == 0
    head = repo.git("rev-parse", "main")
    done = repo.quilt("merge", "two")
    assert done.code == 1 and done.out == ""
    assert "'two' and main both changed: " in done.err
    for path, _, _ in BODIES:  # one conflict in each language
        assert path in done.err
    assert "`git quilt run two -- git merge main`" in done.err
    assert "then merge again" in done.err
    assert repo.git("rev-parse", "main") == head
    assert "two" in repo.branches() and "two" in repo.views()


def test_a_conflict_is_settled_in_the_view_with_plain_git_and_then_merges(repo):
    repo.change("one", "app.js", "'hi ' + name", "'one ' + name")
    repo.change("two", "app.js", "'hi ' + name", "'two ' + name")
    repo.quilt("merge", "one")
    stopped = repo.quilt("run", "two", "--", "git", "merge", "main")
    assert stopped.code != 0
    assert "a merge is unfinished in this view" in stopped.err
    assert "settle it and commit" in stopped.err
    settled = repo.sh("two", "git checkout --ours app.js && git add app.js && git commit -qm done")
    assert settled.code == 0
    done = repo.quilt("merge", "two")
    assert done.code == 0 and "Merged 'two' into main" in done.out
    assert "'two ' + name" in repo.blob("main", "app.js")
    merged_into_main(repo, "two")


def test_a_view_left_in_the_middle_of_a_merge_is_kept_exactly_as_it_is(repo):
    repo.change("one", "lib.py", "x + 1", "x + 11")
    repo.change("two", "lib.py", "x + 1", "x + 12")
    repo.quilt("merge", "one")
    repo.quilt("run", "two", "--", "git", "merge", "main")
    later = repo.sh("two", "git status --short; grep -c '<<<<<<<' lib.py")
    assert later.out.split()[-1] == "1" and "UU lib.py" in later.out


def test_a_branch_that_has_nothing_new_is_reported_as_already_in_and_dropped(repo):
    repo.git("branch", "noop")
    done = repo.quilt("merge", "noop")
    assert done.code == 0 and done.out == "'noop' was already in main. Nothing to do.\n"
    assert "noop" not in repo.branches() and repo.views() == []


def test_merging_a_branch_that_does_not_exist_says_how_to_see_what_does(repo):
    done = repo.quilt("merge", "ghost")
    assert done.code == 1
    assert "There is no branch 'ghost'" in done.err and "`git quilt status`" in done.err


def test_a_merge_removes_the_view_and_the_branch_and_brings_the_files_up_to_date(repo):
    repo.edit("one", "echo a >> notes.txt; mkdir -p new/dir; echo n > new/dir/n.txt")
    repo.quilt("merge", "one")
    assert (repo.path / "notes.txt").read_text() == "one\na\n"
    assert (repo.path / "new" / "dir" / "n.txt").read_text() == "n\n"
    assert repo.views() == [] and repo.branches() == ["main"]
    assert (repo.path / ".venv" / "lib" / "site.py").exists()  # untracked files are left alone


def test_a_merge_deleting_a_file_deletes_it_from_the_main_checkout(repo):
    repo.edit("one", "rm notes.txt")
    repo.quilt("merge", "one")
    assert not (repo.path / "notes.txt").exists() and repo.git("status", "--porcelain") == ""


def test_a_merge_is_refused_before_it_starts_when_local_edits_touch_what_it_changes(repo):
    repo.change("one", "lib.py", "x + 1", "x + 11")
    (repo.path / "lib.py").write_text("# local\n" + (repo.path / "lib.py").read_text())
    head = repo.git("rev-parse", "main")
    done = repo.quilt("merge", "one")
    assert done.code == 1 and done.out == ""
    assert "'one' was not merged" in done.err and "has local changes to lib.py" in done.err
    assert "Nothing was merged" in done.err and "`git stash`" in done.err
    assert "`git quilt merge one`" in done.err
    assert repo.git("rev-parse", "main") == head and "one" in repo.branches()
    assert repo.git("status", "--porcelain") == "M lib.py"  # the checkout is as it was
    repo.git("stash", "-q")
    assert repo.quilt("merge", "one").code == 0
    repo.git("stash", "pop", "-q")
    text = (repo.path / "lib.py").read_text()
    assert (
        "# local" in text and "x + 11" in text and repo.git("status", "--porcelain") == "M lib.py"
    )


def test_local_edits_to_other_files_do_not_stop_a_merge_and_are_kept(repo):
    repo.change("one", "lib.py", "x + 1", "x + 11")
    (repo.path / "notes.txt").write_text("mine\n")
    done = repo.quilt("merge", "one")
    assert done.code == 0 and done.out.startswith("Merged 'one' into main")
    assert "local changes" not in done.both
    assert repo.git("status", "--porcelain") == "M notes.txt"
    assert (repo.path / "notes.txt").read_text() == "mine\n"
    assert "x + 11" in (repo.path / "lib.py").read_text()


def test_an_untracked_file_where_the_merge_adds_one_stops_the_merge_and_says_how_to_put_it_aside(
    repo,
):
    repo.put("one", {"fresh.txt": "from the branch\n"})
    (repo.path / "fresh.txt").write_text("mine\n")
    done = repo.quilt("merge", "one")
    assert done.code == 1 and "has local changes to fresh.txt" in done.err
    assert "git stash --include-untracked" in done.err
    assert (repo.path / "fresh.txt").read_text() == "mine\n" and "one" in repo.branches()


def test_a_renamed_function_assigned_by_name_is_followed_and_its_assignment_moves(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    moved = repo.sh("ren", "perl -pi -e 's/def alpha[(]/def alpha2(/' lib.py")
    assert (
        moved.code == 0 and without_notice(moved.err) == ""
    )  # no warning at the end of the run either
    done = repo.quilt("merge", "ren")
    assert done.code == 0, done.both
    assert "lib.py::alpha is now lib.py::alpha2; its assignment to 'owner' follows it." in done.out
    found = repo.json("locks", "--json")
    assert [(k["surface"], k["holder"]) for k in found] == [("lib.py::alpha2", "owner")]


def test_a_function_assigned_by_name_that_is_renamed_and_edited_is_still_refused(repo):
    repo.quilt("assign", "--for", "owner", "lib.py::alpha")
    repo.change_all(
        "ren", [("lib.py", "def alpha(x):\n    return x + 1", "def alpha2(x):\n    return x + 9")]
    )
    done = repo.quilt("merge", "ren")
    assert done.code == 1 and "lib.py::alpha is assigned to 'owner'" in done.err
    assert "`git quilt unlock lib.py::alpha`" in done.err


def test_two_changes_to_a_lockfile_are_sent_to_be_regenerated_not_settled_by_hand(repo):
    for name in ("one", "two"):
        repo.edit(name, f"echo '{name}' > package-lock.json")
    assert repo.quilt("merge", "one").code == 0
    done = repo.quilt("merge", "two")
    assert done.code == 1 and "'two' and main both changed: package-lock.json." in done.err
    assert "package-lock.json is a generated file" in done.err
    assert "regenerate package-lock.json there with the project's own tool" in done.err
    assert "git quilt run two -- git merge main" in done.err
    assert "settle the conflicts" not in done.err


def test_a_check_that_fails_for_a_package_only_the_branch_installed_says_to_install_it(repo):
    repo.write("scripts/check", "#!/bin/sh\npython3 -c 'import quilt_absent_package'\n", 0o755)
    repo.commit("check")
    repo.edit("one", "echo x >> notes.txt")
    done = repo.quilt("merge", "one", "--always")
    assert done.code == 1 and "nothing was merged" in done.err
    assert "output suggests a package that is not installed" in done.err
    assert f"packages installed in {repo.path.resolve()}" in done.err
    assert "install it there with the project's own install command, then merge again" in done.err
    assert "one" in repo.branches()


def test_a_merge_that_changes_only_the_layout_of_a_signature_says_that_it_counts(repo):
    repo.write("scripts/check", "#!/bin/sh\nexit 0\n", 0o755)
    repo.commit("check")
    repo.change("one", "lib.py", "def alpha(x):", "def alpha( x ):")
    done = repo.quilt("merge", "one")
    assert (
        done.code == 0 and "Tests passed first (`scripts/check`): it changes alpha()." in done.out
    )
    assert "Only the layout of a signature changed, and a signature is compared as text" in done.out
    assert "(no format rule is built)" in done.out


def test_a_main_checkout_on_no_branch_has_nothing_to_merge_into(repo):
    repo.edit("one", "echo a >> notes.txt")
    repo.git("checkout", "-q", "--detach")
    done = repo.quilt("merge", "one")
    assert done.code == 1
    assert "not on a branch" in done.err and "Check out the branch" in done.err
    assert "one" in repo.branches()


def test_a_merge_is_refused_from_inside_a_view(repo):
    repo.edit("one", "echo a >> notes.txt")
    inside = repo.sh("two", f"{shlex.quote(repo.binary)} merge one; echo code=$?")
    assert "code=1" in inside.out and "a merge is made from outside it" in inside.err
    assert "one" in repo.branches()


def test_a_branch_started_from_another_merges_into_it_and_unchecked(repo, tmp_path):
    check, mark = marker_check(tmp_path)
    repo.edit("parent", "echo p >> notes.txt")
    repo.change(
        "child", "lib.py", "def alpha(x)", "def alpha(x, y)", "--from", "parent", base="parent"
    )
    head = repo.git("rev-parse", "main")
    done = repo.quilt("merge", "child", "--check", check)
    assert done.code == 0 and not mark.exists()
    assert "Merged 'child' into parent" in done.out
    assert "No tests needed: 'parent' is checked when it merges into the main line." in done.out
    assert repo.git("rev-parse", "main") == head and "def alpha(x)" in repo.blob("main", "lib.py")
    assert repo.quilt("merge", "parent", "--check", check).code == 0
    assert mark.exists() and "def alpha(x, y)" in repo.blob("main", "lib.py")


def test_always_checks_a_merge_into_another_branch_too(repo, tmp_path):
    check, mark = marker_check(tmp_path)
    repo.edit("parent", "echo p >> notes.txt")
    repo.edit("child", "echo c >> CHANGES.md", "--from", "parent")
    done = repo.quilt("merge", "child", "--always", "--check", check)
    assert done.code == 0 and mark.exists() and "Tests passed first" in done.out


def test_a_branch_recreated_under_a_merged_name_still_merges_into_the_old_parent(repo):
    # QUESTION: after 'kid' (started from 'par') merges into 'par', Git's upstream setting for
    # 'kid' is not removed, so a new branch 'kid' started from main is merged into 'par'.
    repo.edit("par", "echo p >> notes.txt")
    repo.edit("kid", "echo k >> CHANGES.md", "--from", "par")
    repo.quilt("merge", "kid")
    repo.edit("kid", "echo again >> app.js")
    done = repo.quilt("merge", "kid")
    assert "Merged 'kid' into par" in done.out
    assert "again" not in repo.blob("main", "app.js")


def test_run_merge_merges_when_the_command_succeeds(repo):
    done = repo.quilt("run", "quick", "--merge", "--", "sh", "-c", "echo x >> notes.txt")
    assert done.code == 0 and done.out == ""
    assert re.search(MERGED + r" No tests needed", done.err)
    assert repo.blob("main", "notes.txt") == "one\nx\n"
    assert "quick" not in repo.branches() and repo.views() == []


def test_run_merge_keeps_the_branch_and_the_exit_status_when_the_command_fails(repo):
    done = repo.quilt("run", "quick", "--merge", "--", "sh", "-c", "echo x >> notes.txt; exit 4")
    assert done.code == 4 and "Merged" not in done.err
    assert repo.blob("main", "notes.txt") == "one\n" and "quick" in repo.branches()
    assert repo.show("quick", "notes.txt") == "one\nx"


def test_run_merge_runs_the_found_check_and_stops_when_it_fails(repo):
    repo.write("scripts/check", "#!/bin/sh\necho CHECK-FAILED\nexit 1\n", 0o755)
    repo.commit("add a failing check")
    new = "def alpha(x, y)"
    script = f"perl -pi -e 's/def alpha\\(x\\)/{new}/' lib.py"
    done = repo.quilt("run", "quick", "--merge", "--", "sh", "-c", script)
    assert done.code == 1 and "CHECK-FAILED" in done.err and "nothing was merged" in done.err
    assert new not in repo.blob("main", "lib.py") and "quick" in repo.branches()


def test_two_branches_that_add_the_same_lines_in_the_same_place_merge_without_a_conflict(repo):
    """Git takes an identical change once: a refusal here would come from elsewhere."""
    alias = "import typing\n\nProxyTypes = typing.Union[str, bytes]\n"
    for branch in ("one", "two"):
        repo.change(branch, "lib.py", "import os\n", "import os\n" + alias)
    assert "Merged 'one' into main" in repo.quilt("merge", "one").out
    done = repo.quilt("merge", "two")
    assert done.code == 0, done.both
    assert repo.blob("main", "lib.py").count("ProxyTypes = ") == 1


# Two stand-ins on neighbouring lines, as an outline written compactly leaves them.
PATCH = "quilt" + ":patch"
COMPACT = (
    "def base():\n    return 0\n"
    f"# {PATCH} c.one for fill-a\ndef one():\n    return 1\n"
    f"# {PATCH} c.two for fill-b\ndef two():\n    return 2\n"
)


def fill_compact(repo):
    repo.put("plan", {"c.py": COMPACT})
    first = COMPACT.replace(f"# {PATCH} c.one for fill-a\n", "").replace("return 1", "return 11")
    second = COMPACT.replace(f"# {PATCH} c.two for fill-b\n", "").replace("return 2", "return 22")
    for branch, text, line in (("fill-a", first, "- a\n"), ("fill-b", second, "- b\n")):
        repo.put(
            branch,
            {"c.py": text, "CHANGES.md": repo.blob("main", "CHANGES.md") + line},
            "--from",
            "plan",
        )


def test_status_shows_the_changelog_and_the_stand_ins_both_branches_change(repo):
    fill_compact(repo)
    found = repo.overlaps()
    assert found["CHANGES.md::<top>"]["collides"] is False
    assert found["c.py::<top>"]["collides"] is True
    assert sorted(found["CHANGES.md::<top>"]["tasks"]) == ["fill-a", "fill-b"]


def test_a_branch_behind_the_one_it_started_from_is_compared_with_what_that_gained(repo):
    fill_compact(repo)
    assert repo.quilt("merge", "fill-a").code == 0
    found = repo.overlaps()
    assert sorted(found["CHANGES.md::<top>"]["tasks"]) == ["fill-b", "plan"]
    assert found["CHANGES.md::<top>"]["collides"] is False
    assert sorted(found["c.py::<top>"]["tasks"]) == ["fill-b", "plan"]
    assert found["c.py::<top>"]["collides"] is True
    assert "no two branches change" not in repo.quilt("status").out


def test_only_the_real_conflict_is_reported_and_the_list_file_is_said_to_keep_both(repo):
    fill_compact(repo)
    assert repo.quilt("merge", "fill-a").code == 0
    done = repo.quilt("merge", "fill-b")
    assert done.code == 1
    first = done.err.splitlines()[0]
    assert first.endswith("both changed: c.py.") and "CHANGES.md" not in first
    assert "CHANGES.md is a list: quilt keeps both sides' lines" in done.err
    assert "`git merge` stops on it too, so keep every line from both sides there" in done.err
    assert "different functions" in done.err and "A blank line between two stand-ins" in done.err
    # The suggested merge in the view conflicts on the list as well, and keeping both settles it.
    stopped = repo.quilt("run", "fill-b", "--", "git", "merge", "plan")
    assert stopped.err.count("a merge is unfinished in this view") == 1
    both = "def base():\n    return 0\ndef one():\n    return 11\ndef two():\n    return 22\n"
    script = (
        f"printf '{both}' > c.py && perl -ni -e 'print unless /^(<<<<<<<|=======|>>>>>>>)/' "
        "CHANGES.md && git add c.py CHANGES.md && git commit -qm settle"
    )
    assert repo.sh("fill-b", script).code == 0
    assert repo.quilt("merge", "fill-b").code == 0
    assert "- a\n" in repo.blob("plan", "CHANGES.md") and "- b\n" in repo.blob("plan", "CHANGES.md")


def test_a_check_command_that_cannot_start_says_so_and_merges_nothing(repo):
    repo.change("sig", "lib.py", "def alpha(x)", "def alpha(x, y)")
    done = repo.quilt("merge", "sig", "--check", "no-such-command-quilt")
    assert done.code == 1
    assert "the check `no-such-command-quilt` could not run" in done.err
    assert "the check command failing to run, not the code failing the check" in done.err
    assert "name another with `--check COMMAND`" in done.err
    assert "sig" in repo.branches()
