"""Views: each kind of view, what is shared into it, and what stays out of the main checkout."""

import json
import os
import re
import shlex
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

TIERS = ["overlay", "clone", "copy", "checkout"]
SHARED = ["overlay", "clone", "copy"]  # the kinds of view that carry the installed dependencies


def main_state(repo):
    return (
        repo.git("rev-parse", "HEAD"),
        repo.git("symbolic-ref", "HEAD"),
        repo.git("status", "--porcelain"),
        (repo.path / "notes.txt").read_text(),
        (repo.path / "lib.py").read_text(),
    )


@pytest.mark.parametrize("tier", TIERS)
def test_a_command_runs_on_a_branch_and_its_work_is_saved_to_the_branch(repo, need_tier, tier):
    need_tier(tier)
    before = main_state(repo)
    script = "echo $QUILT_BRANCH > who.txt; echo more >> notes.txt; git branch --show-current"
    done = repo.sh("work", script, "--tier", tier)
    assert done.code == 0 and done.out.strip() == "work"
    assert repo.show("work", "who.txt") == "work"
    assert repo.show("work", "notes.txt") == "one\nmore"
    assert repo.git("rev-list", "--count", "main..work") != "0"
    assert main_state(repo) == before  # the main checkout was neither switched nor written
    assert not (repo.path / "who.txt").exists()
    assert repo.task("work")["view"] == tier


@pytest.mark.parametrize("tier", TIERS)
def test_dependencies_are_visible_in_the_view_and_writes_there_stay_in_it(repo, need_tier, tier):
    need_tier(tier)
    repo.write(".venv/where.txt", f"installed at {repo.path.resolve()}\n")
    shared = tier != "checkout"  # a checkout view starts without the installed dependencies
    probe = (
        "cat .venv/lib/site.py node_modules/dep/index.js; "
        'test "$(cat .venv/where.txt)" = "installed at $(pwd -P)" && echo path-leads-here'
    )
    writes = "mkdir -p .venv/lib; echo changed >> .venv/lib/site.py; echo made > .venv/lib/new.py"
    done = repo.sh("w", f"{probe}; {writes}; echo t > tracked.txt", "--tier", tier)
    assert done.code == 0
    assert (done.out == "installed\nmodule.exports = 1;\npath-leads-here\n") == shared
    again = repo.sh("w", "cat .venv/lib/new.py", "--tier", tier)  # the view keeps its own writes
    assert again.out == "made\n"
    where = repo.path / ".venv" / "lib"
    assert (where / "site.py").read_text() == "installed\n" and not (where / "new.py").exists()
    assert not (repo.path / "tracked.txt").exists()
    assert repo.tracked("w") == sorted([*repo.tracked("main"), "tracked.txt"])  # no .venv saved


def test_a_missing_program_in_a_checkout_view_says_to_install_dependencies(repo):
    done = repo.quilt("run", "w", "--tier", "checkout", "--", "no-such-program-xyz")
    assert done.code == 127
    assert "checkout view starts without dependencies" in done.err
    assert "git quilt run w -- npm install" in done.err


def test_an_overlay_view_is_at_the_path_of_the_main_checkout(repo, need_tier):
    need_tier("overlay")
    done = repo.sh("w", "pwd -P", "--tier", "overlay")
    assert done.out.strip() == str(repo.path.resolve())


@pytest.mark.parametrize("tier", ["copy", "checkout"])
def test_a_copy_or_checkout_view_has_a_path_of_its_own_under_git_quilt(repo, tier):
    done = repo.sh("w", "pwd -P", "--tier", tier)
    assert done.out.strip().startswith(str((repo.path / ".git" / "quilt" / "views").resolve()))


def test_a_clone_view_is_refused_with_the_next_kind_to_use_where_it_cannot_be_made(
    repo, tier_problem
):
    if tier_problem("clone") is None:
        pytest.skip("clone views work on this filesystem, so there is no refusal to see")
    done = repo.quilt("run", "w", "--tier", "clone", "--", "true")
    assert done.code == 1
    assert "clone" in done.err and "`git quilt run w --tier copy -- COMMAND`" in done.err
    assert repo.branches() == ["main"] and repo.views() == []


def test_the_default_view_is_the_finest_that_works_and_status_names_it(repo, tier_problem):
    repo.edit("w", "echo x >> notes.txt")
    finest = next(t for t in TIERS if tier_problem(t) is None and t != "checkout")
    assert repo.task("w")["view"] == finest
    assert f"view: {finest}" in repo.quilt("status").out
    assert repo.json("init", "--json")["view"] == finest


def test_timing_reports_how_long_a_view_took_and_then_that_it_was_reused(repo):
    first = repo.quilt("run", "w", "--timing", "--", "sh", "-c", "echo x >> notes.txt")
    second = repo.quilt("run", "w", "--timing", "--", "true")
    assert re.search(r"git quilt: \w+ view made in \d+(\.\d+)? s", first.err)
    assert re.search(r"git quilt: \w+ view reused", second.err)
    assert first.out == "" and first.code == 0


def test_asking_for_another_kind_of_view_replaces_it_and_keeps_the_work(repo):
    repo.edit("w", "echo kept > saved.txt", "--tier", "copy")
    assert repo.task("w")["view"] == "copy"
    done = repo.sh("w", "cat saved.txt", "--tier", "checkout")
    assert done.out == "kept\n"
    assert repo.task("w")["view"] == "checkout"


def test_a_command_exit_status_is_the_exit_status_of_run(repo):
    assert repo.sh("w", "exit 7").code == 7
    assert repo.sh("w", "exit 0").code == 0


def test_a_command_given_without_a_shell_runs_with_its_arguments_intact(repo):
    done = repo.quilt("run", "w", "--", "printf", "%s|", "a b", "c")
    assert done.out == "a b|c|"


def test_standard_input_reaches_the_command(repo):
    done = repo.quilt("run", "w", "--", "sh", "-c", "cat > in.txt", stdin="piped\n")
    assert done.code == 0 and repo.show("w", "in.txt") == "piped"


def test_a_command_in_a_view_knows_its_branch_and_outside_one_there_is_none(repo):
    assert repo.sh("w", "echo $QUILT_BRANCH").out == "w\n"
    assert "QUILT_BRANCH" not in repo.env()


def test_run_with_no_command_says_where_to_put_it(repo):
    for args in (["run", "w"], ["run", "w", "--"]):
        done = repo.quilt(*args)
        assert done.code == 1
        assert "no command given" in done.err and "git quilt run BRANCH -- make test" in done.err
        assert "git quilt switch BRANCH" in done.err
    assert repo.branches() == ["main"]


def test_a_branch_name_git_would_accept_but_quilt_does_not_is_refused_with_the_allowed_set(repo):
    done = repo.quilt("run", "bad name", "--", "true")
    assert done.code == 1 and "cannot name a branch" in done.err
    assert "letters, digits, dots, dashes and underscores" in done.err
    assert repo.branches() == ["main"]


def test_work_a_command_leaves_uncommitted_is_committed_to_the_branch(repo):
    script = (
        "perl -pi -e 's/x \\+ 1/x + 10/' lib.py; echo new > extra.txt; mkdir -p sub/dir; "
        "echo deep > sub/dir/f.txt; printf '#!/bin/sh\\n' > go.sh; chmod +x go.sh; rm notes.txt"
    )
    repo.edit("w", script)
    assert "return x + 10" in repo.show("w", "lib.py")
    assert repo.show("w", "sub/dir/f.txt") == "deep"
    assert "notes.txt" not in repo.tracked("w")
    assert repo.git("ls-tree", "w", "go.sh").startswith("100755")
    assert repo.git("status", "--porcelain") == ""
    assert "return x + 1\n" in (repo.path / "lib.py").read_text()


def test_commits_a_command_makes_itself_are_kept_with_their_own_messages(repo):
    repo.edit(
        "w", "perl -pi -e 's/x \\+ 1/x + 10/' lib.py; git commit -qam 'Return ten from alpha'"
    )
    assert repo.git("log", "-1", "--format=%s", "w") == "Return ten from alpha"
    assert repo.git("rev-list", "--count", "main..w") == "1"
    repo.edit("w", "echo x >> notes.txt; git commit -qam two; echo late > late.txt")
    assert repo.git("log", "-2", "--format=%s", "w").splitlines()[1] == "two"
    assert repo.show("w", "late.txt") == "late"


def test_a_later_command_on_the_branch_starts_from_the_saved_work(repo):
    repo.edit("w", "echo first > a.txt")
    assert repo.sh("w", "cat a.txt").out == "first\n"
    repo.edit("w", "echo second >> a.txt")
    assert repo.show("w", "a.txt") == "first\nsecond"


def test_a_command_that_fails_still_has_its_work_saved(repo):
    assert repo.sh("w", "echo partial > p.txt; exit 3").code == 3
    assert repo.show("w", "p.txt") == "partial"


def test_the_main_checkout_is_not_switched_or_written_while_a_branch_works(repo, tmp_path):
    ready = tmp_path / "ready"
    before = main_state(repo)
    script = f"echo started > fresh.txt; touch {ready}; sleep 3"
    running = subprocess.Popen(
        [repo.binary, "run", "slow", "--", "sh", "-c", script],
        cwd=repo.path,
        env=repo.env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.time() + 30
        while not ready.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert ready.exists()
        assert main_state(repo) == before
        assert not (repo.path / "fresh.txt").exists()
        assert repo.git("branch", "--show-current") == "main"
    finally:
        running.communicate()
    assert repo.show("slow", "fresh.txt") == "started"
    assert main_state(repo) == before


def test_work_survives_quilt_itself_being_killed_in_a_branch_s_first_command(repo, tmp_path):
    ready = tmp_path / "ready"
    script = f"echo kept > fresh.txt; touch {ready}; sleep 300"
    running = subprocess.Popen(
        [repo.binary, "run", "cut", "--", "sh", "-c", script],
        cwd=repo.path,
        env=repo.env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = time.time() + 30
        while not ready.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert ready.exists()
    finally:
        os.killpg(running.pid, signal.SIGKILL)  # quilt and its command, with no chance to save
        running.wait()
    assert repo.git("rev-list", "--count", "main..cut") == "0"
    seen = repo.quilt("status")
    assert "cut  nothing saved yet" in seen.out and "git quilt run cut -- true" in seen.out
    assert json.loads(repo.quilt("status", "--json").out)["unsaved"] == ["cut"]
    assert repo.sh("cut", "true").code == 0  # the next command on the branch saves it
    assert repo.show("cut", "fresh.txt") == "kept"
    assert json.loads(repo.quilt("status", "--json").out)["unsaved"] == []


def test_two_branches_run_at_once_each_in_a_view_of_its_own(repo):
    script = "echo $QUILT_BRANCH > who.txt; sleep 1; cat who.txt; echo $QUILT_BRANCH-only > {n}.txt"

    def run(name):
        return name, repo.sh(name, script.format(n=name))

    with ThreadPoolExecutor(2) as pool:
        done = dict(pool.map(run, ["left", "right"]))
    assert [done[n].out.strip() for n in done] == ["left", "right"]
    assert repo.tracked("left") == sorted([*repo.tracked("main"), "left.txt", "who.txt"])
    assert repo.tracked("right") == sorted([*repo.tracked("main"), "right.txt", "who.txt"])
    assert repo.show("left", "who.txt") == "left" and repo.show("right", "who.txt") == "right"


def test_switch_opens_a_shell_on_the_branch_and_returns_its_status(repo):
    done = repo.quilt(
        "switch", "sw", "--tier", "copy", stdin="echo $QUILT_BRANCH > in.txt\nexit 3\n"
    )
    assert done.code == 3 and repo.task("sw")["view"] == "copy"
    assert repo.show("sw", "in.txt") == "sw"
    assert repo.git("branch", "--show-current") == "main"


def test_a_branch_started_from_another_branch_has_its_work_and_records_it_as_upstream(repo):
    repo.edit("parent", "echo feature > feature.txt")
    repo.edit("child", "cat feature.txt >> got.txt", "--from", "parent")
    assert repo.show("child", "got.txt") == "feature"
    assert repo.git("config", "branch.child.merge") == "refs/heads/parent"
    assert repo.task("child")["onto"] == "parent"
    assert "child (onto parent)" in repo.quilt("status").out


def test_switch_starts_a_branch_from_another_with_from(repo):
    repo.edit("parent", "echo feature > feature.txt")
    done = repo.quilt("switch", "kid", "--from", "parent", stdin="cat feature.txt > got.txt\n")
    assert done.code == 0 and repo.show("kid", "got.txt") == "feature"


def test_starting_a_branch_from_one_that_does_not_exist_is_refused(repo):
    done = repo.quilt("run", "kid", "--from", "ghost", "--", "true")
    assert done.code == 1
    assert "There is no branch 'ghost' to start from" in done.err and "git quilt status" in done.err
    assert "kid" not in repo.branches()


def test_from_on_a_branch_that_exists_is_ignored_by_run_and_refused_by_switch_after_clean(repo):
    # QUESTION: `run old --from main` quietly ignores --from when the branch exists, but once the
    # view is cleaned `switch old --from main` is refused ("exists already ... Leave out --from").
    repo.edit("old", "echo x > x.txt")
    assert repo.quilt("run", "old", "--from", "main", "--", "true").code == 0
    repo.quilt("clean", "old")
    done = repo.quilt("switch", "old", "--from", "main", stdin="exit 0\n")
    assert done.code == 1
    assert "exists already" in done.err and "Leave out --from" in done.err


def test_clean_deletes_the_view_and_keeps_the_branch_and_its_work(repo):
    repo.edit("w", "echo kept > k.txt")
    assert repo.views() == ["w"]
    done = repo.quilt("clean", "w")
    assert done.code == 0 and done.out == ""
    assert repo.views() == [] and "w" in repo.branches()
    assert ".git/quilt/views/w" not in repo.git("worktree", "list")
    assert repo.show("w", "k.txt") == "kept"
    assert "view" not in repo.quilt("status").out.splitlines()[1]
    assert repo.sh("w", "cat k.txt").out == "kept\n"  # a new view is made from the branch


def test_clean_leaves_other_views_alone(repo):
    repo.edit("one", "echo 1 > one.txt")
    repo.edit("two", "echo 2 > two.txt")
    repo.quilt("clean", "one")
    assert repo.views() == ["two"]


def test_a_branch_cannot_be_merged_or_a_second_view_opened_from_inside_a_view(repo):
    binary = shlex.quote(repo.binary)
    script = f"{binary} merge w; echo merge=$?; {binary} run other -- true; echo run=$?"
    done = repo.sh("w", script)
    assert done.out.split() == ["merge=1", "run=1"]
    assert "a merge is made from outside it" in done.err
    assert "a view cannot open another" in done.err


def test_refusing_to_open_a_view_from_inside_one_leaves_a_branch_and_a_view_behind(repo):
    # QUESTION: `git quilt run other -- true` inside the view of 'w' is refused with "a view
    # cannot open another", but the branch 'other' (started from 'w') and its view are made first.
    binary = shlex.quote(repo.binary)
    assert repo.sh("w", f"{binary} run other -- true").code == 1
    assert "other" in repo.branches() and "other" in repo.views()


def test_brief_inside_a_view_names_the_branch_and_how_to_catch_up(repo):
    done = repo.sh("w", f"{shlex.quote(repo.binary)} brief")
    assert "You are on branch `w`, in a private view" in done.out
    assert "git merge main" in done.out
    assert "You do not merge your own branch" in done.out


def test_a_copy_view_keeps_modes_times_links_and_empty_files_of_the_dependencies(repo):
    deps = repo.path / ".venv" / "pkg"
    (deps / "inner").mkdir(parents=True)
    tool = repo.write(".venv/pkg/tool.sh", "#!/bin/sh\necho tool\n", 0o755)
    repo.write(".venv/pkg/inner/empty", "")
    repo.write(".venv/pkg/inner/ro.txt", "read only", 0o444)
    (deps / "link").symlink_to("tool.sh")
    (deps / "dangling").symlink_to("nowhere")
    os.mkfifo(deps / "pipe")
    old = 1_500_000_000
    os.utime(tool, (old, old))
    os.utime(deps / "inner", (old, old))
    (deps / "inner").chmod(0o555)  # a read-only directory still gets its contents
    probe = (
        "cd .venv/pkg && "
        'mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }; '
        'test "$(mode tool.sh)" = 755 && test "$(mode inner/ro.txt)" = 444 && '
        'test "$(mode inner)" = 555 && '
        "test -f inner/empty && test ! -s inner/empty && "
        'test "$(readlink link)" = tool.sh && test "$(readlink dangling)" = nowhere && '
        "test ! -e pipe && "
        'test "$(cat inner/ro.txt)" = "read only" && '
        'test "$(stat -c %Y tool.sh 2>/dev/null || stat -f %m tool.sh)" = 1500000000 && '
        "echo kept"
    )
    try:
        done = repo.sh("w", probe, "--tier", "copy")
    finally:
        (deps / "inner").chmod(0o755)
    assert done.code == 0, done.both
    assert done.out == "kept\n"


def test_an_idle_view_can_take_in_a_main_line_that_gained_files_since(repo):
    repo.edit("waits", "echo mine > mine.txt")
    repo.edit("lands", "echo new > added.txt")
    assert repo.quilt("merge", "lands", "--no-check").code == 0  # main now has added.txt
    # The file is not an untracked one in the other view, so plain Git can merge it in there.
    repo.edit("waits", "test ! -e added.txt && git merge -q --no-edit main && test -e added.txt")
    assert "added.txt" in repo.tracked("waits") and "mine.txt" in repo.tracked("waits")
    assert repo.sh("waits", "test -e .venv/lib/site.py").code == 0  # ignored files are still there


def test_a_branch_is_an_ordinary_branch_that_git_and_its_remotes_understand(repo, tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    repo.git("remote", "add", "origin", str(remote))
    script = (
        'test "$(git branch --show-current)" = t1 && echo more >> notes.txt '
        "&& git push -q origin t1"
    )
    repo.edit("t1", script)
    assert repo.git("branch", "--list", "t1") != ""
    assert repo.git("log", "--format=%s", "main..t1") == "Save work from the view"
    # The push went before the save, so the remote has the branch as it was then.
    assert repo.git("ls-remote", "--heads", "origin", "t1").split()[0] == repo.git(
        "rev-parse", "main"
    )
    refused = subprocess.run(
        ["git", "-C", str(repo.path), "switch", "t1"],
        capture_output=True,
        text=True,
        env=repo.env(),
    )
    assert refused.returncode != 0  # Git itself keeps the main checkout off a branch in use
    assert repo.git("symbolic-ref", "HEAD") == "refs/heads/main"
