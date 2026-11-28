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


def rows(done):
    """The table `plan` prints: (marked failed, phase, branch) for each step."""
    found = re.findall(r"^(x| ) +[\d.]+s +[\d.]+s  (\w+) +(\S+)$", done.out, re.M)
    return [(mark == "x", phase, who) for mark, phase, who in found]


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
        ("reserve", f"search-{n}") for n in ("index", "query", "rank")
    }
    assert {s for s in steps[5:8]} == {("fill", f"search-{n}") for n in ("index", "query", "rank")}
    assert steps[8:] == [  # fills merge into the plan in the order the file lists them
        ("merge", "search-index"),
        ("merge", "search-query"),
        ("merge", "search-rank"),
        ("merge", "search"),
    ]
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
    assert "1 step(s) did not succeed. Each says what to do. Fix, then run it again." in done.out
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
    assert not [p for p in phases(rows(done)) if p[0] == "merge"]
    assert repo.git("rev-parse", "main") == head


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


def test_a_fill_that_changes_a_signature_sends_the_fills_that_use_it_back_with_a_note(
    repo, tmp_path
):
    stubs = {
        "scale.py": py_stub("scale", "maths.scale"),
        "double.py": py_stub("double", "maths.double"),
    }
    scale = writes({"scale.py": "def scale(n, k):\n    return n * k\n"})
    double = f"""
        echo "$QUILT_NOTE" > {tmp_path}/note-in-env.txt
        echo "$1" > {tmp_path}/note-in-text.txt
        call='scale(n)'
        if [ -n "$QUILT_NOTE" ]; then call='scale(n, 2)'; fi
        printf 'def double(n):\\n    return %s\\n' "$call" > double.py
    """
    fills = [
        fill("fill-double", double, ["maths.double"], args="'{note}'"),
        fill("fill-scale", scale, ["maths.scale"]),
    ]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="maths", declare=writes(stubs)))
    assert done.code == 0, done.both
    steps = [s for s in phases(rows(done)) if s[0] in ("merge", "replan")]
    assert steps == [
        ("merge", "fill-scale"),  # the change to the plan goes first
        ("replan", "fill-double"),  # and the fill that used the old signature is sent back
        ("merge", "fill-double"),
        ("merge", "maths"),
    ]
    assert repo.blob("main", "double.py") == "def double(n):\n    return scale(n, 2)\n"
    assert repo.blob("main", "scale.py") == "def scale(n, k):\n    return n * k\n"
    note = (tmp_path / "note-in-env.txt").read_text().strip()
    assert "scale" in note and "signature" in note
    assert (tmp_path / "note-in-text.txt").read_text().strip() == note  # {note} is QUILT_NOTE
    assert repo.branches() == ["main"]


def test_a_fill_sent_back_three_times_stops_the_plan_and_says_to_settle_the_signatures(
    repo, tmp_path
):
    """Four fills: b and c change a signature only when sent back, and d uses all three."""

    def source(n, params, uses):
        return f"def calc_{n}({params}):\n    return {uses}\n"

    def choose(test, then, otherwise):
        return f"{test}\n{writes(then)}else\n{writes(otherwise)}fi\n"

    stubs = {f"calc_{n}.py": py_stub(f"calc_{n}", f"calc.{n}") for n in "abcd"}
    first = {"calc_a.py": source("a", "n, k", "n * k")}
    note = 'if [ -n "$QUILT_NOTE" ]; then'
    b = choose(
        note,
        {"calc_b.py": source("b", "n, k", "calc_a(n, k)")},
        {"calc_b.py": source("b", "n", "calc_a(n)")},
    )
    c_new = {"calc_c.py": source("c", "n, k", "calc_a(n, k)")}
    c_sent = {"calc_c.py": source("c", "n", "calc_a(n, 1) + calc_b(n, 1)")}
    c_first = {"calc_c.py": source("c", "n", "calc_a(n)")}
    c = (  # sent back once it uses calc_a, and again once it uses calc_b
        f'case "$QUILT_NOTE" in\n*calc_b*)\n{writes(c_new)};;\n'
        f'"")\n{writes(c_first)};;\n*)\n{writes(c_sent)};;\nesac\n'
    )
    every = "calc_a(n, 1) + calc_b(n, 1) + calc_c(n, 1)"
    d = choose(
        note, {"calc_d.py": source("d", "n", every)}, {"calc_d.py": source("d", "n", "calc_a(n)")}
    )
    bodies = (writes(first), b, c, d)
    fills = [fill(f"fill-{n}", t, [f"calc.{n}"]) for n, t in zip("abcd", bodies, strict=True)]
    head = repo.git("rev-parse", "main")
    done = repo.quilt("plan", write_plan(tmp_path, fills, name="calc", declare=writes(stubs)))
    assert done.code == 1, done.both
    found = rows(done)
    assert (True, "merge", "fill-d") in found and ("merge", "calc") not in phases(found)
    assert [who for _, phase, who in found if phase == "replan"].count("fill-d") == 3
    assert "was updated 3 times and the plan was still changing under it" in done.out
    assert "Settle the signatures by hand" in done.out
    assert repo.git("rev-parse", "main") == head


def test_a_plan_with_no_branch_name_merges_unrelated_fills_into_the_main_line(repo, tmp_path):
    fills = [
        fill("fill-x", "sed -i 's/x + 1/x + 100/' lib.py\n"),
        fill("fill-y", "echo '- y' >> CHANGES.md\n"),
    ]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name=None))
    assert done.code == 0, done.both
    assert phases(rows(done))[-2:] == [("merge", "fill-x"), ("merge", "fill-y")]
    assert "x + 100" in repo.blob("main", "lib.py") and "- y" in repo.blob("main", "CHANGES.md")


def test_the_plans_check_runs_when_a_fill_changes_a_signature(repo, tmp_path):
    mark = tmp_path / "plan-check-ran"
    fills = [fill("fill-x", "sed -i 's/def alpha(x)/def alpha(x, y)/' lib.py\n")]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name=None, check=f"touch {mark}"))
    assert done.code == 0 and mark.exists()
    assert "Tests passed first" in done.out and "it changes alpha()" in done.out


def test_a_plan_whose_check_fails_merges_nothing(repo, tmp_path):
    head = repo.git("rev-parse", "main")
    fills = [fill("fill-x", "sed -i 's/def alpha(x)/def alpha(x, y)/' lib.py\n")]
    done = repo.quilt("plan", write_plan(tmp_path, fills, name=None, check="exit 1"))
    assert done.code == 1 and "run the check there, and merge again" in done.out
    assert repo.git("rev-parse", "main") == head and "fill-x" in repo.branches()
