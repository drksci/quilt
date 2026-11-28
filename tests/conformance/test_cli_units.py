"""`git quilt units FILE`: what quilt sees in one file."""

import json

PY = """import os

class Stock:
    def take(self, n):
        return n

def allocate(order, stock):
    return stock.take(order)
"""

RS = "struct S;\nimpl S {\n    fn new() -> S { S }\n}\nfn main() {}\n"


def outline(repo, name, text):
    repo.write(name, text)
    done = repo.quilt("units", name, "--json")
    assert done.code == 0, done.both
    return json.loads(done.out)


def by_name(found):
    return {u["name"]: u for u in found["units"]}


def test_units_are_named_by_nesting_with_their_lines_and_where_the_body_starts(repo):
    found = outline(repo, "a.py", PY)
    assert found["language"] == "python" and found["whole_file"] is False
    assert [u["name"] for u in found["units"]] == ["Stock", "Stock.take", "allocate"]
    units = by_name(found)
    assert (units["Stock"]["first_line"], units["Stock"]["last_line"]) == (3, 5)
    assert (units["Stock.take"]["first_line"], units["Stock.take"]["last_line"]) == (4, 5)
    assert units["Stock.take"]["body_line"] == 5
    assert (units["allocate"]["first_line"], units["allocate"]["last_line"]) == (7, 8)
    assert units["allocate"]["kind"] == "function_definition"
    assert units["Stock"]["kind"] == "class_definition"


def test_the_same_rule_reads_another_language(repo):
    units = by_name(outline(repo, "a.rs", RS))
    assert {"S", "S.new", "main"} == set(units)
    assert units["S.new"]["kind"] == "function_item" and units["S.new"]["first_line"] == 3


def test_a_name_that_repeats_stays_distinct(repo):
    found = outline(repo, "a.py", "def f():\n    return 1\n\ndef f():\n    return 2\n")
    assert [u["name"] for u in found["units"]] == ["f", "f#2"]


def test_a_file_with_no_grammar_is_one_whole_file_unit(repo):
    found = outline(repo, "notes.unknownext", "one\ntwo\nthree\n")
    assert found["language"] is None and found["whole_file"] is True
    [only] = found["units"]
    assert (only["name"], only["kind"], only["first_line"], only["last_line"]) == (
        "<file>",
        "file",
        1,
        3,
    )


def test_a_file_with_a_grammar_and_no_function_has_no_units(repo):
    found = outline(repo, "notes.md", "# Notes\n\none\n")
    assert found["language"] == "markdown" and found["whole_file"] is False
    assert found["units"] == []


def test_the_text_form_has_a_line_for_each_unit(repo):
    repo.write("a.py", PY)
    done = repo.quilt("units", "a.py")
    assert done.code == 0
    lines = done.out.splitlines()
    assert lines[0] == "a.py (python): 3 units"
    assert "Stock.take" in lines[2] and "lines 4-5, body from line 5" in lines[2]
    repo.write("n.unknownext", "x\n")
    assert "the whole file is one unit" in repo.quilt("units", "n.unknownext").out


def test_a_file_that_is_not_there_says_what_to_give(repo):
    done = repo.quilt("units", "nope.py")
    assert done.code == 1 and "cannot read nope.py" in done.err and "path of a file" in done.err
    assert done.out == ""


def test_units_reads_the_file_as_it_is_and_writes_nothing(repo):
    repo.write("a.py", PY)
    repo.quilt("units", "a.py")
    assert repo.git("status", "--porcelain") == "?? a.py"
    assert not (repo.path / ".git" / "quilt").exists()
