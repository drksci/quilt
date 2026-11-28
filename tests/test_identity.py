import subprocess
import textwrap

import pytest

from quilt import identity, units
from quilt.identity import affected, match, units_at


class Repo:
    def __init__(self, path):
        self.path = str(path)
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        done = subprocess.run(
            ["git", "-C", self.path, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, files, remove=()):
        for name, text in files.items():
            target = pathlib_path(self.path, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(textwrap.dedent(text).lstrip("\n") if isinstance(text, str) else "")
        for name in remove:
            pathlib_path(self.path, name).unlink()
        self.git("add", "-A")
        self.git("commit", "-qm", "c", "--allow-empty")
        return self.git("rev-parse", "HEAD")


def pathlib_path(root, name):
    import pathlib

    return pathlib.Path(root) / name


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def kinds(matches):
    """Map `path::name` at the old commit to its kind, leaving out what is only at the new one."""
    return {m.old.ref: m.kind for m in matches if m.old and m.kind != "new"}


def one(matches, ref):
    return next(m for m in matches if m.old and m.old.ref == ref)


CLAMP = """\
    def clamp(value, low, high):
        if value < low:
            return low
        if value > high:
            return high
        return value
"""

CHUNKS = """\
    def chunks(items, size):
        out = []
        for start in range(0, len(items), size):
            out.append(items[start : start + size])
        return out
"""

SLUG = """\
    def slugify(text):
        words = text.lower().split()
        cleaned = [w.strip("-_") for w in words if w]
        return "-".join(cleaned)
"""


# --- the hashes -----------------------------------------------------------------------------


def test_hash_is_git_blob_hash_of_the_normalised_text(repo):
    repo.commit({"a.py": CLAMP})
    [found] = [i for i in units_at(repo.path, "HEAD") if i.name == "clamp"]
    done = subprocess.run(
        ["git", "hash-object", "--stdin"], input=found.body_text.encode(), capture_output=True
    )
    assert done.stdout.decode().strip() == found.body
    assert len(found.body_id) == identity.SHORT


def test_only_neutral_whitespace_is_normalised(repo):
    a = repo.commit({"a.py": CLAMP})
    crlf = textwrap.dedent(CLAMP).replace("\n", "\r\n")
    b = repo.commit({"a.py": crlf.replace("return low", "return low   ")})
    c = repo.commit({"a.py": "class K:\n" + textwrap.indent(textwrap.dedent(CLAMP), "    ")})
    [x] = [i for i in units_at(repo.path, a) if i.name == "clamp"]
    [y] = [i for i in units_at(repo.path, b) if i.name == "clamp"]
    [z] = [i for i in units_at(repo.path, c) if i.name == "K.clamp"]
    assert (x.sig, x.body) == (y.sig, y.body) == (z.sig, z.body)
    assert all(m.kind == "same" for m in match(repo.path, a, b))


def test_names_agree_with_the_unit_finder(repo):
    text = (
        "import os\n\nclass A:\n    def f(self):\n        return 1\n\n"
        "def f():\n    return 2\n\ndef f():\n    return 3\n"
    )
    repo.commit({"a.py": text})
    assert {i.name for i in units_at(repo.path, "HEAD") if i.path == "a.py"} == set(
        units.units("a.py", text.encode())
    ) - {units.TOP}


def test_a_file_with_no_grammar_is_one_unit(repo):
    repo.commit({"notes.zzz": "some notes\nmore\n", "a.py": CLAMP})
    found = {i.path: i for i in units_at(repo.path, "HEAD")}
    assert found["notes.zzz"].kind == "file"
    assert found["notes.zzz"].name == "<file>"


# --- Python -----------------------------------------------------------------------------------


def test_same_edited_and_resigned(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS + "\n" + SLUG})
    b = repo.commit(
        {
            "m.py": (CLAMP.replace("(value, low, high)", "(value, *, low, high)"))
            + "\n"
            + CHUNKS.replace("out = []", "out = list()")
            + "\n"
            + SLUG
        }
    )
    got = kinds(match(repo.path, a, b))
    assert got == {"m.py::clamp": "resigned", "m.py::chunks": "edited", "m.py::slugify": "same"}


def test_reordering_changes_nothing(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    b = repo.commit({"m.py": CHUNKS + "\n" + CLAMP})
    assert set(kinds(match(repo.path, a, b)).values()) == {"same"}


def test_moved_to_another_file(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    b = repo.commit({"m.py": CLAMP, "textutil.py": CHUNKS})
    m = one(match(repo.path, a, b), "m.py::chunks")
    assert (m.kind, m.new.ref, m.confidence) == ("moved", "textutil.py::chunks", 1.0)
    assert m.note == "chunks(items, size) moved to textutil.py"


def test_renamed_in_place(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    b = repo.commit({"m.py": CLAMP + "\n" + CHUNKS.replace("chunks", "batches")})
    m = one(match(repo.path, a, b), "m.py::chunks")
    assert (m.kind, m.new.ref) == ("renamed", "m.py::batches")
    assert m.note == "chunks(items, size) is now batches(items, size)"


def test_renamed_and_moved_together(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    b = repo.commit({"m.py": CLAMP, "textutil.py": CHUNKS.replace("chunks", "batches")})
    m = one(match(repo.path, a, b), "m.py::chunks")
    assert (m.kind, m.new.ref) == ("renamed", "textutil.py::batches")
    assert m.note == "chunks(items, size) moved to textutil.py as batches(items, size)"


def test_method_moved_between_classes(repo):
    old = (
        "class A:\n" + textwrap.indent(textwrap.dedent(CHUNKS), "    ") + "\nclass B:\n    x = 1\n"
    )
    new = "class A:\n    y = 2\n\nclass B:\n" + textwrap.indent(textwrap.dedent(CHUNKS), "    ")
    a = repo.commit({"m.py": old})
    b = repo.commit({"m.py": new})
    m = one(match(repo.path, a, b), "m.py::A.chunks")
    assert (m.kind, m.new.ref) == ("moved", "m.py::B.chunks")
    assert "from A to B" in m.note


def test_moved_and_edited_is_found_by_similarity(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    edited = CHUNKS.replace("out = []", "out = []\n        if size <= 0:\n            return out")
    b = repo.commit({"m.py": CLAMP, "textutil.py": edited})
    m = one(match(repo.path, a, b), "m.py::chunks")
    assert m.kind == "moved-and-edited"
    assert m.new.ref == "textutil.py::chunks"
    assert identity.THRESHOLD <= m.confidence < 1.0
    assert "and was edited" in m.note


def test_renamed_and_edited_in_place_is_moved_and_edited(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    new = CHUNKS.replace("chunks", "batches").replace("out = []", "out = []\n        seen = 0")
    b = repo.commit({"m.py": CLAMP + "\n" + new})
    m = one(match(repo.path, a, b), "m.py::chunks")
    assert (m.kind, m.new.name) == ("moved-and-edited", "batches")


def test_gone_and_new(repo):
    a = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    b = repo.commit({"m.py": CLAMP + "\n" + SLUG})
    got = match(repo.path, a, b)
    assert one(got, "m.py::chunks").kind == "gone"
    assert one(got, "m.py::chunks").fallback == ""
    assert [m.new.ref for m in got if m.kind == "new"] == ["m.py::slugify"]


def test_split_and_merged(repo):
    both = """\
        def process(rows):
            total = 0
            for row in rows:
                total += row.price * row.count
            tax = total * 0.1
            label = "total: " + str(total + tax)
            print(label)
            return total + tax
    """
    first = """\
        def totalise(rows):
            total = 0
            for row in rows:
                total += row.price * row.count
            return total
    """
    second = """\
        def report(total):
            tax = total * 0.1
            label = "total: " + str(total + tax)
            print(label)
            return total + tax
    """
    a = repo.commit({"m.py": both})
    b = repo.commit({"m.py": first + "\n" + second})
    got = match(repo.path, a, b)
    m = one(got, "m.py::process")
    assert m.kind == "split"
    assert {n.name for n in m.news} == {"totalise", "report"}
    back = match(repo.path, b, a)
    merged = [x for x in back if x.kind == "merged"]
    assert len(merged) == 1 and merged[0].new.name == "process"
    assert "were merged into" in merged[0].note


# --- another language and a file with no grammar -----------------------------------------------

RUST = """\
pub fn clamp(value: i32, low: i32, high: i32) -> i32 {
    if value < low {
        return low;
    }
    if value > high {
        return high;
    }
    value
}

pub fn chunks(items: &[i32], size: usize) -> Vec<Vec<i32>> {
    let mut out = Vec::new();
    for part in items.chunks(size) {
        out.push(part.to_vec());
    }
    out
}
"""


def test_rust_rename_move_and_resign(repo):
    a = repo.commit({"src/lib.rs": RUST})
    moved = RUST[RUST.index("pub fn chunks") :].replace("chunks(items", "batches(items")
    kept = RUST[: RUST.index("pub fn chunks")].replace("value: i32,", "value: i64,")
    b = repo.commit({"src/lib.rs": kept, "src/text.rs": moved})
    got = match(repo.path, a, b)
    assert one(got, "src/lib.rs::clamp").kind == "resigned"
    m = one(got, "src/lib.rs::chunks")
    assert (m.kind, m.new.ref) == ("renamed", "src/text.rs::batches")
    assert m.note.startswith("chunks(items: &[i32], size: usize) -> Vec<Vec<i32>> moved to")


def test_rust_impl_methods_follow_a_renamed_type(repo):
    old = (
        "struct A;\nimpl A {\n    fn run(&self, n: u32) -> u32 {\n        let mut t = 0;\n"
        "        for i in 0..n {\n            t += i * 2;\n        }\n        t\n    }\n}\n"
    )
    a = repo.commit({"a.rs": old})
    b = repo.commit({"a.rs": old.replace("impl A", "impl B")})
    m = one(match(repo.path, a, b), "a.rs::A.run")
    assert (m.kind, m.new.ref) == ("moved", "a.rs::B.run")


def test_no_grammar_file_edit_move_and_gone(repo):
    text = "".join(f"line {i} of the notes about the {i}th thing\n" for i in range(30))
    a = repo.commit(
        {"docs/notes.zzz": text, "other.zzz": "x\n" * 3 + "different content here\n" * 5}
    )
    b = repo.commit(
        {"docs/notes.zzz": text.replace("line 3 ", "LINE 3 ")},
        remove=["other.zzz"],
    )
    got = match(repo.path, a, b)
    assert one(got, "docs/notes.zzz").kind == "edited"
    assert one(got, "other.zzz").kind == "gone"
    c = repo.commit({"guide.zzz": text.replace("line 3 ", "LINE 3 ")}, remove=["docs/notes.zzz"])
    assert one(match(repo.path, b, c), "docs/notes.zzz").kind == "moved"
    d = repo.commit(
        {"manual.zzz": text.replace("line 3 ", "LINE 3 ").replace("line 9 ", "ROW 9 ")},
        remove=["guide.zzz"],
    )
    got = match(repo.path, c, d)
    assert one(got, "guide.zzz").kind == "moved-and-edited"


def test_binary_file_moves_only_when_identical(repo):
    blob = bytes(range(256)) * 4
    a = repo.commit({})
    for name in ("one.bin",):
        (pathlib_path(repo.path, name)).write_bytes(blob)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "bin")
    b = repo.git("rev-parse", "HEAD")
    repo.git("mv", "one.bin", "two.bin")
    repo.git("commit", "-qm", "mv")
    c = repo.git("rev-parse", "HEAD")
    assert one(match(repo.path, b, c), "one.bin").kind == "moved"
    assert not [m for m in match(repo.path, a, b) if m.kind != "new"]


# --- claims that must not be made ---------------------------------------------------------------


def test_a_small_body_is_not_followed_on_its_own(repo):
    a = repo.commit({"m.py": "def one():\n    return None\n\ndef keep():\n    return 5\n"})
    b = repo.commit({"m.py": "def keep():\n    return 5\n\ndef two():\n    return None\n"})
    got = match(repo.path, a, b)
    assert one(got, "m.py::one").kind == "gone"
    assert [m.new.name for m in got if m.kind == "new"] == ["two"]


def test_a_copy_that_is_edited_is_not_a_rename(repo):
    a = repo.commit({"m.py": CHUNKS})
    b = repo.commit(
        {
            "m.py": CHUNKS.replace("out = []", "out = list()")
            + "\n"
            + CHUNKS.replace("chunks", "pieces")
        }
    )
    got = match(repo.path, a, b)
    assert one(got, "m.py::chunks").kind == "edited"
    assert [m.new.name for m in got if m.kind == "new"] == ["pieces"]


def test_two_equal_bodies_are_not_guessed(repo):
    twin = CHUNKS.replace("chunks", "twin_a") + "\n" + CHUNKS.replace("chunks", "twin_b")
    a = repo.commit(
        {"m.py": CHUNKS.replace("chunks", "first") + "\n" + CHUNKS.replace("chunks", "second")}
    )
    b = repo.commit({"m.py": twin.replace("twin_a", "alpha").replace("twin_b", "beta")})
    got = match(repo.path, a, b)
    # Both bodies are the same text, so nothing says which became which. Nothing is claimed.
    assert {m.kind for m in got} == {"gone", "new"}
    assert {m.fallback for m in got} == {"ambiguous"}


def test_below_the_threshold_is_gone_and_new(repo):
    a = repo.commit({"m.py": CHUNKS})
    other = """\
        def pieces(items, size):
            out = []
            for start in range(0, len(items), size):
                if not items[start : start + size]:
                    continue
                label = "piece " + str(start)
                print(label, file=sys.stderr)
                out.append((label, items[start : start + size]))
                log.append(label)
            return sorted(out, key=len)
    """
    b = repo.commit({"m.py": other})
    got = match(repo.path, a, b)
    assert {m.kind for m in got} == {"gone", "new"}
    assert all(m.fallback in ("", "below-threshold") for m in got)


# --- a heavy refactor ---------------------------------------------------------------------------


def _func(name, n):
    return (
        f"def {name}(items, factor):\n"
        f"    total = {n}\n"
        f"    for item in items:\n"
        f"        total += item * factor + {n}\n"
        f"        if total > {n * 100}:\n"
        f"            break\n"
        f"    return total - {n}\n"
    )


def test_heavy_refactor_is_right_or_coarse(repo):
    names = [f"calc_{i}" for i in range(12)]
    old = "import sys\n\n" + "\n".join(_func(n, i + 3) for i, n in enumerate(names))
    a = repo.commit({"big.py": old})
    # Split into two files. Half the functions are renamed, two are edited as well, one is
    # resigned, one is deleted and one has a twin added.
    truth = {}
    first, second = [], []
    for i, n in enumerate(names):
        text = _func(n, i + 3)
        if i == 11:
            truth[n] = None  # deleted
            continue
        new = n
        if i % 2 == 0:
            new = f"renamed_{i}"
            text = text.replace(n, new)
        if i in (2, 4):
            text = text.replace("break", "break\n        print(total)")
        if i == 5:
            text = text.replace("(items, factor)", "(items, *, factor)")
        truth[n] = new
        (first if i < 6 else second).append(text)
    b = repo.commit(
        {"part_a.py": "import sys\n\n" + "\n".join(first), "part_b.py": "\n".join(second)},
        remove=["big.py"],
    )
    got = match(repo.path, a, b)
    claimed = [m for m in got if m.kind not in ("gone", "new") and m.old]
    for m in claimed:
        want = truth[m.old.label]
        assert want is not None, f"{m.old.ref} was deleted but is reported as {m.kind}"
        assert m.new.label == want, f"{m.old.ref} wrongly followed to {m.new.ref}"
        assert m.new.path == ("part_a.py" if int(m.old.label.split("_")[1]) < 6 else "part_b.py")
    for m in got:
        if m.kind in ("gone", "new"):
            continue
        assert m.confidence >= identity.THRESHOLD
    # What is not followed is reported as gone and new, never as something else.
    assert {m.kind for m in got} <= {"moved", "renamed", "moved-and-edited", "gone", "new"}
    assert len(claimed) >= 10  # the sure ones are found: 11 less none lost by the edits above
    assert one(got, "big.py::calc_11").kind == "gone"


def test_refactor_that_cannot_be_followed_falls_back_whole(repo):
    old = "\n".join(_func(f"f{i}", 7) for i in range(4))
    a = repo.commit({"m.py": old})
    # Four near-identical functions renamed: there is no way to tell which is which.
    b = repo.commit({"m.py": "\n".join(_func(f"g{i}", 7) for i in range(4))})
    got = match(repo.path, a, b)
    assert {m.kind for m in got} == {"gone", "new"}


# --- what a branch is told ---------------------------------------------------------------------


def _branch(repo, base, name, files):
    repo.git("checkout", "-q", "-b", name, base)
    tip = repo.commit(files)
    repo.git("checkout", "-q", "main")
    return tip


def test_affected_resigned_and_moved(repo):
    base = repo.commit(
        {"m.py": CLAMP + "\n" + CHUNKS + "\n" + SLUG, "use.py": "from m import clamp\n"}
    )
    tip = _branch(
        repo,
        base,
        "work",
        {"use.py": "from m import clamp\n\ndef run(x):\n    return clamp(x, 0, 9)\n"},
    )
    main = repo.commit(
        {
            "m.py": CLAMP.replace("(value, low, high)", "(value, *, low, high)") + "\n" + SLUG,
            "textutil.py": CHUNKS.replace("chunks", "batches"),
        }
    )
    got = affected(repo.path, base, main, tip)
    # The branch mentions clamp only, so the move of chunks is not its business.
    assert [a.note for a in got] == ["clamp(value, low, high) is now clamp(value, *, low, high)"]
    assert got[0].reasons == ("mentioned by the branch",)
    assert got[0].kind == "resigned"


def test_affected_moved_unit_the_branch_edited(repo):
    base = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})
    tip = _branch(
        repo, base, "work", {"m.py": CLAMP + "\n" + CHUNKS.replace("out = []", "out = list()")}
    )
    main = repo.commit(
        {"m.py": CLAMP, "textutil.py": CHUNKS.replace("chunks", "batches")},
    )
    [got] = affected(repo.path, base, main, tip)
    assert got.note == "chunks(items, size) moved to textutil.py as batches(items, size)"
    assert got.reasons == ("edited by the branch",)


def test_affected_gone_and_unrelated(repo):
    base = repo.commit({"m.py": CLAMP + "\n" + CHUNKS + "\n" + SLUG})
    tip = _branch(
        repo,
        base,
        "work",
        {"m.py": CLAMP + "\n" + CHUNKS + "\n" + SLUG.replace("lower()", "casefold()")},
    )
    main = repo.commit({"m.py": CLAMP + "\n" + CHUNKS})  # slugify removed
    [got] = affected(repo.path, base, main, tip)
    assert got.kind == "gone"
    assert got.note == "slugify(text) is no longer there"
    # Nothing the branch cares about changed.
    assert affected(repo.path, base, base, tip) == []


def test_affected_whole_file_moved(repo):
    base = repo.commit({"conf.zzz": "a=1\nb=2\nc=3\n" * 5, "m.py": CLAMP})
    tip = _branch(repo, base, "work", {"m.py": CLAMP + "\n# reads conf.zzz\n"})
    main = repo.commit({"settings.zzz": "a=1\nb=2\nc=3\n" * 5}, remove=["conf.zzz"])
    [got] = affected(repo.path, base, main, tip)
    assert got.kind == "moved" and got.news[0].path == "settings.zzz"


def test_a_lookalike_of_something_that_stayed_is_not_a_move(repo):
    # Seen in cobra: a test was commented out, and an unrelated test that was renamed and
    # edited looked 75% like it. The renamed one also looks like the test that kept its name.
    def test(name, extra=""):
        return (
            f"def {name}(project):\n"
            "    project.create()\n"
            "    expected = ['LICENSE', 'main.go', 'cmd/root.go']\n"
            "    for found in project.files():\n"
            "        assert found in expected\n"
            f"{extra}"
            "    return project.path\n"
        )

    a = repo.commit(
        {"t.py": test("test_add", "    assert project.name\n") + "\n" + test("test_init")}
    )
    b = repo.commit(
        {"t.py": test("test_init", "    project.save()\n") + "\n" + test("test_init_golden")}
    )
    got = match(repo.path, a, b)
    assert one(got, "t.py::test_add").kind == "gone"
    assert one(got, "t.py::test_init").kind == "edited"
