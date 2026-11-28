//! Split a source file into units without any per-language code.
//!
//! A unit is any syntax node that has both a name and a body. Those two field names are shared
//! by the tree-sitter grammars for most languages, so the rule is read off the grammar instead of
//! being written once per language. A node with a body and a `type` but no name (a Rust `impl`
//! block) is a container labelled by its type.
//!
//! Each unit has an edge (the text before its body: name, parameters, return type) and an
//! interior (the body, with nested units cut out). Text that belongs to no unit, such as imports,
//! is the file's own unit under the empty path. That loose text is also kept as a set of lines,
//! because it behaves as a list of entries and not as a body.
//!
//! Grammars come from `tree-sitter-language-pack`. A language the pack does not know, or cannot
//! load, gives no units, and the file is then one unit: the coarse fallback.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::rc::Rc;
use std::sync::LazyLock;

use regex::Regex;
use serde::Serialize;
use sha1::{Digest, Sha1};
use streaming_iterator::StreamingIterator;
use tree_sitter::{Language, Node, Parser, Query, QueryCursor, Tree};

pub const TOP: &str = "";
pub const MAX_BYTES: usize = 1_000_000;
pub const WORD: &str = "quilt:patch";
pub const ID: &str = r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?";

// The marker ends its line, but for whatever closes the comment. So a sentence that only
// mentions the words ("a quilt:patch marker for the reader") is not taken for a marker. The part
// after the words is matched here; that the words are not preceded by a backtick or a word
// character is checked where they are found, since this engine has no look-behind.
pub static AFTER: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(&format!(
        r#"^[ \t]+({ID})(?:[ \t]+for[ \t]+([A-Za-z0-9][A-Za-z0-9._-]*)([ \t]+generated\b)?)?[ \t]*(?:\*/|-->|"{{3}}|'{{3}})?[ \t]*\r?$"#
    ))
    .unwrap()
});

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Unit {
    pub edge: String,
    pub interior: String,
    /// Only the file's own unit carries its lines.
    pub lines: BTreeSet<String>,
    /// The edge less all whitespace: tells a change of layout from a real one.
    pub tokens: String,
}

pub type Units = BTreeMap<String, Unit>;

struct Found {
    label: String,
    kind: String,
    start: usize,
    end: usize,
    body_start: usize,
    parent: Option<usize>,
    /// Zero-based rows of the unit's first and last line and of the line its body starts on.
    rows: (usize, usize, usize),
}

pub struct Grammar {
    pub language: Language,
    pub query: Option<Query>,
}

thread_local! {
    static GRAMMARS: RefCell<HashMap<String, Option<Rc<Grammar>>>> = RefCell::new(HashMap::new());
}

/// The grammar for a path, or None when there is none.
pub fn language(path: &str) -> Option<String> {
    tree_sitter_language_pack::detect_language_from_path(path).map(str::to_string)
}

fn grammar(lang: &str) -> Option<Rc<Grammar>> {
    GRAMMARS.with(|cache| {
        cache
            .borrow_mut()
            .entry(lang.to_string())
            .or_insert_with(|| {
                let language = tree_sitter_language_pack::get_language(lang).ok()?;
                // Every node with a body, or none when the grammar has no such field.
                let query = Query::new(&language, "(_ body: (_) @body) @unit").ok();
                Some(Rc::new(Grammar { language, query }))
            })
            .clone()
    })
}

/// Parse `data` as `lang`, or None when the grammar cannot be loaded.
pub fn parse(lang: &str, data: &[u8]) -> Option<(Tree, Rc<Grammar>)> {
    let grammar = grammar(lang)?;
    let mut parser = Parser::new();
    parser.set_language(&grammar.language).ok()?;
    let tree = parser.parse(data, None)?;
    Some((tree, grammar))
}

/// Every node with a body, with that body.
pub fn bodied<'t>(grammar: &Grammar, root: Node<'t>, data: &[u8]) -> Vec<(Node<'t>, Node<'t>)> {
    let Some(query) = &grammar.query else {
        return vec![];
    };
    let names = query.capture_names();
    let unit_at = names.iter().position(|n| *n == "unit");
    let body_at = names.iter().position(|n| *n == "body");
    let (Some(unit_at), Some(body_at)) = (unit_at, body_at) else {
        return vec![];
    };
    let mut cursor = QueryCursor::new();
    let mut matches = cursor.matches(query, root, data);
    let mut out = vec![];
    while let Some(found) = matches.next() {
        let unit = found
            .captures()
            .iter()
            .find(|c| c.index as usize == unit_at);
        let body = found
            .captures()
            .iter()
            .find(|c| c.index as usize == body_at);
        if let (Some(unit), Some(body)) = (unit, body) {
            out.push((unit.node, body.node));
        }
    }
    out
}

/// The units of a file in source order, each with its path, or None when the file can only be one
/// unit.
fn find(path: &str, data: &[u8]) -> Option<(Vec<Found>, Vec<String>)> {
    let lang = language(path)?;
    if data.len() > MAX_BYTES {
        return None;
    }
    let (tree, grammar) = parse(&lang, data)?;

    let mut found: Vec<Found> = Vec::new();
    let mut seen: BTreeSet<(usize, usize)> = BTreeSet::new();
    for (node, body) in bodied(&grammar, tree.root_node(), data) {
        let name = node
            .child_by_field_name("name")
            .or_else(|| node.child_by_field_name("type"));
        let Some(name) = name else { continue };
        if !seen.insert((node.start_byte(), node.end_byte())) {
            continue;
        }
        found.push(Found {
            label: label(&data[name.start_byte()..name.end_byte()]),
            kind: node.kind().to_string(),
            start: node.start_byte(),
            end: node.end_byte(),
            body_start: body.start_byte(),
            parent: None,
            rows: (
                node.start_position().row,
                last_row(node),
                body.start_position().row,
            ),
        });
    }

    found.sort_by_key(|f| (f.start, std::cmp::Reverse(f.end)));
    let mut open: Vec<usize> = Vec::new(); // the units enclosing the current one, outermost first
    for i in 0..found.len() {
        while let Some(&top) = open.last() {
            if found[top].end <= found[i].start {
                open.pop();
            } else {
                break;
            }
        }
        found[i].parent = open.last().copied();
        open.push(i);
    }

    let mut paths: Vec<String> = Vec::with_capacity(found.len());
    let mut taken: BTreeSet<String> = BTreeSet::new();
    for f in &found {
        let base = match f.parent {
            Some(p) => format!("{}.{}", paths[p], f.label),
            None => f.label.clone(),
        };
        let mut path = base.clone();
        let mut n = 1;
        while taken.contains(&path) {
            n += 1;
            path = format!("{base}#{n}");
        }
        taken.insert(path.clone());
        paths.push(path);
    }
    Some((found, paths))
}

/// The row of the last line a node covers: a node that ends at the start of a line stops on the
/// line before it.
fn last_row(node: Node) -> usize {
    let end = node.end_position();
    let start = node.start_position();
    if end.column == 0 && end.row > start.row {
        end.row - 1
    } else {
        end.row
    }
}

/// Map unit path to unit, or None when the file can only be one unit.
pub fn units(path: &str, data: &[u8]) -> Option<Units> {
    let (found, paths) = find(path, data)?;
    let mut children: Vec<Vec<(usize, usize)>> = vec![vec![]; found.len()];
    let mut top: Vec<(usize, usize)> = vec![];
    for f in &found {
        match f.parent {
            Some(p) => children[p].push((f.start, f.end)),
            None => top.push((f.start, f.end)),
        }
    }
    let mut out = Units::new();
    for (i, f) in found.iter().enumerate() {
        let edge = unmarked(&data[f.start..f.body_start]);
        let flat: String = String::from_utf8_lossy(&edge)
            .chars()
            .filter(|c| !is_space(*c))
            .collect();
        out.insert(
            paths[i].clone(),
            Unit {
                edge: hash(&edge),
                interior: hash(&without(data, f.body_start, f.end, &children[i])),
                lines: BTreeSet::new(),
                tokens: hash(flat.as_bytes()),
            },
        );
    }
    let loose = without(data, 0, data.len(), &top);
    let flat: Vec<u8> = loose
        .iter()
        .map(|b| if *b == 0 { b'\n' } else { *b })
        .collect();
    out.insert(
        TOP.to_string(),
        Unit {
            edge: String::new(),
            interior: hash(&loose),
            lines: lines(&flat).unwrap_or_default(),
            tokens: String::new(),
        },
    );
    Some(out)
}

/// One unit as quilt finds it, with where it lies in the file. Lines count from 1.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Located {
    pub name: String,
    /// The grammar's own name for the syntax node, or `file` for a whole file.
    pub kind: String,
    pub first_line: usize,
    pub last_line: usize,
    pub body_line: usize,
}

/// What quilt sees in one file.
#[derive(Debug, Serialize)]
pub struct Outline {
    pub path: String,
    /// The grammar quilt reads the file with, or None when there is none.
    pub language: Option<String>,
    /// True when the file is one unit in its own right: no grammar, one that cannot be loaded, or
    /// a file too large to read. A file with a grammar and no named unit has none, and its text is
    /// the loose text that quilt treats as a list.
    pub whole_file: bool,
    pub units: Vec<Located>,
}

/// The units of a file, in source order, as `git quilt units` prints them.
pub fn outline(path: &str, data: &[u8]) -> Outline {
    let language = language(path);
    let lines = String::from_utf8_lossy(data).lines().count().max(1);
    match find(path, data) {
        None => Outline {
            path: path.to_string(),
            language,
            whole_file: true,
            units: vec![Located {
                name: "<file>".to_string(),
                kind: "file".to_string(),
                first_line: 1,
                last_line: lines,
                body_line: 1,
            }],
        },
        Some((found, paths)) => Outline {
            path: path.to_string(),
            language,
            whole_file: false,
            units: found
                .iter()
                .zip(paths)
                .map(|(f, name)| Located {
                    name,
                    kind: f.kind.clone(),
                    first_line: f.rows.0 + 1,
                    last_line: f.rows.1 + 1,
                    body_line: f.rows.2 + 1,
                })
                .collect(),
        },
    }
}

/// The outline as text for a person: one line for each unit.
pub fn render_outline(outline: &Outline) -> String {
    let language = outline.language.as_deref().unwrap_or("no grammar");
    let head = match (outline.whole_file, outline.units.len()) {
        (true, _) => format!("{} ({language}): the whole file is one unit", outline.path),
        (false, 0) => format!(
            "{} ({language}): no units, so its text is one list of lines",
            outline.path
        ),
        (false, 1) => format!("{} ({language}): 1 unit", outline.path),
        (false, n) => format!("{} ({language}): {n} units", outline.path),
    };
    let width = outline
        .units
        .iter()
        .map(|u| u.name.len())
        .max()
        .unwrap_or(0);
    let kind = outline
        .units
        .iter()
        .map(|u| u.kind.len())
        .max()
        .unwrap_or(0);
    let mut lines = vec![head];
    for u in &outline.units {
        lines.push(format!(
            "  {:width$}  {:kind$}  lines {}-{}, body from line {}",
            u.name, u.kind, u.first_line, u.last_line, u.body_line
        ));
    }
    lines.join("\n")
}

/// The text before a body, less any line that holds only a patch marker.
///
/// Some grammars put a comment that stands before a body's first statement outside the body, so
/// in the text before it. Filling a patch deletes that line, and that is a change of body, not of
/// signature. A line counts only when nothing but comment punctuation stands before the marker,
/// so a signature that ends in a marker comment is still compared in full.
fn unmarked(edge: &[u8]) -> Vec<u8> {
    let text = String::from_utf8_lossy(edge);
    if !text.contains(WORD) {
        return edge.to_vec();
    }
    let mut kept = String::new();
    for line in text.split_inclusive('\n') {
        if !is_marker_line(line) {
            kept.push_str(line);
        }
    }
    kept.into_bytes()
}

fn is_marker_line(line: &str) -> bool {
    line.match_indices(WORD).any(|(at, _)| {
        let before = &line[..at];
        let glued = before
            .chars()
            .next_back()
            .is_some_and(|c| c == '`' || c.is_alphanumeric() || c == '_');
        let rest = line[at + WORD.len()..].trim_end_matches('\n');
        !glued && !before.chars().any(char::is_alphanumeric) && AFTER.is_match(rest)
    })
}

fn is_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// Python's `str.splitlines`.
fn split_lines(text: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let mut start = 0;
    let mut chars = text.char_indices().peekable();
    while let Some((i, c)) = chars.next() {
        let breaks = matches!(
            c,
            '\n' | '\r'
                | '\u{b}'
                | '\u{c}'
                | '\u{1c}'
                | '\u{1d}'
                | '\u{1e}'
                | '\u{85}'
                | '\u{2028}'
                | '\u{2029}'
        );
        if breaks {
            out.push(&text[start..i]);
            let mut next = i + c.len_utf8();
            if c == '\r' && matches!(chars.peek(), Some((_, '\n'))) {
                chars.next();
                next += 1;
            }
            start = next;
        }
    }
    if start < text.len() {
        out.push(&text[start..]);
    }
    out
}

/// The non-blank lines of a text, or None when it cannot be read as lines.
pub fn lines(data: &[u8]) -> Option<BTreeSet<String>> {
    if data.len() > MAX_BYTES || data[..data.len().min(8000)].contains(&0) {
        return None;
    }
    let text = String::from_utf8_lossy(data);
    Some(
        split_lines(&text)
            .into_iter()
            .map(|line| line.trim_matches(is_space))
            .filter(|line| !line.is_empty())
            .map(str::to_string)
            .collect(),
    )
}

/// A name as one line of at most 80 characters.
pub fn label(text: &[u8]) -> String {
    let text = String::from_utf8_lossy(text);
    text.split(|c: char| is_space(c))
        .filter(|w| !w.is_empty())
        .collect::<Vec<_>>()
        .join(" ")
        .chars()
        .take(80)
        .collect()
}

fn without(data: &[u8], start: usize, end: usize, holes: &[(usize, usize)]) -> Vec<u8> {
    let mut parts: Vec<&[u8]> = Vec::new();
    let mut at = start;
    for &(a, b) in holes {
        parts.push(&data[at..a.max(at)]);
        at = b;
    }
    parts.push(&data[at.min(end)..end]);
    parts.join(&0u8)
}

fn hash(data: &[u8]) -> String {
    let digest = Sha1::digest(data);
    digest.iter().map(|b| format!("{b:02x}")).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lines_split_as_python_does_and_drop_blanks() {
        let found = lines(b"a\r\n  b  \n\n\x0bc\xc2\x85d").unwrap();
        let want: BTreeSet<String> = ["a", "b", "c", "d"].iter().map(|s| s.to_string()).collect();
        assert_eq!(found, want);
    }

    #[test]
    fn binary_or_huge_text_has_no_lines() {
        assert!(lines(b"a\0b").is_none());
        assert!(lines(&vec![b'a'; MAX_BYTES + 1]).is_none());
    }

    #[test]
    fn a_label_is_one_line_of_at_most_eighty_characters() {
        assert_eq!(label(b"fn   add\n(a)"), "fn add (a)");
        assert_eq!(label("x".repeat(200).as_bytes()).len(), 80);
    }

    #[test]
    fn holes_are_cut_out_and_joined_by_a_nul() {
        assert_eq!(
            without(b"0123456789", 0, 10, &[(2, 4), (6, 8)]),
            b"01\x0045\x0089"
        );
    }

    #[test]
    fn a_file_with_no_grammar_is_one_unit() {
        assert!(units("notes.xyz-unknown", b"text").is_none());
    }

    #[test]
    fn an_outline_gives_lines_and_the_whole_file_when_there_is_no_grammar() {
        let found = outline("a.py", b"class A:\n    def f(self):\n        return 1\n");
        let names: Vec<&str> = found.units.iter().map(|u| u.name.as_str()).collect();
        assert_eq!(names, ["A", "A.f"]);
        assert_eq!(
            (found.units[1].first_line, found.units[1].last_line),
            (2, 3)
        );
        assert_eq!(found.units[1].body_line, 3);
        let whole = outline("notes.xyz-unknown", b"a\nb\n");
        assert!(whole.whole_file && whole.units.len() == 1);
        assert_eq!(whole.units[0].last_line, 2);
    }
}
