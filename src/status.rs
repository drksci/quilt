//! What is in flight: each task, what it touches, and where tasks overlap.
//!
//! Also the first look at a repository, which reports what quilt found there and writes nothing.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::sync::LazyLock;

use regex::Regex;
use serde::Serialize;

use crate::error::Result;
use crate::git::{Blobs, Commit, attempt, changes, git, raw};
use crate::locks::{self, Lock, PERSON};
use crate::survey::{self, Cache, DERIVED, LIST, Report, Touched, collides};
use crate::units::{TOP, units};
use crate::{patches, task, view};

#[derive(Debug, Clone, Serialize)]
pub struct PatchState {
    pub id: String,
    /// `path::function` when the function is known, else `path:line`.
    #[serde(rename = "where")]
    pub place: String,
    /// The branch it is for.
    pub assigned: Option<String>,
    /// Written by an outline step, not by a person.
    pub generated: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct TaskState {
    pub name: String,
    pub commit: String,
    /// Commits the task has that the main line does not.
    pub edits: usize,
    /// Commits its base has gained since the task began.
    pub behind: usize,
    /// The branch it merges into.
    pub onto: String,
    pub idle_seconds: i64,
    pub view: Option<String>,
    pub files: Vec<String>,
    /// Surface to kind.
    pub surfaces: BTreeMap<String, String>,
    /// Units whose signature it changes or removes.
    pub edges: Vec<String>,
    /// Those of `edges` that differ in layout only.
    pub layout: Vec<String>,
    /// Patches still open on the branch.
    pub patches: Vec<PatchState>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Overlap {
    pub surface: String,
    pub kind: String,
    pub tasks: Vec<String>,
    /// False when the kind's rule lets both changes stand.
    pub collides: bool,
    /// What the merge will do, in words.
    pub verdict: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct Status {
    pub head: String,
    pub branch: String,
    pub tasks: Vec<TaskState>,
    pub overlaps: Vec<Overlap>,
    pub locks: Vec<Lock>,
    /// A function assigned to a branch is a patch: not written yet, open, or being filled.
    pub holes: BTreeMap<String, String>,
    /// Whether a command in a view has a localhost of its own: "private" or "shared". Empty when
    /// no branch has a view, since finding out costs a moment.
    pub ports: String,
    /// Branches with no commit of their own yet whose view has a command in it: one that is
    /// running, or one that was cut off before it could save.
    pub unsaved: Vec<String>,
}

/// The paths on which Git cannot merge two branches, by the pair, or None where it cannot say.
type Conflicts = BTreeMap<(String, String), Option<BTreeSet<String>>>;

/// The branch the main checkout is on: the main line.
pub fn branch_of(repo: &str) -> String {
    let named = || -> Result<String> {
        let main = view::main_checkout(repo)?;
        git(
            &main.to_string_lossy(),
            &["symbolic-ref", "--short", "-q", "HEAD"],
        )
    };
    named()
        .map(|b| b.trim().to_string())
        .unwrap_or_else(|_| "detached".into())
}

/// Everything in flight, or with `only` a single branch, which is quicker.
pub fn status(repo: &str, only: Option<&str>) -> Result<Status> {
    let main = view::main_checkout(repo)?.to_string_lossy().to_string();
    let head = git(&main, &["rev-parse", "HEAD"])?.trim().to_string();
    let mut out = Status {
        head: head.clone(),
        branch: branch_of(repo),
        tasks: vec![],
        overlaps: vec![],
        locks: vec![],
        holes: BTreeMap::new(),
        ports: String::new(),
        unsaved: vec![],
    };
    // Work in flight is every local branch with commits the main line does not have.
    let listed = task::unmerged(repo, &head)?;
    let mut touched: Vec<(String, Touched)> = Vec::new();
    // What the branch a task was started from has gained since: those changes are not in the
    // task, so they can collide with it. Task to its parent and what the parent gained.
    let mut gained: BTreeMap<String, (String, Touched)> = BTreeMap::new();
    let mut deleted: BTreeMap<String, BTreeSet<String>> = BTreeMap::new(); // files each removes
    let held = locks::held(repo)?;
    let given = patches::owners(&held);
    {
        let mut blobs = Blobs::new(repo)?;
        let mut cache = Cache::new();
        for line in listed.lines() {
            let mut fields = line.split_whitespace();
            let (Some(name), Some(commit), Some(when)) =
                (fields.next(), fields.next(), fields.next())
            else {
                continue;
            };
            let name = name.strip_prefix(task::REFS).unwrap_or(name);
            if only.is_some_and(|o| o != name) {
                continue;
            }
            // A branch is measured against the branch it was started from.
            let onto = task::parent(repo, name)?;
            let under = match &onto {
                Some(branch) => task::tip(repo, branch)?.unwrap_or_else(|| head.clone()),
                None => head.clone(),
            };
            let start = git(repo, &["merge-base", &under, commit])?
                .trim()
                .to_string();
            let changed = changes(repo, &start, commit)?;
            let found = survey::touched_by(
                &Commit {
                    sha: commit.to_string(),
                    changes: changed.clone(),
                },
                &mut blobs,
                &mut cache,
                &BTreeSet::new(),
                &mut Report::new(),
            )?;
            let behind = start != under;
            if let (Some(parent), true) = (&onto, behind) {
                let news = changes(repo, &start, &under)?;
                let fresh = survey::touched_by(
                    &Commit {
                        sha: under.clone(),
                        changes: news,
                    },
                    &mut blobs,
                    &mut cache,
                    &BTreeSet::new(),
                    &mut Report::new(),
                )?;
                gained.insert(name.to_string(), (parent.clone(), fresh));
            }
            let count = |range: String| -> Result<usize> {
                Ok(git(repo, &["rev-list", "--count", &range])?
                    .trim()
                    .parse()
                    .unwrap_or(0))
            };
            deleted.insert(
                name.to_string(),
                changed
                    .iter()
                    .filter(|c| c.new.is_none())
                    .map(|c| c.path.clone())
                    .collect(),
            );
            let mut files: Vec<String> = changed.iter().map(|c| c.path.clone()).collect();
            files.sort();
            let mut marks = Vec::new();
            for m in patches::find(repo, commit)? {
                marks.push(PatchState {
                    id: m.id.clone(),
                    place: patches::place(repo, commit, &m),
                    assigned: patches::owner(&m, &given),
                    generated: m.generated,
                });
            }
            out.tasks.push(TaskState {
                name: name.to_string(),
                commit: commit.to_string(),
                edits: count(format!("{start}..{commit}"))?,
                behind: count(format!("{start}..{under}"))?,
                onto: onto.unwrap_or_else(|| out.branch.clone()),
                idle_seconds: (locks::now() - when.parse::<i64>().unwrap_or(0)).max(0),
                view: view::tier_of(repo, name)?,
                files,
                surfaces: found.units.clone(),
                edges: found.edge_changed.iter().cloned().collect(),
                layout: found.layout_only.iter().cloned().collect(),
                patches: marks,
            });
            touched.push((name.to_string(), found));
        }
    }

    out.locks = held.values().map(|(lock, _)| lock.clone()).collect();
    out.locks.sort_by(|a, b| a.surface.cmp(&b.surface));
    for lock in out.locks.clone() {
        if lock.by != PERSON && !lock.surface.starts_with(patches::PATCH) {
            let mine = out.tasks.iter().find(|t| t.name == lock.holder);
            let state = if mine.is_some_and(|t| t.surfaces.keys().any(|s| lock.covers(s))) {
                "being filled"
            } else {
                let parent = task::parent(repo, &lock.holder)?.unwrap_or_default();
                let at = task::tip(repo, &parent)?.unwrap_or_else(|| head.clone());
                if exists(repo, &at, &lock.surface) {
                    "open"
                } else {
                    "not written yet"
                }
            };
            out.holes.insert(lock.surface.clone(), state.to_string());
        }
    }
    let mut holders: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    for (name, t) in &touched {
        for surface in t.units.keys() {
            holders.entry(surface).or_default().push(name);
        }
    }
    // A branch that has fallen behind the branch it was started from is not one line of work with
    // it any more, for the surfaces that the parent has since changed and the branch changes too.
    let mut stale: BTreeSet<(&str, &str, &str)> = BTreeSet::new(); // parent, branch, surface
    for (name, (parent, fresh)) in &gained {
        let Some((_, mine)) = touched.iter().find(|(n, _)| n == name) else {
            continue;
        };
        if !touched.iter().any(|(n, _)| n == parent) {
            continue;
        }
        for surface in fresh.units.keys().filter(|u| mine.units.contains_key(*u)) {
            let held = holders.entry(surface).or_default();
            if !held.contains(&parent.as_str()) {
                held.push(parent);
            }
            stale.insert((parent, name, surface));
        }
    }
    let onto: BTreeMap<&str, &str> = out
        .tasks
        .iter()
        .map(|t| (t.name.as_str(), t.onto.as_str()))
        .collect();
    let under = |start: &str| -> BTreeSet<String> {
        let mut seen = BTreeSet::new();
        let mut name = start.to_string();
        while let Some(next) = onto.get(name.as_str()) {
            if !seen.insert(name.clone()) {
                break;
            }
            name = next.to_string();
        }
        seen
    };
    let find = |name: &str| &touched.iter().find(|(n, _)| n == name).expect("a task").1;
    let tips: BTreeMap<&str, &str> = out
        .tasks
        .iter()
        .map(|t| (t.name.as_str(), t.commit.as_str()))
        .collect();
    let views: BTreeMap<&str, bool> = out
        .tasks
        .iter()
        .map(|t| (t.name.as_str(), t.view.is_some()))
        .collect();
    let code_files: BTreeSet<&str> = touched
        .iter()
        .flat_map(|(_, t)| t.code_files.iter().map(String::as_str))
        .collect();
    let ancestors: RefCell<BTreeMap<(String, String), bool>> = RefCell::new(BTreeMap::new());
    let merges: RefCell<Conflicts> = RefCell::new(BTreeMap::new());
    // Whether branch n is part of branch m's work: its parent, or contained in it. A branch an
    // agent makes for itself inside its view points at, or behind, the agent's own branch. Of two
    // at the same commit the one with a view is the agent, else the first by name.
    let within = |n: &str, m: &str| -> bool {
        if under(m).contains(n) {
            return true;
        }
        if tips[n] == tips[m] {
            let keeper = [n, m]
                .into_iter()
                .min_by_key(|x| (!views[x], *x))
                .unwrap_or(m);
            return keeper == m;
        }
        let key = (n.to_string(), m.to_string());
        if let Some(found) = ancestors.borrow().get(&key) {
            return *found;
        }
        let code = attempt(
            repo,
            &["merge-base", "--is-ancestor", tips[n], tips[m]],
            &[],
        )
        .map_or(1, |(code, _)| code);
        ancestors.borrow_mut().insert(key, code == 0);
        code == 0
    };
    // The paths on which Git cannot merge two branches, or None where it cannot say.
    let conflicts = |a: &str, b: &str| -> Option<BTreeSet<String>> {
        let key = (a.to_string(), b.to_string());
        if let Some(found) = merges.borrow().get(&key) {
            return found.clone();
        }
        let found = attempt(
            repo,
            &[
                "merge-tree",
                "--write-tree",
                "--name-only",
                "--no-messages",
                tips[a],
                tips[b],
            ],
            &[],
        )
        .ok()
        .and_then(|(code, said)| {
            (code == 0 || code == 1)
                .then(|| said.trim().lines().skip(1).map(str::to_string).collect())
        });
        merges.borrow_mut().insert(key, found.clone());
        found
    };
    for (surface, names) in &holders {
        // A branch and the branch it was started from are one line of work, not two.
        let names: Vec<&str> = names
            .iter()
            .copied()
            .filter(|n| {
                !names
                    .iter()
                    .any(|m| n != m && within(n, m) && !stale.contains(&(*n, *m, *surface)))
            })
            .collect();
        if names.len() < 2 {
            continue;
        }
        let pairs: Vec<(&str, &str)> = names
            .iter()
            .enumerate()
            .flat_map(|(i, a)| names[i + 1..].iter().map(move |b| (*a, *b)))
            .collect();
        // What a branch changed on this surface, for a comparison with `other`: a parent that the
        // other has fallen behind is taken for what it has gained since.
        let side = |n: &str, other: &str| -> &Touched {
            match gained.get(other) {
                Some((_, fresh)) if stale.contains(&(n, other, *surface)) => fresh,
                _ => find(n),
            }
        };
        let mut clash = pairs
            .iter()
            .any(|(a, b)| collides(surface, side(b, a), side(a, b)));
        let kind = names
            .iter()
            .find_map(|n| find(n).units.get(*surface))
            .or_else(|| gained.values().find_map(|(_, f)| f.units.get(*surface)))
            .cloned()
            .unwrap_or_default();
        let mut verdict = if clash {
            "collide".to_string()
        } else {
            stands(&kind).to_string()
        };
        let path = surface.split("::").next().unwrap_or(surface);
        // Where the kind's rule is not what the merge does, ask Git: loose text in a code file is
        // merged by Git alone, and a file one branch removes may have been renamed.
        let gone_in = |n: &&str| deleted.get(*n).is_some_and(|d| d.contains(path));
        let removed = names.iter().any(gone_in) && !names.iter().all(gone_in);
        if kind != DERIVED
            && (removed || (surface.ends_with("::<top>") && code_files.contains(path)))
        {
            let found: Vec<Option<BTreeSet<String>>> =
                pairs.iter().map(|(a, b)| conflicts(a, b)).collect();
            if found.iter().all(Option::is_some) {
                clash = found.iter().flatten().any(|c| c.contains(path));
                verdict = if clash {
                    "collide"
                } else if removed {
                    "merge follows the rename"
                } else {
                    "merge is clean, as the edits are apart"
                }
                .to_string();
            }
        }
        out.overlaps.push(Overlap {
            surface: surface.to_string(),
            kind,
            tasks: names.iter().map(|n| n.to_string()).collect(),
            collides: clash,
            verdict,
        });
    }
    let shown: BTreeSet<&str> = out.tasks.iter().map(|t| t.name.as_str()).collect();
    out.unsaved = in_use(&view::views_dir(repo)?, "")
        .into_iter()
        .filter(|name| !shown.contains(name.as_str()) && only.is_none_or(|o| o == name))
        .collect();
    Ok(out)
}

/// The words in the code lines added between two commits: what the change mentions.
///
/// Only files that hold functions count. A word such as `get` or `request` in a changelog or a
/// document is prose, and would send a fill back for nothing.
pub fn words_added(repo: &str, old: &str, new: &str) -> Result<BTreeSet<String>> {
    let mut blobs = Blobs::new(repo)?;
    let mut code = Vec::new();
    for change in changes(repo, old, new)? {
        let mut versions = Vec::new();
        for sha in [&change.old, &change.new].into_iter().flatten() {
            versions.push(blobs.read(sha)?);
        }
        let slices: Vec<&[u8]> = versions.iter().map(Vec::as_slice).collect();
        if survey::file_kind(&change.path, &slices) == survey::CODE {
            code.push(change);
        }
    }
    let found = survey::touched_by(
        &Commit {
            sha: new.to_string(),
            changes: code,
        },
        &mut blobs,
        &mut Cache::new(),
        &BTreeSet::new(),
        &mut Report::new(),
    )?;
    Ok(found.mentions)
}

/// The units whose signature changed or went away between two commits.
pub fn edges_between(repo: &str, old: &str, new: &str) -> Result<Vec<String>> {
    Ok(edge_changes(repo, old, new)?.0)
}

/// The units whose signature changed or went away between two commits, and those of them that
/// differ in layout only.
pub fn edge_changes(repo: &str, old: &str, new: &str) -> Result<(Vec<String>, Vec<String>)> {
    if old == new {
        return Ok((vec![], vec![]));
    }
    let mut blobs = Blobs::new(repo)?;
    let found = survey::touched_by(
        &Commit {
            sha: new.to_string(),
            changes: changes(repo, old, new)?,
        },
        &mut blobs,
        &mut Cache::new(),
        &BTreeSet::new(),
        &mut Report::new(),
    )?;
    Ok((
        found.edge_changed.into_iter().collect(),
        found.layout_only.into_iter().collect(),
    ))
}

/// The functions a branch only renamed or moved, as the old surface and the new one.
///
/// One unit removed and one added with exactly the same body (the text after the signature,
/// nested units apart), and no other removed or added unit with that body. That is as much as Git
/// can show of a rename. Anything less sure is left as a change to the old function.
pub fn renames(repo: &str, name: &str) -> Result<BTreeMap<String, String>> {
    let none = BTreeMap::new();
    let Some(tip) = task::tip(repo, name)? else {
        return Ok(none);
    };
    let under = match task::parent(repo, name)? {
        Some(onto) => task::tip(repo, &onto)?,
        None => {
            let main = view::main_checkout(repo)?.to_string_lossy().to_string();
            Some(git(&main, &["rev-parse", "HEAD"])?.trim().to_string())
        }
    };
    let Some(under) = under else {
        return Ok(none);
    };
    let start = git(repo, &["merge-base", &under, &tip])?.trim().to_string();
    let mut gone: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut came: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut blobs = Blobs::new(repo)?;
    let mut cache = Cache::new();
    let empty = crate::units::Units::new();
    for change in changes(repo, &start, &tip)? {
        let old = survey::read(&change.path, change.old.as_deref(), &mut blobs, &mut cache)?;
        let new = survey::read(&change.path, change.new.as_deref(), &mut blobs, &mut cache)?;
        let before = old
            .as_ref()
            .and_then(|o| o.units.as_ref())
            .unwrap_or(&empty);
        let after = new
            .as_ref()
            .and_then(|n| n.units.as_ref())
            .unwrap_or(&empty);
        for (unit, found) in before {
            if unit != TOP && !after.contains_key(unit) {
                gone.entry(found.interior.clone())
                    .or_default()
                    .push(format!("{}::{unit}", change.path));
            }
        }
        for (unit, found) in after {
            if unit != TOP && !before.contains_key(unit) {
                came.entry(found.interior.clone())
                    .or_default()
                    .push(format!("{}::{unit}", change.path));
            }
        }
    }
    Ok(gone
        .into_iter()
        .filter(|(body, was)| was.len() == 1 && came.get(body).is_some_and(|c| c.len() == 1))
        .map(|(body, was)| (was[0].clone(), came[&body][0].clone()))
        .collect())
}

/// Functions assigned to another branch that this branch renamed or moved, old to new.
pub fn followed(repo: &str, name: &str, found: &Status) -> Result<BTreeMap<String, String>> {
    let Some(mine) = found.tasks.iter().find(|t| t.name == name) else {
        return Ok(BTreeMap::new());
    };
    let held: BTreeSet<&str> = found
        .locks
        .iter()
        .filter(|k| k.by == locks::TASK && k.holder != name)
        .map(|k| k.surface.as_str())
        .collect();
    if !mine.surfaces.keys().any(|s| held.contains(s.as_str())) {
        return Ok(BTreeMap::new());
    }
    Ok(renames(repo, name)?
        .into_iter()
        .filter(|(old, _)| held.contains(old.as_str()))
        .collect())
}

/// What stands between a task and a clean merge, each with what to do about it.
pub fn concerns(repo: &str, task: &str, found: Option<&Status>) -> Result<Vec<String>> {
    let fresh;
    let found = match found {
        Some(f) => f,
        None => {
            fresh = status(repo, None)?;
            &fresh
        }
    };
    let Some(mine) = found.tasks.iter().find(|t| t.name == task) else {
        return Ok(vec![]);
    };
    let mut out = Vec::new();
    let seen = locks::last_seen(repo);
    let moved = followed(repo, task, found)?;
    for lock in &found.locks {
        let mut hit: Vec<&String> = mine
            .surfaces
            .keys()
            .filter(|s| {
                lock.covers(s)
                    && lock.holder != task
                    && !(lock.by == locks::TASK && **s == lock.surface && moved.contains_key(*s))
            })
            .collect();
        hit.sort();
        if !hit.is_empty() {
            let place: Vec<&str> = hit
                .iter()
                .take(3)
                .map(|s| s.strip_suffix("::<top>").unwrap_or(s))
                .collect();
            let held = if lock.by == PERSON {
                format!("locked by {}", lock.holder)
            } else {
                format!("assigned to '{}'", lock.holder)
            };
            let then = if lock.by == locks::TASK && lock.lapsed(seen(&lock.holder)) {
                format!(
                    "The assignment has lapsed, as '{}' has been idle for over {}: take it over with `git quilt assign --for {task} {}`, or ask for `git quilt unlock {}`.",
                    lock.holder,
                    age(locks::idle()),
                    lock.surface,
                    lock.surface
                )
            } else {
                format!("Undo it, or ask for `git quilt unlock {}`.", lock.surface)
            };
            out.push(format!(
                "{} is {held}, so this branch cannot merge with that change. {then}",
                place.join(", ")
            ));
        }
    }
    let into = if mine.onto == found.branch {
        found.head.clone()
    } else {
        task::tip(repo, &mine.onto)?.unwrap_or_else(|| found.head.clone())
    };
    out.extend(patches::removed_from_others(
        repo,
        task,
        &into,
        &mine.commit,
    )?);
    for o in &found.overlaps {
        if o.collides && o.tasks.iter().any(|t| t == task) {
            let others: Vec<String> = o
                .tasks
                .iter()
                .filter(|n| *n != task)
                .map(|n| format!("'{n}'"))
                .collect();
            out.push(format!(
                "{} is also changed by {}. The first to merge wins, and the other updates its branch with `git merge` inside its view.",
                o.surface,
                others.join(", ")
            ));
        }
    }
    Ok(out)
}

fn plural(n: usize) -> &'static str {
    if n == 1 { "" } else { "s" }
}

/// The branches whose view has the mark a command leaves while it runs, found under `dir`.
fn in_use(dir: &Path, prefix: &str) -> Vec<String> {
    let mut found = vec![];
    let Ok(entries) = fs::read_dir(dir) else {
        return found;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_dir() {
            continue;
        }
        let name = format!("{prefix}{}", entry.file_name().to_string_lossy());
        if path.join("synced.busy").exists() {
            found.push(name);
        } else if !path.join("tier").exists() {
            found.extend(in_use(&path, &format!("{name}/")));
        }
    }
    found.sort();
    found
}

pub fn render(s: &Status) -> String {
    let mut lines = vec![format!("{}  {}", s.branch, &s.head[..8.min(s.head.len())])];
    for name in &s.unsaved {
        lines.push(format!(
            "  {name}  nothing saved yet: a command is running in its view, or was cut off. \
             `git quilt run {name} -- true` saves what a cut-off command wrote."
        ));
    }
    if s.tasks.is_empty() && s.unsaved.is_empty() {
        lines.push("  no branches in flight. Start one with `git quilt switch BRANCH`.".into());
    }
    if s.tasks.is_empty() {
        lines.extend(locks_section(s));
        return lines.join("\n");
    }
    for (i, t) in s.tasks.iter().enumerate() {
        let last = i == s.tasks.len() - 1;
        let (fork, rail) = if last {
            ("└─", "  ")
        } else {
            ("├─", "│ ")
        };
        let mut notes = vec![
            format!("{} edit{}", t.edits, plural(t.edits)),
            format!("{} file{}", t.files.len(), plural(t.files.len())),
            format!("idle {}", age(t.idle_seconds)),
        ];
        if t.behind > 0 {
            notes.push(format!("{} behind", t.behind));
        }
        if let Some(tier) = &t.view {
            notes.push(format!("view: {tier}"));
            if !s.ports.is_empty() {
                notes.push(format!("{} ports", s.ports));
            }
        }
        let onto = if t.onto == s.branch {
            String::new()
        } else {
            format!(" (onto {})", t.onto)
        };
        lines.push(format!("{fork} {}{onto}  {}", t.name, notes.join(", ")));
        let shared: BTreeMap<&str, &Overlap> = s
            .overlaps
            .iter()
            .filter(|o| o.tasks.contains(&t.name))
            .map(|o| (o.surface.as_str(), o))
            .collect();
        for (surface, kind) in &t.surfaces {
            let mark = match shared.get(surface.as_str()) {
                Some(o) if o.collides => "!",
                Some(_) => "~",
                None => " ",
            };
            lines.push(format!("{rail}   {mark} {kind:<7} {surface}"));
        }
        for p in &t.patches {
            let who = p
                .assigned
                .as_ref()
                .map(|a| format!(", for {a}"))
                .unwrap_or_default();
            let made = if p.generated { ", generated" } else { "" };
            lines.push(format!(
                "{rail}     patch   {}  {}{who}{made}",
                p.id, p.place
            ));
        }
    }
    if s.overlaps.is_empty() {
        lines.push(String::new());
        lines.push("no two branches change the same file or function".into());
    } else {
        lines.push(String::new());
        lines.push("overlaps".into());
        for o in &s.overlaps {
            let verdict = if !o.verdict.is_empty() {
                o.verdict.as_str()
            } else if o.collides {
                "collide"
            } else {
                stands(&o.kind)
            };
            lines.push(format!(
                "  {} {}  {}  {verdict}",
                if o.collides { "!" } else { "~" },
                o.surface,
                o.tasks.join(", ")
            ));
        }
    }
    lines.extend(locks_section(s));
    lines.join("\n")
}

fn locks_section(s: &Status) -> Vec<String> {
    let mut out = Vec::new();
    let holes: Vec<&Lock> = s
        .locks
        .iter()
        .filter(|k| k.by != PERSON && !k.surface.starts_with(patches::PATCH))
        .collect();
    if !holes.is_empty() {
        out.push(String::new());
        out.push("patches".into());
        for k in holes {
            let state = s.holes.get(&k.surface).map_or("open", String::as_str);
            out.push(format!("  {}  {state}, for {}", k.surface, k.holder));
        }
    }
    let person: Vec<Lock> = s.locks.iter().filter(|k| k.by == PERSON).cloned().collect();
    let text = render_locks(&person, None);
    if !text.is_empty() {
        out.push(String::new());
        out.push("locked by a person".into());
        out.push(text);
    }
    out
}

/// The locks, one to a line. With `seen` (see `locks::last_seen`), an assignment whose branch has
/// been idle too long is marked as lapsed, which a fresh `assign` takes over.
pub fn render_locks(found: &[Lock], seen: Option<&dyn Fn(&str) -> i64>) -> String {
    found
        .iter()
        .map(|lock| {
            let who = if lock.by == PERSON {
                lock.holder.clone()
            } else if lock.by == locks::RELEASED {
                "released, for no one".to_string()
            } else {
                format!("for {}", lock.holder)
            };
            let mut line = format!(
                "  {}  {who}, {}",
                lock.surface,
                age((locks::now() - lock.since).max(0))
            );
            if let Some(seen) = seen
                && lock.by == locks::TASK
                && lock.lapsed(seen(&lock.holder))
            {
                line.push_str(&format!(
                    ", lapsed: idle for over {}. `git quilt assign --for BRANCH {}` takes it over",
                    age(locks::idle()),
                    lock.surface
                ));
            }
            line
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// Whether a surface is on the main line already.
fn exists(repo: &str, at: &str, surface: &str) -> bool {
    let (path, name) = match surface.split_once("::") {
        Some((p, n)) => (p, n),
        None => (surface, ""),
    };
    let Ok(data) = raw(repo, &["cat-file", "blob", &format!("{at}:{path}")]) else {
        return false;
    };
    name.is_empty() || units(path, &data).is_some_and(|u| u.contains_key(name))
}

fn stands(kind: &str) -> &'static str {
    if kind == DERIVED {
        "regenerated, not merged"
    } else if kind == LIST {
        "entries commute"
    } else {
        "compatible"
    }
}

pub fn age(seconds: i64) -> String {
    for (size, unit) in [(86400, "d"), (3600, "h"), (60, "min")] {
        if seconds >= size {
            return format!("{} {unit}", seconds / size);
        }
    }
    format!("{seconds} s")
}

// ---- first look at a repository ----

static COMMAND: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"`([^`\n]{3,80})`").unwrap());
static CHECK_WORD: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\b(test|check|pytest)\b").unwrap());
const RULE_FILES: [&str; 4] = [
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    ".github/copilot-instructions.md",
];

#[derive(Debug, Clone, Serialize)]
pub struct FirstLook {
    pub repository: String,
    pub tracked_files: usize,
    pub branch: String,
    pub view: String,
    pub ports: String,
    pub ports_note: String,
    pub untracked_at_top: Vec<String>,
    pub rule_files: Vec<String>,
    pub tool_directories: Vec<String>,
    pub workflows: Vec<String>,
    pub check_commands: Vec<String>,
    pub tasks: usize,
}

/// What quilt found in this repository. Reads only.
/// Say whether commands in a view have a localhost of their own. Asking costs a moment, so only
/// the commands that show it ask.
pub fn with_ports(repo: &str, found: &mut Status) {
    if found.tasks.iter().any(|t| t.view.is_some()) {
        found.ports = crate::ports::word(repo).to_string();
    }
}

pub fn first_look(repo: &str) -> Result<FirstLook> {
    let root = view::main_checkout(repo)?;
    let listing = git(repo, &["ls-files"])?;
    let tracked: Vec<&str> = listing.lines().collect();
    let home = view::views_dir(repo)?;
    let quilt_dir = home.parent().map(Path::to_path_buf).unwrap_or_default();
    let fresh = !quilt_dir.exists();
    let tier = view::pick(repo)?;
    if fresh {
        // the probe made quilt's directory; a first look leaves nothing behind
        let _ = fs::remove_dir_all(&quilt_dir);
    }
    let tops: BTreeSet<&str> = tracked
        .iter()
        .map(|p| p.split('/').next().unwrap_or(p))
        .collect();
    let mut untracked: Vec<String> = fs::read_dir(&root)?
        .filter_map(|e| e.ok())
        .map(|e| e.file_name().to_string_lossy().to_string())
        .filter(|name| name != ".git" && !tops.contains(name.as_str()))
        .collect();
    untracked.sort();
    let tools: BTreeSet<String> = tracked
        .iter()
        .filter(|p| p.starts_with('.') && p.contains('/'))
        .map(|p| p.split('/').next().unwrap_or(p).to_string())
        .collect();
    let mut workflows: Vec<String> = tracked
        .iter()
        .filter(|p| p.starts_with(".github/workflows/"))
        .map(|p| p.to_string())
        .collect();
    workflows.sort();
    Ok(FirstLook {
        repository: root.to_string_lossy().to_string(),
        tracked_files: tracked.len(),
        branch: branch_of(repo),
        view: tier.to_string(),
        ports: crate::ports::word(repo).to_string(),
        ports_note: crate::ports::note(repo),
        untracked_at_top: untracked,
        rule_files: RULE_FILES
            .iter()
            .filter(|name| root.join(name).is_file())
            .map(|n| n.to_string())
            .collect(),
        tool_directories: tools.into_iter().collect(),
        workflows,
        check_commands: checks(&root),
        tasks: status(repo, None)?.tasks.len(),
    })
}

fn view_note(tier: &str) -> &'static str {
    match tier {
        view::OVERLAY => "overlay mount: instant, dependencies shared",
        view::CLONE => "copy-on-write clone: dependencies shared",
        view::COPY => "plain copy: dependencies copied; slower to make and uses their space again",
        _ => "plain checkout: dependencies must be installed in each view",
    }
}

pub fn render_first_look(found: &FirstLook) -> String {
    let listed = |items: &[String], none: &str| {
        if items.is_empty() {
            none.to_string()
        } else {
            items.join(", ")
        }
    };
    let checks = &found.check_commands;
    let mut lines = vec![
        format!("quilt in {}", found.repository),
        String::new(),
        format!("  tracked files        {}", found.tracked_files),
        format!(
            "  view                 {}  ({})",
            found.view,
            view_note(&found.view)
        ),
        format!(
            "  ports                {}  ({})",
            found.ports, found.ports_note
        ),
        format!(
            "  shared with views    {}",
            listed(&found.untracked_at_top, "nothing untracked")
        ),
        format!(
            "  rule files found     {}",
            listed(&found.rule_files, "none")
        ),
        format!(
            "  tool directories     {}",
            listed(&found.tool_directories, "none")
        ),
        format!(
            "  check command        {}",
            checks.first().map_or(
                "none found; name one with --check when merging",
                String::as_str
            )
        ),
    ];
    for other in checks.iter().skip(1) {
        lines.push(format!("                       {other}"));
    }
    lines.extend([
        format!("  branches in flight   {}", found.tasks),
        String::new(),
        "Nothing was written. quilt keeps its state in refs/quilt/ and .git/quilt/.".into(),
        String::new(),
        "  git quilt switch BRANCH           a shell on BRANCH; no checkout is switched".into(),
        "  git quilt run BRANCH -- COMMAND   a command, or an agent, on BRANCH".into(),
        "  git quilt status                  branches in flight, locks, patches and overlaps"
            .into(),
        "  git quilt merge BRANCH            merge it; the check runs if a signature changed"
            .into(),
        "  git quilt lock PATH               keep every branch out of a file or directory".into(),
        "  git quilt brief                   a briefing to hand to an agent".into(),
    ]);
    lines.join("\n")
}

/// Check commands the repository itself declares, most direct first.
fn checks(root: &Path) -> Vec<String> {
    let mut found: Vec<String> = Vec::new();
    for folder in ["scripts", "bin", "."] {
        for name in ["check", "test"] {
            let script = root.join(folder).join(name);
            let runnable = fs::metadata(&script)
                .is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0);
            if runnable {
                found.push(if folder == "." {
                    format!("./{name}")
                } else {
                    format!("{folder}/{name}")
                });
            }
        }
    }
    let makefile = root.join("Makefile");
    if makefile.is_file() {
        let text = fs::read(&makefile)
            .map(|b| String::from_utf8_lossy(&b).into_owned())
            .unwrap_or_default();
        for target in ["check", "test"] {
            if Regex::new(&format!("(?m)^{target}:"))
                .unwrap()
                .is_match(&text)
            {
                found.push(format!("make {target}"));
            }
        }
    }
    for name in RULE_FILES {
        let path = root.join(name);
        if path.is_file() {
            let text = fs::read(&path)
                .map(|b| String::from_utf8_lossy(&b).into_owned())
                .unwrap_or_default();
            for m in COMMAND.captures_iter(&text) {
                let command = &m[1];
                if CHECK_WORD.is_match(command) && command.trim().contains(' ') {
                    found.push(command.trim().to_string());
                }
            }
        }
    }
    let mut seen = BTreeSet::new();
    found.retain(|c| seen.insert(c.clone()));
    found.truncate(5);
    found
}

/// A briefing for an agent: what quilt found here and how to fit in with it.
pub fn brief(found: &FirstLook) -> String {
    let listed = |items: &[String]| {
        items
            .iter()
            .map(|i| format!("`{i}`"))
            .collect::<Vec<_>>()
            .join(", ")
    };
    let inside = std::env::var(view::INSIDE).ok().filter(|v| !v.is_empty());
    let mut lines: Vec<String> = vec![
        "Several agents are working on this repository at once, each on its own branch.".into(),
        String::new(),
    ];
    if let Some(inside) = inside {
        lines.extend([
            format!(
                "You are on branch `{inside}`, in a private view of the repository. No other agent sees your files and you do not see theirs, although everyone is at this same path."
            ),
            String::new(),
            "Work exactly as you normally would.".into(),
            "- Edit files, run the tests and builds, and use `git` as usual: commit, diff, log, push. The installed dependencies are already here.".into(),
            "- Stay on this branch. Do not switch branches or check out another one.".into(),
            if found.ports == "private" {
                "- Every command you run has a `localhost` of its own, so a test server on a fixed port cannot clash with another agent's. The outside network works as usual. Nothing needs choosing.".into()
            } else {
                "- Ports are shared on this machine, so a test server on a fixed port can clash with another agent's. `git quilt alone -- COMMAND` gives a command a private `localhost` and no outside network.".into()
            },
            "- When you stop, anything you have not committed is committed to the branch for you. Nothing is lost.".into(),
            "- To see what the other branches are changing, run `git quilt status`.".into(),
            format!(
                "- If the main line has moved and you need it, run `git merge {}` and settle any conflict here, as in any Git merge.",
                found.branch
            ),
            "- You do not merge your own branch. Whoever started you does that.".into(),
        ]);
    } else {
        lines.extend([
            "Each branch gets a private view of the repository at this same path, with the installed dependencies, so nobody switches the checkout and nobody waits.".into(),
            String::new(),
            "- Start an agent or a shell on a branch (made if new): `git quilt run BRANCH -- COMMAND`, or `git quilt switch BRANCH`.".into(),
            "- Inside, work as usual with ordinary tools and ordinary `git`. On the way out, uncommitted work is committed to the branch.".into(),
            "- You cannot move a running process into a view. If you are already running and must change a file on a branch, do it through a command, for example `git quilt run BRANCH -- sh -c 'cat > PATH' < NEWFILE`. Do not edit the checkout itself.".into(),
            "- See every branch in flight, and where two of them touch the same thing, with `git quilt status`.".into(),
            "- Merge a finished branch with `git quilt merge BRANCH`. It merges onto the current main line, runs the check on the result if a function's signature changed, and only then moves the branch. A refusal says what to do.".into(),
        ]);
    }
    lines.extend([
        String::new(),
        "quilt changes only where work happens. Keep following the process, roles, specifications and conventions this repository already has:".into(),
    ]);
    let facts = [
        ("rule files", &found.rule_files),
        ("tool and process directories", &found.tool_directories),
        ("pipelines", &found.workflows),
        ("check commands", &found.check_commands),
    ];
    let mut any = false;
    for (label, items) in facts {
        if !items.is_empty() {
            any = true;
            lines.push(format!("- {label}: {}", listed(items)));
        }
    }
    if !any {
        lines.push(
            "- none were found. Ask the person who gave you the task before assuming a process."
                .into(),
        );
    }
    lines.extend([
        String::new(),
        "A file or directory that a person has locked (see `git quilt locks`) is not yours to change, such as a specification or a test. A branch that changes one will not merge.".into(),
    ]);
    lines.join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ages_use_the_largest_whole_unit() {
        assert_eq!(age(5), "5 s");
        assert_eq!(age(125), "2 min");
        assert_eq!(age(7300), "2 h");
        assert_eq!(age(200_000), "2 d");
    }
}
