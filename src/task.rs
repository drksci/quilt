//! A task is an ordinary branch that nobody has to check out.
//!
//! Its work arrives as commits made in its view, by the agent or by quilt when a command there
//! ends. The functions here write and read a task without a view, for a caller that has no shell:
//! the file becomes a blob, a private index turns the branch's last tree plus that blob into a new
//! tree, and the branch moves to a commit of it. The main checkout, its index and HEAD take no
//! part.
//!
//! A write is never refused. Whether two tasks have changed the same unit, or a task has changed
//! something a person locked, is reported after the write and settled when the task merges.

use crate::bail;
use crate::error::{Error, Result};
use crate::git::{NULL, attempt, git, git_with, raw};

pub const REFS: &str = "refs/heads/";
/// Used only where the repository has no identity configured.
pub const IDENTITY: [(&str, &str); 4] = [
    ("GIT_AUTHOR_NAME", "quilt"),
    ("GIT_AUTHOR_EMAIL", "quilt@localhost"),
    ("GIT_COMMITTER_NAME", "quilt"),
    ("GIT_COMMITTER_EMAIL", "quilt@localhost"),
];

/// Whether a name is made of letters, digits, dots, dashes and underscores, and starts with a
/// letter or a digit.
pub fn plain_name(name: &str) -> bool {
    let mut chars = name.chars();
    chars.next().is_some_and(|c| c.is_ascii_alphanumeric())
        && name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-'))
}

pub fn reference(task: &str) -> Result<String> {
    if !plain_name(task) || task.ends_with(".lock") || task.ends_with('.') || task.contains("..") {
        bail!(
            "'{task}' cannot name a branch here. Use letters, digits, dots, dashes and underscores."
        );
    }
    Ok(format!("{REFS}{task}"))
}

/// The task's last commit, or None before its first edit.
pub fn tip(repo: &str, task: &str) -> Result<Option<String>> {
    if task.is_empty() {
        return Ok(None);
    }
    let name = format!("{}^{{commit}}", reference(task)?);
    match git(repo, &["rev-parse", "--verify", "--quiet", &name]) {
        Ok(sha) => Ok(Some(sha.trim().to_string())),
        Err(error) if error.is_silent() => Ok(None),
        Err(error) => Err(error),
    }
}

/// The local branch a task was started from and merges into, if it has one.
pub fn parent(repo: &str, task: &str) -> Result<Option<String>> {
    let (code, remote) = attempt(
        repo,
        &["config", "--get", &format!("branch.{task}.remote")],
        &[],
    )?;
    if code != 0 || remote.trim() != "." {
        return Ok(None);
    }
    let (code, merges) = attempt(
        repo,
        &["config", "--get", &format!("branch.{task}.merge")],
        &[],
    )?;
    let name = merges
        .trim()
        .strip_prefix(REFS)
        .unwrap_or(merges.trim())
        .to_string();
    Ok(if code == 0 && tip(repo, &name)?.is_some() {
        Some(name)
    } else {
        None
    })
}

pub fn base(repo: &str) -> Result<String> {
    match git(repo, &["rev-parse", "--verify", "--quiet", "HEAD^{commit}"]) {
        Ok(sha) => Ok(sha.trim().to_string()),
        Err(_) => {
            bail!("This repository has no commit yet. Make a first commit, then run this again.")
        }
    }
}

/// A file as the task sees it: its own branch over HEAD.
pub fn read(repo: &str, task: &str, path: &str) -> Result<Vec<u8>> {
    let at = match tip(repo, task)? {
        Some(at) => at,
        None => base(repo)?,
    };
    let inside = inside(path)?;
    raw(repo, &["cat-file", "blob", &format!("{at}:{inside}")]).map_err(|_| {
        Error::new(format!(
            "{path} does not exist on branch '{task}'. List its files with `git ls-tree -r --name-only {}`.",
            &at[..12.min(at.len())]
        ))
    })
}

/// Commit one file's new content (None removes it) to the task. Returns the commit.
pub fn write(repo: &str, task: &str, path: &str, data: Option<&[u8]>) -> Result<String> {
    let path = inside(path)?;
    let name = reference(task)?;
    let old = tip(repo, task)?;
    let parent = match &old {
        Some(sha) => sha.clone(),
        None => base(repo)?,
    };
    let scratch = tempfile::tempdir()?;
    let index = scratch.path().join("index"); // Git wants to create the index itself
    let index = index.to_string_lossy().to_string();
    let env = [("GIT_INDEX_FILE", index.as_str())];
    git_with(repo, &["read-tree", &parent], None, &env)?;
    match data {
        None => {
            git_with(
                repo,
                &["update-index", "--force-remove", "--", &path],
                None,
                &env,
            )?;
        }
        Some(data) => {
            let blob = git_with(repo, &["hash-object", "-w", "--stdin"], Some(data), &[])?;
            let was = git_with(repo, &["ls-files", "-s", "--", &path], None, &env)?;
            let mode = was.split_whitespace().next().unwrap_or("100644");
            let info = format!("{mode},{},{path}", blob.trim());
            git_with(
                repo,
                &["update-index", "--add", "--cacheinfo", &info],
                None,
                &env,
            )?;
        }
    }
    let tree = git_with(repo, &["write-tree"], None, &env)?
        .trim()
        .to_string();
    drop(scratch);
    if tree == git(repo, &["rev-parse", &format!("{parent}^{{tree}}")])?.trim() {
        return Ok(parent); // nothing changed, so there is nothing to commit
    }
    let identity: &[(&str, &str)] = if has_identity(repo) { &[] } else { &IDENTITY };
    let message = format!("quilt: edit {path}");
    let commit = git_with(
        repo,
        &["commit-tree", &tree, "-p", &parent, "-m", &message],
        None,
        identity,
    )?
    .trim()
    .to_string();
    let was = old.as_deref().unwrap_or(NULL);
    if git(
        repo,
        &["update-ref", "-m", "quilt: edit", &name, &commit, was],
    )
    .is_err()
    {
        bail!(
            "Branch '{task}' moved while {path} was being written, so the edit was not recorded. Read the file again and repeat the edit."
        );
    }
    Ok(commit)
}

fn inside(path: &str) -> Result<String> {
    let parts: Vec<&str> = path.split('/').collect();
    if path.starts_with('/') || parts.contains(&"..") || parts.contains(&".git") || path.is_empty()
    {
        bail!("'{path}' is not a path inside the repository. Give it relative to the root.");
    }
    Ok(parts
        .into_iter()
        .filter(|p| !matches!(*p, "" | "."))
        .collect::<Vec<_>>()
        .join("/"))
}

pub fn has_identity(repo: &str) -> bool {
    git_with(
        repo,
        &["var", "GIT_COMMITTER_IDENT"],
        None,
        &[("GIT_COMMITTER_NAME", "")],
    )
    .is_ok()
}

/// The environment that makes a commit where the repository has no identity of its own.
pub fn identity_env(repo: &str) -> &'static [(&'static str, &'static str)] {
    if has_identity(repo) { &[] } else { &IDENTITY }
}

/// The local branches with commits that `head` does not have, one line each: the full name of the
/// ref, its commit, and when that was committed, as `git for-each-ref` writes them.
///
/// `for-each-ref --no-merged` asks the same, but with no commit graph it reads the whole history
/// of `head` to prove a commit is not in it (0.4 s on a 70,000-commit history, each time it is
/// asked). Walking from the branches and stopping at what `head` has is bounded by the work in
/// flight, so that is what is done here.
pub fn unmerged(repo: &str, head: &str) -> Result<String> {
    let all = git(
        repo,
        &[
            "for-each-ref",
            "--format=%(refname) %(objectname) %(committerdate:unix)",
            REFS,
        ],
    )?;
    let ahead = git(repo, &["rev-list", "--branches", "--not", head])?;
    let ahead: std::collections::HashSet<&str> = ahead.split_whitespace().collect();
    Ok(all
        .lines()
        .filter(|line| {
            line.split_whitespace()
                .nth(1)
                .is_some_and(|commit| ahead.contains(commit))
        })
        .map(|line| format!("{line}\n"))
        .collect())
}
