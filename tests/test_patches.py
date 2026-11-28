"""Patches: stand-ins found by a `quilt:patch` marker, wherever the marker goes."""

import json
import subprocess

import pytest

from quilt import locks, merge, patches, plan, status, view
from quilt.git import GitError

P = "quilt" + ":patch"  # spelt in two parts so that this file carries no marker itself

PY_DOC = (
    f'def build(n):\n    """Build it.\n\n    {P} index.build\n    """\n'
    "    raise NotImplementedError\n"
)
PY_BODY = f"def query(q):\n    # {P} index.query for fill-q\n    raise NotImplementedError\n"
JS = f"function lookup(k) {{\n  // {P} index.lookup\n  throw new Error('todo');\n}}\n"
RS = f"/// Count them.\n/// {P} index.count\nfn count(n: u32) -> u32 {{\n    todo!()\n}}\n"
TXT = f"notes\n{P} index.notes for fill-n generated\n"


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
    (tmp_path / "keep.py").write_text("def keep():\n    return 1\n")
    git("add", "-A")
    git("commit", "-qm", "first")
    return str(tmp_path), git


WRITE = (
    "import json, os, sys\n"
    "for p, t in json.loads(sys.argv[1]).items():\n"
    "    os.makedirs(os.path.dirname(p) or '.', exist_ok=True)\n"
    "    os.remove(p) if t is None else open(p, 'w').write(t)\n"
)


def put(path, name, files, start=None):
    argv = ["python3", "-c", WRITE, json.dumps(files)]
    assert view.run(path, name, argv, start=start) == 0


def test_a_marker_is_found_in_a_doc_comment_a_body_comment_and_other_languages(repo):
    path, git = repo
    put(path, "plan", {"a.py": PY_DOC, "b.py": PY_BODY, "c.js": JS, "d.rs": RS, "e.txt": TXT})
    found = {m.id: m for m in patches.find(path, "plan")}
    assert set(found) == {
        "index.build",
        "index.query",
        "index.lookup",
        "index.count",
        "index.notes",
    }
    assert found["index.query"].branch == "fill-q" and found["index.build"].branch is None
    assert found["index.notes"].branch == "fill-n" and found["index.notes"].generated
    assert not found["index.query"].generated
    where = {i: patches.where(path, "plan", m) for i, m in found.items()}
    assert where["index.build"] == "a.py::build"
    assert where["index.query"] == "b.py::query"
    assert where["index.lookup"] == "c.js::lookup"
    assert where["index.count"] == "d.rs::count"  # a doc comment above the function
    assert where["index.notes"] == "e.txt:2"  # no grammar: the file and line
    assert patches.find(path, "main") == []


def test_a_marker_in_code_quoted_in_backticks_or_in_a_generated_file_is_ignored(repo):
    path, git = repo
    put(
        path,
        "plan",
        {
            "doc.md": f"Write `{P} ID` in the stand-in.\n",
            "gen.py": f"# {P} gen.one\n",
            ".gitattributes": "gen.py linguist-generated\n",
        },
    )
    assert patches.find(path, "plan") == []


def test_a_renamed_and_moved_patch_is_still_tracked_and_blocks_the_plan(repo):
    path, git = repo
    put(
        path,
        "plan",
        {"a.py": f"def c(n):\n    # {P} p.c for fill-c\n    raise NotImplementedError\n"},
    )
    put(
        path,
        "fill-c",
        {
            "a.py": None,
            "sub/b.py": f"def moved(n):\n    # {P} p.c for fill-c\n    raise NotImplementedError\n",
        },
        start="plan",
    )
    shown = status.render(status.status(path))
    assert "patch   p.c  sub/b.py::moved, for fill-c" in shown
    as_data = status.status(path).as_dict()
    assert as_data["tasks"][0]["patches"] == [
        {"id": "p.c", "where": "sub/b.py::moved", "assigned": "fill-c", "generated": False}
    ]
    with pytest.raises(GitError, match=r"'fill-c' was to fill the patch p.c \(sub/b.py::moved\)"):
        merge.merge(path, "fill-c")
    with pytest.raises(GitError, match=r"'plan' still has patches that are not filled: p.c"):
        merge.merge(path, "plan")
    put(path, "fill-c", {"sub/b.py": "def moved(n):\n    return n\n"})
    assert "Merged 'fill-c' into plan" in merge.merge(path, "fill-c")
    assert "Merged 'plan' into main" in merge.merge(path, "plan")
    assert "return n" in git("show", "main:sub/b.py")


def test_a_patch_the_plan_file_assigns_is_followed_and_released_with_unlock(repo):
    path, git = repo
    put(path, "plan", {"a.py": PY_DOC})
    locks.take(path, "fill-b", [patches.PATCH + "index.build"])
    put(path, "fill-b", {"a.py": PY_DOC.replace("raise", "pass  #")}, start="plan")
    with pytest.raises(GitError, match="was to fill the patch index.build"):
        merge.merge(path, "fill-b")
    put(path, "fill-b", {"a.py": "def build(n):\n    return n\n"})
    assert "Merged 'fill-b' into plan" in merge.merge(path, "fill-b")
    assert locks.held(path) == {}


def test_a_branch_that_removes_the_marker_of_another_is_refused(repo):
    path, git = repo
    both = (
        f"def a():\n    # {P} p.a for fill-a\n    pass\n\n"
        f"def b():\n    # {P} p.b for fill-b\n    pass\n"
    )
    put(path, "plan", {"m.py": both})
    put(
        path, "fill-b", {"m.py": "def a():\n    return 0\n\ndef b():\n    return 1\n"}, start="plan"
    )
    with pytest.raises(GitError) as refused:
        merge.merge(path, "fill-b")
    assert "removed the patch p.a" in str(refused.value) and "belongs to 'fill-a'" in str(
        refused.value
    )
    assert "git quilt unlock --for fill-a" in str(refused.value)
    # Taking out only its own marker is a fill.
    put(
        path,
        "fill-b",
        {"m.py": both.replace(f"    # {P} p.b for fill-b\n    pass", "    return 1")},
    )
    assert "Merged 'fill-b' into plan" in merge.merge(path, "fill-b")


def test_a_patch_released_by_unlock_may_be_removed_by_any_branch(repo):
    path, git = repo
    put(path, "plan", {"a.py": PY_DOC})
    locks.take(path, "fill-a", [patches.PATCH + "index.build"])
    put(path, "other", {"a.py": "def build(n):\n    return n\n"}, start="plan")
    with pytest.raises(GitError, match="belongs to 'fill-a'"):
        merge.merge(path, "other")
    locks.release(path, "fill-a")
    assert "Merged 'other' into plan" in merge.merge(path, "other")


def test_the_main_line_never_carries_a_patch(repo):
    path, git = repo
    put(path, "loose", {"a.py": PY_DOC})
    with pytest.raises(GitError, match=r"still has patches that are not filled: index.build"):
        merge.merge(path, "loose")
    assert patches.find(path, "main") == []


def test_a_plan_file_lists_patches_and_checks_they_are_marked(repo, tmp_path_factory):
    path, git = repo
    work = tmp_path_factory.mktemp("plan")
    declare = "printf 'def c(n):\\n    # " + P + " p.c\\n    raise NotImplementedError\\n' > c.py"
    fill = "printf 'def c(n):\\n    return n\\n' > c.py"
    text = f'name = "pl"\ndeclare = "{declare}"\n\n[[fill]]\nbranch = "fill-c"\nrun = "{fill}"\n'
    (work / "ok.toml").write_text(text + 'patches = ["p.c"]\n')
    (work / "bad.toml").write_text(text + 'patches = ["p.c", "p.missing"]\n')
    log = plan.run(path, str(work / "bad.toml"))
    assert [(s["phase"], s["ok"]) for s in log.steps] == [("declare", True), ("patches", False)]
    assert "p.missing" in log.steps[-1]["said"] and f"`{P} ID`" in log.steps[-1]["said"]
    log = plan.run(path, str(work / "ok.toml"))
    assert all(s["ok"] for s in log.steps), plan.render(log)
    assert [s["phase"] for s in log.steps] == [
        "declare",
        "patches",
        "reserve",
        "fill",
        "merge",
        "merge",
    ]
    assert "return n" in git("show", "main:c.py") and locks.held(path) == {}


def test_a_patch_id_that_is_not_an_id_is_refused_by_the_plan(tmp_path):
    (tmp_path / "p.toml").write_text('[[fill]]\nbranch = "f"\nrun = "true"\npatches = ["a b"]\n')
    with pytest.raises(GitError, match="not a patch ID"):
        plan.load(str(tmp_path / "p.toml"))


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("plans/declare-search.sh", True),
        ("docs/plans/anything.md", True),
        ("tools/declare.sh", True),
        ("search.plan.toml", True),
        ("src/search.py", False),
        ("plan.py", False),
        ("src/declaration.py", False),
    ],
)
def test_the_files_a_plan_writes_its_markers_in_are_not_searched(path, expected):
    assert patches.is_plan_file(path) is expected
