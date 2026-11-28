"""Patches that are found by a marker in the text, not by a path and a name.

A patch is marked by the words `quilt:patch ID` anywhere inside the function,
normally in its doc comment or on a comment line in its stand-in body, where ID
is made of letters, digits, `-`, `_` and `.`. `quilt:patch ID for BRANCH` also
names the branch that is to fill it. The marker is plain text, so it works in
any language's comment syntax and quilt has no code per language.

The patch's identity is its ID. Wherever the marker moves, the patch is there:
a rename, a move to another file or a new signature changes nothing. A patch is
open while a marker is present and filled once a branch has removed it.

Markers are found by searching the text of a tree with `git grep`, so any
branch can be read without a checkout. The unit finder is used only to say
which function holds a marker, for a message. Where the file has no grammar,
or the marker is outside any function, the answer is the file and line.

Two cases are left to the person who writes the plan. A marker inside a string
literal counts, because quilt does not read the language. A file that is
generated or vendored and carries the text can be marked `linguist-generated`
in `.gitattributes`, and its markers are then ignored. The same goes for a plan
file or a declare script, which write markers as text: a file under a `plans/`
directory, one whose name starts with `declare`, and one named `*.plan.toml`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import tree_sitter_language_pack as pack

from . import units
from .git import GitError, git, marked_generated, raw

PATCH = "patch:"  # a lock on this surface assigns a patch, by ID, to a branch
WORD = "quilt:patch"
ID = r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?"
# The marker ends its line, but for whatever closes the comment. So a sentence that only
# mentions the words ("a quilt:patch marker for the reader") is not taken for a marker.
MARK = re.compile(
    rf"(?<![`\w]){WORD}[ \t]+({ID})"
    r"(?:[ \t]+for[ \t]+([A-Za-z0-9][A-Za-z0-9._-]*)([ \t]+generated\b)?)?"
    r"""[ \t]*(?:\*/|-->|\"{3}|'{3})?[ \t]*\r?$""",
    re.MULTILINE,
)


@dataclass(frozen=True)
class Mark:
    id: str
    path: str
    line: int
    branch: str | None  # the branch the marker itself names, if any
    generated: bool = False  # `... for BRANCH generated`: a stand-in written by an outline step


def valid(name: str) -> bool:
    return re.fullmatch(ID, name) is not None


def find(repo: str, rev: str) -> list[Mark]:
    """Every marker in the tracked text of a commit or tree, in path and line order."""
    try:
        out = raw(repo, "grep", "-z", "-n", "-I", "--no-color", "-F", "-e", WORD, rev, "--").decode(
            "utf-8", "replace"
        )
    except GitError as error:
        if str(error):  # no match is exit status 1 with no message
            raise
        return []
    found: list[Mark] = []
    for row in out.split("\n"):
        if not row:
            continue
        where, line, text = row.split("\0", 2)
        for m in MARK.finditer(text):
            found.append(
                Mark(
                    m.group(1),
                    where[len(rev) + 1 :],
                    int(line),
                    _branch(m.group(2)),
                    bool(m.group(3)),
                )
            )
    skip = marked_generated(repo, rev, {m.path for m in found})
    return [m for m in found if m.path not in skip and not is_plan_file(m.path)]


def is_plan_file(path: str) -> bool:
    """A plan file or a declare script, which write markers as text and hold none."""
    parts = path.split("/")
    name = parts[-1]
    return "plans" in parts[:-1] or name.startswith("declare") or name.endswith(".plan.toml")


def _branch(name: str | None) -> str | None:
    return name.rstrip(".") if name else None


def owners(held: dict) -> dict[str, str]:
    """The branch each patch is assigned to by the plan file, from the locks."""
    return {
        lock.surface.removeprefix(PATCH): lock.holder
        for lock, _ in held.values()
        if lock.surface.startswith(PATCH)
    }


def owner(mark: Mark, assigned: dict[str, str]) -> str | None:
    """Who the patch is for: the marker's own `for`, else the plan file's assignment.

    A patch released with `git quilt unlock --for BRANCH` is for no one, whatever its marker says.
    """
    if assigned.get(mark.id) == "":
        return None
    return mark.branch or assigned.get(mark.id)


def where(repo: str, rev: str, mark: Mark) -> str:
    """Where a marker is, as `path::function` when the function is known, else `path:line`."""
    name = _function(repo, rev, mark)
    return f"{mark.path}::{name}" if name else f"{mark.path}:{mark.line}"


def _function(repo: str, rev: str, mark: Mark) -> str | None:
    lang = units.language(mark.path)
    if lang is None:
        return None
    try:
        data = raw(repo, "cat-file", "blob", f"{rev}:{mark.path}")
        if len(data) > units.MAX_BYTES:
            return None
        root = pack.get_parser(lang).parse(data).root_node
        row, best = mark.line - 1, None
        for node, _ in units._bodied(lang, root):
            name = node.child_by_field_name("name")
            if name is None:
                continue
            first = node  # a doc comment above the function belongs to it
            while (p := first.prev_sibling) is not None and (
                "comment" in p.type or "attribute" in p.type
            ):
                first = p
            size = node.end_byte - node.start_byte
            if first.start_point[0] <= row <= node.end_point[0] and (
                best is None or size < best[0]
            ):
                best = (size, units._label(name.text))
        return best[1] if best else None
    except Exception:  # a grammar that cannot be loaded, or text that cannot be parsed
        return None


def removed_from_others(repo: str, task: str, head: str, tip: str) -> list[str]:
    """What a branch did to patches that belong to other branches, one message each.

    `head` is the branch it merges into and `tip` is its own last commit. A marker that the
    target also dropped is not this branch's doing.
    """
    from . import locks  # locks imports PATCH from here

    given = owners(locks.held(repo))
    start = git(repo, "merge-base", head, tip).strip()
    was = find(repo, start)
    if not was:
        return []
    at_tip = {m.id for m in find(repo, tip)}
    gone = {m.id: m for m in was if m.id not in at_tip}
    if gone:
        on_head = {m.id for m in find(repo, head)}
        gone = {i: m for i, m in gone.items() if i in on_head}
    out = []
    for patch_id, mark in sorted(gone.items()):
        who = owner(mark, given)
        if who and who != task:
            out.append(
                f"'{task}' removed the patch {patch_id} ({where(repo, start, mark)}), "
                f"which belongs to '{who}'. Put its `{WORD} {patch_id}` line back, or "
                "ask whoever "
                f"started the plan to release it with `git quilt unlock --for {who}`."
            )
    return out


def release_marked(repo: str, branch: str) -> list[str]:
    """Release every patch whose marker says `for BRANCH`, on any branch. Returns their IDs.

    The marker is text in the source, so it is not edited. A lock held by no one is recorded
    instead, and the patch is then open and for no branch.
    """
    from . import locks  # locks imports PATCH from here

    heads = git(repo, "for-each-ref", "--format=%(objectname)", "refs/heads").split()
    ids = sorted({m.id for head in heads for m in find(repo, head) if m.branch == branch})
    held = locks.held(repo)
    ids = [i for i in ids if PATCH + i not in held or held[PATCH + i][0].by != locks.RELEASED]
    for patch_id in ids:
        locks.take(repo, "", [PATCH + patch_id], locks.RELEASED)
    return ids
