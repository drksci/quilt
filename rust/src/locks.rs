//! Locks: who may change a surface, kept as refs.
//!
//! A lock is a ref under refs/quilt/locks/ that points at a small blob naming the surface and its
//! holder. Git creates a ref only if it does not exist, so the ref is the lock and there is no
//! server. The word and the commands follow `git lfs lock`.
//!
//! A lock does not stand in the way of an edit. It is reported when a command in a view ends, and
//! it stops a merge. A person can hold a lock on a unit, a file or a directory, which keeps every
//! branch from merging a change to it: that is how a specification or a test is kept from being
//! edited to fit the code. A lock taken for a task reserves a unit for the branch that will fill
//! it, and may name a unit that does not exist yet.
//!
//! A task's lock lapses when the task has been idle for a while, so a crashed agent does not hold
//! a unit forever. A person's lock does not lapse.

use std::time::{SystemTime, UNIX_EPOCH};

use indexmap::IndexMap;
use serde::{Deserialize, Serialize};
use sha1::{Digest, Sha1};

use crate::error::{Error, Result};
use crate::git::{Blobs, NULL, git, git_with};
use crate::patches::PATCH;
use crate::task;

pub const REFS: &str = "refs/quilt/locks/";
pub const TASK: &str = "task";
pub const PERSON: &str = "person";
/// A patch given back with `unlock --for`: held by no one, and open again.
pub const RELEASED: &str = "released";

/// Every lock, by surface, with the object its ref points at.
pub type Held = IndexMap<String, (Lock, String)>;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Lock {
    pub surface: String,
    pub holder: String,
    /// TASK or PERSON.
    pub by: String,
    pub since: i64,
}

pub fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs() as i64)
}

/// Seconds before a task's lock lapses.
pub fn idle() -> i64 {
    std::env::var("QUILT_LOCK_IDLE")
        .ok()
        .and_then(|v| v.trim().parse().ok())
        .unwrap_or(8 * 3600)
}

impl Lock {
    /// A lock on a file covers its units, and one on a directory covers its files.
    pub fn covers(&self, surface: &str) -> bool {
        let mine = &self.surface;
        surface == mine
            || surface.starts_with(&format!("{mine}::"))
            || surface.starts_with(&format!("{}/", mine.trim_end_matches('/')))
    }

    pub fn lapsed(&self, last_seen: i64) -> bool {
        self.by == TASK && now() - self.since.max(last_seen) > idle()
    }
}

/// A function from a branch's name to when it last committed, in Unix seconds (0: never).
pub fn last_seen(repo: &str) -> impl Fn(&str) -> i64 + '_ {
    move |holder: &str| {
        let tip = if holder.is_empty() {
            None
        } else {
            task::tip(repo, holder).ok().flatten()
        };
        tip.and_then(|tip| {
            git(repo, &["log", "-1", "--format=%ct", &tip])
                .ok()
                .and_then(|said| said.trim().parse().ok())
        })
        .unwrap_or(0)
    }
}

/// A length of time as a person says it: `8 h`, `3 s`.
pub fn span(seconds: i64) -> String {
    for (size, unit) in [(86400, "d"), (3600, "h"), (60, "min")] {
        if seconds >= size {
            return format!("{} {unit}", seconds / size);
        }
    }
    format!("{seconds} s")
}

pub fn reference(surface: &str) -> String {
    let digest = Sha1::digest(surface.as_bytes());
    let hex: String = digest.iter().map(|b| format!("{b:02x}")).collect();
    format!("{REFS}{hex}")
}

/// Every lock, by surface, with the object its ref points at.
pub fn held(repo: &str) -> Result<Held> {
    let listed = git(repo, &["for-each-ref", "--format=%(objectname)", REFS])?;
    let mut out = Held::new();
    if listed.split_whitespace().next().is_none() {
        return Ok(out);
    }
    let mut blobs = Blobs::new(repo)?;
    for sha in listed.split_whitespace() {
        let lock: Lock = serde_json::from_slice(&blobs.read(sha)?)?;
        out.insert(lock.surface.clone(), (lock, sha.to_string()));
    }
    Ok(out)
}

/// Lock every surface for the holder, or none of them. `last_seen` gives, for a task's name, when
/// that task last committed.
pub fn take(
    repo: &str,
    holder: &str,
    surfaces: &[String],
    by: &str,
    last_seen: Option<&dyn Fn(&str) -> i64>,
) -> Result<()> {
    let existing = held(repo)?;
    let mut made: Vec<(String, String)> = Vec::new();
    let result = (|| -> Result<()> {
        for surface in surfaces {
            let blocker = existing.values().find(|(lock, _)| {
                let mine = Lock {
                    surface: surface.clone(),
                    holder: String::new(),
                    by: by.into(),
                    since: 0,
                };
                (lock.covers(surface) || mine.covers(&lock.surface))
                    && (lock.holder.as_str(), lock.by.as_str()) != (holder, by)
                    && lock.by != RELEASED
            });
            let mut old = NULL.to_string();
            if let Some((was, sha)) = existing.get(surface)
                && was.by == RELEASED
                && by != RELEASED
            {
                old = sha.clone(); // a patch that was released can be given out again
            }
            if let Some((lock, sha)) = blocker {
                let seen = match last_seen {
                    Some(f) if lock.by == TASK => f(&lock.holder),
                    _ => 0,
                };
                if !lock.lapsed(seen) || &lock.surface != surface {
                    return Err(refusal(surface, lock, lock.lapsed(seen), by));
                }
                old = sha.clone(); // a lapsed lock on this very surface is taken over
            }
            if blocker.is_none()
                && existing
                    .get(surface)
                    .is_some_and(|(lock, _)| lock.holder == holder)
            {
                continue;
            }
            let lock = Lock {
                surface: surface.clone(),
                holder: holder.into(),
                by: by.into(),
                since: now(),
            };
            let body = serde_json::to_string(&lock)?;
            let blob = git_with(
                repo,
                &["hash-object", "-w", "--stdin"],
                Some(body.as_bytes()),
                &[],
            )?
            .trim()
            .to_string();
            if git(repo, &["update-ref", &reference(surface), &blob, &old]).is_err() {
                return Err(match held(repo)?.get(surface) {
                    Some((now, _)) => refusal(surface, now, false, TASK),
                    None => Error::new(format!(
                        "{surface} could not be locked. Run the command again."
                    )),
                });
            }
            made.push((surface.clone(), blob));
        }
        Ok(())
    })();
    if result.is_err() {
        for (surface, blob) in made {
            git(repo, &["update-ref", "-d", &reference(&surface), &blob])?;
        }
    }
    result
}

/// Drop one surface's lock, or all of a holder's. Returns what was dropped.
pub fn release(repo: &str, holder: Option<&str>, surface: Option<&str>) -> Result<Vec<Lock>> {
    let mut dropped = Vec::new();
    for (lock, sha) in held(repo)?.values() {
        if surface.is_none_or(|s| lock.surface == s) && holder.is_none_or(|h| lock.holder == h) {
            git(repo, &["update-ref", "-d", &reference(&lock.surface), sha])?;
            dropped.push(lock.clone());
        }
    }
    Ok(dropped)
}

pub fn person(repo: &str) -> String {
    match git(repo, &["config", "user.name"]) {
        Ok(name) => {
            let name = name.trim();
            if name.is_empty() {
                "someone".into()
            } else {
                name.into()
            }
        }
        Err(_) => std::env::var("USER").unwrap_or_else(|_| "someone".into()),
    }
}

fn refusal(surface: &str, lock: &Lock, lapsed: bool, by: &str) -> Error {
    if let Some(id) = surface.strip_prefix(PATCH)
        && lock.by == TASK
    {
        return Error::new(format!(
            "The patch {id} is assigned to '{}'. Give it to one fill only, or release it with `git quilt unlock --for {}`.",
            lock.holder, lock.holder
        ));
    }
    let surface = surface.strip_suffix("::<top>").unwrap_or(surface); // a file's loose text is shown as the file
    let whole = Lock {
        surface: surface.to_string(),
        holder: String::new(),
        by: lock.by.clone(),
        since: 0,
    };
    if !lock.covers(surface) && whole.covers(&lock.surface) {
        // The new surface holds one that is already taken: the same overlap, the other way round.
        let held = if lock.by == PERSON {
            format!("locked by {}", lock.holder)
        } else {
            format!("assigned to '{}'", lock.holder)
        };
        let free = if lock.by == PERSON {
            format!(
                "ask {} to run `git quilt unlock {}`",
                lock.holder, lock.surface
            )
        } else {
            format!("release it with `git quilt unlock {}`", lock.surface)
        };
        let (verb, name) = if by == PERSON {
            ("lock", "Lock")
        } else {
            ("assign", "Assign")
        };
        return Error::new(format!(
            "{surface} cannot be {verb}ed as a whole: {} in it is {held}. {name} the other functions in it one at a time, or {free} and then {verb} {surface}.",
            lock.surface
        ));
    }
    let place = if lock.surface == surface {
        surface.to_string()
    } else {
        format!("{surface} (inside {})", lock.surface)
    };
    if lock.by == PERSON {
        return Error::new(format!(
            "{place} is locked by {} and is not to be changed by any branch. Leave it as it is and say what change you wanted, or ask {} to run `git quilt unlock {}`.",
            lock.holder, lock.holder, lock.surface
        ));
    }
    if lapsed {
        return Error::new(format!(
            "{place} is assigned to '{}', which has been idle for over {}, so the assignment has lapsed. Release it with `git quilt unlock {}` and assign it again.",
            lock.holder,
            span(idle()),
            lock.surface
        ));
    }
    let file = surface.split("::").next().unwrap_or(surface);
    Error::new(format!(
        "{place} is assigned to '{}'. Choose another function or file, or see that branch's version with `git show {}:{file}`.",
        lock.holder, lock.holder
    ))
}
