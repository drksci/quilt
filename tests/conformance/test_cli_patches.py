"""Patches: stand-ins found by a `quilt:patch` marker, wherever the marker moves."""

import re

# Spelt in two parts so that this suite carries no marker itself.
PATCH = "quilt" + ":patch"

PY_DOC = (
    f'def build(n):\n    """Build it.\n\n    {PATCH} index.build\n    """\n'
    "    raise NotImplementedError\n"
)
PY_BODY = f"def query(q):\n    # {PATCH} index.query for fill-q\n    raise NotImplementedError\n"
JS = f"function lookup(k) {{\n  // {PATCH} index.lookup\n  throw new Error('todo');\n}}\n"
RS = f"/// Count them.\n/// {PATCH} index.count\nfn count(n: u32) -> u32 {{\n    todo!()\n}}\n"
TXT = f"notes\n{PATCH} index.notes for fill-n generated\n"
STUB = f"def build(n):\n    # {PATCH} p.build for fill-b\n    raise NotImplementedError\n"
FILLED = "def build(n):\n    return n\n"


def patch_lines(repo):
    return [line.strip() for line in repo.quilt("status").out.splitlines() if " patch " in line]


def test_a_marker_is_found_in_every_language_and_says_where_it_is_and_who_it_is_for(repo):
    files = {"a.py": PY_DOC, "b.py": PY_BODY, "c.js": JS, "d.rs": RS, "e.txt": TXT}
    repo.put("plan", files)
    shown = " ".join(patch_lines(repo))
    shown = re.sub(r"\s+", " ", shown)
    assert "patch index.build a.py::build" in shown
    assert "patch index.query b.py::query, for fill-q" in shown
    assert "patch index.lookup c.js::lookup" in shown
    assert "patch index.count d.rs::count" in shown  # the doc comment above a Rust function
    assert "patch index.notes e.txt:2, for fill-n, generated" in shown  # no grammar: file and line


def test_status_json_lists_each_patch_with_its_place_owner_and_origin(repo):
    repo.put("plan", {"a.py": PY_DOC, "b.py": PY_BODY, "e.txt": TXT})
    found = {p["id"]: p for p in repo.task("plan")["patches"]}
    assert found["index.build"] == {
        "id": "index.build",
        "where": "a.py::build",
        "assigned": None,
        "generated": False,
    }
    assert found["index.query"]["assigned"] == "fill-q"
    assert found["index.notes"]["generated"] is True and found["index.notes"]["where"] == "e.txt:2"


def test_a_marker_in_prose_in_backticks_or_in_a_generated_file_is_not_a_patch(repo):
    repo.put(
        "plan",
        {
            "doc.md": f"Write `{PATCH} ID` in the stand-in.\n",
            "sentence.txt": f"a {PATCH} marker for the reader to know\n",
            "gen.py": f"# {PATCH} gen.one\n",
            ".gitattributes": "gen.py linguist-generated\n",
        },
    )
    assert repo.task("plan")["patches"] == []
    assert repo.quilt("merge", "plan").code == 0  # nothing open, so the main line may take it


def test_a_patch_exists_only_while_a_branch_has_the_marker(repo):
    assert repo.json("status", "--json")["tasks"] == []
    repo.put("plan", {"a.py": PY_DOC})
    assert [p["id"] for p in repo.task("plan")["patches"]] == ["index.build"]
    repo.put("plan", {"a.py": FILLED})
    assert repo.task("plan")["patches"] == []


def test_a_branch_cannot_merge_while_its_own_patch_is_open_and_then_can(repo):
    repo.put("plan", {"a.py": STUB})
    repo.edit("fill-b", "echo x > other.txt", "--from", "plan")
    done = repo.quilt("merge", "fill-b")
    assert done.code == 1 and done.out == ""
    assert "'fill-b' was to fill the patch p.build (a.py::build)" in done.err
    assert "its marker is still there" in done.err
    assert f"delete the `{PATCH} ...` line" in done.err
    assert "`git quilt unlock --for fill-b`" in done.err
    repo.put("fill-b", {"a.py": FILLED})
    done = repo.quilt("merge", "fill-b")
    assert done.code == 0 and "Merged 'fill-b' into plan" in done.out


def test_the_main_line_never_carries_a_patch_even_one_nobody_is_assigned(repo):
    repo.put("loose", {"a.py": PY_DOC})
    head = repo.git("rev-parse", "main")
    done = repo.quilt("merge", "loose")
    assert done.code == 1
    assert "'loose' still has patches that are not filled: index.build (a.py::build)" in done.err
    assert "The main line never carries an open patch" in done.err
    assert repo.git("rev-parse", "main") == head
    repo.put("loose", {"a.py": FILLED})
    assert repo.quilt("merge", "loose").code == 0
    assert repo.git("grep", "-c", PATCH, "main", check=False) == ""


def test_a_plan_branch_merges_into_the_main_line_once_every_fill_is_in(repo):
    repo.put("plan", {"a.py": STUB})
    repo.put("fill-b", {"a.py": FILLED}, "--from", "plan")
    refused = repo.quilt("merge", "plan")
    assert refused.code == 1 and "still has" in refused.err
    assert repo.quilt("merge", "fill-b").code == 0
    done = repo.quilt("merge", "plan")
    assert done.code == 0 and "Merged 'plan' into main" in done.out
    assert repo.blob("main", "a.py") == FILLED and repo.lock_refs() == []


def test_a_renamed_and_moved_patch_is_still_tracked_and_still_blocks_its_plan(repo):
    repo.put("plan", {"a.py": STUB})
    moved = f"def moved(n):\n    # {PATCH} p.build for fill-b\n    raise NotImplementedError\n"
    repo.put("fill-b", {"a.py": None, "sub/b.py": moved}, "--from", "plan")
    assert "p.build sub/b.py::moved, for fill-b" in re.sub(r"\s+", " ", " ".join(patch_lines(repo)))
    assert repo.task("fill-b")["patches"][0]["where"] == "sub/b.py::moved"
    done = repo.quilt("merge", "fill-b")
    assert done.code == 1 and "was to fill the patch p.build (sub/b.py::moved)" in done.err
    repo.put("fill-b", {"sub/b.py": "def moved(n):\n    return n\n"})
    assert repo.quilt("merge", "fill-b").code == 0
    assert repo.quilt("merge", "plan").code == 0
    assert "return n" in repo.blob("main", "sub/b.py") and "a.py" not in repo.tracked("main")


def test_a_patch_may_be_given_a_new_signature_by_any_branch(repo):
    repo.put("plan", {"a.py": STUB})
    resigned = STUB.replace("def build(n)", "def build(n, extra)")
    repo.put("other", {"a.py": resigned}, "--from", "plan")
    assert repo.task("other")["patches"][0]["id"] == "p.build"


def test_a_branch_that_removes_the_marker_of_another_is_refused_and_told_how_to_release_it(repo):
    both = (
        f"def a():\n    # {PATCH} p.a for fill-a\n    pass\n\n"
        f"def b():\n    # {PATCH} p.b for fill-b\n    pass\n"
    )
    repo.put("plan", {"m.py": both})
    repo.put(
        "fill-b", {"m.py": "def a():\n    return 0\n\ndef b():\n    return 1\n"}, "--from", "plan"
    )
    done = repo.quilt("merge", "fill-b")
    assert done.code == 1
    assert "'fill-b' removed the patch p.a" in done.err and "belongs to 'fill-a'" in done.err
    assert f"Put its `{PATCH} p.a` line back" in done.err
    assert "`git quilt unlock --for fill-a`" in done.err
    own_only = both.replace(f"    # {PATCH} p.b for fill-b\n    pass", "    return 1")
    repo.put("fill-b", {"m.py": own_only})  # taking out only its own marker is a fill
    assert "Merged 'fill-b' into plan" in repo.quilt("merge", "fill-b").out


def test_a_patch_in_two_places_is_open_until_both_markers_are_gone(repo):
    twice = f"def one():\n    # {PATCH} p.two for fill-t\n    pass\n"
    other = f"def two():\n    # {PATCH} p.two for fill-t\n    pass\n"
    repo.put("plan", {"one.py": twice, "two.py": other})
    repo.put("fill-t", {"one.py": "def one():\n    return 1\n"}, "--from", "plan")
    assert "was to fill the patch p.two" in repo.quilt("merge", "fill-t").err
    repo.put("fill-t", {"two.py": "def two():\n    return 2\n"})
    assert repo.quilt("merge", "fill-t").code == 0


def test_a_patch_marked_in_a_python_doc_comment_is_filled_with_no_signature_change(repo):
    repo.put("plan", {"g.py": PY_DOC})
    repo.put("fill", {"g.py": FILLED}, "--from", "plan")
    assert repo.task("fill")["edges"] == []


def test_a_patch_marked_in_a_python_body_comment_is_filled_with_no_signature_change(repo):
    # The comment that stands before a Python function's first statement is read by the grammar
    # as part of the text before the body. Deleting it is a change of body, not of signature.
    repo.put("plan", {"g.py": STUB})
    repo.put("fill-b", {"g.py": FILLED}, "--from", "plan")
    assert repo.task("fill-b")["edges"] == []


# Every place a marker may stand: the file, the stand-in and the filled text.
POSITIONS = {
    "python body comment": (
        "g.py",
        f"def build(n):\n    # {PATCH} p.build\n    raise NotImplementedError\n",
        "def build(n):\n    return n\n",
    ),
    "python doc comment inside": (
        "g.py",
        f'def build(n):\n    """Build.\n\n    {PATCH} p.build\n    """\n'
        "    raise NotImplementedError\n",
        'def build(n):\n    """Build."""\n    return n\n',
    ),
    "python comment above": (
        "g.py",
        f"{PATCH.join(['# ', ' p.build'])}\ndef build(n):\n    raise NotImplementedError\n",
        "def build(n):\n    return n\n",
    ),
    "ruby body comment": (
        "g.rb",
        f"def build(n)\n  # {PATCH} p.build\n  raise 'todo'\nend\n",
        "def build(n)\n  n\nend\n",
    ),
    "lua body comment": (
        "g.lua",
        f"function build(n)\n  -- {PATCH} p.build\n  error('todo')\nend\n",
        "function build(n)\n  return n\nend\n",
    ),
    "javascript body comment": (
        "g.js",
        f"function build(n) {{\n  // {PATCH} p.build\n  throw new Error('todo');\n}}\n",
        "function build(n) {\n  return n;\n}\n",
    ),
    "rust doc comment above": (
        "g.rs",
        f"/// Build it.\n/// {PATCH} p.build\nfn build(n: u32) -> u32 {{\n    todo!()\n}}\n",
        "/// Build it.\nfn build(n: u32) -> u32 {\n    n\n}\n",
    ),
}


def _stand_in_on_main(repo, name, text):
    # A marker is committed to the main line with plain Git, since quilt would refuse to merge it.
    repo.write(name, text)
    repo.commit("a stand-in")


def test_filling_a_body_and_deleting_its_marker_merges_with_no_check_in_every_position(repo):
    for label, (name, stub, filled) in POSITIONS.items():
        _stand_in_on_main(repo, name, stub)
        repo.put("fill", {name: filled})
        assert repo.task("fill")["edges"] == [], label
        done = repo.quilt("merge", "fill", "--check", "false")
        assert done.code == 0, label + done.both
        assert "No tests needed: no signature changed." in done.out, label
        repo.write(name, "")  # the next position starts clean
        repo.commit("clear")
        repo.git("rm", "-q", "--cached", name)
        repo.git("commit", "-qm", "drop")


def test_a_real_signature_change_in_a_filled_stand_in_still_runs_the_check(repo, tmp_path):
    for label, (name, stub, filled) in POSITIONS.items():
        _stand_in_on_main(repo, name, stub)
        resigned = filled.replace("build(n", "build(n, extra", 1).replace(
            "build(n: u32", "build(n: u32, extra: u32", 1
        )
        assert resigned != filled, label
        repo.put("fill", {name: resigned})
        done = repo.quilt("merge", "fill", "--check", "true")
        assert done.code == 0, label + done.both
        assert "Tests passed first (`true`): it changes build()." in done.out, label
        assert "layout" not in done.out, label  # a real change is not blamed on layout
        repo.git("rm", "-q", name)
        repo.git("commit", "-qm", "drop")


def test_the_layout_sentence_is_shown_only_when_the_signature_changed_in_whitespace_alone(repo):
    repo.change("spaced", "lib.py", "def alpha(x):", "def alpha( x ):")
    done = repo.quilt("merge", "spaced", "--check", "true")
    assert "Tests passed first (`true`): it changes alpha()." in done.out
    assert "Only the layout of a signature changed" in done.out
    repo.change("real", "lib.py", "def beta(x):", "def beta(x, y=1):", base="main")
    done = repo.quilt("merge", "real", "--check", "true")
    assert "Tests passed first (`true`): it changes beta()." in done.out
    assert "layout" not in done.out


def test_a_patch_can_be_a_class_a_page_a_config_block_or_a_sql_file(repo):
    files = {
        "cache.py": f'class Cache:\n    """A cache.\n\n    {PATCH} kinds.cls for a-1\n    """\n\n'
        "    def get(self, key):\n        raise NotImplementedError\n",
        "guide.md": f"<!-- {PATCH} kinds.page for a-2 -->\n# Caching\n\nTo be written.\n",
        "config.yaml": f"# {PATCH} kinds.conf for a-3\ncache:\n  max_items: 0\n",
        "001.sql": f"-- {PATCH} kinds.table for a-4\nCREATE TABLE c (k TEXT);\n",
    }
    repo.put("plan", files)
    shown = re.sub(r"\s+", " ", " ".join(patch_lines(repo)))
    assert "patch kinds.cls cache.py::Cache, for a-1" in shown
    assert "patch kinds.page guide.md:1, for a-2" in shown
    assert "patch kinds.conf config.yaml:1, for a-3" in shown
    assert "patch kinds.table 001.sql:1, for a-4" in shown


def test_removing_another_branchs_marker_is_warned_about_when_the_run_ends(repo):
    both = (
        f"def a():\n    # {PATCH} p.a for fill-a\n    pass\n\n"
        f"def b():\n    # {PATCH} p.b for fill-b\n    pass\n"
    )
    repo.put("plan", {"m.py": both})
    done = repo.sh(
        "fill-b",
        "printf 'def a():\\n    return 0\\n\\ndef b():\\n    return 1\\n' > m.py",
        "--from",
        "plan",
    )
    assert done.code == 0
    assert "'fill-b' removed the patch p.a" in done.err and "belongs to 'fill-a'" in done.err
    assert f"Put its `{PATCH} p.a` line back" in done.err
    own_only = both.replace(f"    # {PATCH} p.b for fill-b\n    pass", "    return 1")
    quiet = repo.sh("fill-b", f"printf '{own_only}' > m.py")
    assert "removed the patch" not in quiet.err
