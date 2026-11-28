"""Split a source file into units without any per-language code.

A unit is any syntax node that has both a name and a body. Those two field
names are shared by the tree-sitter grammars for most languages, so the rule
is read off the grammar instead of being written once per language. A node
with a body and a `type` but no name (a Rust `impl` block) is a container
labelled by its type.

Each unit has an edge (the text before its body: name, parameters, return
type) and an interior (the body, with nested units cut out). Text that
belongs to no unit, such as imports, is the file's own unit under the empty
path.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import tree_sitter_language_pack as pack

TOP = ""
MAX_BYTES = 1_000_000


@dataclass(frozen=True)
class Unit:
    edge: str
    interior: str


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
    stack = [(tree.root_node, None)]
    while stack:
        node, parent = stack.pop()
        body = node.child_by_field_name("body")
        if body is not None:
            name = node.child_by_field_name("name") or node.child_by_field_name("type")
            if name is not None:
                parent = _Found(
                    _label(name.text), node.start_byte, node.end_byte, body.start_byte, parent
                )
                found.append(parent)
        stack.extend((child, parent) for child in node.children)

    found.sort(key=lambda f: (f.start, -f.end))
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
    out[TOP] = Unit("", _hash(_without(data, 0, len(data), top)))
    return out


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
