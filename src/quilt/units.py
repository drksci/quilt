"""Split a source file into units without any per-language code.

A unit is any syntax node that has both a name and a body. Those two field
names are shared by the tree-sitter grammars for most languages, so the rule
is read off the grammar instead of being written once per language. A node
with a body and a `type` but no name (a Rust `impl` block) is a container
labelled by its type.

Each unit has an edge (the text before its body: name, parameters, return
type) and an interior (the body, with nested units cut out). Text that
belongs to no unit, such as imports, is the file's own unit under the empty
path. That loose text is also kept as a set of lines, because it behaves as
a list of entries and not as a body.
"""

from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass

import tree_sitter
import tree_sitter_language_pack as pack

TOP = ""
MAX_BYTES = 1_000_000


@dataclass(frozen=True)
class Unit:
    edge: str
    interior: str
    lines: frozenset[str] = frozenset()  # only the file's own unit carries its lines


@dataclass
class _Found:
    label: str
    start: int
    end: int
    body_start: int
    parent: _Found | None
    path: str = ""


def language(path: str) -> str | None:
    """The grammar for a path, or None when there is none."""
    return pack.detect_language_from_path(path)


def units(path: str, data: bytes) -> dict[str, Unit] | None:
    """Map unit path to unit, or None when the file can only be one unit."""
    lang = language(path)
    if lang is None or len(data) > MAX_BYTES:
        return None
    try:
        tree = pack.get_parser(lang).parse(data)
    except Exception:  # a grammar that cannot be fetched or loaded
        return None

    found: list[_Found] = []
    seen: set[tuple[int, int]] = set()
    for node, body in _bodied(lang, tree.root_node):
        name = node.child_by_field_name("name") or node.child_by_field_name("type")
        if name is None or (node.start_byte, node.end_byte) in seen:
            continue
        seen.add((node.start_byte, node.end_byte))
        found.append(
            _Found(_label(name.text), node.start_byte, node.end_byte, body.start_byte, None)
        )

    found.sort(key=lambda f: (f.start, -f.end))
    open_: list[_Found] = []  # the units enclosing the current one, outermost first
    for f in found:
        while open_ and open_[-1].end <= f.start:
            open_.pop()
        f.parent = open_[-1] if open_ else None
        open_.append(f)

    out: dict[str, Unit] = {}
    for f in found:
        base = f"{f.parent.path}.{f.label}" if f.parent else f.label
        f.path, n = base, 1
        while f.path in out:
            n += 1
            f.path = f"{base}#{n}"
        out[f.path] = Unit("", "")

    for f in found:
        inner = [(c.start, c.end) for c in found if c.parent is f]
        out[f.path] = Unit(
            _hash(data[f.start : f.body_start]),
            _hash(_without(data, f.body_start, f.end, inner)),
        )
    top = [(f.start, f.end) for f in found if f.parent is None]
    loose = _without(data, 0, len(data), top)
    out[TOP] = Unit("", _hash(loose), lines(loose.replace(b"\0", b"\n")) or frozenset())
    return out


def lines(data: bytes) -> frozenset[str] | None:
    """The non-blank lines of a text, or None when it cannot be read as lines."""
    if len(data) > MAX_BYTES or b"\0" in data[:8000]:
        return None
    text = data.decode("utf-8", "replace")
    return frozenset(line.strip() for line in text.splitlines() if line.strip())


@functools.cache
def _query(lang: str) -> tree_sitter.Query | None:
    """Every node with a body, or None when the grammar has no such field."""
    try:
        return tree_sitter.Query(pack.get_language(lang), "(_ body: (_) @body) @unit")
    except tree_sitter.QueryError:
        return None


def _bodied(lang: str, root: tree_sitter.Node) -> list[tuple[tree_sitter.Node, tree_sitter.Node]]:
    # The search runs inside tree-sitter. Walking every node from Python took
    # two thirds of a survey's time (see docs/status.md).
    query = _query(lang)
    if query is None:
        return []
    matches = tree_sitter.QueryCursor(query).matches(root)
    return [(found["unit"][0], found["body"][0]) for _, found in matches]


def _label(text: bytes) -> str:
    return " ".join(text.decode("utf-8", "replace").split())[:80]


def _without(data: bytes, start: int, end: int, holes: list[tuple[int, int]]) -> bytes:
    parts, at = [], start
    for a, b in holes:
        parts.append(data[at:a])
        at = b
    parts.append(data[at:end])
    return b"\0".join(parts)


def _hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()
