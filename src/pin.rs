//! Pinning: the first time a branch changes a function, that function is assigned to the branch,
//! so a second branch that starts on the same one hears of it at its first edit and not at its
//! merge. It is what `git quilt assign` does, done from the edit itself.
//!
//! Run inside a view, after an edit, by the agent or by its tool hook. Only functions, methods
//! and classes are pinned: a file's loose text and a file with no grammar merge line by line, and
//! two branches adding lines there is the ordinary case.

use std::path::Path;

use crate::error::{Error, Result};
use crate::git::{git, raw};
use crate::locks::{self, TASK};
use crate::units::{self, TOP};
use crate::view;

/// A function this branch changed that another branch already holds.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Clash {
    pub surface: String,
    pub holder: String,
}

/// The branch whose view this is, or None outside a view.
pub fn inside() -> Option<String> {
    std::env::var(view::INSIDE).ok().filter(|v| !v.is_empty())
}

/// The path as the repository names it, for one given absolute or relative to where `repo` is.
fn named(repo: &str, top: &str, path: &str) -> Result<String> {
    if Path::new(path).is_absolute() {
        let under = Path::new(path).strip_prefix(top).map_err(|_| {
            Error::new(format!(
                "{path} is not in this repository ({top}). Give a file inside it."
            ))
        })?;
        return Ok(under.to_string_lossy().into_owned());
    }
    let prefix = git(repo, &["rev-parse", "--show-prefix"])?;
    Ok(format!("{}{path}", prefix.trim()))
}

/// Assign to `branch` every function the files in its view have changed since its last commit.
/// Returns what was newly pinned and what another branch holds.
pub fn pin(repo: &str, branch: &str, paths: &[String]) -> Result<(Vec<String>, Vec<Clash>)> {
    let top = git(repo, &["rev-parse", "--show-toplevel"])?
        .trim()
        .to_string();
    let seen = locks::last_seen(repo);
    let (mut pinned, mut clashes) = (vec![], vec![]);
    for path in paths {
        let name = named(repo, &top, path)?;
        let Ok(now) = std::fs::read(Path::new(&top).join(&name)) else {
            continue; // deleted, or not a file: nothing to pin
        };
        let Some(new) = units::units(&name, &now) else {
            continue; // no grammar: the file merges as lines
        };
        let old = raw(&top, &["show", &format!("HEAD:{name}")])
            .ok()
            .and_then(|was| units::units(&name, &was))
            .unwrap_or_default();
        for (unit, found) in &new {
            if unit == TOP || old.get(unit) == Some(found) {
                continue;
            }
            let surface = format!("{name}::{unit}");
            let before = locks::held(repo)?;
            if before
                .get(&surface)
                .is_some_and(|(lock, _)| lock.holder == branch && lock.by == TASK)
            {
                continue;
            }
            match locks::take(
                repo,
                branch,
                std::slice::from_ref(&surface),
                TASK,
                Some(&seen),
            ) {
                Ok(()) => pinned.push(surface),
                Err(_) => {
                    let holder = before
                        .values()
                        .find(|(lock, _)| lock.covers(&surface) && lock.holder != branch)
                        .map(|(lock, _)| lock.holder.clone())
                        .unwrap_or_else(|| "another branch".to_string());
                    clashes.push(Clash { surface, holder });
                }
            }
        }
    }
    Ok((pinned, clashes))
}

/// What to tell the agent that ran into another branch's function.
pub fn refusal(branch: &str, clashes: &[Clash]) -> String {
    let named: Vec<String> = clashes
        .iter()
        .map(|c| format!("{} ('{}' has it)", c.surface, c.holder))
        .collect();
    format!(
        "'{branch}' has started changing what another branch is already changing: {}. Two branches \
         changing one function conflict when the second merges. Put it back as it was and tell \
         whoever gave you this task, who decides which branch does it. If it is yours to do, they \
         run `git quilt unlock SURFACE` and you edit it again.",
        named.join(", ")
    )
}

/// The file an agent's tool hook says was just written, from the JSON it sends on stdin.
pub fn hooked_path(said: &str) -> Option<String> {
    let value: serde_json::Value = serde_json::from_str(said).ok()?;
    let input = value.get("tool_input")?;
    ["file_path", "path", "notebook_path"]
        .iter()
        .find_map(|key| input.get(key)?.as_str().map(str::to_string))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_hook_reads_the_file_a_tool_wrote() {
        let said = r#"{"tool_name":"Edit","tool_input":{"file_path":"/r/a.py","old_string":"x"}}"#;
        assert_eq!(hooked_path(said), Some("/r/a.py".to_string()));
        assert_eq!(hooked_path(r#"{"tool_input":{"command":"ls"}}"#), None);
        assert_eq!(hooked_path("not json"), None);
    }
}
