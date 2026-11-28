from quilt.units import TOP, units

PY = b"""import os

class Stock:
    def take(self, n):
        return n

def allocate(order, stock):
    return stock.take(order)
"""


def test_units_are_named_by_nesting():
    assert set(units("a.py", PY)) == {TOP, "Stock", "Stock.take", "allocate"}


def test_body_change_touches_only_that_unit():
    before = units("a.py", PY)
    after = units("a.py", PY.replace(b"return n", b"return n + 0"))
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {"Stock.take"}
    assert before["Stock.take"].edge == after["Stock.take"].edge


def test_signature_change_moves_the_edge():
    before = units("a.py", PY)
    after = units("a.py", PY.replace(b"(order, stock)", b"(order, stock, strict)"))
    assert before["allocate"].edge != after["allocate"].edge
    assert before["allocate"].interior == after["allocate"].interior


def test_import_change_is_the_files_own_unit():
    before = units("a.py", PY)
    after = units("a.py", PY.replace(b"import os", b"import sys"))
    assert {k for k in before if before[k] != after[k]} == {TOP}


def test_same_rule_reads_another_language():
    rs = b"struct S;\nimpl S {\n    fn new() -> S { S }\n}\nfn main() {}\n"
    assert {"S.new", "main"} <= set(units("a.rs", rs))


def test_repeated_names_stay_distinct():
    found = units("a.py", b"def f():\n    return 1\n\ndef f():\n    return 2\n")
    assert {"f", "f#2"} <= set(found)


def test_no_grammar_means_one_unit():
    assert units("notes.unknownext", b"anything") is None
