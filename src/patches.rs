//! Patches that are found by a marker in the text, not by a path and a name.
//!
//! A patch is marked by the words `quilt:patch ID` anywhere inside the function, normally in its
//! doc comment or on a comment line in its stand-in body, where ID is made of letters, digits,
//! `-`, `_` and `.`. `quilt:patch ID for BRANCH` also names the branch that is to fill it. The
//! marker is plain text, so it works in any language's comment syntax and quilt has no code per
//! language.
//!
//! The patch's identity is its ID. Wherever the marker moves, the patch is there. A patch is open
//! while a marker is present and filled once a branch has removed it.
//!
//! Markers are found by searching the text of a tree with `git grep`, so any branch can be read
//! without a checkout. The unit finder is used only to say which function holds a marker, for a
//! message. Where the file has no grammar, or the marker is outside any function, the answer is
//! the file and line.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, Mutex};

use regex::Regex;
use serde_json::{Value, json};

use crate::error::Result;
use crate::git::{lossy, marked_generated, raw};
use crate::locks::Held;
use crate::units;

/// A lock on this surface assigns a patch, by ID, to a branch.
pub const PATCH: &str = "patch:";
pub use crate::units::WORD;
use crate::units::{AFTER, ID};
static VALID: LazyLock<Regex> = LazyLock::new(|| Regex::new(&format!("^{ID}$")).unwrap());

#[derive(Debug, Clone)]
pub struct Mark {
    pub id: String,
    pub path: String,
    pub line: usize,
    /// The branch the marker itself names, if any.
    pub branch: Option<String>,
    /// `... for BRANCH generated`: a stand-in written by an outline step.
    pub generated: bool,
}

pub fn valid(name: &str) -> bool {
    VALID.is_match(name)
}

/// Every marker in the tracked text of a commit or tree, in path and line order.
///
/// Searching a whole tree costs a read of every file, 0.15 to 0.25 s on a checkout of 7,000 files,
/// and a merge asks about five trees. A commit or tree never changes, so what was found for one
/// is kept: in memory for the rest of the run, and under `.git/quilt/marks/` for the next. A tree
/// that is not kept is worked out from a kept one that is close to it, searching only the files
/// that differ, and from nothing only when none is close.
pub fn find(repo: &str, rev: &str) -> Result<Vec<Mark>> {
    if !is_object_id(rev) {
        return scan(repo, rev, None);
    }
    let key = (repo.to_string(), rev.to_string());
    if let Some(found) = held(&MEMO).get(&key) {
        return Ok(found.clone());
    }
    let dir = cache_dir(repo);
    let found = match dir.as_deref().and_then(|d| recall(d, rev)) {
        Some(found) => found,
        None => {
            let found = nearby(repo, rev, dir.as_deref())?;
            let found = match found {
                Some(found) => found,
                None => scan(repo, rev, None)?,
            };
            if let Some(dir) = &dir {
                remember(dir, rev, &found);
            }
            found
        }
    };
    held(&MEMO).insert(key, found.clone());
    Ok(found)
}

type Memo = Mutex<HashMap<(String, String), Vec<Mark>>>;
static MEMO: LazyLock<Memo> = LazyLock::new(|| Mutex::new(HashMap::new()));

fn held(memo: &Memo) -> std::sync::MutexGuard<'_, HashMap<(String, String), Vec<Mark>>> {
    memo.lock().unwrap_or_else(|e| e.into_inner())
}

/// A full object name, which says what it names for good.
fn is_object_id(rev: &str) -> bool {
    matches!(rev.len(), 40 | 64) && rev.bytes().all(|b| b.is_ascii_hexdigit())
}

/// Bump when what is kept, or how it is worked out, changes.
const MARKS: &str = "marks-v1";
/// How many changed files make a search of the whole tree the better way.
const NEAR: usize = 400;
/// The newest kept results that are tried as a starting point.
const TRIED: usize = 2;
/// How many results are kept on disk before the oldest are dropped.
const KEPT: usize = 64;

fn cache_dir(repo: &str) -> Option<PathBuf> {
    let dir = crate::view::views_dir(repo).ok()?.parent()?.join(MARKS);
    fs::create_dir_all(&dir).ok()?;
    Some(dir)
}

fn recall(dir: &Path, rev: &str) -> Option<Vec<Mark>> {
    let text = fs::read_to_string(dir.join(rev)).ok()?;
    let mut found = Vec::new();
    for row in text.lines() {
        let Ok(Value::Array(f)) = serde_json::from_str::<Value>(row) else {
            return None; // damaged: worked out again
        };
        found.push(Mark {
            id: f.first()?.as_str()?.to_string(),
            path: f.get(1)?.as_str()?.to_string(),
            line: f.get(2)?.as_u64()? as usize,
            branch: f.get(3)?.as_str().map(str::to_string),
            generated: f.get(4)?.as_bool()?,
        });
    }
    Some(found)
}

fn remember(dir: &Path, rev: &str, found: &[Mark]) {
    let mut text = String::new();
    for m in found {
        text.push_str(&json!([m.id, m.path, m.line, m.branch, m.generated]).to_string());
        text.push('\n');
    }
    // Written aside and renamed, so that a run beside this one never reads half a file.
    let Ok(mut aside) = tempfile::NamedTempFile::new_in(dir) else {
        return;
    };
    if aside.write_all(text.as_bytes()).is_err() || aside.persist(dir.join(rev)).is_err() {
        return;
    }
    let mut all: Vec<(std::time::SystemTime, PathBuf)> = fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|e| Some((e.metadata().ok()?.modified().ok()?, e.path())))
        .collect();
    if all.len() > KEPT {
        all.sort();
        for (_, old) in &all[..all.len() - KEPT / 2] {
            let _ = fs::remove_file(old);
        }
    }
}

/// The markers of `rev`, from a kept result for a tree that differs from it in few files: the kept
/// markers of the files that did not change, and a search of the files that did. None when no kept
/// result is close, or when what differs includes an attributes file, which can change what a path
/// is marked as.
fn nearby(repo: &str, rev: &str, dir: Option<&Path>) -> Result<Option<Vec<Mark>>> {
    let Some(dir) = dir else {
        return Ok(None);
    };
    let mut kept: Vec<(std::time::SystemTime, String)> = fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|e| {
            let name = e.file_name().to_string_lossy().to_string();
            Some((e.metadata().ok()?.modified().ok()?, name)).filter(|(_, n)| is_object_id(n))
        })
        .collect();
    kept.sort();
    for (_, base) in kept.iter().rev().take(TRIED) {
        let Ok(out) = raw(
            repo,
            &[
                "diff-tree",
                "-r",
                "-z",
                "--name-only",
                "--no-renames",
                base,
                rev,
            ],
        ) else {
            continue; // the object is gone
        };
        let changed: BTreeSet<String> = lossy(&out)
            .split('\0')
            .filter(|p| !p.is_empty())
            .map(str::to_string)
            .collect();
        if changed.len() > NEAR || changed.iter().any(|p| p.ends_with(".gitattributes")) {
            continue;
        }
        let Some(mut found) = recall(dir, base) else {
            continue;
        };
        found.retain(|m| !changed.contains(&m.path));
        found.extend(scan(repo, rev, Some(&changed))?);
        found.sort_by(|a, b| (&a.path, a.line).cmp(&(&b.path, b.line)));
        return Ok(Some(found));
    }
    Ok(None)
}

/// Search the tree of `rev`, or only `paths` in it, with `git grep`.
fn scan(repo: &str, rev: &str, paths: Option<&BTreeSet<String>>) -> Result<Vec<Mark>> {
    let mut found = Vec::new();
    let specs: Vec<Vec<String>> = match paths {
        None => vec![vec![]],
        Some(paths) => paths
            .iter()
            .map(|p| format!(":(literal){p}"))
            .collect::<Vec<_>>()
            .chunks(200)
            .map(<[String]>::to_vec)
            .collect(),
    };
    for spec in &specs {
        let mut args = vec![
            "grep",
            "-z",
            "-n",
            "-I",
            "--no-color",
            "-F",
            "-e",
            WORD,
            rev,
            "--",
        ];
        args.extend(spec.iter().map(String::as_str));
        let out = match raw(repo, &args) {
            Ok(out) => lossy(&out),
            Err(error) if error.is_silent() => continue,
            Err(error) => return Err(error),
        };
        marks_in(&out, rev, &mut found);
    }
    let paths: BTreeSet<String> = found.iter().map(|m| m.path.clone()).collect();
    let skip = marked_generated(repo, rev, &paths);
    found.retain(|m| !skip.contains(&m.path) && !is_plan_file(&m.path));
    Ok(found)
}

/// The markers in the output of `git grep -z -n` over `rev`, added to `found`.
fn marks_in(out: &str, rev: &str, found: &mut Vec<Mark>) {
    for row in out.split('\n') {
        if row.is_empty() {
            continue;
        }
        let mut parts = row.splitn(3, '\0');
        let (Some(place), Some(line), Some(text)) = (parts.next(), parts.next(), parts.next())
        else {
            continue;
        };
        let path = place.get(rev.len() + 1..).unwrap_or(place);
        for (at, _) in text.match_indices(WORD) {
            if let Some(before) = text[..at].chars().next_back()
                && (before == '`' || before.is_alphanumeric() || before == '_')
            {
                continue;
            }
            if let Some(m) = AFTER.captures(&text[at + WORD.len()..]) {
                found.push(Mark {
                    id: m[1].to_string(),
                    path: path.to_string(),
                    line: line.parse().unwrap_or(0),
                    branch: m
                        .get(2)
                        .map(|b| b.as_str().trim_end_matches('.').to_string()),
                    generated: m.get(3).is_some(),
                });
            }
        }
    }
}

/// A plan file or a declare script, which write markers as text and hold none.
pub fn is_plan_file(path: &str) -> bool {
    let parts: Vec<&str> = path.split('/').collect();
    let name = parts.last().copied().unwrap_or("");
    parts[..parts.len() - 1].contains(&"plans")
        || name.starts_with("declare")
        || name.ends_with(".plan.toml")
}

/// The branch each patch is assigned to by the plan file, from the locks.
pub fn owners(held: &Held) -> BTreeMap<String, String> {
    held.values()
        .filter(|(lock, _)| lock.surface.starts_with(PATCH))
        .map(|(lock, _)| (lock.surface[PATCH.len()..].to_string(), lock.holder.clone()))
        .collect()
}

/// Who the patch is for: the marker's own `for`, else the plan file's assignment.
///
/// A patch released with `git quilt unlock --for BRANCH` is for no one, whatever its marker says.
pub fn owner(mark: &Mark, assigned: &BTreeMap<String, String>) -> Option<String> {
    if assigned.get(&mark.id).is_some_and(String::is_empty) {
        return None;
    }
    mark.branch
        .clone()
        .or_else(|| assigned.get(&mark.id).cloned())
}

/// Where a marker is, as `path::function` when the function is known, else `path:line`.
pub fn place(repo: &str, rev: &str, mark: &Mark) -> String {
    match function(repo, rev, mark) {
        Some(name) => format!("{}::{name}", mark.path),
        None => format!("{}:{}", mark.path, mark.line),
    }
}

fn function(repo: &str, rev: &str, mark: &Mark) -> Option<String> {
    let lang = units::language(&mark.path)?;
    let data = raw(repo, &["cat-file", "blob", &format!("{rev}:{}", mark.path)]).ok()?;
    if data.len() > units::MAX_BYTES {
        return None;
    }
    let (tree, grammar) = units::parse(&lang, &data)?;
    let row = mark.line.checked_sub(1)?;
    let mut best: Option<(usize, String)> = None;
    for (node, _) in units::bodied(&grammar, tree.root_node(), &data) {
        let Some(name) = node.child_by_field_name("name") else {
            continue;
        };
        let mut first = node; // a doc comment above the function belongs to it
        while let Some(p) = first.prev_sibling() {
            if p.kind().contains("comment") || p.kind().contains("attribute") {
                first = p;
            } else {
                break;
            }
        }
        let size = node.end_byte() - node.start_byte();
        if first.start_position().row <= row
            && row <= node.end_position().row
            && best.as_ref().is_none_or(|(s, _)| size < *s)
        {
            best = Some((
                size,
                units::label(&data[name.start_byte()..name.end_byte()]),
            ));
        }
    }
    best.map(|(_, name)| name)
}

/// What a branch did to patches that belong to other branches, one message each.
///
/// `head` is the branch it merges into and `tip` is its own last commit. A marker that the target
/// also dropped is not this branch's doing.
pub fn removed_from_others(repo: &str, name: &str, head: &str, tip: &str) -> Result<Vec<String>> {
    let given = owners(&crate::locks::held(repo)?);
    let start = crate::git::git(repo, &["merge-base", head, tip])?
        .trim()
        .to_string();
    let was = find(repo, &start)?;
    if was.is_empty() {
        return Ok(vec![]);
    }
    let tip_ids: BTreeSet<String> = find(repo, tip)?.into_iter().map(|m| m.id).collect();
    let mut gone: BTreeMap<String, Mark> = BTreeMap::new();
    for m in &was {
        if !tip_ids.contains(&m.id) {
            gone.insert(m.id.clone(), m.clone());
        }
    }
    if !gone.is_empty() {
        let on_head: BTreeSet<String> = find(repo, head)?.into_iter().map(|m| m.id).collect();
        gone.retain(|id, _| on_head.contains(id));
    }
    let mut out = Vec::new();
    for (id, mark) in &gone {
        if let Some(who) = owner(mark, &given)
            && who != name
        {
            out.push(format!(
                "'{name}' removed the patch {id} ({}), which belongs to '{who}'. Put its `{WORD} {id}` line back, or ask whoever started the plan to release it with `git quilt unlock --for {who}`.",
                place(repo, &start, mark)
            ));
        }
    }
    Ok(out)
}

/// Release every patch whose marker says `for BRANCH`, on any branch. Returns their IDs.
///
/// The marker is text in the source, so it is not edited. A lock held by no one is recorded
/// instead, and the patch is then open and for no branch.
pub fn release_marked(repo: &str, branch: &str) -> Result<Vec<String>> {
    let heads = crate::git::git(
        repo,
        &["for-each-ref", "--format=%(objectname)", "refs/heads"],
    )?;
    let mut ids = BTreeSet::new();
    for head in heads.split_whitespace() {
        for m in find(repo, head)? {
            if m.branch.as_deref() == Some(branch) {
                ids.insert(m.id);
            }
        }
    }
    let held = crate::locks::held(repo)?;
    let ids: Vec<String> = ids
        .into_iter()
        .filter(|i| {
            held.get(&format!("{PATCH}{i}"))
                .is_none_or(|(lock, _)| lock.by != crate::locks::RELEASED)
        })
        .collect();
    for id in &ids {
        crate::locks::take(
            repo,
            "",
            &[format!("{PATCH}{id}")],
            crate::locks::RELEASED,
            None,
        )?;
    }
    Ok(ids)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_marker_must_end_its_line() {
        let ok = AFTER.captures(" slug.fill for fill-slug  ").unwrap();
        assert_eq!(&ok[1], "slug.fill");
        assert_eq!(&ok[2], "fill-slug");
        assert!(AFTER.captures(" slug.fill is a thing").is_none());
        assert!(AFTER.captures(" a */").is_some());
    }

    #[test]
    fn ids_follow_the_rule() {
        assert!(valid("search.index") && valid("a-b_c"));
        assert!(!valid("a b") && !valid("-a") && !valid(""));
    }

    #[test]
    fn plan_files_hold_no_patch() {
        assert!(is_plan_file("plans/x.sh") && is_plan_file("tools/declare.sh"));
        assert!(is_plan_file("a/b.plan.toml") && !is_plan_file("src/lib.rs"));
    }
}
