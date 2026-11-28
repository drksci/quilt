//! Run a plan: a change written down as patches and the commands that fill them.
//!
//! A plan is a small TOML file. Running it is a fixed procedure with no choices left in it, from
//! the outline to the last merge:
//!
//! 1. outline: the plan's branch holds the shared seams (types, signatures with working
//!    stand-ins, each marked `quilt:patch ID for BRANCH`). Either the orchestrator committed them
//!    there before the plan ran, or the plan's older `declare` command writes them. A branch committed
//!    beforehand is brought up to date with the main line, its patches are checked against the
//!    fills, and the check runs on it, all before any fill starts;
//! 2. assign: give each patch to the branch that will fill it, all or none;
//! 3. fill: run every fill's command at once, each on its own branch started from the plan's
//!    branch, in its own view;
//! 4. merge each fill into the plan's branch as soon as it is done, without waiting for another.
//!    A fill that changed a signature has changed the plan: once it has merged, any fill that
//!    finishes after it and uses what it changed is brought up to date and run again, with a note
//!    saying what changed, before it merges;
//! 5. merge the plan's branch into the main line, if every fill merged.
//!
//! A fill's command may contain `{note}`, which is empty the first time and holds that note when
//! the fill is sent back. The note is also in `QUILT_NOTE`. A fill may name a `prompt_file`,
//! whose path is `{prompt_file}` and `QUILT_PROMPT_FILE` in the command and whose text is
//! `QUILT_PROMPT`, so that a long prompt needs no quoting in the plan.
//!
//! Each step is appended to a log as one line of JSON, with when it started, how long it took,
//! how it ended, what it said, and where every branch stood when it finished. The commands are
//! where an agent goes: any program that works in the directory it is started in. quilt does not
//! know or care which.
//!
//! ```toml
//! name = "helpers"                         # the plan's branch; leave out for no plan branch
//! declare = "sh plans/declare-helpers.sh"  # leave out if `helpers` already holds the outline
//! check = "pytest -q"                      # used where a merge needs a check
//! shared = true                            # leave out: each fill has a localhost of its own
//!                                          # and each check one with no network
//!
//! [[fill]]
//! branch = "fill-slugify"
//! patches = ["helpers.slugify"]            # marked `quilt:patch helpers.slugify` in the stand-in
//! prompt_file = "prompts/slugify.md"       # optional, relative to this file
//! run = "claude -p \"$QUILT_PROMPT\""
//! ```

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Write;
use std::path::Path;
use std::sync::{Mutex, MutexGuard};
use std::time::Instant;

use indexmap::IndexMap;
use serde_json::{Map, Value, json};

use crate::alone;
use crate::bail;
use crate::error::{Error, Result};
use crate::git::{attempt, git};
use crate::ports::Net;
use crate::{locks, merge, patches, status, task, view};

/// How many times a fill may be sent back before the plan stops.
const ROUNDS: usize = 3;

pub struct Log {
    pub steps: Vec<Value>,
    /// The plan file and its branch, to say how to resume.
    pub plan: (String, Option<String>),
}

/// What a step's action said: text, or an exit status with what the command printed, and maybe a
/// new phase to record it under.
enum Said {
    Text(String),
    Ran(i32, String),
    Phased(i32, String, &'static str),
}

struct Recorder {
    path: Option<String>,
    repo: String,
    steps: Mutex<Vec<Value>>,
    zero: Instant,
}

fn held<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|e| e.into_inner())
}

fn round3(x: f64) -> f64 {
    (x * 1000.0).round() / 1000.0
}

/// Where every branch stands: the main line's commit, and how far each branch is ahead.
fn snapshot(repo: &str) -> Result<Value> {
    let main = view::main_checkout(repo)?.to_string_lossy().to_string();
    let head = git(&main, &["rev-parse", "HEAD"])?.trim().to_string();
    // Each branch is counted by the commit it had when it was listed: another fill's merge may
    // delete the branch while this runs, and a name that is gone is not a failure of the plan.
    let listed = task::unmerged(repo, &head)?;
    let mut ahead = Map::new();
    for line in listed.lines() {
        let mut fields = line.split_whitespace();
        let (Some(name), Some(commit)) = (fields.next(), fields.next()) else {
            continue;
        };
        let name = name.strip_prefix(task::REFS).unwrap_or(name);
        let count = attempt(
            repo,
            &["rev-list", "--count", &format!("{head}..{commit}")],
            &[],
        )?
        .1;
        ahead.insert(
            name.to_string(),
            json!(count.trim().parse::<u64>().unwrap_or(0)),
        );
    }
    Ok(json!({"main": &head[..8.min(head.len())], "branches": ahead}))
}

impl Recorder {
    fn new(path: Option<&str>, repo: &str) -> Result<Self> {
        if let Some(path) = path {
            fs::write(path, "")?;
        }
        Ok(Recorder {
            path: path.map(str::to_string),
            repo: repo.to_string(),
            steps: Mutex::new(Vec::new()),
            zero: Instant::now(),
        })
    }

    /// Run one step and record it. Returns whether it succeeded.
    ///
    /// With `silent`, a step whose action asks for that phase is not recorded.
    fn step(
        &self,
        phase: &str,
        who: &str,
        action: impl FnOnce() -> Result<Said>,
        silent: Option<&str>,
    ) -> Result<bool> {
        let started = Instant::now();
        let (mut ok, said, mut phase) = match action() {
            Ok(Said::Text(text)) => (true, text, phase.to_string()),
            Ok(Said::Ran(code, text)) => (code == 0, text, phase.to_string()),
            Ok(Said::Phased(code, text, other)) => (code == 0, text, other.to_string()),
            Err(error) => (false, error.0, phase.to_string()),
        };
        if silent == Some(phase.as_str()) {
            return Ok(ok);
        }
        let ended = Instant::now();
        let last: Vec<&str> = said
            .trim()
            .lines()
            .filter(|l| !l.trim().is_empty())
            .collect();
        // A step that failed keeps more of what it printed, since the table shows it.
        let (lines, chars_kept) = if ok { (12, 1500) } else { (40, 4000) };
        let tail = &last[last.len().saturating_sub(lines)..];
        let joined = tail.join("\n");
        let output: String = {
            let chars: Vec<char> = joined.chars().collect();
            chars[chars.len().saturating_sub(chars_kept)..]
                .iter()
                .collect()
        };
        let mut entry = Map::new();
        entry.insert("phase".into(), json!(std::mem::take(&mut phase)));
        entry.insert("who".into(), json!(who));
        entry.insert(
            "start".into(),
            json!(round3((started - self.zero).as_secs_f64())),
        );
        entry.insert(
            "seconds".into(),
            json!(round3((ended - started).as_secs_f64())),
        );
        entry.insert("ok".into(), json!(ok));
        entry.insert("said".into(), json!(last.last().copied().unwrap_or("")));
        entry.insert("output".into(), json!(output));
        if let Value::Object(more) = snapshot(&self.repo)? {
            entry.extend(more);
        }
        ok = ok && true;
        let mut steps = held(&self.steps);
        steps.push(Value::Object(entry.clone()));
        if let Some(path) = &self.path {
            let mut file = fs::OpenOptions::new()
                .append(true)
                .create(true)
                .open(path)?;
            writeln!(file, "{}", crate::out::compact(&Value::Object(entry)))?;
        }
        Ok(ok)
    }
}

#[derive(Debug, Clone, Default)]
struct Fill {
    branch: String,
    run: String,
    patches: Vec<String>,
    holes: Vec<String>,
    /// The prompt file's absolute path, and its text.
    prompt_file: Option<String>,
    prompt: String,
}

struct Plan {
    name: Option<String>,
    check: Option<String>,
    shared: bool,
    declare: Option<String>,
    fills: Vec<Fill>,
}

fn strings(table: &toml::Table, key: &str) -> Vec<toml::Value> {
    match table.get(key) {
        Some(toml::Value::Array(items)) => items.clone(),
        _ => vec![],
    }
}

fn text_of(table: &toml::Table, key: &str) -> Option<String> {
    table
        .get(key)
        .and_then(toml::Value::as_str)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
}

fn load(path: &str) -> Result<Plan> {
    let source = fs::read_to_string(path).map_err(|e| {
        Error::new(format!(
            "Could not read the plan {path}: {}.",
            view::strerror(&e)
        ))
    })?;
    let plan: toml::Table = source.parse().map_err(|e: toml::de::Error| {
        Error::new(format!(
            "The plan {path} is not valid TOML: {}. Fix it and run again.",
            e.message()
        ))
    })?;
    let mut fills = Vec::new();
    for item in strings(&plan, "fill") {
        let empty = toml::Table::new();
        let table = item.as_table().unwrap_or(&empty);
        let (Some(branch), Some(run)) = (text_of(table, "branch"), text_of(table, "run")) else {
            bail!("Every [[fill]] in {path} needs a `branch` and a `run` command.");
        };
        task::reference(&branch)?;
        let mut fill = Fill {
            branch,
            run,
            ..Fill::default()
        };
        for id in strings(table, "patches") {
            match id.as_str() {
                Some(id) if patches::valid(id) => fill.patches.push(id.to_string()),
                _ => {
                    let shown = id.as_str().map_or_else(|| id.to_string(), str::to_string);
                    bail!(
                        "'{shown}' in `patches` of {path} is not a patch ID. Use letters, digits, `-`, `_` and `.`, as in `patches = [\"search.index\"]`."
                    );
                }
            }
        }
        fill.holes = strings(table, "holes")
            .iter()
            .filter_map(|h| h.as_str().map(str::to_string))
            .collect();
        if let Some(file) = text_of(table, "prompt_file") {
            let base = fs::canonicalize(path).unwrap_or_else(|_| path.into());
            let at = base.parent().unwrap_or(Path::new("")).join(&file);
            match fs::read_to_string(&at) {
                Ok(text) => {
                    fill.prompt = text;
                    fill.prompt_file = Some(at.to_string_lossy().to_string());
                }
                Err(_) => bail!(
                    "The prompt_file of '{}' in {path} cannot be read: {}. Give its path relative to the plan file, or as an absolute path.",
                    fill.branch,
                    at.display()
                ),
            }
        }
        fills.push(fill);
    }
    if fills.is_empty() {
        bail!("The plan {path} has no [[fill]]. Add at least one.");
    }
    let (name, declare) = (text_of(&plan, "name"), text_of(&plan, "declare"));
    if declare.is_some() && name.is_none() {
        bail!("The plan {path} has a `declare` command and no `name` for its branch.");
    }
    Ok(Plan {
        name,
        check: text_of(&plan, "check"),
        shared: plan
            .get("shared")
            .and_then(toml::Value::as_bool)
            .unwrap_or(false),
        declare,
        fills,
    })
}

/// Python's `shlex.quote`.
fn quote(text: &str) -> String {
    let safe = |c: char| {
        c.is_alphanumeric()
            || matches!(c, '_' | '@' | '%' | '+' | '=' | ':' | ',' | '.' | '/' | '-')
    };
    if !text.is_empty() && text.chars().all(safe) {
        text.to_string()
    } else {
        format!("'{}'", text.replace('\'', "'\"'\"'"))
    }
}

fn command(
    repo: &str,
    branch: &str,
    line: &str,
    start: Option<&str>,
    note: &str,
    fill: Option<&Fill>,
    net: Net,
) -> Result<Said> {
    let fresh = if task::tip(repo, branch)?.is_none() {
        start
    } else {
        None
    };
    let mut line = line.replace("{note}", &note.replace('\'', "\u{2019}"));
    let mut env = vec![("QUILT_NOTE".to_string(), note.to_string())];
    if let Some(fill) = fill
        && let Some(file) = &fill.prompt_file
    {
        line = line.replace("{prompt_file}", &quote(file));
        env.push(("QUILT_PROMPT_FILE".into(), file.clone()));
        env.push(("QUILT_PROMPT".into(), fill.prompt.clone()));
    }
    let (code, output) = view::run_captured(
        repo,
        branch,
        &["sh".into(), "-c".into(), line],
        None,
        fresh,
        &env,
        net,
    )?;
    Ok(Said::Ran(code, output))
}

/// A fill that is ready to merge: what it changed in signatures, the words it added, and how
/// many times it was sent back.
#[derive(Clone)]
struct Ready {
    fill: Fill,
    edges: Vec<String>,
    words: BTreeSet<String>,
    sent: usize,
}

/// A fill whose check failed on a clean merge, waiting for another fill to merge.
struct Parked {
    ready: Ready,
    said: String,
}

/// What the fills share while they finish: one at a time.
#[derive(Default)]
struct Shared {
    /// What each merged signature change did.
    landed: Vec<Vec<String>>,
    refused: bool,
    halted: bool,
    /// A check that fails on a clean merge may only be waiting for a fill that has not merged yet.
    /// So that fill is parked, not refused, and tried again each time another one merges.
    parked: IndexMap<String, Parked>,
    /// Fills already merged, with the words they added and how often they were sent back. One that
    /// mentions a signature that changes after it merged is sent back too, from the plan's branch
    /// as it now is, so the rule holds whichever fill finishes first.
    done: IndexMap<String, (Fill, BTreeSet<String>, usize)>,
}

type Scope<'s, 'e> = std::thread::Scope<'s, 'e>;

struct Context<'a> {
    repo: &'a str,
    name: Option<&'a str>,
    check: Option<&'a str>,
    shared: bool,
    verify: bool,
    log: &'a Recorder,
    /// What went wrong in a fill's thread, for the plan to stop on.
    errors: Mutex<Vec<Error>>,
}

/// The name a signature goes by in a fill's words: `path::Unit.name` is `name`.
fn short_name(unit: &str) -> &str {
    let tail = unit.rsplit("::").next().unwrap_or(unit);
    tail.rsplit('.').next().unwrap_or(tail)
}

impl<'e> Context<'e> {
    /// What a fill's command gets: its own localhost, or the machine's ports if the plan says so.
    fn net(&self) -> Net {
        if self.shared {
            Net::Shared
        } else {
            Net::Private
        }
    }

    /// Run a fill in a thread of its own, from round `first_round`.
    fn start<'s>(
        &'e self,
        scope: &'s Scope<'s, 'e>,
        gate: &'e Mutex<Shared>,
        fill: Fill,
        note: String,
        seen: usize,
        first_round: usize,
    ) {
        scope.spawn(move || {
            if let Err(error) = self.one(scope, gate, &fill, note, seen, first_round) {
                held(&self.errors).push(error);
            }
        });
    }

    fn try_merge<'s>(
        &'e self,
        scope: &'s Scope<'s, 'e>,
        gate: &'e Mutex<Shared>,
        shared: &mut Shared,
        ready: &Ready,
        quiet: bool,
    ) -> Result<bool> {
        let branch = ready.fill.branch.as_str();
        let mut failed: Vec<String> = Vec::new();
        let action = || match merge::merge(
            self.repo,
            branch,
            self.check,
            true,
            false,
            self.verify,
            self.shared,
        ) {
            Ok(text) => Ok(Said::Ran(0, text)),
            Err(error) if error.1 => {
                failed.push(error.0);
                Ok(Said::Phased(
                    0,
                    format!(
                        "Parked: the check `{}` failed on the merged result, which may need a fill that has not merged yet. It is tried again as the others merge.",
                        self.check.unwrap_or("")
                    ),
                    "park",
                ))
            }
            Err(error) => Err(error),
        };
        let ok = self
            .log
            .step("merge", branch, action, quiet.then_some("park"))?;
        if let Some(said) = failed.into_iter().next() {
            shared.parked.insert(
                branch.to_string(),
                Parked {
                    ready: ready.clone(),
                    said,
                },
            );
            return Ok(false);
        }
        shared.parked.shift_remove(branch);
        shared.refused = shared.refused || !ok;
        if ok {
            let (fill, words) = (ready.fill.clone(), ready.words.clone());
            shared
                .done
                .insert(branch.to_string(), (fill, words, ready.sent));
            if !ready.edges.is_empty() {
                shared.landed.push(ready.edges.clone());
                self.send_back(scope, gate, shared, branch, &ready.edges)?;
            }
        }
        Ok(ok)
    }

    /// Fills that merged before this signature changed, and mention it, are run again.
    fn send_back<'s>(
        &'e self,
        scope: &'s Scope<'s, 'e>,
        gate: &'e Mutex<Shared>,
        shared: &mut Shared,
        changer: &str,
        edges: &[String],
    ) -> Result<()> {
        let names: BTreeMap<&str, &String> = edges.iter().map(|e| (short_name(e), e)).collect();
        let merged: Vec<String> = shared.done.keys().cloned().collect();
        for branch in merged {
            let (fill, words, sent) = shared.done[&branch].clone();
            let uses: Vec<&str> = words
                .iter()
                .map(String::as_str)
                .filter(|w| names.contains_key(w))
                .collect();
            if branch == changer || uses.is_empty() {
                continue;
            }
            shared.done.shift_remove(&branch);
            if sent >= ROUNDS {
                self.log
                    .step("merge", &branch, || Err(stuck(&branch)), None)?;
                shared.refused = true;
                continue;
            }
            let mut units: Vec<&str> = uses.iter().map(|u| names[u].as_str()).collect();
            units.sort();
            let note = format!(
                "The plan changed after your work merged: the signature of {} is different now. Your earlier work is already in the plan branch, which has the new signature, so do not do it again or apply it again. Read what is there and change only what the new signature needs.",
                units.join(", ")
            );
            self.start(scope, gate, fill, note, shared.landed.len(), sent + 1);
        }
        Ok(())
    }

    /// Merge a fill, then try again those parked, for as long as one of them gets in.
    fn merged<'s>(
        &'e self,
        scope: &'s Scope<'s, 'e>,
        gate: &'e Mutex<Shared>,
        shared: &mut Shared,
        ready: &Ready,
    ) -> Result<()> {
        let mut again = self.try_merge(scope, gate, shared, ready, false)?;
        while again && !shared.parked.is_empty() {
            again = false;
            let waiting: Vec<Ready> = shared.parked.values().map(|p| p.ready.clone()).collect();
            for ready in waiting {
                if self.try_merge(scope, gate, shared, &ready, true)? {
                    again = true;
                    break; // `any` stops at the first that gets in
                }
            }
        }
        Ok(())
    }

    fn one<'s>(
        &'e self,
        scope: &'s Scope<'s, 'e>,
        gate: &'e Mutex<Shared>,
        fill: &Fill,
        mut note: String,
        mut seen: usize,
        first_round: usize,
    ) -> Result<()> {
        let repo = self.repo;
        let branch = fill.branch.as_str();
        for sent in first_round..=ROUNDS {
            let ran = self.log.step(
                if sent == 0 { "fill" } else { "replan" },
                branch,
                || {
                    command(
                        repo,
                        branch,
                        &fill.run,
                        self.name,
                        &note,
                        Some(fill),
                        self.net(),
                    )
                },
                None,
            )?;
            if !ran {
                held(gate).halted = true; // a fill whose command failed has filled nothing
                return Ok(());
            }
            {
                let mut shared = held(gate);
                if shared.halted {
                    return Ok(());
                }
                let Some(tip) = task::tip(repo, branch)? else {
                    // sent back after it merged, and it had nothing to change
                    self.log.step(
                        "merge",
                        branch,
                        || Ok(Said::Text("Nothing to merge: nothing was changed.".into())),
                        None,
                    )?;
                    shared
                        .done
                        .insert(branch.to_string(), (fill.clone(), BTreeSet::new(), sent));
                    return Ok(());
                };
                let target = match self.name {
                    Some(name) => task::tip(repo, name)?.unwrap_or_default(),
                    None => task::base(repo)?,
                };
                let start = git(repo, &["merge-base", &target, branch])?
                    .trim()
                    .to_string();
                let mut names: BTreeMap<String, String> = BTreeMap::new();
                for found in &shared.landed[seen.min(shared.landed.len())..] {
                    for e in found {
                        names.insert(short_name(e).to_string(), e.clone());
                    }
                }
                // What the fill mentions, less the names of the signatures it changed itself: where
                // it writes a declaration it does not call the one another fill changed, and a
                // unit of the same name elsewhere is not the unit that changed.
                let edges = status::edges_between(repo, &start, &tip)?;
                let own: BTreeSet<&str> = edges.iter().map(|e| short_name(e)).collect();
                let mut words = status::words_added(repo, &start, &tip)?;
                words.retain(|w| !own.contains(w.as_str()));
                let uses: BTreeSet<&String> =
                    words.iter().filter(|w| names.contains_key(*w)).collect();
                if uses.is_empty() {
                    let ready = Ready {
                        fill: fill.clone(),
                        edges,
                        words,
                        sent,
                    };
                    return self.merged(scope, gate, &mut shared, &ready);
                }
                if sent == ROUNDS {
                    self.log
                        .step("merge", branch, || Err(stuck(branch)), None)?;
                    shared.refused = true;
                    return Ok(());
                }
                let mut units: Vec<&String> = uses.iter().map(|u| &names[*u]).collect();
                units.sort();
                let listed = units
                    .iter()
                    .map(|u| u.as_str())
                    .collect::<Vec<_>>()
                    .join(", ");
                note = format!(
                    "The plan changed while you worked: the signature of {listed} is different now. Your branch has been brought up to date and still holds your earlier work, so do not do it again or apply it again. Read the new signature and change only what it needs."
                );
                seen = shared.landed.len();
            }
            // bring it up to date, then run it again
            let onto = match self.name {
                Some(name) => name.to_string(),
                None => status::branch_of(repo),
            };
            command(
                repo,
                branch,
                &format!("git merge -q --no-edit {onto} || true"),
                self.name,
                "",
                None,
                Net::Shared, // Git only: it binds no port
            )?;
        }
        Ok(())
    }
}

fn stuck(branch: &str) -> Error {
    Error::new(format!(
        "'{branch}' was updated {ROUNDS} times and the plan was still changing under it. Settle the signatures by hand, then run the plan again."
    ))
}

pub fn run(repo: &str, path: &str, log_path: Option<&str>, merge_plan: bool) -> Result<Log> {
    let plan = load(path)?;
    let log = Recorder::new(log_path, repo)?;
    // A fill that already merged into the plan's branch is not run again: its branch is gone and
    // its merge is in the plan's history. The outline is there already too, and running `declare`
    // again could write the stand-ins over what the fills put in.
    let mut done_before: Vec<String> = Vec::new();
    if let Some(name) = plan.name.as_deref() {
        for fill in &plan.fills {
            if was_merged(repo, name, &fill.branch)? {
                done_before.push(fill.branch.clone());
            }
        }
    }
    let outcome = execute(repo, &plan, &log, merge_plan, &done_before);
    // However the plan ended, a fill that is not merged is said so, as a step of its own: the
    // table, the exit status and the log must not call a plan done while work is left out.
    let left = unmerged(&plan, &done_before, &held(&log.steps));
    for (branch, why) in left {
        log.step("unmerged", &branch, || Err(Error::new(why)), None)?;
    }
    outcome?;
    Ok(Log {
        steps: held(&log.steps).clone(),
        plan: (path.to_string(), plan.name.clone()),
    })
}

/// The fills that did not end up merged, each with why, from what the log says happened to it.
///
/// A fill is merged when the last thing recorded for it is a merge that succeeded (including
/// "nothing to merge"), or when an earlier run of the plan merged it.
fn unmerged(plan: &Plan, resumed: &[String], steps: &[Value]) -> Vec<(String, String)> {
    let stopped = steps
        .iter()
        .find(|s| !s["ok"].as_bool().unwrap_or(false))
        .map(|s| {
            format!(
                "the plan stopped at the {} step for '{}': {}",
                s["phase"].as_str().unwrap_or(""),
                s["who"].as_str().unwrap_or(""),
                s["said"].as_str().unwrap_or("")
            )
        });
    let mut out = Vec::new();
    for fill in &plan.fills {
        if resumed.contains(&fill.branch) {
            continue;
        }
        let last = steps
            .iter()
            .rev()
            .find(|s| s["who"].as_str() == Some(fill.branch.as_str()));
        let ok = last.is_some_and(|s| s["ok"].as_bool().unwrap_or(false));
        let phase = last.and_then(|s| s["phase"].as_str()).unwrap_or("");
        let said = last.and_then(|s| s["said"].as_str()).unwrap_or("");
        let branch = &fill.branch;
        let why = match (last, ok, phase) {
            (Some(_), true, "merge") => continue,
            (None, ..) => format!(
                "it never started: {}",
                stopped.as_deref().unwrap_or("the plan ended before it ran")
            ),
            (Some(_), false, "merge") => format!("its merge was refused: {said}"),
            (Some(_), false, "replan") => format!(
                "it was sent back to run again and the command failed ({said}). Its earlier work is on the branch '{branch}'"
            ),
            (Some(_), false, _) => {
                format!("its command failed ({said}). What it saved is on the branch '{branch}'")
            }
            (Some(_), true, "park") => {
                "its check failed on the merged result and no other fill made it pass".to_string()
            }
            (Some(_), true, _) => format!(
                "it finished, but the plan stopped before it was merged ({}). Its work is on the branch '{branch}'",
                stopped.as_deref().unwrap_or("another step failed")
            ),
        };
        out.push((branch.clone(), why));
    }
    out
}

fn execute(
    repo: &str,
    plan: &Plan,
    log: &Recorder,
    merge_plan: bool,
    done_before: &[String],
) -> Result<()> {
    let (name, check) = (plan.name.as_deref(), plan.check.as_deref());
    let mut declared = plan.declare.as_deref();
    let net = if plan.shared {
        Net::Shared
    } else {
        Net::Private
    };
    let fills: Vec<Fill> = plan
        .fills
        .iter()
        .filter(|f| !done_before.contains(&f.branch))
        .cloned()
        .collect();
    if let (Some(name), false) = (name, done_before.is_empty()) {
        declared = None;
        let said = format!(
            "{} already merged into '{name}', so {} not run again.",
            done_before.join(", "),
            if done_before.len() == 1 {
                "it is"
            } else {
                "they are"
            }
        );
        log.step("resume", name, || Ok(Said::Text(said)), None)?;
    }

    if let Some(name) = name
        && behind(repo, name)?
        && !log.step("update", name, || update(repo, name).map(Said::Text), None)?
    {
        return Ok(());
    }
    if let Some(declared) = declared {
        let name = name.unwrap_or("");
        if !log.step(
            "declare",
            name,
            || command(repo, name, declared, None, "", None, net),
            None,
        )? {
            return Ok(());
        }
    }
    let wanted: Vec<&String> = fills.iter().flat_map(|f| f.patches.iter()).collect();
    if let (Some(name), None) = (name, declared) {
        // the outline was committed beforehand, so it is read, not trusted
        if !log.step(
            "outline",
            name,
            || outlined(repo, name, &fills).map(Said::Text),
            None,
        )? {
            return Ok(());
        }
        if !log.step(
            "check",
            name,
            || outline_check(repo, name, check, plan.shared).map(Said::Text),
            None,
        )? {
            return Ok(());
        }
    } else if !wanted.is_empty()
        && !log.step(
            "patches",
            name.unwrap_or(""),
            || marked(repo, name, &wanted).map(Said::Text),
            None,
        )?
    {
        return Ok(());
    }
    for fill in &fills {
        let mut take = fill.holes.clone();
        take.extend(
            fill.patches
                .iter()
                .map(|i| format!("{}{i}", patches::PATCH)),
        );
        if !take.is_empty()
            && !log.step(
                "assign",
                &fill.branch,
                || {
                    locks::take(repo, &fill.branch, &take, locks::TASK, None)?;
                    Ok(Said::Text(String::new()))
                },
                None,
            )?
        {
            return Ok(());
        }
    }

    // Each fill is merged as soon as it is done, one merge at a time, and no fill waits for another
    // that is still running, being sent back or refused. A fill that changed a signature has
    // changed the plan: it is merged like any other, and every fill that finishes after it and
    // mentions what it changed is sent back first, with a note.
    let gate = Mutex::new(Shared::default());
    // the outline passed its check, so the plan can be checked
    let context = Context {
        repo,
        name,
        check,
        shared: plan.shared,
        verify: name.is_some() && declared.is_none(),
        log,
        errors: Mutex::new(Vec::new()),
    };
    std::thread::scope(|scope| {
        for fill in &fills {
            context.start(scope, &gate, fill.clone(), String::new(), 0, 0);
        }
    });
    if let Some(error) = held(&context.errors).drain(..).next() {
        return Err(error);
    }
    let mut shared = held(&gate);
    let parked = std::mem::take(&mut shared.parked);
    for (branch, waiting) in parked {
        // still failing with every other fill merged
        log.step("merge", &branch, || Err(Error::new(waiting.said)), None)?;
        shared.refused = true;
    }
    if let Some(name) = name
        && merge_plan
        && !shared.refused
        && !shared.halted
    {
        log.step(
            "merge",
            name,
            || {
                merge::merge(repo, name, check, true, check.is_some(), false, plan.shared)
                    .map(Said::Text)
            },
            None,
        )?;
    }
    Ok(())
}

/// Whether a fill's branch is gone because it was merged into the plan's branch.
fn was_merged(repo: &str, name: &str, branch: &str) -> Result<bool> {
    let Some(tip) = task::tip(repo, name)? else {
        return Ok(false);
    };
    if task::tip(repo, branch)?.is_some() {
        return Ok(false);
    }
    let into = task::parent(repo, name)?.unwrap_or_else(|| status::branch_of(repo));
    let Some(start) = task::tip(repo, &into)? else {
        return Ok(false);
    };
    let (code, said) = attempt(
        repo,
        &["log", "--merges", "--format=%s", &format!("{start}..{tip}")],
        &[],
    )?;
    let wanted = format!("Merge branch '{branch}'");
    Ok(code == 0 && said.lines().any(|l| l == wanted))
}

/// Whether the plan's branch is there and the main line has commits it does not.
fn behind(repo: &str, name: &str) -> Result<bool> {
    let tip = task::tip(repo, name)?;
    let into = task::parent(repo, name)?.unwrap_or_else(|| status::branch_of(repo));
    let onto = task::tip(repo, &into)?;
    let (Some(tip), Some(onto)) = (tip, onto) else {
        return Ok(false);
    };
    Ok(attempt(repo, &["merge-base", "--is-ancestor", &onto, &tip], &[])?.0 != 0)
}

/// A plan branch that is behind the main line is brought up to date, or refused.
fn update(repo: &str, name: &str) -> Result<String> {
    let into = task::parent(repo, name)?.unwrap_or_else(|| status::branch_of(repo));
    let line = format!("git merge -q --no-edit {into} || {{ git merge --abort; exit 1; }}");
    let (code, _) = view::run_captured(
        repo,
        name,
        &["sh".into(), "-c".into(), line],
        None,
        None,
        &[],
        Net::Shared, // Git only: it binds no port
    )?;
    if code != 0 {
        bail!(
            "The plan branch '{name}' is out of date: {into} has moved on, and the two conflict. Run `git quilt run {name} -- git merge {into}`, settle the conflict there, commit, then run the plan again."
        );
    }
    Ok(format!(
        "'{name}' was out of date, and has been updated from {into}."
    ))
}

/// The outline is on the plan's branch, and every patch in it has a fill.
fn outlined(repo: &str, name: &str, fills: &[Fill]) -> Result<String> {
    let tip = task::tip(repo, name)?;
    let into = task::parent(repo, name)?.unwrap_or_else(|| status::branch_of(repo));
    let head = match task::tip(repo, &into)? {
        Some(head) => head,
        None => task::base(repo)?,
    };
    let same = match &tip {
        None => true,
        Some(tip) => {
            git(repo, &["rev-parse", &format!("{tip}^{{tree}}")])?
                == git(repo, &["rev-parse", &format!("{head}^{{tree}}")])?
        }
    };
    let Some(tip) = tip.filter(|_| !same) else {
        let why = if task::tip(repo, name)?.is_none() {
            "not there".to_string()
        } else {
            format!("no different from {into}")
        };
        bail!(
            "The plan branch '{name}' has no outline: it is {why}. Commit the shared signatures, each with a working stand-in marked `{} ID for BRANCH`, to it with `git quilt run {name} -- COMMAND`, then run the plan again.",
            patches::WORD
        );
    };
    let marks = patches::find(repo, &tip)?;
    let have: BTreeSet<&String> = marks.iter().map(|m| &m.id).collect();
    let listed: BTreeSet<&String> = fills.iter().flat_map(|f| f.patches.iter()).collect();
    let missing: Vec<&str> = listed.difference(&have).map(|s| s.as_str()).collect();
    if !missing.is_empty() {
        bail!(
            "The plan lists patches that have no marker on {name}: {}. Add `{} ID for BRANCH` to each stand-in (in its doc comment or a comment line in its body) and commit it to {name}, then run the plan again.",
            missing.join(", "),
            patches::WORD
        );
    }
    let branches: BTreeSet<&String> = fills.iter().map(|f| &f.branch).collect();
    let stray: BTreeSet<&str> = marks
        .iter()
        .filter(|m| m.branch.as_ref().is_some_and(|b| !branches.contains(b)))
        .map(|m| m.id.as_str())
        .collect();
    let loose: BTreeSet<&str> = marks
        .iter()
        .filter(|m| m.branch.is_none() && !listed.contains(&m.id))
        .map(|m| m.id.as_str())
        .collect();
    if !stray.is_empty() || !loose.is_empty() {
        let mut said = Vec::new();
        if !stray.is_empty() {
            said.push(format!(
                "marked for a branch that is not a fill: {}",
                stray.into_iter().collect::<Vec<_>>().join(", ")
            ));
        }
        if !loose.is_empty() {
            said.push(format!(
                "with no fill: {}",
                loose.into_iter().collect::<Vec<_>>().join(", ")
            ));
        }
        bail!(
            "The outline on {name} has patches {}. Give each a fill: add its ID to the `patches` of a [[fill]], or mark it `{} ID for BRANCH` with the branch of a fill, then run the plan again.",
            said.join("; "),
            patches::WORD
        );
    }
    let mut unmarked: Vec<&str> = fills
        .iter()
        .filter(|f| {
            f.patches.is_empty()
                && f.holes.is_empty()
                && !marks
                    .iter()
                    .any(|m| m.branch.as_deref() == Some(f.branch.as_str()))
        })
        .map(|f| f.branch.as_str())
        .collect();
    unmarked.sort();
    let note = if unmarked.is_empty() {
        String::new()
    } else {
        format!(" {} fill no patch.", unmarked.join(", "))
    };
    Ok(format!(
        "The outline on {name} has {} patches, each with a fill.{note}",
        have.len()
    ))
}

/// The check passes on the outline, before any fill starts.
fn outline_check(repo: &str, name: &str, check: Option<&str>, shared: bool) -> Result<String> {
    let found = match check {
        Some(c) => Some(c.to_string()),
        None => status::first_look(repo)?.check_commands.into_iter().next(),
    };
    let Some(check) = found else {
        return Ok(
            "The outline was not checked: the plan names no `check` and none was found.".into(),
        );
    };
    let trial = format!("quilt-outline-{name}");
    let tip = task::tip(repo, name)?.unwrap_or_default();
    git(repo, &["update-ref", &task::reference(&trial)?, &tip])?;
    let ran = view::run_captured(
        repo,
        &trial,
        &["sh".into(), "-c".into(), check.clone()],
        None,
        None,
        &[],
        if shared { Net::Shared } else { Net::Alone },
    );
    view::remove(repo, &trial)?;
    attempt(repo, &["update-ref", "-d", &task::reference(&trial)?], &[])?;
    let (code, output) = ran?;
    if code != 0 {
        let tail = merge::tail_of(&output);
        if merge::did_not_start(code, &output) {
            let main = view::main_checkout(repo)?.to_string_lossy().to_string();
            bail!(
                "The check `{check}` could not run on the outline in '{name}' (it exited with {code}), so no fill was started.\n{tail}\n{} Then run the plan again.",
                merge::not_started_advice(
                    &main,
                    "name another command as `check` in the plan file"
                )
            );
        }
        let hint = if !shared && alone::needed_outside(&output) {
            format!(
                " {} put `shared = true` in the plan file.",
                alone::NEEDS_NETWORK
            )
        } else {
            String::new()
        };
        bail!(
            "{tail}\nThe check `{check}` fails on the outline in '{name}', so no fill was started. Fix the stand-ins on the branch with `git quilt run {name} -- COMMAND`, commit, and run the plan again.{hint}"
        );
    }
    Ok(format!("The outline passes the check (`{check}`)."))
}

/// Every patch a fill lists has a marker on the plan's branch.
fn marked(repo: &str, name: Option<&str>, wanted: &[&String]) -> Result<String> {
    let at = match name {
        Some(name) => match task::tip(repo, name)? {
            Some(tip) => tip,
            None => task::base(repo)?,
        },
        None => task::base(repo)?,
    };
    let have: BTreeSet<String> = patches::find(repo, &at)?
        .into_iter()
        .map(|m| m.id)
        .collect();
    let mut seen = BTreeSet::new();
    let missing: Vec<&str> = wanted
        .iter()
        .filter(|i| seen.insert(i.as_str()))
        .filter(|i| !have.contains(**i))
        .map(|i| i.as_str())
        .collect();
    if !missing.is_empty() {
        bail!(
            "The plan lists patches that have no marker on {}: {}. Make the outline carry `{} ID` in each stand-in (in its doc comment or a comment line in its body), then run the plan again.",
            name.unwrap_or("the current branch"),
            missing.join(", "),
            patches::WORD
        );
    }
    Ok(format!("{} patches are marked.", seen.len()))
}

/// The line that names the fills whose work is not in the plan's branch or the main line.
fn not_merged(left: &[&str]) -> String {
    let (noun, theirs) = if left.len() == 1 {
        ("fill", "Its")
    } else {
        ("fills", "Their")
    };
    format!(
        "NOT MERGED, so the plan is not done: {} {noun} ({}). {theirs} work is still on {} own {}, and the rows marked x above say why.",
        left.len(),
        left.join(", "),
        theirs.to_lowercase(),
        if left.len() == 1 {
            "branch"
        } else {
            "branches"
        }
    )
}

pub fn render(log: &Log) -> String {
    let mut lines = vec!["  start  took    step      branch".to_string()];
    for s in &log.steps {
        let ok = s["ok"].as_bool().unwrap_or(false);
        let phase = s["phase"].as_str().unwrap_or("");
        let mut line = format!(
            "{} {:5.1}s {:5.1}s  {:<8}  {}",
            if ok { " " } else { "x" },
            s["start"].as_f64().unwrap_or(0.0),
            s["seconds"].as_f64().unwrap_or(0.0),
            phase,
            s["who"].as_str().unwrap_or("")
        );
        if !ok {
            // A step that failed shows the last lines of what it printed, not only the last one:
            // for a check, that is the failing command's own output.
            let printed = s["output"].as_str().unwrap_or("");
            let said = s["said"].as_str().unwrap_or("");
            let shown = if printed.is_empty() { said } else { printed };
            for text in shown.lines() {
                line.push_str(&format!("\n{:27}{text}", ""));
            }
        } else if phase == "merge" || phase == "park" || phase == "resume" {
            line.push_str(&format!("\n{:27}{}", "", s["said"].as_str().unwrap_or("")));
        }
        lines.push(line);
    }
    lines.push(String::new());
    let failed: Vec<&Value> = log
        .steps
        .iter()
        .filter(|s| !s["ok"].as_bool().unwrap_or(false) && s["phase"].as_str() != Some("unmerged"))
        .collect();
    let left: Vec<&str> = log
        .steps
        .iter()
        .filter(|s| s["phase"].as_str() == Some("unmerged"))
        .map(|s| s["who"].as_str().unwrap_or(""))
        .collect();
    let Some(first) = failed.first() else {
        if left.is_empty() {
            lines.push("Every step succeeded.".to_string());
        } else {
            lines.push(not_merged(&left));
        }
        return lines.join("\n");
    };
    let (path, name) = &log.plan;
    let more = if failed.len() > 1 {
        format!(
            " {} more did not succeed; each says what to do.",
            failed.len() - 1
        )
    } else {
        String::new()
    };
    let again = if path.is_empty() {
        "the plan".to_string()
    } else {
        format!("`git quilt plan {path}`")
    };
    lines.push(format!(
        "Stopped at the {} step for '{}'.{more} To resume, fix what it says, then run {again} again.",
        first["phase"].as_str().unwrap_or(""),
        first["who"].as_str().unwrap_or("")
    ));
    if !left.is_empty() {
        lines.push(not_merged(&left));
    }
    let merged: Vec<&str> = log
        .steps
        .iter()
        .filter(|s| {
            s["ok"].as_bool().unwrap_or(false)
                && s["phase"].as_str() == Some("merge")
                && Some(s["who"].as_str().unwrap_or("")) != name.as_deref()
        })
        .map(|s| s["who"].as_str().unwrap_or(""))
        .collect();
    if let Some(name) = name {
        if merged.is_empty() {
            lines.push("Every fill runs again, on the branch it has, with what it saved.".into());
        } else {
            lines.push(format!(
                "Fills already merged into '{name}' ({}) are not run again. The others run again on the branches they have, with what they saved.",
                merged.join(", ")
            ));
        }
    }
    lines.join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quoting_matches_shlex() {
        assert_eq!(quote("plain/path-1.md"), "plain/path-1.md");
        assert_eq!(quote("it's here"), "'it'\"'\"'s here'");
        assert_eq!(quote(""), "''");
    }
}
