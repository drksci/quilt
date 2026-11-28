"""The whole loop: work in a view with ordinary tools, then merge."""

import subprocess
import sys

import pytest

from quilt import locks, merge, status, task, view
from quilt.git import GitError

M = "import os\n\n\ndef a():\n    return {a}\n\n\ndef b():\n    return {b}\n"


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        done = subprocess.run(
            ["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@example.com")
    (tmp_path / "m.py").write_text(M.format(a=1, b=2))
    (tmp_path / "CHANGES.md").write_text("# Changes\n\n- first\n")
    (tmp_path / ".gitignore").write_text("deps/\n")
    git("add", "-A")
    git("commit", "-qm", "first")
    (tmp_path / "deps").mkdir()
    (tmp_path / "deps" / "lib.txt").write_text("installed\n")
    return str(tmp_path), git


def sh(repo, name, script):
    assert view.run(repo, name, ["sh", "-c", script]) == 0


def test_work_done_in_a_view_with_ordinary_tools_is_saved_to_the_task(repo):
    path, git = repo
    sh(
        path,
        "one",
        "perl -pi -e 's/return 1/return 10/' m.py; echo new > extra.txt; echo x > deps/y",
    )
    assert task.read(path, "one", "m.py").decode() == M.format(a=10, b=2)
    assert task.read(path, "one", "extra.txt") == b"new\n"
    assert git("ls-tree", "-r", "--name-only", "refs/heads/one").count("deps") == 0
    assert git("status", "--porcelain") == ""  # the main checkout saw none of it
    sh(path, "one", "grep -q 'return 10' m.py && rm extra.txt")
    assert "extra.txt" not in git("ls-tree", "-r", "--name-only", "refs/heads/one")


def test_commits_the_agent_makes_itself_are_kept_as_they_are(repo):
    path, git = repo
    sh(path, "one", "perl -pi -e 's/return 1/return 10/' m.py; git commit -qam 'Return ten from a'")
    assert git("log", "-1", "--format=%s", "refs/heads/one") == "Return ten from a"
    assert git("rev-list", "--count", "main..refs/heads/one") == "1"


def test_tasks_that_touch_different_units_and_one_list_both_merge(repo):
    path, git = repo
    sh(path, "one", "perl -pi -e 's/return 1/return 10/' m.py; echo '- from one' >> CHANGES.md")
    sh(path, "two", "perl -pi -e 's/return 2/return 20/' m.py; echo '- from two' >> CHANGES.md")
    assert status.concerns(path, "two") == []
    assert "no signature changed" in merge.merge(path, "one", check="python3 m.py")
    assert "Tests passed first (`python3 m.py`)" in merge.merge(
        path, "two", "python3 m.py", always=True
    )
    with open(f"{path}/m.py") as merged:  # the main checkout follows its branch
        assert merged.read() == M.format(a=10, b=20)
    with open(f"{path}/CHANGES.md") as merged:
        assert set(merged.read().splitlines()[2:]) == {"- first", "- from one", "- from two"}
    assert git("status", "--porcelain") == ""
    assert status.status(path).tasks == []  # merged tasks are gone, and so are their views


def test_a_true_conflict_is_settled_inside_the_task_with_plain_git(repo):
    path, git = repo
    sh(path, "one", "perl -pi -e 's/return 1/return 10/' m.py")
    sh(path, "two", "perl -pi -e 's/return 1/return 11/' m.py")
    merge.merge(path, "one", checked=False)
    with pytest.raises(GitError) as refused:
        merge.merge(path, "two", checked=False)
    assert "both changed: m.py" in str(refused.value)
    assert "`git quilt run two -- git merge main`" in str(refused.value)
    assert view.run(path, "two", ["git", "merge", "-q", "main"]) != 0  # Git reports the conflict
    sh(
        path,
        "two",
        "perl -ni -e 'print unless /^[<=>]/ || /return 10/' m.py; git commit -qam 'Settle a'",
    )
    assert "Merged 'two' into main" in merge.merge(path, "two", checked=False)
    with open(f"{path}/m.py") as merged:
        assert merged.read() == M.format(a=11, b=2)


def test_a_failing_check_stops_the_merge_and_says_why(repo):
    path, git = repo
    head = git("rev-parse", "main")
    sh(path, "one", "perl -pi -e 's/return 1/return 1 +/' m.py")
    with pytest.raises(GitError) as refused:
        merge.merge(path, "one", check="python3 m.py", always=True)
    assert "the check `python3 m.py` then fails, so nothing was merged" in str(refused.value)
    assert "SyntaxError" in str(refused.value)
    assert git("rev-parse", "main") == head
    assert task.tip(path, "one") is not None  # the work is still there to fix


def test_one_command_does_the_work_and_merges_it(repo, capsys):
    from quilt.cli import main

    path, git = repo
    edit = "perl -pi -e 's/return 1/return 10/' m.py"
    assert main(["-C", path, "run", "one", "--merge", "--", "sh", "-c", edit]) == 0
    assert "Merged 'one' into main" in capsys.readouterr().err
    with open(f"{path}/m.py") as merged:
        assert "return 10" in merged.read()
    assert git("branch", "--list", "one") == ""


def test_an_agent_inside_a_view_is_briefed_for_where_it_is(repo, tmp_path_factory):
    path, _ = repo
    out = tmp_path_factory.mktemp("out") / "brief.txt"
    quilt = [sys.executable, "-m", "quilt.cli"]
    script = f"{' '.join(quilt)} brief > {out}; {' '.join(quilt)} merge one; echo $? >> {out}"
    assert view.run(path, "one", ["sh", "-c", script]) == 0
    inside = out.read_text()
    assert "You are on branch `one`, in a private view" in inside
    assert "run `git merge main`" in inside
    assert inside.strip().endswith("1")  # a merge is refused from inside the view
    outside = status.brief(status.first_look(path))
    assert "`git quilt run BRANCH -- COMMAND`" in outside


def test_a_branch_written_against_an_old_signature_is_checked_when_it_merges_late(repo):
    path, git = repo
    sh(path, "widen", "perl -pi -e 's/def a\\(\\):/def a(n):/; s/return 1/return n/' m.py")
    sh(path, "caller", "printf 'import m\\n\\nprint(m.a())\\n' > use.py")
    check = "python3 use.py 2>&1 || python3 m.py"
    # The branch that changes the signature is checked, and passes: nothing calls a() yet.
    assert ": it changes a()." in merge.merge(path, "widen", check="python3 m.py")
    # The caller changed no signature itself, and is checked because the main line did.
    with pytest.raises(GitError, match="the check `python3 use.py` then fails"):
        merge.merge(path, "caller", check="python3 use.py")
    assert check and git("ls-tree", "--name-only", "main").count("use.py") == 0
    # Merging the main line in does not make the branch right, and does not hide the change.
    sh(path, "caller", "git merge -q main")
    with pytest.raises(GitError, match="the check `python3 use.py` then fails"):
        merge.merge(path, "caller", check="python3 use.py")
    sh(path, "caller", "perl -pi -e 's/m.a\\(\\)/m.a(1)/' use.py")
    said = merge.merge(path, "caller", check="python3 use.py")
    assert ": a() changed on main since it began." in said
    assert "Merged 'caller' into main" in said


def test_fills_merge_into_the_plan_and_the_plan_merges_once_complete(repo):
    path, git = repo
    stub = "".join(f"\\n\\ndef {n}(n):\\n    raise NotImplementedError\\n" for n in "cd")
    sh(path, "plan", f"printf '{stub}' >> m.py")
    locks.take(path, "fill-c", ["m.py::c"])
    locks.take(path, "fill-d", ["m.py::d"])
    fill = "perl -pi -e 's/raise NotImplementedError/return n/ if $p; $p = /def {0}[(]n[)]/' m.py"
    assert view.run(path, "fill-c", ["sh", "-c", fill.format("c")], start="plan") == 0
    assert view.run(path, "fill-d", ["sh", "-c", fill.format("d")], start="plan") == 0
    shown = status.render(status.status(path))
    assert "fill-c (onto plan)  1 edit, 1 file" in shown
    assert "m.py::c  being filled, for fill-c" in shown
    assert status.status(path).overlaps == []  # each fill is measured against the plan

    with pytest.raises(GitError, match="'plan' still has patches that are not filled: m.py::c"):
        merge.merge(path, "plan")
    assert "Merged 'fill-c' into plan" in merge.merge(path, "fill-c")
    assert "Merged 'fill-d' into plan" in merge.merge(path, "fill-d")
    assert "raise" not in git("show", "plan:m.py")
    assert "def c" not in git("show", "main:m.py")  # the main line never saw a stand-in
    assert "Merged 'plan' into main" in merge.merge(path, "plan")
    assert "return n" in git("show", "main:m.py")
    assert status.status(path).tasks == [] and locks.held(path) == {}


def test_a_plan_file_runs_the_whole_procedure_and_logs_every_step(repo, tmp_path_factory):
    from quilt import plan

    path, git = repo
    work = tmp_path_factory.mktemp("plan")
    fill = "perl -pi -e 's/raise NotImplementedError/return n/ if $p; $p = /def {0}[(]n[)]/' m.py"
    stub = "".join(f"\\n\\ndef {n}(n):\\n    raise NotImplementedError\\n" for n in "cd")
    (work / "plan.toml").write_text(
        f"""
name = "helpers"
declare = "printf '{stub}' >> m.py"
check = "python3 m.py"

[[fill]]
branch = "fill-c"
holes = ["m.py::c"]
run = "{fill.format("c")} && echo '- add c' >> CHANGES.md"

[[fill]]
branch = "fill-d"
holes = ["m.py::d"]
run = "{fill.format("d")} && echo '- add d' >> CHANGES.md"
"""
    )
    log = plan.run(path, str(work / "plan.toml"), str(work / "steps.jsonl"))
    steps = [(s["phase"], s["who"], s["ok"]) for s in log.steps if s["phase"] != "fill"]
    # The two fills are independent, so the order of their merges is not part of the rule.
    assert steps[:3] == [
        ("declare", "helpers", True),
        ("reserve", "fill-c", True),
        ("reserve", "fill-d", True),
    ]
    assert sorted(steps[3:5]) == [("merge", "fill-c", True), ("merge", "fill-d", True)]
    assert steps[5:] == [("merge", "helpers", True)]
    assert len((work / "steps.jsonl").read_text().splitlines()) == len(log.steps) == 8
    merged = git("show", "main:m.py")
    assert merged.count("return n") == 2 and "raise" not in merged
    assert {"- add c", "- add d"} <= set(git("show", "main:CHANGES.md").splitlines())
    assert status.status(path).tasks == [] and locks.held(path) == {}
    assert "Every step succeeded." in plan.render(log)


def test_a_fill_that_changes_a_signature_sends_the_fills_that_use_it_back(repo, tmp_path_factory):
    from quilt import plan

    path, git = repo
    work = tmp_path_factory.mktemp("plan")
    stubs = (
        "\\n\\ndef scale(n):\\n    raise NotImplementedError\\n"
        "\\n\\ndef double(n):\\n    raise NotImplementedError\\n"
    )
    # scale's fill finds it needs a factor, and changes the signature it was given.
    scale = (
        "perl -pi -e 's/def scale[(]n[)]:/def scale(n, k):/; "
        "s/raise .*/return n * k/ if $p; $p = /def scale/' m.py"
    )
    # double's fill calls scale the way the plan first said, until it is told otherwise.
    (work / "double.sh").write_text(
        "call='scale(n)'; [ -n \"$QUILT_NOTE\" ] && call='scale(n, 2)'\n"
        'call="$call" perl -pi -e \'s/raise .*|return scale[(]n[)]/return $ENV{call}/ if $p; '
        "$p = /def double/' m.py\n"
        "git commit -qam 'Fill double' 2>/dev/null; true\n"
    )
    (work / "plan.toml").write_text(
        f"""
name = "maths"
declare = "printf '{stubs}' >> m.py"

[[fill]]
branch = "fill-double"
holes = ["m.py::double"]
run = "sh {work}/double.sh"

[[fill]]
branch = "fill-scale"
holes = ["m.py::scale"]
run = "{scale}"
"""
    )
    log = plan.run(path, str(work / "plan.toml"))
    steps = [(s["phase"], s["who"]) for s in log.steps]
    # Whichever finishes first, double is run again once, and merges last after scale's change.
    assert steps.count(("replan", "fill-double")) == 1
    last = max(i for i, s in enumerate(steps) if s == ("merge", "fill-double"))
    assert steps.index(("merge", "fill-scale")) < last < steps.index(("merge", "maths"))
    assert all(s["ok"] for s in log.steps)
    merged = git("show", "main:m.py")
    assert "def scale(n, k):" in merged and "return scale(n, 2)" in merged
    assert status.status(path).tasks == [] and locks.held(path) == {}


def test_a_hole_left_unfilled_stops_the_plan_before_the_main_line(repo, tmp_path_factory):
    from quilt import plan

    path, git = repo
    work = tmp_path_factory.mktemp("plan")
    stub = "\\n\\ndef scale(n):\\n    raise NotImplementedError\\n"
    text = 'name = "maths"\ndeclare = "printf \'{}\' >> m.py"\n\n[[fill]]\nbranch = "fill-scale"\n'
    text += 'holes = ["m.py::scale"]\nrun = "{}"\n'
    (work / "fails.toml").write_text(text.format(stub, "exit 3"))
    log = plan.run(path, str(work / "fails.toml"))
    assert [(s["phase"], s["ok"]) for s in log.steps] == [
        ("declare", True),
        ("reserve", True),
        ("fill", False),
    ]
    assert "def scale" not in git("show", "main:m.py")
    # A fill that runs and changes nothing is caught at its merge.
    with pytest.raises(
        GitError, match="'fill-scale' was to fill m.py::scale and has not changed it"
    ):
        merge.merge(path, "fill-scale")
    with pytest.raises(GitError, match="'maths' still has patches that are not filled"):
        merge.merge(path, "maths")


def test_an_idle_view_can_take_in_a_main_line_that_gained_files_since(repo):
    path, git = repo
    sh(path, "waits", "echo mine > mine.txt")
    sh(path, "lands", "echo new > added.txt")
    merge.merge(path, "lands", checked=False)  # the main checkout now has added.txt
    # It is not an untracked file in the other view, so Git can merge it in there.
    sh(path, "waits", "test ! -e added.txt && git merge -q --no-edit main && test -e added.txt")
    assert git("ls-tree", "--name-only", "waits").split() == [
        ".gitignore",
        "CHANGES.md",
        "added.txt",
        "m.py",
        "mine.txt",
    ]
    sh(path, "waits", "test -e deps/lib.txt")  # ignored files are still there
