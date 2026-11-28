"""plan: declare patches, fill them in parallel, resend fills that use a changed signature."""

import json
import re
import textwrap

import pytest

# Spelt in two parts so that this suite carries no marker itself.
PATCH = "quilt" + ":patch"


def py_stub(name, patch):
    """A Python stand-in with its marker in the doc comment."""
    return (
        f'def {name}(n):\n    """Stand-in.\n\n    {PATCH} {patch}\n    """\n'
        "    raise NotImplementedError\n"
    )


STUBS = {
    "search_index.py": py_stub("build_index", "search.index").replace("(n)", "(items)"),
    "search_query.js": (
        f"function runQuery(text) {{\n  // {PATCH} search.query\n  throw new Error('todo');\n}}\n"
    ),
    "search_rank.rs": (
        f"pub fn rank(n: u32) -> u32 {{\n    // {PATCH} search.rank\n    todo!()\n}}\n"
    ),
}
FILLS = {
    "search_index.py": "def build_index(items):\n    return sorted(items)\n",
    "search_query.js": "function runQuery(text) {\n  return text.trim();\n}\n",
    "search_rank.rs": "pub fn rank(n: u32) -> u32 {\n    n + 1\n}\n",
}


def script(tmp_path, name, body, args=""):
    path = tmp_path / name
    path.write_text(textwrap.dedent(body))
    return f"sh {path} {args}".strip()


def writes(files):
    """Shell that writes whole files, so that a fill or a declare needs no quoting of its own."""
    return "".join(f"cat > {n} <<'END_OF_FILE'\n{t}END_OF_FILE\n" for n, t in files.items())


def fill(branch, body, patches=None, holes=None, args=""):
    return {"branch": branch, "body": body, "patches": patches, "holes": holes, "args": args}


def write_plan(tmp_path, fills, name="search", declare=None, check=None):
    """A plan file in tmp_path; each fill's command is a script file beside it."""
    lines = []
    if name:
        lines.append(f"name = {json.dumps(name)}")
    if declare:
        lines.append(f"declare = {json.dumps(script(tmp_path, 'declare.sh', declare))}")
    if check:
        lines.append(f"check = {json.dumps(check)}")
    for one in fills:
        lines += ["", "[[fill]]", f"branch = {json.dumps(one['branch'])}"]
        for key in ("patches", "holes"):
            if one[key]:
                lines.append(f"{key} = {json.dumps(one[key])}")
        command = script(tmp_path, f"{one['branch']}.sh", one["body"], one["args"])
        lines.append(f"run = {json.dumps(command)}")
    plan = tmp_path / "plan.toml"
    plan.write_text("\n".join(lines) + "\n")
    return str(plan)


def rendezvous(tmp_path, who):
    """Shell that waits until every fill has started: it only ends if the fills run at once."""
    names = ("index", "query", "rank")
    waits = " && ".join(f'[ -e "{tmp_path}/started.{n}" ]' for n in names)
    return (
        f"touch {tmp_path}/started.{who}\n"
        f"for i in $(seq 1 300); do if {waits}; then break; fi; sleep 0.1; done\n"
        f"{waits} || exit 9\n"
    )


def search_plan(tmp_path, instead=None, **kwargs):
    """The three-language plan; `instead` gives a different body for the fills it names."""
    instead = instead or {}
    fills = []
    for who, (file, patch) in {
        "index": ("search_index.py", "search.index"),
        "query": ("search_query.js", "search.query"),
        "rank": ("search_rank.rs", "search.rank"),
    }.items():
        text = instead.get(who) or writes({file: FILLS[file]}) + f"echo '- {who}' >> CHANGES.md\n"
        fills.append(fill(f"search-{who}", rendezvous(tmp_path, who) + text, [patch]))
    return write_plan(tmp_path, fills, declare=writes(STUBS), **kwargs)


def rows(done, unmerged=False):
    """The table `plan` prints: (marked failed, phase, branch) for each step.

    The closing rows that name each fill left unmerged are left out unless asked for.
    """
    found = re.findall(r"^(x| ) +[\d.]+s +[\d.]+s  (\w+) +(\S+)$", done.out, re.M)
    return [
        (mark == "x", phase, who) for mark, phase, who in found if unmerged or phase != "unmerged"
    ]


def phases(rows_):
    return [(phase, who) for _, phase, who in rows_]


def test_a_plan_declares_fills_in_parallel_merges_them_and_merges_the_plan(repo, tmp_path):
    log = tmp_path / "steps.jsonl"
    done = repo.quilt("plan", search_plan(tmp_path), "--log", str(log))
    assert done.code == 0, done.both
    assert "Every step succeeded." in done.out and "start  took    step      branch" in done.out
    steps = phases(rows(done))
    assert steps[:2] == [("declare", "search"), ("patches", "search")]
    assert {s for s in steps[2:5]} == {
        ("assign", f"search-{n}") for n in ("index", "query", "rank")
    }
    # Each fill merges as soon as it is done, in whatever order they finish, and the plan last.
    for n in ("index", "query", "rank"):
        assert steps.index(("fill", f"search-{n}")) < steps.index(("merge", f"search-{n}"))
    assert sorted(s for s in steps[5:] if s[0] == "merge") == [
        ("merge", "search"),
        ("merge", "search-index"),
        ("merge", "search-query"),
        ("merge", "search-rank"),
    ]
    assert steps[-1] == ("merge", "search")
    for file, text in FILLS.items():
        assert repo.blob("main", file) == text
    assert repo.git("grep", "-c", PATCH, "main", check=False) == ""
    assert {"- index", "- query", "- rank"} <= set(repo.blob("main", "CHANGES.md").splitlines())
    assert repo.branches() == ["main"] and repo.lock_refs() == [] and repo.views() == []
    assert repo.git("status", "--porcelain") == ""


def test_the_log_has_one_line_of_json_for_each_step(repo, tmp_path):
    log = tmp_path / "steps.jsonl"
    done = repo.quilt("plan", search_plan(tmp_path), "--log", str(log))
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(lines) == len(rows(done)) == 12
    for entry in lines:
        assert {"phase", "who", "start", "seconds", "ok", "said"} <= set(entry)
        assert isinstance(entry["ok"], bool) and entry["start"] >= 0 <= entry["seconds"]
    assert all(entry["ok"] for entry in lines)
    assert lines[0]["phase"] == "declare" and lines[-1]["who"] == "search"
    assert lines[-1]["said"].startswith("Merged 'search' into main")


def test_keep_leaves_the_plans_branch_unmerged(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", search_plan(tmp_path), "--keep")
    assert done.code == 0 and ("merge", "search") not in phases(rows(done))
    assert repo.git("rev-parse", "main") == head and repo.branches() == ["main", "search"]
    assert repo.blob("search", "search_rank.rs") == FILLS["search_rank.rs"]
    assert repo.quilt("merge", "search").code == 0
    assert repo.blob("main", "search_rank.rs") == FILLS["search_rank.rs"]


def test_a_fill_that_leaves_its_patch_open_stops_the_plan_before_the_main_line(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    lazy = {"index": "echo untouched > lazy.txt\n"}
    done = repo.quilt("plan", search_plan(tmp_path, lazy))
    assert done.code == 1
    assert (True, "merge", "search-index") in rows(done)
    assert "was to fill the patch search.index" in done.out
    assert "Stopped at the merge step for 'search-index'." in done.out
    assert "To resume, fix what it says, then run `git quilt plan " in done.out
    assert ("merge", "search") not in phases(rows(done))
    assert repo.git("rev-parse", "main") == head and "search" in repo.branches()
    refused = repo.quilt("merge", "search")
    assert (
        refused.code == 1 and "still has patches that are not filled: search.index" in refused.err
    )


def test_a_patch_the_plan_assigned_blocks_other_branches_until_it_is_released(repo, tmp_path):
    repo.quilt("plan", search_plan(tmp_path, {"index": "echo untouched > lazy.txt\n"}))
    marker = f"    {PATCH} search.index\n"
    repo.change("other", "search_index.py", marker, "", "--from", "search", base="search")
    done = repo.quilt("merge", "other")
    assert done.code == 1
    assert "removed the patch search.index" in done.err and "belongs to 'search-index'" in done.err
    assert "`git quilt unlock --for search-index`" in done.err
    assert repo.quilt("unlock", "--for", "search-index").code == 0
    assert "Merged 'other' into search" in repo.quilt("merge", "other").out


def test_a_fill_whose_command_fails_stops_the_plan_and_nothing_is_merged(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", search_plan(tmp_path, {"rank": "exit 3\n"}))
    assert done.code == 1
    assert (True, "fill", "search-rank") in rows(done)
    assert ("merge", "search") not in phases(rows(done))  # nothing reaches the main line
    assert repo.git("rev-parse", "main") == head and "search" in repo.branches()


def test_a_declare_step_that_fails_stops_the_plan_at_once(repo, tmp_path):
    plan = write_plan(tmp_path, [fill("f", "true\n")], declare="exit 5\n")
    done = repo.quilt("plan", plan)
    assert done.code == 1 and phases(rows(done)) == [("declare", "search")]
    assert rows(done)[0][0] is True and repo.branches() == ["main", "search"]


def test_a_patch_listed_with_no_marker_stops_the_plan_and_says_how_to_mark_it(repo, tmp_path):
    fills = [fill("fill-a", "true\n", ["search.index", "search.missing"])]
    done = repo.quilt("plan", write_plan(tmp_path, fills, declare=writes(STUBS)))
    assert done.code == 1
    assert phases(rows(done)) == [("declare", "search"), ("patches", "search")]
    assert "have no marker on search: search.missing" in done.out
    assert f"`{PATCH} ID`" in done.out


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("name = ", "is not valid TOML"),
        ('name = "x"\n', "has no [[fill]]"),
        ('[[fill]]\nbranch = "a"\n', "needs a `branch` and a `run` command"),
        ('[[fill]]\nrun = "true"\n', "needs a `branch` and a `run` command"),
        ('declare = "true"\n[[fill]]\nbranch = "a"\nrun = "true"\n', "no `name` for its branch"),
        ('[[fill]]\nbranch = "a b"\nrun = "true"\n', "cannot name a branch"),
        ('[[fill]]\nbranch = "a"\nrun = "true"\npatches = ["a b"]\n', "is not a patch ID"),
    ],
)
def test_a_plan_file_that_cannot_be_run_is_refused_before_anything_starts(
    repo, tmp_path, text, message
):
    (tmp_path / "bad.toml").write_text(text)
    done = repo.quilt("plan", str(tmp_path / "bad.toml"))
    assert done.code == 1 and done.out == ""
    assert done.err.startswith("git quilt: ") and message in done.err
    assert repo.branches() == ["main"] and repo.lock_refs() == []


def test_a_plan_file_that_is_not_there_is_refused_naming_it(repo, tmp_path):
    done = repo.quilt("plan", str(tmp_path / "nope.toml"))
    assert done.code == 1 and "Could not read the plan" in done.err and "nope.toml" in done.err


def test_the_older_holes_key_still_works_with_no_markers(repo, tmp_path):
    stub = "def gamma(x):\n    raise NotImplementedError\n"
    filled = "def gamma(x):\n    return x\n"
    fills = [fill("fill-g", writes({"gamma.py": filled}), holes=["gamma.py::gamma"])]
    done = repo.quilt("plan", write_plan(tmp_path, fills, declare=writes({"gamma.py": stub})))
    assert done.code == 0, done.both
    assert repo.blob("main", "gamma.py") == filled and repo.lock_refs() == []


def waits_for(repo, branch, name, text):
    """Shell that waits until a file on a branch holds some text: until a fill has merged."""
    show = f'git -C {repo.path} show {branch}:{name} 2>/dev/null | grep -q "{text}"'
    return (
        f"for i in $(seq 1 300); do if {show}; then break; fi; sleep 0.1; done\n{show} || exit 9\n"
    )


@pytest.mark.parametrize("order", ["double first", "scale first", "either"])
def test_a_fill_that_uses_a_signature_another_fill_changes_is_run_again_whichever_merges_first(
    repo, tmp_path, order
):
    """Which fill finishes first decides only when double is run again, not whether.

    `double first` merges before the signature changes, so it is sent back after it merged.
    `scale first` finishes after, so it is sent back before it merges. `either` leaves it to timing.
    """
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "double.py": py_stub("double", "maths.double"),
    }
    scale = writes({"scale.py": "def scale(n, k):\n    return n * k\n"})
    if order == "double first":  # scale waits until double is on the plan's branch
        scale = waits_for(repo, "maths", "double.py", "scale(n)") + scale
    double = f"""
        echo "$QUILT_NOTE" > {tmp_path}/note-in-env.txt
        echo "$1" > {tmp_path}/note-in-text.txt
        call='scale(n)'
        if [ -n "$QUILT_NOTE" ]; then call='scale(n, 2)'; fi
        printf 'def double(n):\\n    return %s\\n' "$call" > double.py
    """
    if order == "scale first":  # double finishes only once the new signature has merged
        double = waits_for(repo, "maths", "scale.py", "scale(n, k)") + double
    fills = [
        fill("fill-double", double, ["maths.double"], args="'{note}'"),
        fill("fill-scale", scale, ["maths.scale"]),
    ]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="maths", declare=writes(stubs)))
    assert done.code == 0, done.both
    steps = phases(rows(done))
    assert steps.count(("replan", "fill-double")) == 1  # sent back once, never twice
    assert ("replan", "fill-scale") not in steps
    # What must hold: the signature change merged, and double's last merge came after it.
    last_double = max(i for i, s in enumerate(steps) if s == ("merge", "fill-double"))
    assert steps.index(("merge", "fill-scale")) < last_double < steps.index(("merge", "maths"))
    assert repo.blob("main", "double.py") == "def double(n):\n    return scale(n, 2)\n"
    assert repo.blob("main", "scale.py") == "def scale(n, k):\n    return n * k\n"
    note = (tmp_path / "note-in-env.txt").read_text().strip()
    assert "scale" in note and "signature" in note
    assert "earlier work" in note and "do not do it again" in note  # safe for a command that adds
    assert (tmp_path / "note-in-text.txt").read_text().strip() == note  # {note} is QUILT_NOTE
    assert repo.branches() == ["main"]


def test_a_fill_sent_back_three_times_stops_the_plan_and_says_to_settle_the_signatures(
    repo, tmp_path
):
    """Four fills each change a signature, one after another, and the fifth uses all four.

    Each change merges while the fifth is being run again, so that it is sent back each time.
    """
    stubs = {f"calc_{n}.py": py_stub(f"calc_{n}", f"calc.{n}") for n in "1234"}
    stubs["d.py"] = py_stub("d", "calc.d")
    uses = " + ".join(f"calc_{n}(n, 1)" for n in "1234")
    d = f"""
        n=$(( $(cat {tmp_path}/d.runs 2>/dev/null || echo 0) + 1 ))
        echo $n > {tmp_path}/d.runs
        touch {tmp_path}/d.run.$n
        {waits_for(repo, "calc", "calc_$n.py", "def calc_$n(n, k)")}
        printf 'def d(n):\\n    return {uses}\\n' > d.py
    """
    fills = [fill("fill-d", d, ["calc.d"])]
    for k in "1234":
        seen = f"{tmp_path}/d.run.{k}"
        earlier = (
            ""
            if k == "1"
            else f"for i in $(seq 1 300); do [ -e {seen} ] && break; sleep 0.1; done\n"
        )
        body = earlier + writes({f"calc_{k}.py": f"def calc_{k}(n, k):\n    return n * k\n"})
        fills.append(fill(f"fill-{k}", body, [f"calc.{k}"]))
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="calc", declare=writes(stubs)))
    assert done.code == 1, done.both
    found = rows(done)
    assert (True, "merge", "fill-d") in found and ("merge", "calc") not in phases(found), done.both
    assert [who for _, phase, who in found if phase == "replan"].count("fill-d") == 3
    assert "was updated 3 times and the plan was still changing under it" in done.out
    assert "Settle the signatures by hand" in done.out
    assert repo.git("rev-parse", "main") == head


def test_a_plan_with_no_branch_name_merges_unrelated_fills_into_the_main_line(repo, tmp_path):
    fills = [
        fill("fill-x", "perl -pi -e 's/x \\+ 1/x + 100/' lib.py\n"),
        fill("fill-y", "echo '- y' >> CHANGES.md\n"),
    ]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name=None))
    assert done.code == 0, done.both
    assert sorted(phases(rows(done))[-2:]) == [("merge", "fill-x"), ("merge", "fill-y")]
    assert "x + 100" in repo.blob("main", "lib.py") and "- y" in repo.blob("main", "CHANGES.md")


def test_the_plans_check_runs_when_a_fill_changes_a_signature(repo, tmp_path):
    mark = tmp_path / "plan-check-ran"
    fills = [fill("fill-x", "perl -pi -e 's/def alpha\\(x\\)/def alpha(x, y)/' lib.py\n")]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name=None, check=f"touch {mark}"))
    assert done.code == 0 and mark.exists()
    assert "Tests passed first" in done.out and "it changes alpha()" in done.out


def test_a_plan_whose_check_fails_merges_nothing(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    fills = [fill("fill-x", "perl -pi -e 's/def alpha\\(x\\)/def alpha(x, y)/' lib.py\n")]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name=None, check="exit 1"))
    assert done.code == 1 and "run the check there, and merge again" in done.out
    assert repo.git("rev-parse", "main") == head and "fill-x" in repo.branches()


# --- a fill merges as soon as it is done ---------------------------------------------------


def test_a_fill_that_is_done_merges_without_waiting_for_one_that_is_still_running(repo, tmp_path):
    slow = waits_for(repo, "plan", "fast.txt", "fast") + "echo slow > slow.txt\n"
    fills = [fill("slow", slow), fill("fast", "echo fast > fast.txt\n")]
    done = repo.quilt(
        "plan", write_plan(tmp_path, fills, name="plan", declare="echo plan > plan.txt\n")
    )
    assert done.code == 0, done.both
    steps = phases(rows(done))
    # slow could only finish once fast was on the plan's branch, though slow is listed first.
    assert steps.index(("merge", "fast")) < steps.index(("fill", "slow"))
    assert repo.blob("main", "slow.txt") == "slow\n" and repo.blob("main", "fast.txt") == "fast\n"


def test_a_fill_being_sent_back_does_not_hold_up_a_fill_that_is_done(repo, tmp_path):
    """double is sent back and its second run waits for `other`, which needs double's second run."""
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "double.py": py_stub("double", "maths.double"),
    }
    scale = writes({"scale.py": "def scale(n, k):\n    return n * k\n"})
    double = (
        waits_for(repo, "maths", "scale.py", "scale(n, k)")
        + f"""
        if [ -n "$QUILT_NOTE" ]; then
            touch {tmp_path}/double.again
            {waits_for(repo, "maths", "other.txt", "other")}
            printf 'def double(n):\\n    return scale(n, 2)\\n' > double.py
        else
            printf 'def double(n):\\n    return scale(n)\\n' > double.py
        fi
    """
    )
    other = f"for i in $(seq 1 300); do [ -e {tmp_path}/double.again ] && break; sleep 0.1; done\n"
    other += f"[ -e {tmp_path}/double.again ] || exit 9\necho other > other.txt\n"
    fills = [
        fill("fill-double", double, ["maths.double"]),
        fill("fill-scale", scale, ["maths.scale"]),
        fill("fill-other", other),
    ]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="maths", declare=writes(stubs)))
    assert done.code == 0, done.both
    steps = phases(rows(done))
    assert steps.index(("merge", "fill-other")) < steps.index(("merge", "fill-double"))
    assert repo.blob("main", "other.txt") == "other\n"


def test_a_refused_merge_does_not_stop_the_fills_that_finish_after_it(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    first = "perl -pi -e 's/x \\+ 1/x + 100/' lib.py\n"
    wait = waits_for(repo, "plan", "lib.py", "x + 100")
    second = wait + "perl -pi -e 's/x \\+ 1/x + 200/' lib.py\n"
    third = wait + "echo '- third' >> CHANGES.md\n"
    fills = [fill("one", first), fill("two", second), fill("three", third)]
    plan = write_plan(tmp_path, fills, name="plan", declare="echo plan > plan.txt\n")
    done = repo.quilt("plan", plan)
    assert done.code == 1
    assert (True, "merge", "two") in rows(done) and (False, "merge", "three") in rows(done)
    assert ("merge", "plan") not in phases(rows(done)) and repo.git("rev-parse", "main") == head
    assert "- third" in repo.blob("plan", "CHANGES.md") and "two" in repo.branches()


# --- the outline is committed first, and checked before any fill starts --------------------


def outline_files(by_marker=True):
    """The seams of the search plan with working stand-ins, each marked for the fill it is for."""
    files = {}
    for who, (file, patch) in {
        "index": ("search_index.py", "search.index"),
        "query": ("search_query.js", "search.query"),
    }.items():
        mark = f"{patch} for search-{who}" if by_marker else patch
        files[file] = STUBS[file].replace(patch, mark)
    return files


def outline_plan(repo, tmp_path, files=None, by_marker=True, check=None, branch="search", **kw):
    """The outline committed to the plan's branch by an agent, and a plan file that names it."""
    repo.put(branch, files or outline_files(by_marker))
    fills = []
    for who, (file, patch) in {
        "index": ("search_index.py", "search.index"),
        "query": ("search_query.js", "search.query"),
    }.items():
        body = f"[ -e {tmp_path}/checked ] || exit 9\n" + writes({file: FILLS[file]})
        fills.append(fill(f"search-{who}", body, None if by_marker else [patch]))
    return write_plan(tmp_path, fills, name=branch, check=check, **kw)


def test_an_outline_already_on_the_plans_branch_is_checked_and_then_the_fills_run(repo, tmp_path):
    plan = outline_plan(repo, tmp_path, check=f"touch {tmp_path}/checked")
    done = repo.quilt("plan", plan)
    assert done.code == 0, done.both  # each fill exits 9 if the check had not run before it
    steps = phases(rows(done))
    assert steps[:2] == [("outline", "search"), ("check", "search")]
    assert ("declare", "search") not in steps
    assert steps.index(("check", "search")) < steps.index(("fill", "search-index"))
    for file in ("search_index.py", "search_query.js"):
        assert repo.blob("main", file) == FILLS[file]
    assert repo.git("grep", "-c", PATCH, "main", check=False) == ""
    assert repo.branches() == ["main"] and repo.views() == []


def test_a_patch_can_be_given_to_a_fill_by_the_plan_file_in_place_of_a_marker(repo, tmp_path):
    plan = outline_plan(repo, tmp_path, by_marker=False, check=f"touch {tmp_path}/checked")
    done = repo.quilt("plan", plan)
    assert done.code == 0, done.both
    assert ("assign", "search-index") in phases(rows(done))


def test_a_check_that_fails_on_the_outline_starts_no_fill_and_says_what_to_do(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    plan = outline_plan(repo, tmp_path, check="echo broken stand-in; exit 1")
    done = repo.quilt("plan", plan)
    assert done.code == 1
    assert (True, "check", "search") in rows(done)
    assert "fill" not in {phase for phase, _ in phases(rows(done))}
    assert "fails on the outline in 'search', so no fill was started" in done.out
    assert "git quilt run search -- COMMAND" in done.out and "run the plan again" in done.out
    assert repo.git("rev-parse", "main") == head and repo.lock_refs() == []


def test_a_check_that_fails_on_the_outline_shows_the_last_lines_it_printed(repo, tmp_path):
    plan = outline_plan(repo, tmp_path, check="echo FIRST-LINE; echo SECOND-LINE; exit 1")
    done = repo.quilt("plan", plan)
    assert done.code == 1
    assert "FIRST-LINE" in done.out and "SECOND-LINE" in done.out
    assert "Fix the stand-ins" in done.out  # the check ran, so the stand-ins are what to fix


@pytest.mark.parametrize(
    "check", ["python3 -m no_such_module_quilt", "no-such-command-quilt --flag"]
)
def test_a_check_command_that_cannot_start_is_not_blamed_on_the_stand_ins(repo, tmp_path, check):
    plan = outline_plan(repo, tmp_path, check=check)
    done = repo.quilt("plan", plan)
    assert done.code == 1
    assert "could not run on the outline in 'search' (it exited with" in done.out
    assert "so no fill was started" in done.out
    assert "the check command failing to run, not the code failing the check" in done.out
    assert "Fix the stand-ins" not in done.out
    assert "name another command as `check` in the plan file" in done.out
    assert "no_such_module_quilt" in done.out or "no-such-command-quilt" in done.out


def test_the_outline_check_is_run_on_the_outline_and_changes_nothing_on_the_branch(repo, tmp_path):
    seen = tmp_path / "seen.txt"
    plan = outline_plan(
        repo, tmp_path, check=f"cat search_index.py > {seen}; touch {tmp_path}/checked; touch junk"
    )
    before = repo.git("rev-parse", "search")
    assert repo.quilt("plan", plan, "--keep").code == 0
    assert "NotImplementedError" in seen.read_text()  # it saw the stand-in, not a fill
    assert "junk" not in repo.tracked("search")
    assert repo.git("rev-parse", "search") != before  # the fills merged into it


def test_a_patch_a_fill_lists_that_the_outline_does_not_mark_is_refused_before_any_fill(
    repo, tmp_path
):
    plan = outline_plan(repo, tmp_path, by_marker=False, check=f"touch {tmp_path}/checked")
    text = (tmp_path / "plan.toml").read_text().replace('["search.query"]', '["search.nothere"]')
    (tmp_path / "plan.toml").write_text(text)
    done = repo.quilt("plan", plan)
    assert done.code == 1 and (True, "outline", "search") in rows(done)
    assert "have no marker on search: search.nothere" in done.out
    assert f"Add `{PATCH} ID for BRANCH` to each stand-in" in done.out
    assert "fill" not in {phase for phase, _ in phases(rows(done))}


def test_a_patch_with_no_fill_or_for_a_branch_that_is_no_fill_is_refused_before_any_fill(
    repo, tmp_path
):
    files = outline_files()
    files["search_rank.rs"] = STUBS["search_rank.rs"]  # a patch no fill is for
    files["search_other.py"] = py_stub("other", "search.other for elsewhere")
    plan = outline_plan(repo, tmp_path, files=files, check=f"touch {tmp_path}/checked")
    done = repo.quilt("plan", plan)
    assert done.code == 1 and (True, "outline", "search") in rows(done)
    assert "marked for a branch that is not a fill: search.other" in done.out
    assert "with no fill: search.rank" in done.out
    assert "Give each a fill" in done.out and "fill" not in {p for p, _ in phases(rows(done))}


@pytest.mark.parametrize("exists", [False, True])
def test_a_plan_branch_with_no_outline_is_refused_and_says_how_to_make_one(repo, tmp_path, exists):
    if exists:
        repo.git("branch", "search")
    plan = write_plan(tmp_path, [fill("search-index", "true\n")], name="search")
    done = repo.quilt("plan", plan)
    assert done.code == 1 and (True, "outline", "search") in rows(done)
    assert "The plan branch 'search' has no outline" in done.out
    assert ("no different from main" if exists else "not there") in done.out
    assert "git quilt run search -- COMMAND" in done.out and "declare" not in done.out
    assert [p for p in phases(rows(done)) if p[0] == "fill"] == []


def test_a_plan_branch_that_is_behind_the_main_line_is_updated_first(repo, tmp_path):
    plan = outline_plan(repo, tmp_path, check=f"touch {tmp_path}/checked")
    repo.write("CHANGES.md", "# Changes\n\n- first\n- later\n")
    repo.commit("main moved on")
    done = repo.quilt("plan", plan)
    assert done.code == 0, done.both
    assert phases(rows(done))[0] == ("update", "search")
    assert "- later" in repo.blob("main", "CHANGES.md")
    assert repo.blob("main", "search_index.py") == FILLS["search_index.py"]


def test_a_plan_branch_that_conflicts_with_the_main_line_is_refused_with_the_next_step(
    repo, tmp_path
):
    plan = outline_plan(repo, tmp_path, check=f"touch {tmp_path}/checked")
    repo.write("search_index.py", "def build_index(items):\n    return items\n")
    repo.commit("main wrote it too")
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", plan)
    assert done.code == 1 and rows(done) == [(True, "update", "search")]
    assert "The plan branch 'search' is out of date: main has moved on, and the two conflict" in (
        done.out
    )
    assert "git quilt run search -- git merge main" in done.out
    assert repo.git("rev-parse", "main") == head
    assert "<<<<<<<" not in repo.blob("search", "search_index.py")  # the half merge was undone


def test_the_plans_check_runs_on_each_signature_change_and_on_the_final_merge(repo, tmp_path):
    ran = tmp_path / "ran.txt"
    files = {"scale.py": py_stub("scale", "maths.scale for fill-scale").replace("(n)", "(n)")}
    repo.put("maths", files)
    scale = writes({"scale.py": "def scale(n, k):\n    return n * k\n"})
    fills = [fill("fill-scale", f"touch {tmp_path}/checked\n" + scale)]
    plan = write_plan(
        tmp_path, fills, name="maths", check=f"echo run >> {ran}; touch {tmp_path}/checked"
    )
    done = repo.quilt("plan", plan)
    assert done.code == 0, done.both
    # once on the outline, once where the signature of scale changed, and once at the end
    assert ran.read_text().count("run") == 3
    assert "Tests passed first" in done.out and "it changes scale()" in done.out


def test_the_plans_check_runs_on_the_final_merge_even_when_no_signature_changed(repo, tmp_path):
    ran = tmp_path / "ran.txt"
    check = f"echo run >> {ran}"
    plan = search_plan(tmp_path, check=check)
    done = repo.quilt("plan", plan)
    assert done.code == 0, done.both
    assert ran.read_text().count("run") == 1  # the fills only fill bodies: only the end is checked
    assert "Tests passed first" in done.out


def test_a_failing_check_stops_the_plans_final_merge_even_when_no_signature_changed(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", search_plan(tmp_path, check="exit 1"))
    assert done.code == 1 and (True, "merge", "search") in rows(done)
    assert "run the check there, and merge again" in done.out
    assert repo.git("rev-parse", "main") == head


def test_unlock_for_a_branch_releases_the_patches_its_markers_name(repo, tmp_path):
    repo.put("plan", outline_files())
    nothing = repo.quilt("unlock", "--for", "elsewhere")
    assert nothing.code == 1 and "nothing matching is locked" in nothing.err
    done = repo.quilt("unlock", "--for", "search-index")
    assert done.code == 0, done.both
    assert "Released the patch search.index, marked for search-index." in done.out
    assert "search.query" not in done.out
    seen = {p["id"]: p["assigned"] for p in repo.task("plan")["patches"]}
    assert seen == {"search.index": None, "search.query": "search-query"}
    # a branch may now fill it, and a second release finds nothing left
    assert repo.quilt("unlock", "--for", "search-index").code == 1
    marker = f"    {PATCH} search.index for search-index\n"
    repo.change("other", "search_index.py", marker, "", "--from", "plan", base="plan")
    assert "Merged 'other' into plan" in repo.quilt("merge", "other").out


def test_marker_text_in_a_plan_file_or_a_declare_script_is_not_a_patch(repo, tmp_path):
    declare = f"cat > search_index.py <<'END_OF_FILE'\n{STUBS['search_index.py']}END_OF_FILE\n"
    repo.write("plans/declare-search.sh", declare + f"# {PATCH} search.index\n")
    repo.write("plans/search.plan.toml", f"# marks each stand-in: {PATCH} search.index\n")
    repo.write("tools/declare.sh", f"echo '# {PATCH} search.other'\n")
    repo.commit("the plan's own files")
    fills = [
        fill(
            "search-index", writes({"search_index.py": FILLS["search_index.py"]}), ["search.index"]
        )
    ]
    write_plan(tmp_path, fills, declare=declare)
    text = (tmp_path / "plan.toml").read_text()
    (tmp_path / "plan.toml").write_text(
        text.replace(f"sh {tmp_path}/declare.sh", "sh plans/declare-search.sh")
    )
    done = repo.quilt("plan", str(tmp_path / "plan.toml"))
    assert done.code == 0, done.both
    assert repo.blob("main", "search_index.py") == FILLS["search_index.py"]
    assert repo.quilt("status").out.count("search.other") == 0


def test_a_prompt_can_come_from_a_file_so_the_plan_needs_no_quoting(repo, tmp_path):
    prompt = 'Don\'t "quote" this: $HOME `date` \\ {note}\nSecond line.\n'
    (tmp_path / "prompt.md").write_text(prompt)
    body = (
        'cat "$QUILT_PROMPT_FILE" > seen-file.txt\nprintf \'%s\' "$QUILT_PROMPT" > seen-env.txt\n'
        'cat "$1" > seen-arg.txt\n'
    )
    fills = [fill("one", body, args="{prompt_file}")]
    plan = write_plan(tmp_path, fills, name=None)
    text = (
        (tmp_path / "plan.toml")
        .read_text()
        .replace('run = "', 'prompt_file = "prompt.md"\nrun = "')
    )
    (tmp_path / "plan.toml").write_text(text)
    done = repo.quilt("plan", plan)
    assert done.code == 0, done.both
    assert repo.blob("main", "seen-file.txt") == prompt
    assert repo.blob("main", "seen-env.txt") == prompt
    assert repo.blob("main", "seen-arg.txt") == prompt


def test_a_prompt_file_that_cannot_be_read_is_refused_before_anything_starts(repo, tmp_path):
    (tmp_path / "bad.toml").write_text(
        '[[fill]]\nbranch = "a"\nrun = "true"\nprompt_file = "nope.md"\n'
    )
    done = repo.quilt("plan", str(tmp_path / "bad.toml"))
    assert done.code == 1 and done.out == ""
    assert "The prompt_file of 'a' in" in done.err and "nope.md" in done.err
    assert "relative to the plan file" in done.err and repo.branches() == ["main"]


# --- a check that fails on a clean merge parks the fill before anyone is asked -------------


def parking_plan(repo, tmp_path, check):
    """`one` needs the module `two` writes, and `two` waits until `one` has been parked."""
    log = tmp_path / "steps.jsonl"
    edit = (
        "perl -pi -e 's/^import os$/import os\\nimport newmod/; "
        "s/def alpha\\(x\\)/def alpha(x, y=0)/' "
        "lib.py\n"
    )
    park = (
        f'for i in $(seq 1 300); do grep -q \'"phase": "park"\' {log} && break; sleep 0.1; done\n'
    )
    two = park + "echo 'VALUE = 1' > newmod.py\n"
    fills = [fill("one", edit), fill("two", two)]
    return write_plan(tmp_path, fills, name=None, check=check), log


def test_a_check_that_fails_on_a_clean_merge_parks_the_fill_and_merges_it_after_the_others(
    repo, tmp_path
):
    plan, log = parking_plan(repo, tmp_path, "python3 -c 'import lib'")
    done = repo.quilt("plan", plan, "--log", str(log))
    assert done.code == 0, done.both
    found = rows(done)
    steps = phases(found)
    assert (
        steps.index(("park", "one")) < steps.index(("merge", "two")) < steps.index(("merge", "one"))
    )
    assert (False, "park", "one") in found and (True, "merge", "one") not in found
    assert "Parked: the check `python3 -c 'import lib'` failed on the merged result" in done.out
    assert "Tests passed first" in done.out  # the second try ran the check again, and it passed
    assert "import newmod" in repo.blob("main", "lib.py") and "VALUE" in repo.blob(
        "main", "newmod.py"
    )
    assert repo.branches() == ["main"]


def test_a_parked_fill_whose_check_still_fails_is_refused_and_nothing_bad_reaches_the_main_line(
    repo, tmp_path
):
    plan, log = parking_plan(repo, tmp_path, "python3 -c 'import lib; import neverthere'")
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", plan, "--log", str(log))
    assert done.code == 1
    steps = phases(rows(done))
    assert steps.index(("park", "one")) < steps.index(("merge", "two"))
    assert (True, "merge", "one") in rows(done)  # the last row says why, for whoever settles it
    assert "run the check there, and merge again" in done.out
    assert "import newmod" not in repo.blob("main", "lib.py")
    assert repo.git("rev-parse", "main") != head and "one" in repo.branches()


def test_a_word_in_a_changelog_does_not_send_a_fill_back(repo, tmp_path):
    """`scale` is in the prose of a document, not in code that calls it, so nothing is re-run."""
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "notes.py": py_stub("notes", "maths.notes"),
    }
    scale = writes({"scale.py": "def scale(n, k):\n    return n * k\n"})
    prose = waits_for(repo, "maths", "scale.py", "scale(n, k)") + (
        "echo 'Call scale with a factor.' >> CHANGES.md\n"
        + writes({"notes.py": "def notes(n):\n    return n\n"})
    )
    fills = [fill("fill-notes", prose, ["maths.notes"]), fill("fill-scale", scale, ["maths.scale"])]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="maths", declare=writes(stubs)))
    assert done.code == 0, done.both
    assert "replan" not in {phase for phase, _ in phases(rows(done))}
    assert "Call scale with a factor." in repo.blob("main", "CHANGES.md")


def test_a_stopped_plan_names_the_step_and_how_to_resume_and_a_rerun_skips_merged_fills(
    repo, tmp_path
):
    once = tmp_path / "failed-once"
    slow = (
        waits_for(repo, "plan", "fast.txt", "fast")
        + f"if [ ! -e {once} ]; then touch {once}; echo 'model API limit' >&2; exit 3; fi\n"
        + "echo slow > slow.txt\n"
    )
    fills = [fill("slow", slow), fill("fast", "echo fast > fast.txt\n")]
    path = write_plan(tmp_path, fills, name="plan", declare="echo plan > plan.txt\n")
    first = repo.quilt("plan", path)
    assert first.code == 1 and (True, "fill", "slow") in rows(first)
    assert "Stopped at the fill step for 'slow'." in first.out
    assert f"run `git quilt plan {path}` again" in first.out
    assert "Fills already merged into 'plan' (fast) are not run again" in first.out
    assert "main" in repo.branches() and "fast" not in repo.branches()

    second = repo.quilt("plan", path)
    assert second.code == 0, second.both
    steps = phases(rows(second))
    assert ("resume", "plan") in steps and "fast already merged into 'plan'" in second.out
    assert ("fill", "fast") not in steps and ("declare", "plan") not in steps
    assert ("fill", "slow") in steps and ("merge", "plan") in steps
    assert [repo.blob("main", n) for n in ("plan.txt", "fast.txt", "slow.txt")] == [
        "plan\n",
        "fast\n",
        "slow\n",
    ]


def test_a_rerun_with_every_fill_already_merged_only_merges_the_plans_branch(repo, tmp_path):
    fills = [fill("one", "echo one > one.txt\n")]
    path = write_plan(tmp_path, fills, name="plan", declare="echo plan > plan.txt\n")
    assert repo.quilt("plan", path, "--keep").code == 0
    again = repo.quilt("plan", path)
    assert again.code == 0, again.both
    assert ("fill", "one") not in phases(rows(again)) and ("merge", "plan") in phases(rows(again))
    assert repo.blob("main", "one.txt") == "one\n"


def logged(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_a_fill_that_never_merged_is_named_with_why_in_the_table_the_log_and_the_exit(
    repo, tmp_path
):
    log = tmp_path / "steps.jsonl"
    done = repo.quilt("plan", search_plan(tmp_path, {"rank": "exit 3\n"}), "--log", str(log))
    assert done.code == 1
    left = [s for s in logged(log) if s["phase"] == "unmerged"]
    assert left and all(s["ok"] is False for s in left)
    # What the plan calls unmerged is exactly the fills whose branches are still there.
    assert sorted(s["who"] for s in left) == sorted(
        b for b in repo.branches() if b.startswith("search-")
    )
    assert "search-rank" in {s["who"] for s in left}
    rank = next(s for s in left if s["who"] == "search-rank")
    assert "its command failed" in rank["said"] and "branch 'search-rank'" in rank["said"]
    assert (True, "unmerged", "search-rank") in rows(done, unmerged=True)
    assert "NOT MERGED, so the plan is not done:" in done.out and "search-rank" in done.out
    assert "Every step succeeded." not in done.out


def test_a_fill_sent_back_whose_rerun_fails_is_not_hidden_by_the_others_merging(repo, tmp_path):
    """The plan changes a signature after `double` merged, `double` is sent back, and its command
    fails the second time: the plan must say `double` is not merged and exit non-zero."""
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "double.py": py_stub("double", "maths.double"),
    }
    double = (
        '[ -z "$QUILT_NOTE" ] || { echo "cannot run twice" >&2; exit 4; }\n'
        "printf 'def double(n):\\n    return scale(n)\\n' > double.py\n"
    )
    scale = waits_for(repo, "maths", "double.py", "scale(n)") + writes(
        {"scale.py": "def scale(n, k):\n    return n * k\n"}
    )
    fills = [
        fill("fill-double", double, ["maths.double"]),
        fill("fill-scale", scale, ["maths.scale"]),
    ]
    log = tmp_path / "steps.jsonl"
    path = write_plan(tmp_path, fills, name="maths", declare=writes(stubs))
    done = repo.quilt("plan", path, "--log", str(log))
    assert done.code == 1, done.both
    assert (True, "replan", "fill-double") in rows(done)
    left = [s for s in logged(log) if s["phase"] == "unmerged"]
    assert [s["who"] for s in left] == ["fill-double"]  # fill-scale merged, so it is not named
    assert "sent back to run again" in left[0]["said"] or "cannot run twice" in left[0]["said"]
    assert "NOT MERGED, so the plan is not done: 1 fill (fill-double)." in done.out
    assert ("merge", "maths") not in phases(rows(done))
    assert "double.py" not in repo.git("ls-tree", "-r", "--name-only", "main")


def test_a_plan_that_stops_before_any_fill_names_each_fill_as_not_started(repo, tmp_path):
    log = tmp_path / "steps.jsonl"
    plan = write_plan(tmp_path, [fill("f", "true\n")], declare="exit 5\n")
    done = repo.quilt("plan", plan, "--log", str(log))
    assert done.code == 1
    (left,) = [s for s in logged(log) if s["phase"] == "unmerged"]
    assert left["who"] == "f" and "never started" in left["output"]
    assert "the plan stopped at the declare step" in left["output"]


def test_a_fill_that_only_declares_a_name_another_fills_signature_shares_is_not_sent_back(
    repo, tmp_path
):
    """`scale` changes in one file; another fill changes a different `scale` of its own.

    The second mentions the name only where it writes its own declaration, so the signature the
    first changed is not one it calls, and running it again would be for nothing.
    """
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "other.py": py_stub("scale", "maths.other"),
    }
    scale = waits_for(repo, "maths", "other.py", "unit") + writes(
        {"scale.py": "def scale(n, k):\n    return n * k\n"}
    )
    other = writes({"other.py": "def scale(n, unit):\n    return (n, unit)\n"})
    fills = [fill("fill-other", other, ["maths.other"]), fill("fill-scale", scale, ["maths.scale"])]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="maths", declare=writes(stubs)))
    assert done.code == 0, done.both
    assert "replan" not in {phase for phase, _ in phases(rows(done))}
    assert repo.blob("main", "other.py") == "def scale(n, unit):\n    return (n, unit)\n"


def test_a_fill_that_calls_the_changed_signature_is_still_sent_back_when_it_declares_another_name(
    repo, tmp_path
):
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "area.py": py_stub("area", "maths.area"),
    }
    scale = waits_for(repo, "maths", "area.py", "scale(n)") + writes(
        {"scale.py": "def scale(n, k):\n    return n * k\n"}
    )
    area = (
        "call='scale(n)'; [ -z \"$QUILT_NOTE\" ] || call='scale(n, 2)'\n"
        "printf 'def area(n, unit):\\n    return %s\\n' \"$call\" > area.py\n"
    )
    fills = [fill("fill-area", area, ["maths.area"]), fill("fill-scale", scale, ["maths.scale"])]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="maths", declare=writes(stubs)))
    assert done.code == 0, done.both
    assert phases(rows(done)).count(("replan", "fill-area")) == 1
    assert "scale(n, 2)" in repo.blob("main", "area.py")
