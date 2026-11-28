//! Merge a task into the main line: the commit of its transaction.
//!
//! A task was written against a snapshot of the main line, which may have moved since. The merge
//! is made on the current head without touching any checkout, checked in a fresh view, and then
//! the branch is moved only if it still points where it did. The first task to merge wins; a later
//! one that truly conflicts is told to bring itself up to date inside its own view with plain
//! `git merge`.
//!
//! The check is not a test-first gate. A branch that only fills bodies cannot undo what another
//! branch relies on, so it merges without one. The check is run where a signature changes.
//!
//! Git's own three-way merge is the coarse tier and settles most of it. On top of that, a file
//! that is a list of entries is merged as the union of both sides. A derived file is not merged at
//! all: it has to be regenerated.

use std::collections::BTreeSet;
use std::fs;

use crate::alone;
use crate::bail;
use crate::error::{Error, Result};
use crate::git::{attempt, git, git_with, raw};
use crate::status::{self, Status};
use crate::survey::{LIST, file_kind};
use crate::{locks, patches, task, view};

/// Merge a task and return what happened, as text for a person or an agent.
///
/// `within` says that the branch it merges into is a plan's, whose outline already passed the
/// check, so a fill that changes a signature is checked there too, not only at the end. The check
/// runs alone, with a private localhost, unless `shared` asks for the network.
pub fn merge(
    repo: &str,
    name: &str,
    check: Option<&str>,
    checked: bool,
    always: bool,
    within: bool,
    shared: bool,
) -> Result<String> {
    if let Ok(inside) = std::env::var(view::INSIDE) {
        bail!(
            "This is the view of '{inside}', and a merge is made from outside it. Finish and leave; whoever started this session merges the branch."
        );
    }
    let main = view::main_checkout(repo)?.to_string_lossy().to_string();
    let (code, line) = attempt(&main, &["symbolic-ref", "-q", "HEAD"], &[])?;
    let into = task::parent(repo, name)?;
    if into.is_none() && code != 0 {
        bail!(
            "The main checkout is not on a branch, so there is nothing to merge into. Check out the branch that others should merge into, then run this again."
        );
    }
    // A branch merges into the branch it was started from, and otherwise the main line.
    let branch = match &into {
        Some(into) => format!("{}{into}", task::REFS),
        None => line.trim().to_string(),
    };
    let head = git(repo, &["rev-parse", &branch])?.trim().to_string();
    let Some(tip) = task::tip(repo, name)? else {
        bail!("There is no branch '{name}'. See what is in flight with `git quilt status`.");
    };
    // A stub assigned to this branch that the branch has not changed is still a stub.
    let only = status::status(repo, Some(name))?;
    let changed = only
        .tasks
        .first()
        .map(|t| t.surfaces.clone())
        .unwrap_or_default();
    let mut unfilled: Vec<String> = locks::held(repo)?
        .values()
        .filter(|(lock, _)| {
            lock.by == locks::TASK
                && lock.holder == name
                && !changed.contains_key(&lock.surface)
                && !lock.surface.starts_with(patches::PATCH)
        })
        .map(|(lock, _)| lock.surface.clone())
        .collect();
    unfilled.sort();
    if !unfilled.is_empty() {
        bail!(
            "'{name}' was to fill {} and has not changed {}. Fill what was assigned, or release it with `git quilt unlock --for {name}` if it is no longer wanted.",
            unfilled.join(", "),
            if unfilled.len() == 1 { "it" } else { "them" }
        );
    }
    if attempt(repo, &["merge-base", "--is-ancestor", &tip, &head], &[])?.0 == 0 {
        finish(repo, name)?;
        return Ok(format!(
            "'{name}' was already in {}. Nothing to do.",
            short(&branch)
        ));
    }

    patch_rules(repo, name, &head, &tip)?;
    let mut open: Vec<String> = Vec::new();
    for (lock, _) in locks::held(repo)?.values() {
        if lock.by == locks::TASK
            && task::parent(repo, &lock.holder)?.as_deref() == Some(name)
            && !lock.surface.starts_with(patches::PATCH)
        {
            open.push(format!("{} (for {})", lock.surface, lock.holder));
        }
    }
    open.sort();
    if !open.is_empty() {
        bail!(
            "'{name}' still has stubs that are not filled: {}. Merge the branches that fill them first, or release each with `git quilt unlock --for BRANCH`.",
            open.join(", ")
        );
    }
    let mine: Status = status::status(repo, Some(name))?;
    let said = status::concerns(repo, name, Some(&mine))?;
    let blocked: Vec<String> = said
        .into_iter()
        .filter(|c| c.contains("cannot merge with that change"))
        .collect();
    if !blocked.is_empty() {
        return Err(Error::new(blocked.join("\n")));
    }

    let (tree, unsettled) = merged_tree(repo, &head, &tip)?;
    if !unsettled.is_empty() {
        bail!(
            "'{name}' and {} both changed: {}.\nBring the branch up to date with `git quilt run {name} -- git merge {}`, settle the conflicts there as in any Git merge and commit, then merge again.",
            short(&branch),
            unsettled.join(", "),
            short(&branch)
        );
    }
    if into.is_none() {
        no_patch_left(repo, name, &tree)?;
    }
    let identity = task::identity_env(repo);
    let message = format!("Merge branch '{name}'");
    let commit = git_with(
        repo,
        &[
            "commit-tree",
            &tree,
            "-p",
            &head,
            "-p",
            &tip,
            "-m",
            &message,
        ],
        None,
        identity,
    )?
    .trim()
    .to_string();

    // A branch that only fills bodies, adds units or adds list entries cannot undo what another
    // branch relies on, so it merges unchecked. A signature change can, from either side: when
    // this branch changes one, or when the main line changed one after this branch began, so that
    // the branch was written against the old one.
    let edges: Vec<String> = mine
        .tasks
        .iter()
        .find(|t| t.name == name)
        .map(|t| t.edges.clone())
        .unwrap_or_default();
    let began = began(repo, &head, &tip)?;
    let moved = status::edges_between(repo, &began, &head)?;
    let reason = if !edges.is_empty() {
        format!("it changes {}", names(&edges))
    } else if !moved.is_empty() {
        format!(
            "{} changed on {} since it began",
            names(&moved),
            short(&branch)
        )
    } else {
        "asked for".to_string()
    };
    let note = if !checked {
        "Tests skipped, as asked.".to_string()
    } else if let (Some(into), false, false) = (&into, always, within) {
        // A plan with holes still open cannot pass a check. The rule is applied to the plan as a
        // whole when it merges into the main line.
        format!("No tests needed: '{into}' is checked when it merges into the main line.")
    } else if edges.is_empty() && moved.is_empty() && !always {
        "No tests needed: no signature changed.".to_string()
    } else {
        let found = match check {
            Some(c) => Some(c.to_string()),
            None => status::first_look(repo)?.check_commands.into_iter().next(),
        };
        match found {
            Some(check) => {
                run_check(repo, name, &commit, &check, short(&branch), shared)?;
                format!("Tests passed first (`{check}`): {reason}.")
            }
            None => format!(
                "Tests NOT run, though {reason}: no check command was found. Name one with --check."
            ),
        }
    };

    let message = format!("quilt: merge {name}");
    if git(
        repo,
        &["update-ref", "-m", &message, &branch, &commit, &head],
    )
    .is_err()
    {
        bail!(
            "{} moved while '{name}' was being checked. Nothing was merged. Run the merge again.",
            short(&branch)
        );
    }
    let mut behind = String::new();
    attempt(&main, &["update-index", "-q", "--refresh"], &[])?; // or unchanged files look changed
    if branch == line.trim()
        && attempt(&main, &["read-tree", "-m", "-u", &head, &commit], &[])?.0 != 0
    {
        behind = format!(
            "\nThe files in {main} could not be updated because some have local changes. See them with `git status` there."
        );
    }
    finish(repo, name)?;
    Ok(format!(
        "Merged '{name}' into {} as {}. {note}{behind}",
        short(&branch),
        &commit[..8]
    ))
}

/// A branch fills what it was given, and does not fill what was given to another.
fn patch_rules(repo: &str, name: &str, head: &str, tip: &str) -> Result<()> {
    let held = locks::held(repo)?;
    let given = patches::owners(&held);
    let at_tip = patches::find(repo, tip)?;
    let mut mine: std::collections::BTreeMap<&str, &patches::Mark> =
        std::collections::BTreeMap::new();
    for m in &at_tip {
        if patches::owner(m, &given).as_deref() == Some(name) {
            mine.insert(&m.id, m); // the last marker of an ID stands for it
        }
    }
    let last: Vec<&patches::Mark> = mine.into_values().collect();
    if !last.is_empty() {
        let listed: Vec<String> = last
            .iter()
            .map(|m| format!("{} ({})", m.id, patches::place(repo, tip, m)))
            .collect();
        bail!(
            "'{name}' was to fill the patch {} and its marker is still there, so it is not filled. Replace the stand-in body and delete the `{} ...` line, or release it with `git quilt unlock --for {name}` if it is no longer wanted.",
            listed.join(", "),
            patches::WORD
        );
    }
    let start = git(repo, &["merge-base", head, tip])?.trim().to_string();
    let was = patches::find(repo, &start)?;
    let tip_ids: BTreeSet<String> = at_tip.iter().map(|m| m.id.clone()).collect();
    let mut gone: std::collections::BTreeMap<String, patches::Mark> =
        std::collections::BTreeMap::new();
    for m in &was {
        if !tip_ids.contains(&m.id) {
            gone.insert(m.id.clone(), m.clone());
        }
    }
    if !gone.is_empty() {
        // a marker that the main line also dropped is not this branch's doing
        let on_head: BTreeSet<String> = patches::find(repo, head)?
            .into_iter()
            .map(|m| m.id)
            .collect();
        gone.retain(|id, _| on_head.contains(id));
    }
    for (id, mark) in &gone {
        if let Some(who) = patches::owner(mark, &given)
            && who != name
        {
            bail!(
                "'{name}' removed the patch {id} ({}), which belongs to '{who}'. Put its `{} {id}` line back, or ask whoever started the plan to release it with `git quilt unlock --for {who}`.",
                patches::place(repo, &start, mark),
                patches::WORD
            );
        }
    }
    Ok(())
}

/// The main line never carries an open patch.
fn no_patch_left(repo: &str, name: &str, tree: &str) -> Result<()> {
    let left = patches::find(repo, tree)?;
    if !left.is_empty() {
        let listed: Vec<String> = left
            .iter()
            .take(5)
            .map(|m| {
                format!(
                    "{} ({}{})",
                    m.id,
                    patches::place(repo, tree, m),
                    m.branch
                        .as_ref()
                        .map(|b| format!(", for {b}"))
                        .unwrap_or_default()
                )
            })
            .collect();
        bail!(
            "'{name}' still has patches that are not filled: {}. The main line never carries an open patch. Merge the branches that fill them first, or delete each `{} ...` line if the patch is no longer wanted, then merge again.",
            listed.join(", "),
            patches::WORD
        );
    }
    Ok(())
}

/// The commit a branch was started from.
///
/// Not the merge base: a branch that has merged its target into itself has a recent merge base,
/// and would then look as if nothing had changed under it.
fn began(repo: &str, head: &str, tip: &str) -> Result<String> {
    let own = git(
        repo,
        &["rev-list", "--first-parent", &format!("{head}..{tip}")],
    )?;
    if let Some(oldest) = own.split_whitespace().last() {
        let (code, parent) = attempt(
            repo,
            &["rev-parse", "--verify", "--quiet", &format!("{oldest}^")],
            &[],
        )?;
        if code == 0 {
            return Ok(parent.trim().to_string());
        }
    }
    Ok(git(repo, &["merge-base", head, tip])?.trim().to_string())
}

fn finish(repo: &str, name: &str) -> Result<()> {
    view::remove(repo, name)?;
    locks::release(repo, Some(name), None)?;
    let reference = task::reference(name)?;
    let (code, at) = attempt(repo, &["rev-parse", "--verify", "--quiet", &reference], &[])?;
    if code == 0 {
        git(repo, &["update-ref", "-d", &reference, at.trim()])?;
    }
    Ok(())
}

fn run_check(
    repo: &str,
    name: &str,
    commit: &str,
    check: &str,
    branch: &str,
    shared: bool,
) -> Result<()> {
    let trial = format!("quilt-merging-{name}");
    git(repo, &["update-ref", &task::reference(&trial)?, commit])?;
    let ran = view::run_captured(
        repo,
        &trial,
        &["sh".into(), "-c".into(), check.into()],
        None,
        None,
        &[],
        !shared,
    );
    view::remove(repo, &trial)?;
    attempt(repo, &["update-ref", "-d", &task::reference(&trial)?], &[])?;
    let (code, output) = ran?;
    if code != 0 {
        let all: Vec<&str> = output.trim_end().lines().collect();
        let tail = all[all.len().saturating_sub(30)..].join("\n");
        let hint = if !shared && alone::needed_outside(&output) {
            format!(
                " {} `git quilt merge {name} --shared`.",
                alone::NEEDS_NETWORK
            )
        } else {
            String::new()
        };
        return Err(Error::check_failed(format!(
            "'{name}' merges cleanly, and the check `{check}` then fails, so nothing was merged.\n{tail}\nFix it on the branch: bring it up to date with `git quilt run {name} -- git merge {branch}`, run the check there, and merge again.{hint}"
        )));
    }
    Ok(())
}

/// The merged tree, and the paths that neither Git nor a kind rule could settle.
fn merged_tree(repo: &str, head: &str, tip: &str) -> Result<(String, Vec<String>)> {
    let (code, out) = attempt(
        repo,
        &[
            "merge-tree",
            "--write-tree",
            "--name-only",
            "--no-messages",
            head,
            tip,
        ],
        &[],
    )?;
    if code != 0 && code != 1 {
        bail!(
            "This Git cannot merge without a checkout. Update Git to 2.38 or later, then run this again."
        );
    }
    let mut lines = out.trim().lines();
    let tree = lines.next().unwrap_or("").to_string();
    let conflicted: Vec<&str> = lines.collect();
    if code == 0 {
        return Ok((tree, vec![]));
    }
    let start = git(repo, &["merge-base", head, tip])?.trim().to_string();
    let scratch = tempfile::tempdir()?;
    let index = scratch.path().join("index").to_string_lossy().to_string();
    let env = [("GIT_INDEX_FILE", index.as_str())];
    let mut unsettled = Vec::new();
    git_with(repo, &["read-tree", &tree], None, &env)?;
    for path in conflicted {
        let sides = [
            blob(repo, head, path),
            blob(repo, &start, path),
            blob(repo, tip, path),
        ];
        match union(repo, path, &sides)? {
            None => unsettled.push(path.to_string()),
            Some(united) => {
                let listing = git(repo, &["ls-tree", head, "--", path])?;
                let mode = listing.split_whitespace().next().unwrap_or("100644");
                let info = format!("{mode},{united},{path}");
                git_with(repo, &["update-index", "--cacheinfo", &info], None, &env)?;
            }
        }
    }
    let written = git_with(repo, &["write-tree"], None, &env)?
        .trim()
        .to_string();
    Ok((written, unsettled))
}

fn blob(repo: &str, at: &str, path: &str) -> Option<Vec<u8>> {
    let (code, sha) = attempt(
        repo,
        &["rev-parse", "--verify", "--quiet", &format!("{at}:{path}")],
        &[],
    )
    .ok()?;
    if code != 0 {
        return None;
    }
    raw(repo, &["cat-file", "blob", sha.trim()]).ok()
}

/// A list file merged as the union of both sides, or None when it is not a list.
fn union(repo: &str, path: &str, sides: &[Option<Vec<u8>>; 3]) -> Result<Option<String>> {
    let Some(data): Option<Vec<&[u8]>> = sides.iter().map(|s| s.as_deref()).collect() else {
        return Ok(None);
    };
    if file_kind(path, &data) != LIST {
        return Ok(None);
    }
    let work = tempfile::Builder::new().prefix("quilt-merge-").tempdir()?;
    let mut names = Vec::new();
    for (i, side) in data.iter().enumerate() {
        let file = work.path().join(i.to_string());
        fs::write(&file, side)?;
        names.push(file.to_string_lossy().to_string());
    }
    let args = ["merge-file", "--union", &names[0], &names[1], &names[2]];
    let (code, _) = attempt(repo, &args, &[])?;
    if !(0..=127).contains(&code) {
        return Ok(None);
    }
    let merged = fs::read(&names[0])?;
    Ok(Some(
        git_with(repo, &["hash-object", "-w", "--stdin"], Some(&merged), &[])?
            .trim()
            .to_string(),
    ))
}

/// Signatures as a person would say them: `clamp()`, not the path to it.
fn names(edges: &[String]) -> String {
    edges
        .iter()
        .map(|e| format!("{}()", e.rsplit("::").next().unwrap_or(e)))
        .collect::<Vec<_>>()
        .join(", ")
}

fn short(branch: &str) -> &str {
    branch.strip_prefix("refs/heads/").unwrap_or(branch)
}
