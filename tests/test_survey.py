import subprocess

import pytest

from quilt.cli import main
from quilt.survey import survey

BASE = """import os

def a():
    return 1

def b():
    return 2
"""


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    def commit(text, name="m.py"):
        (tmp_path / name).write_text(text)
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "c")

    git("init", "-q")
    commit(BASE)
    commit(BASE.replace("return 1", "return 10"))  # body of a
    commit(BASE.replace("return 1", "return 10").replace("return 2", "return 20"))  # body of b
    commit(
        BASE.replace("return 1", "return 11").replace("return 2", "return 20")
    )  # body of a again
    return tmp_path, commit


def test_same_file_different_units_do_not_collide(repo):
    path, _ = repo
    r = survey(str(path), count=3, window=2)
    assert (r.pairs, r.file_pairs, r.unit_pairs) == (2, 2, 0)


def test_same_unit_collides_inside_the_window(repo):
    path, _ = repo
    r = survey(str(path), count=3, window=3)
    assert r.unit_pairs == 1
    assert r.contested == [("m.py::a", 1)]


def test_signature_change_counts_as_an_edge_change(repo):
    path, commit = repo
    commit((path / "m.py").read_text().replace("def a():", "def a(x):"))
    assert survey(str(path), count=1).edge_change_commits == 1


def test_file_without_a_grammar_is_one_unit(repo):
    path, commit = repo
    commit("one", "data.unknownext")
    commit("two", "data.unknownext")
    r = survey(str(path), count=2, window=2)
    assert (r.file_pairs, r.unit_pairs, r.files_resolved) == (1, 1, 0)


def test_cli_says_what_to_do_outside_a_repository(tmp_path, capsys):
    assert main(["-C", str(tmp_path), "survey"]) == 1
    assert "Run this inside one" in capsys.readouterr().err
