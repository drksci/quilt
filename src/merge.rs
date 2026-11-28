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
use crate::ports::Net;
use crate::status::{self, Status};
use crate::survey::{DERIVED, LIST, file_kind};
use crate::{locks, patches, task, units, view};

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
    // A function or file assigned to this branch that it has not changed is still open. A change
    // anywhere inside an assigned file or directory counts.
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
                && !changed.keys().any(|surface| lock.covers(surface))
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
            "'{name}' still has patches that are not filled: {}. Merge the branches that fill them first, or release each with `git quilt unlock --for BRANCH`.",
            open.join(", ")
        );
    }
    // Nothing above changed the branch or what is assigned, so the first reading still holds.
    let mine: Status = only;
    let said = status::concerns(repo, name, Some(&mine))?;
    let blocked: Vec<String> = said
        .into_iter()
        .filter(|c| c.contains("cannot merge with that change"))
        .collect();
    if !blocked.is_empty() {
        return Err(Error::new(blocked.join("\n")));
    }

    let renamed = status::followed(repo, name, &mine)?;

    let Merged {
        tree,
        unsettled,
        derived,
        united,
        apart,
    } = merged_tree(repo, &head, &tip)?;
    if !unsettled.is_empty() {
        let update = format!("`git quilt run {name} -- git merge {}`", short(&branch));
        let mut said = format!(
            "'{name}' and {} both changed: {}.\n",
            short(&branch),
            unsettled.join(", ")
        );
        let rest: Vec<&String> = unsettled.iter().filter(|p| !derived.contains(p)).collect();
        if derived.is_empty() {
            said.push_str(&format!(
                "Bring the branch up to date with {update}, settle the conflicts there as in any Git merge and commit, then merge again."
            ));
        } else {
            let names = derived.join(", ");
            said.push_str(&format!(
                "{names} {}, so a merge cannot settle {}. Bring the branch up to date with {update}, regenerate {names} there with the project's own tool (the one that wrote it), `git add` the result",
                if derived.len() == 1 {
                    "is a generated file"
                } else {
                    "are generated files"
                },
                if derived.len() == 1 { "it" } else { "them" }
            ));
            if rest.is_empty() {
                said.push_str(", commit, then merge again.");
            } else {
                let rest: Vec<&str> = rest.iter().map(|p| p.as_str()).collect();
                said.push_str(&format!(
                    ", settle {} as in any Git merge, commit, then merge again.",
                    rest.join(", ")
                ));
            }
        }
        if !united.is_empty() {
            // Git's own merge in the view does not know that a list keeps both sides' lines.
            let (one, noun) = if united.len() == 1 {
                ("it", "is a list")
            } else {
                ("them", "are lists")
            };
            said.push_str(&format!(
                " {} {noun}: quilt keeps both sides' lines, but `git merge` stops on {one} too, so keep every line from both sides there.",
                united.join(", ")
            ));
        }
        if !apart.is_empty() {
            said.push_str(&format!(
                " In {} each branch changed different functions, but on neighbouring lines, which Git reads as one change. A blank line between two stand-ins keeps their lines apart.",
                apart.join(", ")
            ));
        }
        return Err(Error::new(said));
    }
    if into.is_none() {
        no_patch_left(repo, name, &tree)?;
    }
    if branch == line.trim() {
        local_changes(repo, name, &main, &head, &tree)?;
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
    let ours = mine.tasks.iter().find(|t| t.name == name);
    let edges: Vec<String> = ours.map(|t| t.edges.clone()).unwrap_or_default();
    let began = began(repo, &head, &tip)?;
    let (moved, moved_layout) = status::edge_changes(repo, &began, &head)?;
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
    // A signature is compared as text, so a change of layout alone counts as a change. Say so only
    // when that is the likely cause: every changed signature differs in whitespace only.
    let plain: std::collections::BTreeSet<&String> = ours
        .map(|t| t.layout.iter())
        .into_iter()
        .flatten()
        .chain(moved_layout.iter())
        .collect();
    let layout = if (!edges.is_empty() || !moved.is_empty())
        && edges.iter().chain(moved.iter()).all(|e| plain.contains(e))
    {
        " Only the layout of a signature changed, and a signature is compared as text, so that counts as a change (no format rule is built)."
    } else {
        ""
    };
    let note = if !checked {
        "Tests skipped, as asked.".to_string()
    } else if let (Some(into), false, false) = (&into, always, within) {
        // A plan with patches still open cannot pass a check. The rule is applied to the plan as a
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
                format!("Tests passed first (`{check}`): {reason}.{layout}")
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
    attempt(&main, &["update-index", "-q", "--refresh"], &[])?; // or unchanged files look changed
    if branch == line.trim()
        && attempt(&main, &["read-tree", "-m", "-u", &head, &commit], &[])?.0 != 0
    {
        // The files changed after the check above. The merge is taken back, so that the
        // checkout and the branch are never left out of step.
        let _ = attempt(
            repo,
            &[
                "update-ref",
                "-m",
                &format!("quilt: undo merge {name}"),
                &branch,
                &head,
                &commit,
            ],
            &[],
        );
        bail!(
            "'{name}' was not merged: files in {main} changed while the merge was being made, so the checkout could not be brought up to date. Nothing was merged. In {main}, see them with `git status`, commit them or put them aside with `git stash`, then run `git quilt merge {name}` again."
        );
    }
    finish(repo, name)?;
    let mut followed = String::new();
    for (old, new) in &renamed {
        for (lock, _) in locks::held(repo)?.values() {
            if &lock.surface == old && lock.by == locks::TASK {
                let moved_on = locks::take(
                    repo,
                    &lock.holder,
                    std::slice::from_ref(new),
                    locks::TASK,
                    None,
                )
                .and_then(|()| locks::release(repo, Some(&lock.holder), Some(old)).map(|_| ()));
                match moved_on {
                    Ok(()) => followed.push_str(&format!(
                        " {old} is now {new}; its assignment to '{}' follows it.",
                        lock.holder
                    )),
                    Err(_) => followed.push_str(&format!(
                        " {old} is now {new}. Assign it again with `git quilt assign --for {} {new}`.",
                        lock.holder
                    )),
                }
            }
        }
    }
    Ok(format!(
        "Merged '{name}' into {} as {}. {note}{followed}",
        short(&branch),
        &commit[..8]
    ))
}

/// Refuse, before merging, when the main checkout has edits to files the merge changes.
fn local_changes(repo: &str, name: &str, main: &str, head: &str, tree: &str) -> Result<()> {
    attempt(main, &["update-index", "-q", "--refresh"], &[])?;
    let listed = |where_: &str, args: &[&str]| -> Result<BTreeSet<String>> {
        Ok(attempt(where_, args, &[])?
            .1
            .split('\0')
            .filter(|p| !p.is_empty())
            .map(str::to_string)
            .collect())
    };
    let changed = listed(repo, &["diff-tree", "-r", "-z", "--name-only", head, tree])?;
    let edited = listed(main, &["diff-index", "-z", "--name-only", head])?;
    let fresh = listed(main, &["ls-files", "-z", "--others", "--exclude-standard"])?;
    let clash: Vec<&String> = changed
        .iter()
        .filter(|p| edited.contains(*p) || fresh.contains(*p))
        .collect();
    if !clash.is_empty() {
        let stash = if changed.iter().any(|p| fresh.contains(p)) {
            "git stash --include-untracked"
        } else {
            "git stash"
        };
        let mut listed: String = clash
            .iter()
            .take(5)
            .map(|p| p.as_str())
            .collect::<Vec<_>>()
            .join(", ");
        if clash.len() > 5 {
            listed.push_str(&format!(" and {} more", clash.len() - 5));
        }
        bail!(
            "'{name}' was not merged: {main} has local changes to {listed}, which the merge also changes. Nothing was merged. In {main}, commit them or put them aside with `{stash}`, then run `git quilt merge {name}` again. `git stash pop` brings put-aside changes back."
        );
    }
    Ok(())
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
    if let Some(said) = patches::removed_from_others(repo, name, head, tip)?
        .into_iter()
        .next()
    {
        bail!("{said}");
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

/// The last lines of what a check printed, for a message.
pub fn tail_of(output: &str) -> String {
    let all: Vec<&str> = output.trim_end().lines().collect();
    if all.is_empty() {
        return "(the check printed nothing)".to_string();
    }
    all[all.len().saturating_sub(30)..].join("\n")
}

/// Whether a failed check never ran, as its exit status or its output says: the shell could not
/// find or start the command, or a module the command imports at start-up is missing. The code
/// under test was not looked at.
pub fn did_not_start(code: i32, output: &str) -> bool {
    static SHELL: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    let shell = SHELL.get_or_init(|| {
        regex::Regex::new(r"(?im)no module named|: command not found|: not found\s*$|^(?:sh|bash|zsh|dash): .*not found")
            .expect("the pattern is fixed")
    });
    code == 126 || code == 127 || shell.is_match(output)
}

/// What to do when the check command itself could not run.
pub fn not_started_advice(main: &str, other: &str) -> String {
    format!(
        "That is the check command failing to run, not the code failing the check. Run it by hand in {main} to see why. The check runs in a fresh view that has the packages installed in {main}, so install what it needs there with the project's own install command, or {other}."
    )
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
        if shared { Net::Shared } else { Net::Alone },
    );
    view::remove(repo, &trial)?;
    attempt(repo, &["update-ref", "-d", &task::reference(&trial)?], &[])?;
    let (code, output) = ran?;
    if code != 0 {
        let tail = tail_of(&output);
        let unrun = did_not_start(code, &output);
        // A shell that cannot find the command says so in its own words, which differ by system
        // (dash: `not found`; bash on macOS: `command not found`). Its exit status does not.
        if unrun && (code == 126 || code == 127 || !alone::missing_dependency(&output)) {
            let main = view::main_checkout(repo)?.to_string_lossy().to_string();
            return Err(Error::check_failed(format!(
                "'{name}' merges cleanly, but the check `{check}` could not run (it exited with {code}), so nothing was merged.\n{tail}\n{}",
                not_started_advice(&main, "name another with `--check COMMAND`")
            )));
        }
        let hint = if !shared && alone::needed_outside(&output) {
            format!(
                " {} `git quilt merge {name} --shared`.",
                alone::NEEDS_NETWORK
            )
        } else {
            String::new()
        };
        let mut fix = format!(
            "Fix it on the branch: bring it up to date with `git quilt run {name} -- git merge {branch}`, run the check there, and merge again."
        );
        if alone::missing_dependency(&output) {
            // The check runs on a fresh view of the merged result. That view shares the main
            // checkout's installed packages, not those the branch installed in its own view.
            let main = view::main_checkout(repo)?.to_string_lossy().to_string();
            let mut lower = fix.clone();
            lower.replace_range(..1, &fix[..1].to_lowercase());
            fix = format!(
                "The output suggests a package that is not installed. The check runs in a fresh view of the merged result, which has the packages installed in {main} and not those the branch installed in its own view. If the branch added a dependency, install it there with the project's own install command, then merge again. Otherwise {lower}"
            );
        }
        return Err(Error::check_failed(format!(
            "'{name}' merges cleanly, and the check `{check}` then {}, so nothing was merged.\n{tail}\n{fix}{hint}",
            if unrun { "could not run" } else { "fails" }
        )));
    }
    Ok(())
}

/// The merged tree, the paths that neither Git nor a kind rule could settle, and which of those
/// are generated files.
/// A merged tree, and what neither Git nor a kind rule could settle.
struct Merged {
    tree: String,
    unsettled: Vec<String>,
    /// Of those, the generated files.
    derived: Vec<String>,
    /// List files that Git conflicted on and the union settled.
    united: Vec<String>,
    /// Unsettled code files in which each side changed other functions than the other.
    apart: Vec<String>,
}

fn merged_tree(repo: &str, head: &str, tip: &str) -> Result<Merged> {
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
        return Ok(Merged {
            tree,
            unsettled: vec![],
            derived: vec![],
            united: vec![],
            apart: vec![],
        });
    }
    let start = git(repo, &["merge-base", head, tip])?.trim().to_string();
    let scratch = tempfile::tempdir()?;
    let index = scratch.path().join("index").to_string_lossy().to_string();
    let env = [("GIT_INDEX_FILE", index.as_str())];
    let mut unsettled = Vec::new();
    let mut derived = Vec::new();
    let mut united = Vec::new();
    let mut apart = Vec::new();
    git_with(repo, &["read-tree", &tree], None, &env)?;
    for path in conflicted {
        let sides = [
            blob(repo, head, path),
            blob(repo, &start, path),
            blob(repo, tip, path),
        ];
        match union(repo, path, &sides)? {
            None => {
                unsettled.push(path.to_string());
                let present: Vec<&[u8]> = sides.iter().flatten().map(Vec::as_slice).collect();
                if file_kind(path, &present) == DERIVED {
                    derived.push(path.to_string());
                } else if different_functions(path, &sides) {
                    apart.push(path.to_string());
                }
            }
            Some(blob) => {
                united.push(path.to_string());
                let listing = git(repo, &["ls-tree", head, "--", path])?;
                let mode = listing.split_whitespace().next().unwrap_or("100644");
                let info = format!("{mode},{blob},{path}");
                git_with(repo, &["update-index", "--cacheinfo", &info], None, &env)?;
            }
        }
    }
    let written = git_with(repo, &["write-tree"], None, &env)?
        .trim()
        .to_string();
    Ok(Merged {
        tree: written,
        unsettled,
        derived,
        united,
        apart,
    })
}

/// Whether, in a code file, each side changed functions that the other did not touch.
///
/// Only a hint for the message: the merge itself is still left to Git.
fn different_functions(path: &str, sides: &[Option<Vec<u8>>; 3]) -> bool {
    let [Some(ours), Some(base), Some(theirs)] = sides else {
        return false;
    };
    let (Some(ours), Some(base), Some(theirs)) = (
        units::units(path, ours),
        units::units(path, base),
        units::units(path, theirs),
    ) else {
        return false;
    };
    let changed = |side: &units::Units| -> BTreeSet<String> {
        side.keys()
            .chain(base.keys())
            .filter(|k| !k.is_empty() && side.get(*k) != base.get(*k))
            .cloned()
            .collect()
    };
    let (mine, other) = (changed(&ours), changed(&theirs));
    !mine.is_empty() && !other.is_empty() && mine.is_disjoint(&other)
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
