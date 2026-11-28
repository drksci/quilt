"""Git-style identity for units: what is what after a refactor.

`path::name` loses track of a unit that is renamed or moved. This module gives each unit
two hashes, as Git gives each file one, and then says where each unit at one commit went by the
next. It is a prototype read beside the commands, and nothing calls it yet.

A unit has a signature hash (the text before its body) and a body hash (its body with nested
units cut out). Each is the sha1 of the normalised text, framed as Git frames a blob, so
`git hash-object` of the normalised text gives the same value. The short id is its first ten
characters. Normalising touches only what no language gives meaning to: line endings, trailing
whitespace, blank lines at either end and the indentation every line shares. A file with no
grammar, or with a grammar but no unit, is one unit of kind `file`. Text in no unit (imports) is
not a unit here.

`match` follows each unit from one commit to another, the way Git follows a file:

1. Same place (`path::name` at both): `same`, `edited` (body differs) or `resigned` (signature
   differs).
2. A place that was vacated and one that is new hold the same body: `moved` (same signature,
   other path or parent) or `renamed` (other name). A body that is only a few tokens has no
   identity of its own, so it follows only when its neighbours moved the same way.
3. Token shingles, a threshold and a margin: `moved-and-edited`, for a match that is both a new
   place and a changed text. A rename plus an edit lands here as well.
4. One old unit whose text is spread over two or more new ones is `split`, and the reverse is
   `merged`.
5. Anything left is `gone` or `new`.

Nothing is claimed that is not sure. A pair that is below the threshold, or that has a second
candidate nearly as good, is reported as `gone` and `new` with a `fallback` that says which. The
caller then treats the whole file as changed, which is the coarse answer and is always correct.
A place that is still occupied is never a source or a target of a move, so a copy that is edited
is not mistaken for a rename.

Confidence is 1.0 for an exact unique match, a little less where a tie was broken, the
similarity itself for a match found by shingles, and 0.5 plus half the similarity for an edit in
place (the name is the only evidence there).

`affected` turns the matches on the main line into notes for a branch that began earlier.
"""

from __future__ import annotations

import hashlib
import re
import textwrap
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import tree_sitter_language_pack as pack

from . import units as _units
from .git import Blobs, git, raw

SHORT = 10  # characters of a short id
THRESHOLD = 0.6  # similarity at which a changed unit is taken to be the same one
NEAR = 0.4  # similarity at which a miss is worth reporting as a near miss
MARGIN = 0.05  # how far the best candidate must lead the second
MIN_BODY = 8  # tokens a body needs before it can be followed to another name or place
MIN_TEXT = 12  # tokens a whole unit needs before similarity can claim it
SPLIT_PART = 0.6  # the share of a piece's shingles that must come from the old unit
SPLIT_COVER = 0.7  # the share of the old unit's shingles that its pieces must cover
MAX_SIMILAR_BYTES = 200_000  # a larger whole file is matched by identical content only
MAX_PAIRS = 50_000  # old by new units beyond which split and merge are not looked for
FILE = "<file>"

KINDS = (
    "same",
    "edited",
    "resigned",
    "moved",
    "renamed",
    "moved-and-edited",
    "split",
    "merged",
    "gone",
    "new",
)
CHANGED_FOR_OTHERS = ("resigned", "renamed", "moved", "moved-and-edited", "split", "merged", "gone")

_TOKEN = re.compile(r"\w+|[^\w\s]")
_WORD = re.compile(r"[A-Za-z_]\w*")
_cache: dict[tuple[str, str], list[Ident]] = {}


@dataclass(frozen=True)
class Ident:
    """One unit at one commit."""

    path: str
    name: str  # `Outer.inner`, with `#2` after a repeated name; `<file>` for a whole file
    kind: str  # the grammar's own node type, or `file`
    sig: str  # sha1 of the normalised signature
    body: str  # sha1 of the normalised body, nested units cut out
    label: str = ""  # the unit's own name, without its parents
    parent: str = ""  # the enclosing unit's name, or empty
    sig_text: str = field(default="", compare=False, repr=False)
    body_text: str = field(default="", compare=False, repr=False)

    @property
    def key(self) -> tuple[str, str]:
        return (self.path, self.name)

    @property
    def ref(self) -> str:
        return self.path if self.kind == "file" else f"{self.path}::{self.name}"

    @property
    def sig_id(self) -> str:
        return self.sig[:SHORT]

    @property
    def body_id(self) -> str:
        return self.body[:SHORT]


@dataclass(frozen=True)
class Match:
    """Where the unit or units at the old commit are at the new one."""

    kind: str
    olds: tuple[Ident, ...]
    news: tuple[Ident, ...]
    confidence: float
    fallback: str = (
        ""  # for gone and new: `ambiguous` or `below-threshold` when a candidate existed
    )

    @property
    def old(self) -> Ident | None:
        return self.olds[0] if self.olds else None

    @property
    def new(self) -> Ident | None:
        return self.news[0] if self.news else None

    @property
    def note(self) -> str:
        return describe(self)


@dataclass(frozen=True)
class Affected:
    """Something on the main line that a branch should hear about in its update step."""

    kind: str
    olds: tuple[Ident, ...]
    news: tuple[Ident, ...]
    reasons: tuple[str, ...]  # `edited by the branch`, `mentioned by the branch`
    confidence: float
    note: str


def short(digest: str) -> str:
    return digest[:SHORT]


def units_at(repo: str, commit: str) -> list[Ident]:
    """Every unit at a commit, in path and name order."""
    blobs = Blobs(repo)
    try:
        found = [i for p, sha in _tree(repo, commit).items() for i in _idents(blobs, p, sha)]
    finally:
        blobs.close()
    return sorted(found, key=lambda i: i.key)


def match(repo: str, old: str, new: str, *, unchanged: bool = True) -> list[Match]:
    """Follow every unit at `old` to `new`, and report each unit that is only at `new`.

    A file with the same blob at both commits holds only `same` units; `unchanged=False` leaves
    them out, so that only the files that differ are read.
    """
    a, b = _tree(repo, old), _tree(repo, new)
    out: list[Match] = []
    gone: list[Ident] = []
    fresh: list[Ident] = []
    blobs = Blobs(repo)
    try:
        for path in sorted(a.keys() | b.keys()):
            if a.get(path) == b.get(path):
                if unchanged:
                    out += [Match("same", (i,), (i,), 1.0) for i in _idents(blobs, path, a[path])]
                continue
            if path in a:
                gone += _idents(blobs, path, a[path])
            if path in b:
                fresh += _idents(blobs, path, b[path])
    finally:
        blobs.close()
    return out + _pair(gone, fresh)


def affected(repo: str, base: str, main_now: str, branch_tip: str) -> list[Affected]:
    """What changed on the main line since `base` that a branch from `base` should hear about.

    A unit counts when the branch edited it or its added lines mention its name (as `plan` does
    for a fill that is sent back), and the main line has since resigned, renamed, moved, split,
    merged or removed it. Each carries a note in a line.
    """
    theirs = [
        m for m in match(repo, base, main_now, unchanged=False) if m.kind in CHANGED_FOR_OTHERS
    ]
    if not theirs:
        return []
    edited = {
        i.key
        for m in match(repo, base, branch_tip, unchanged=False)
        if m.kind != "same"
        for i in m.olds
    }
    words, text = _added(repo, base, branch_tip)
    out: list[Affected] = []
    for m in theirs:
        why = []
        if any(o.key in edited for o in m.olds):
            why.append("edited by the branch")
        if any(_mentions(o, words, text) for o in m.olds):
            why.append("mentioned by the branch")
        if why:
            out.append(Affected(m.kind, m.olds, m.news, tuple(why), m.confidence, describe(m)))
    return sorted(out, key=lambda a: (a.olds[0].path, a.olds[0].name))


def describe(m: Match) -> str:
    """One line a person or an agent can read."""
    o, n = m.old, m.new
    if m.kind == "same":
        return f"{_ref(o)} is unchanged"
    if m.kind == "edited":
        return f"{_call(o)} was edited in place"
    if m.kind == "resigned":
        return f"{_call(o)} is now {_call(n)}"
    if m.kind in ("moved", "renamed", "moved-and-edited"):
        edit = " and was edited" if m.kind == "moved-and-edited" else ""
        if o.label != n.label:
            if o.path != n.path:
                return f"{_call(o)} moved to {n.path} as {_call(n)}{edit}"
            return f"{_call(o)} is now {_call(n)}{edit}"
        if o.path != n.path:
            return f"{_call(o)} moved to {n.path}{edit}"
        top = "the top level"
        return f"{_call(o)} moved from {o.parent or top} to {n.parent or top}{edit}"
    if m.kind == "split":
        return f"{_call(o)} was split into {_names(m.news)}"
    if m.kind == "merged":
        return f"{_names(m.olds)} were merged into {_call(n)}"
    if m.kind == "gone":
        more = f"; it may have been rewritten, so read {o.path} again" if m.fallback else ""
        return f"{_call(o)} is no longer there{more}"
    return f"{_call(n)} is new"


# --- reading -------------------------------------------------------------------------------


def _hash(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _norm(data: bytes, indent: bytes = b"") -> str:
    text = (indent + data).decode("utf-8", "replace")
    lines = [x.rstrip() for x in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return textwrap.dedent("\n".join(lines))


def _indent(data: bytes, at: int) -> bytes:
    """The whitespace before `at` on its line, when nothing else is there."""
    before = data[data.rfind(b"\n", 0, at) + 1 : at]
    return before if not before.strip() else b""


def _tree(repo: str, rev: str) -> dict[str, str]:
    files: dict[str, str] = {}
    for rec in raw(repo, "ls-tree", "-r", "-z", rev).split(b"\0"):
        if not rec:
            continue
        meta, _, path = rec.partition(b"\t")
        mode, kind, sha = meta.split()
        if kind == b"blob" and mode != b"120000":
            files[path.decode("utf-8", "replace")] = sha.decode()
    return files


def _idents(blobs: Blobs, path: str, sha: str) -> list[Ident]:
    key = (path, sha)
    if key not in _cache:
        if len(_cache) > 4000:
            _cache.clear()
        _cache[key] = _extract(path, blobs.read(sha))
    return _cache[key]


def _extract(path: str, data: bytes) -> list[Ident]:
    return _split(path, data) or [_whole(path, data)]


def _whole(path: str, data: bytes) -> Ident:
    try:
        text = data.decode("utf-8") if b"\0" not in data[:8000] else None
    except UnicodeDecodeError:
        text = None
    if text is None:
        return Ident(path, FILE, "file", _hash(b""), _hash(data), FILE)
    body = _norm(data)
    return Ident(path, FILE, "file", _hash(b""), _hash(body.encode()), FILE, "", "", body)


def _split(path: str, data: bytes) -> list[Ident] | None:
    """The units of a file by the rule in units.py, with their text. None when there are none."""
    lang = _units.language(path)
    if lang is None or len(data) > _units.MAX_BYTES:
        return None
    try:
        root = pack.get_parser(lang).parse(data).root_node
        bodied = _units._bodied(lang, root)
    except Exception:  # a grammar that cannot be fetched or loaded
        return None
    found: list[_units._Found] = []
    types: dict[int, str] = {}
    seen: set[tuple[int, int]] = set()
    for node, body in bodied:
        label = node.child_by_field_name("name") or node.child_by_field_name("type")
        span = (node.start_byte, node.end_byte)
        if label is None or span in seen:
            continue
        seen.add(span)
        f = _units._Found(_units._label(label.text), span[0], span[1], body.start_byte, None)
        types[id(f)] = node.type
        found.append(f)
    if not found:
        return None
    found.sort(key=lambda f: (f.start, -f.end))
    open_: list[_units._Found] = []
    for f in found:
        while open_ and open_[-1].end <= f.start:
            open_.pop()
        f.parent = open_[-1] if open_ else None
        open_.append(f)
    taken: set[str] = set()
    for f in found:
        base = f"{f.parent.path}.{f.label}" if f.parent else f.label
        f.path, n = base, 1
        while f.path in taken:
            n += 1
            f.path = f"{base}#{n}"
        taken.add(f.path)
    out = []
    for f in found:
        inner = [(c.start, c.end) for c in found if c.parent is f]
        sig = _norm(data[f.start : f.body_start], _indent(data, f.start))
        body = _norm(_units._without(data, f.body_start, f.end, inner), _indent(data, f.body_start))
        out.append(
            Ident(
                path, f.path, types[id(f)], _hash(sig.encode()), _hash(body.encode()),
                f.label, f.parent.path if f.parent else "", sig, body,
            )
        )  # fmt: skip
    return out


# --- matching ------------------------------------------------------------------------------


def _text(i: Ident) -> str:
    return i.sig_text + "\n" + i.body_text


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text)


def _shingles(text: str) -> frozenset[tuple[str, ...]]:
    t = _tokens(text)
    return frozenset(zip(t, t[1:], t[2:], strict=False)) if len(t) >= 3 else frozenset([tuple(t)])


def _jaccard(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a or b else 1.0


class _Sim:
    """Shingles of each unit, made once."""

    def __init__(self) -> None:
        self.whole: dict[Ident, frozenset] = {}
        self.body: dict[Ident, frozenset] = {}

    def full(self, i: Ident) -> frozenset:
        if i not in self.whole:
            self.whole[i] = _shingles(_text(i))
        return self.whole[i]

    def inner(self, i: Ident) -> frozenset:
        if i not in self.body:
            self.body[i] = _shingles(i.body_text)
        return self.body[i]

    def size(self, i: Ident) -> int:
        return len(_tokens(_text(i)))

    def eligible(self, i: Ident) -> bool:
        """Text that can be compared: a binary file has none, a huge one is not compared, and a
        body of a few tokens says too little about what it is."""
        return (
            bool(i.body_text)
            and _weighty(i)
            and len(i.body_text) <= MAX_SIMILAR_BYTES
            and (self.size(i) >= MIN_TEXT)
        )


def _pair(olds: list[Ident], news: list[Ident]) -> list[Match]:
    sim = _Sim()
    out: list[Match] = []
    used_o: set[tuple[str, str]] = set()
    used_n: set[tuple[str, str]] = set()
    where: dict[tuple[str, str], Ident] = {}  # old key -> the unit it became

    def take(kind: str, o: tuple[Ident, ...], n: tuple[Ident, ...], conf: float, why: str = ""):
        out.append(Match(kind, o, n, round(conf, 2), why))
        used_o.update(i.key for i in o)
        used_n.update(i.key for i in n)
        if len(o) == 1 and len(n) == 1:
            where[o[0].key] = n[0]

    # 1. the same place
    new_at = {n.key: n for n in news}
    for o in olds:
        n = new_at.get(o.key)
        if n is None:
            continue
        if o.sig == n.sig and o.body == n.body:
            take("same", (o,), (n,), 1.0)
            continue
        kind = "edited" if o.sig == n.sig else "resigned"
        score = _jaccard(sim.full(o), sim.full(n)) if o.body_text or n.body_text else 0.0
        take(kind, (o,), (n,), 0.5 + 0.5 * score)

    vo = [o for o in olds if o.key not in used_o]
    fn = [n for n in news if n.key not in used_n]
    unsure: dict[tuple[str, str], str] = {}  # key -> why a candidate was left

    # 2. the same body at a vacated place and a new one
    by_o, by_n = defaultdict(list), defaultdict(list)
    for o in vo:
        by_o[o.body].append(o)
    for n in fn:
        by_n[n.body].append(n)
    trivial: list[tuple[Ident, Ident]] = []
    for h, lo in by_o.items():
        ln = by_n.get(h)
        if not ln:
            continue
        big = _weighty(lo[0])
        pairs, tie = _exact(lo, ln)
        if not big:
            trivial += [(o, n) for o, n in pairs if o.name == n.name and o.sig == n.sig]
            continue
        for o, n in pairs:
            take(*_exact_kind(o, n), 1.0 if not tie else 0.9)
        left_o = [o for o in lo if o.key not in used_o]
        left_n = [n for n in ln if n.key not in used_n]
        if left_o and left_n:
            for i in left_o + left_n:
                unsure[i.key] = "ambiguous"

    # 3. similar text, found by shingles
    vo = [o for o in olds if o.key not in used_o and o.key not in unsure and sim.eligible(o)]
    fn = [n for n in news if n.key not in used_n and n.key not in unsure and sim.eligible(n)]
    index: dict[tuple, list[int]] = defaultdict(list)
    for j, n in enumerate(fn):
        for s in sim.full(n):
            index[s].append(j)
    scores: dict[tuple[int, int], float] = {}
    for i, o in enumerate(vo):
        hits = Counter(j for s in sim.full(o) for j in _posting(index, s))
        for j, _ in hits.most_common(10):
            score = _jaccard(sim.full(o), sim.full(fn[j]))
            if score >= NEAR:
                scores[(i, j)] = score
    # A unit that still resembles one that stayed in place is a copy or a coincidence, not a move.
    ask_o, ask_n = sorted({i for i, _ in scores}), sorted({j for _, j in scores})
    pool_n = [n for n in news if n.key in used_n and sim.eligible(n)] if scores else []
    pool_o = [o for o in olds if o.key in used_o and sim.eligible(o)] if scores else []
    stay_o = dict(zip(ask_o, _closest(sim, [vo[i] for i in ask_o], pool_n), strict=True))
    stay_n = dict(zip(ask_n, _closest(sim, [fn[j] for j in ask_n], pool_o), strict=True))
    by_i, by_j = defaultdict(list), defaultdict(list)
    for (i, j), score in scores.items():
        by_i[i].append(score)
        by_j[j].append(score)

    def rival(group: list[float], score: float) -> float:
        rest = sorted(group, reverse=True)
        rest.remove(score)
        return rest[0] if rest else 0.0

    for (i, j), score in sorted(scores.items(), key=lambda kv: -kv[1]):
        lead = score - max(rival(by_i[i], score), rival(by_j[j], score), stay_o[i], stay_n[j])
        if score >= THRESHOLD and lead >= MARGIN:
            take("moved-and-edited", (vo[i],), (fn[j],), min(score, 0.99))
    taken = used_o | used_n
    for (i, j), score in scores.items():
        for side in (vo[i], fn[j]):
            if side.key not in taken:
                unsure.setdefault(
                    side.key, "ambiguous" if score >= THRESHOLD else "below-threshold"
                )

    # 2b. a small body follows only where its neighbours went the same way
    went = Counter((o.path, n.path) for o, n in _moved(out) if o.path != n.path)
    for o, n in trivial:
        if o.key in used_o or n.key in used_n:
            continue
        parent = where.get((o.path, o.parent)) if o.parent else None
        if (parent is not None and parent.key == (n.path, n.parent)) or went[(o.path, n.path)]:
            take("moved", (o,), (n,), 0.8)

    # 4. split and merged
    ro = [o for o in olds if o.key not in used_o and sim.eligible(o)]
    rn = [n for n in news if n.key not in used_n and sim.eligible(n)]
    if len(ro) * len(rn) <= MAX_PAIRS:
        for kind, many, one in (("split", rn, ro), ("merged", ro, rn)):
            claims: dict[tuple[str, str], list[Ident]] = defaultdict(list)
            plan: dict[tuple[str, str], tuple[Ident, list[Ident], float]] = {}
            for x in one:
                whole = sim.inner(x)
                if len(_tokens(x.body_text)) < 2 * MIN_BODY:
                    continue
                parts = [
                    p
                    for p in many
                    if len(_tokens(p.body_text)) >= MIN_BODY
                    and _contained(sim.inner(p), whole) >= SPLIT_PART
                ]
                if len(parts) < 2:
                    continue
                covered = set().union(*(sim.inner(p) & whole for p in parts))
                cover = len(covered) / len(whole)
                if cover >= SPLIT_COVER:
                    plan[x.key] = (x, parts, cover)
                    for p in parts:
                        claims[p.key].append(x)
            for x, parts, cover in plan.values():
                if any(len(claims[p.key]) > 1 or p.key in (used_n | used_o) for p in parts):
                    continue
                if x.key in used_o | used_n:
                    continue
                if kind == "split":
                    take("split", (x,), tuple(parts), cover * 0.9)
                else:
                    take("merged", tuple(parts), (x,), cover * 0.9)

    # 5. what is left
    for o in olds:
        if o.key not in used_o:
            out.append(Match("gone", (o,), (), 1.0, unsure.get(o.key, "")))
    for n in news:
        if n.key not in used_n:
            out.append(Match("new", (), (n,), 1.0, unsure.get(n.key, "")))
    return out


def _closest(sim: _Sim, items: list[Ident], pool: list[Ident]) -> list[float]:
    """For each unit, its best similarity to any unit of the pool."""
    index: dict[tuple, list[int]] = defaultdict(list)
    for k, p in enumerate(pool):
        for s in sim.full(p):
            index[s].append(k)
    best = []
    for i in items:
        hits = Counter(k for s in sim.full(i) for k in _posting(index, s))
        best.append(
            max(
                (_jaccard(sim.full(i), sim.full(pool[k])) for k, _ in hits.most_common(5)),
                default=0.0,
            )
        )
    return best


def _posting(index: dict, shingle: tuple) -> list[int]:
    found = index.get(shingle, [])
    return found if len(found) <= 50 else []  # a shingle in many units says little


def _weighty(i: Ident) -> bool:
    """Whether a body is long enough, or a binary file's content, to be an identity of its own."""
    if i.body_text:
        return len(_tokens(i.body_text)) >= MIN_BODY
    return i.kind == "file" and i.body != _hash(b"")


def _moved(matches: list[Match]):
    for m in matches:
        if m.kind in ("moved", "renamed", "moved-and-edited") and len(m.olds) == len(m.news) == 1:
            yield m.old, m.new


def _contained(part: frozenset, whole: frozenset) -> float:
    return len(part & whole) / len(part)


def _exact(lo: list[Ident], ln: list[Ident]) -> tuple[list[tuple[Ident, Ident]], bool]:
    """Pair units with one body without guessing. The flag says a tie was broken."""
    if len(lo) == 1 and len(ln) == 1:
        return [(lo[0], ln[0])], False
    so, sn = defaultdict(list), defaultdict(list)
    for o in lo:
        so[o.sig].append(o)
    for n in ln:
        sn[n.sig].append(n)
    return [(so[s][0], sn[s][0]) for s in so if len(so[s]) == 1 and len(sn.get(s, ())) == 1], True


def _exact_kind(o: Ident, n: Ident) -> tuple[str, tuple[Ident, ...], tuple[Ident, ...]]:
    if o.sig == n.sig:
        return "moved", (o,), (n,)
    if o.label != n.label:
        return "renamed", (o,), (n,)
    return "moved-and-edited", (o,), (n,)  # the same body and name, a signature that changed


# --- notes ---------------------------------------------------------------------------------


def _call(i: Ident | None) -> str:
    """A unit as it is written, from its name on: `clamp(value, low, high)`."""
    if i is None:
        return ""
    if i.kind == "file":
        return i.path
    text = " ".join(i.sig_text.split())
    at = re.search(rf"(?<!\w){re.escape(i.label)}(?!\w)", text)
    return (text[at.start() :] if at else text).rstrip(" :{") or i.label


def _ref(i: Ident | None) -> str:
    return i.ref if i else ""


def _names(items: tuple[Ident, ...]) -> str:
    return ", ".join(_call(i) for i in items)


def _added(repo: str, base: str, tip: str) -> tuple[set[str], str]:
    """The words, and the text, of the lines a branch added."""
    diff = git(repo, "diff", "-U0", "--no-color", "--no-renames", base, tip)
    lines = [x[1:] for x in diff.splitlines() if x.startswith("+") and not x.startswith("+++")]
    text = "\n".join(lines)
    return set(_WORD.findall(text)), text


def _mentions(i: Ident, words: set[str], text: str) -> bool:
    if i.kind == "file":
        return i.path in text or i.path.rpartition("/")[2] in text
    return i.label in words
