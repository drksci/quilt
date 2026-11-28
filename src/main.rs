//! Several agents on one repository at once, each on its own branch in a private view.
//!
//! Git finds this as `git quilt` once `git-quilt` is on PATH.

mod alone;
mod error;
mod git;
mod locks;
mod mcp;
mod merge;
mod out;
mod patches;
mod pin;
mod plan;
mod ports;
mod status;
mod survey;
mod task;
mod units;
mod view;

use std::io::IsTerminal;

use clap::{Args, Parser, Subcommand};

use crate::error::{Error, Result};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Git's own word for giving a piece of work to someone: `git quilt assign` is `lock`.
#[derive(Parser)]
#[command(
    name = "git-quilt",
    bin_name = "git quilt",
    version = VERSION,
    about = "Several agents on one repository at once, each on its own branch in a private view.",
    long_about = "Several agents on one repository at once, each on its own branch in a private view.\n\nGit finds this as `git quilt` once `git-quilt` is on PATH.",
    disable_help_subcommand = true
)]
struct Cli {
    /// repository to use (default: here)
    #[arg(short = 'C', default_value = ".", global = true, value_name = "REPO")]
    repo: String,
    #[command(subcommand)]
    command: Command,
}

#[derive(Args)]
struct Tier {
    /// kind of view (default: the finest that works)
    #[arg(long, value_parser = ["overlay", "clone", "copy", "checkout"])]
    tier: Option<String>,
    /// start a new branch there
    #[arg(long = "from", value_name = "BRANCH")]
    start: Option<String>,
}

#[derive(Subcommand)]
enum Command {
    /// show branches in flight, locks, patches, and where branches overlap
    Status {
        /// print it as JSON
        #[arg(long)]
        json: bool,
        /// at a terminal, show it again every two seconds until interrupted
        #[arg(long, conflicts_with = "json")]
        watch: bool,
    },
    /// open a shell on a branch, made if new; no checkout is switched
    Switch {
        task: String,
        #[command(flatten)]
        tier: Tier,
        /// use the machine's own ports, not a localhost of the command's own (the default is a
        /// private localhost that keeps the outside network)
        #[arg(long)]
        shared: bool,
    },
    /// run a command on a branch: git quilt run BRANCH -- COMMAND
    Run {
        task: String,
        #[command(flatten)]
        tier: Tier,
        /// report how long the view took to make
        #[arg(long)]
        timing: bool,
        /// merge the branch if the command succeeds
        #[arg(long)]
        merge: bool,
        /// give the command a private localhost and no outside network (a test run)
        #[arg(long)]
        alone: bool,
        /// use the machine's own ports, not a localhost of the command's own (the default is a
        /// private localhost that keeps the outside network)
        #[arg(long)]
        shared: bool,
        /// what to run
        #[arg(last = true, value_name = "-- command")]
        argv: Vec<String>,
    },
    /// run a command with a private localhost: git quilt alone -- COMMAND
    Alone {
        /// bring `lo` up and become the command; for quilt's own use inside the new network
        #[arg(long, hide = true)]
        up: bool,
        /// what to run
        #[arg(last = true, value_name = "-- command")]
        argv: Vec<String>,
    },
    /// delete a branch's view on disk; the branch stays
    Clean { task: String },
    /// assign files or functions to a branch to fill: git quilt assign --for BRANCH PATH...
    Assign {
        /// a path, or a function as PATH::NAME; all or none
        #[arg(required = true)]
        surface: Vec<String>,
        /// the branch that is to fill them
        #[arg(long = "for", value_name = "BRANCH", required = true)]
        task: Option<String>,
    },
    /// lock a file, directory or function so no branch can merge a change to it (your own lock)
    Lock {
        /// a path, or a function as PATH::NAME; all or none
        #[arg(required = true)]
        surface: Vec<String>,
        /// the same as `git quilt assign --for BRANCH`
        #[arg(long = "for", value_name = "BRANCH", hide = true)]
        task: Option<String>,
    },
    /// list the locks
    Locks {
        /// print it as JSON
        #[arg(long)]
        json: bool,
    },
    /// release a lock, or with --for everything assigned to a branch
    Unlock {
        surface: Option<String>,
        /// release everything assigned to it
        #[arg(long = "for", value_name = "BRANCH")]
        task: Option<String>,
    },
    /// merge a branch into the branch it started from, or the main line
    Merge {
        task: String,
        /// the check command to use (default: the one found)
        #[arg(long, value_name = "COMMAND")]
        check: Option<String>,
        /// run the check even if no signature changed
        #[arg(long)]
        always: bool,
        /// merge without running the check
        #[arg(long)]
        no_check: bool,
        /// run the check with the outside network and the machine's ports (default: alone)
        #[arg(long)]
        shared: bool,
    },
    /// run a plan file: check the outline, fill the patches in parallel, merge
    Plan {
        file: String,
        /// write each step as a line of JSON
        #[arg(long, value_name = "FILE")]
        log: Option<String>,
        /// do not merge the plan's branch at the end
        #[arg(long)]
        keep: bool,
    },
    /// report what quilt found in this repository; writes nothing
    Init {
        /// print it as JSON
        #[arg(long)]
        json: bool,
    },
    /// print a briefing for an agent about quilt in this repository
    Brief,
    /// serve quilt as tools for an agent, over MCP on stdio
    Mcp,
    /// in a view, assign to this branch the functions these files have just changed
    Pin {
        /// the files that were edited
        #[arg(required = true)]
        file: Vec<String>,
    },
    /// the same as pin, for an agent's tool hook: reads the hook's JSON on stdin
    Hook,
    /// list the units quilt finds in a file: name, kind, lines, where the body starts
    Units {
        /// the file to read
        file: String,
        /// print it as JSON
        #[arg(long)]
        json: bool,
    },
    /// measure how history collides by file, by function and by kind of file
    Survey {
        /// where to read history from
        #[arg(default_value = "HEAD")]
        rev: String,
        /// commits to read (default 200)
        #[arg(short = 'n', long, default_value_t = 200)]
        commits: usize,
        /// commits treated as in flight together
        #[arg(short = 'w', long, default_value_t = 8)]
        window: usize,
        /// print the raw counts as JSON
        #[arg(long)]
        json: bool,
    },
}

fn main() {
    let cli = Cli::parse();
    let code = match dispatch(cli) {
        Ok(code) => code,
        Err(error) => {
            out::say(&error.0);
            1
        }
    };
    std::process::exit(code & 0xff);
}

fn dispatch(cli: Cli) -> Result<i32> {
    let repo = cli.repo.as_str();
    alone::in_repository(repo);
    match cli.command {
        Command::Status { json, watch } => {
            // A person watching the work: the same report, drawn again in place. Into a pipe it
            // is printed once, since nothing there can be drawn over.
            while watch && std::io::stdout().is_terminal() {
                let mut found = status::status(repo, None)?;
                status::with_ports(repo, &mut found);
                out::line(&format!(
                    "\x1b[H\x1b[2J{}\n\nShown again every 2 s. Ctrl-C to stop.",
                    status::render(&found)
                ));
                std::thread::sleep(std::time::Duration::from_secs(2));
            }
            let mut found = status::status(repo, None)?;
            status::with_ports(repo, &mut found);
            if json {
                out::json(&found);
            } else {
                out::line(&status::render(&found));
            }
        }
        Command::Switch { task, tier, shared } => {
            let net = ports::choose(false, shared)?;
            let shell = std::env::var("SHELL").unwrap_or_else(|_| "sh".into());
            let code = view::run(
                repo,
                &task,
                &[shell],
                tier.tier.as_deref(),
                tier.start.as_deref(),
                net,
            )?;
            warn(repo, &task)?;
            return Ok(code);
        }
        Command::Plan { file, log, keep } => {
            let done = plan::run(repo, &file, log.as_deref(), !keep)?;
            out::line(&plan::render(&done));
            let ok = done
                .steps
                .iter()
                .all(|s| s["ok"].as_bool().unwrap_or(false));
            return Ok(if ok { 0 } else { 1 });
        }
        Command::Merge {
            task,
            check,
            always,
            no_check,
            shared,
        } => {
            out::line(&merge::merge(
                repo,
                &task,
                check.as_deref(),
                !no_check,
                always,
                false,
                shared,
            )?);
        }
        Command::Run {
            task,
            tier,
            timing,
            merge,
            alone,
            shared,
            argv,
        } => {
            let net = ports::choose(alone, shared)?;
            if argv.is_empty() {
                return Err(Error::new(
                    "no command given. Put it after `--`, as in `git quilt run BRANCH -- make test`, or open a shell with `git quilt switch BRANCH`.",
                ));
            }
            let (kind, start) = (tier.tier.as_deref(), tier.start.as_deref());
            // Where a branch that does not exist yet will begin, to tell afterwards whether the
            // command added anything to it.
            let began = if task::tip(repo, &task)?.is_none() {
                Some(match start {
                    Some(from) => task::tip(repo, from)?.unwrap_or_default(),
                    None => {
                        let main = view::main_checkout(repo)?.to_string_lossy().to_string();
                        git::git(&main, &["rev-parse", "HEAD"])?.trim().to_string()
                    }
                })
            } else {
                None
            };
            if timing {
                let made = view::materialise(repo, &task, kind, start)?;
                let took = match made.made_in {
                    None => "reused".to_string(),
                    Some(secs) => format!("made in {secs:.3} s"),
                };
                out::say(&format!("{} view {took}", made.tier));
                out::say(&format!("commands get {}", ports::kind(net, repo)));
            }
            let fresh = if task::tip(repo, &task)?.is_none() {
                start
            } else {
                None
            };
            let before = task::tip(repo, &task)?;
            let code = view::run(repo, &task, &argv, kind, fresh, net)?;
            if !merge && let Some(began) = &began {
                // A run that changed nothing on a branch it made leaves nothing behind.
                if discard_untouched(repo, &task, began)? {
                    if std::io::stdout().is_terminal() {
                        out::line(&format!(
                            "git quilt: nothing was saved to '{task}', so its branch and view were not kept."
                        ));
                    }
                    return Ok(code);
                }
            }
            if !merge && std::io::stdout().is_terminal() {
                // A person at a terminal gets one line saying what was saved. A pipe or an agent
                // gets nothing added, since a command's output may be read as data.
                saved_line(repo, &task, before.as_deref())?;
            }
            if merge && code == 0 {
                out::note(&merge::merge(repo, &task, None, true, false, false, false)?);
            } else {
                warn(repo, &task)?;
            }
            return Ok(code);
        }
        Command::Alone { up, argv } => {
            if up {
                return alone::up(&argv);
            }
            if argv.is_empty() {
                return Err(Error::new(
                    "no command given. Put it after `--`, as in `git quilt alone -- pytest`.",
                ));
            }
            return alone::run(&argv);
        }
        Command::Clean { task } => view::remove(repo, &task)?,
        Command::Lock { surface, task } | Command::Assign { surface, task } => {
            let (holder, by) = match &task {
                Some(task) => (task.clone(), locks::TASK),
                None => (locks::person(repo), locks::PERSON),
            };
            if let Some(task) = &task {
                task::reference(task)?;
            }
            let trimmed: Vec<String> = surface
                .iter()
                .map(|s| s.trim_end_matches('/').to_string())
                .collect();
            let seen = locks::last_seen(repo);
            locks::take(repo, &holder, &trimmed, by, Some(&seen))?;
            for s in &surface {
                if task.is_some() {
                    out::line(&format!("Assigned {s} to {holder}."));
                } else {
                    out::line(&format!("Locked {s} for {holder}."));
                }
            }
        }
        Command::Locks { json } => {
            let found: Vec<locks::Lock> = locks::held(repo)?
                .values()
                .map(|(lock, _)| lock.clone())
                .collect();
            if json {
                out::json(&found);
            } else {
                let seen = locks::last_seen(repo);
                let text = status::render_locks(&found, Some(&seen));
                out::line(if text.is_empty() { "no locks" } else { &text });
            }
        }
        Command::Unlock { surface, task } => {
            if surface.is_none() && task.is_none() {
                return Err(Error::new(
                    "name what to unlock: `git quilt unlock SURFACE` or `--for BRANCH`.",
                ));
            }
            let trimmed = surface
                .as_ref()
                .map(|s| s.trim_end_matches('/').to_string());
            let dropped = locks::release(repo, task.as_deref(), trimmed.as_deref())?;
            let by_marker = match (&task, &surface) {
                (Some(task), None) => patches::release_marked(repo, task)?,
                _ => vec![],
            };
            if dropped.is_empty() && by_marker.is_empty() {
                return Err(Error::new(
                    "nothing matching is locked. List the locks with `git quilt locks`.",
                ));
            }
            let lines: Vec<String> = dropped
                .iter()
                .map(|lock| {
                    if lock.by == locks::TASK {
                        format!("Released {}, assigned to {}.", lock.surface, lock.holder)
                    } else {
                        format!("Unlocked {}, held by {}.", lock.surface, lock.holder)
                    }
                })
                .chain(by_marker.iter().map(|id| {
                    format!(
                        "Released the patch {id}, marked for {}.",
                        task.as_deref().unwrap_or("")
                    )
                }))
                .collect();
            out::line(&lines.join("\n"));
        }
        Command::Init { json } => {
            let look = status::first_look(repo)?;
            if json {
                out::json(&look);
            } else {
                out::line(&status::render_first_look(&look));
            }
        }
        Command::Brief => out::line(&status::brief(&status::first_look(repo)?)),
        Command::Mcp => return mcp::serve(repo),
        Command::Pin { file } => {
            let Some(branch) = pin::inside() else {
                return Err(Error::new(
                    "`git quilt pin` notes what a branch is changing, and this is not a branch's view. Run it in one: `git quilt run BRANCH -- git quilt pin FILE`.",
                ));
            };
            let (pinned, clashes) = pin::pin(repo, &branch, &file)?;
            for surface in &pinned {
                out::line(&format!("Assigned {surface} to {branch}."));
            }
            if !clashes.is_empty() {
                out::say(&pin::refusal(&branch, &clashes));
                return Ok(2);
            }
        }
        Command::Hook => {
            // Outside a view, or for a tool that wrote no file, there is nothing to do.
            let mut said = String::new();
            std::io::Read::read_to_string(&mut std::io::stdin(), &mut said)?;
            if let (Some(branch), Some(path)) = (pin::inside(), pin::hooked_path(&said)) {
                let (_, clashes) = pin::pin(repo, &branch, &[path])?;
                if !clashes.is_empty() {
                    out::say(&pin::refusal(&branch, &clashes));
                    return Ok(2); // the status at which a tool hook hands its words to the agent
                }
            }
        }
        Command::Units { file, json } => {
            let data = std::fs::read(&file).map_err(|error| {
                Error::new(format!(
                    "cannot read {file}: {error}. Give the path of a file, as in `git quilt units src/main.rs`."
                ))
            })?;
            let found = units::outline(&file, &data);
            if json {
                out::json(&found);
            } else {
                out::line(&units::render_outline(&found));
            }
        }
        Command::Survey {
            rev,
            commits,
            window,
            json,
        } => {
            let report = survey::survey(repo, &rev, commits, window)?;
            if report.commits < 2 {
                return Err(Error::new(
                    "fewer than two commits to compare. Make some history, or raise -n.",
                ));
            }
            if json {
                out::json(&report);
            } else {
                out::line(&survey::render(&report));
            }
        }
    }
    Ok(0)
}

/// Delete a branch made for one command, and its view, when the command added nothing to it.
/// Returns whether it did.
fn discard_untouched(repo: &str, task: &str, began: &str) -> Result<bool> {
    let Some(tip) = task::tip(repo, task)? else {
        return Ok(false);
    };
    if tip != began {
        return Ok(false);
    }
    view::remove(repo, task)?;
    // Deleting it with the branch command also drops the upstream the view recorded for it.
    git::git(repo, &["branch", "-D", "--quiet", task])?;
    Ok(true)
}

/// One line on what a command left on the branch: the files it changed, or that it changed none.
fn saved_line(repo: &str, task: &str, before: Option<&str>) -> Result<()> {
    let Some(after) = task::tip(repo, task)? else {
        return Ok(());
    };
    let base = match before {
        Some(commit) => commit.to_string(),
        None => {
            let main = view::main_checkout(repo)?.to_string_lossy().to_string();
            let head = git::git(&main, &["rev-parse", "HEAD"])?.trim().to_string();
            git::git(repo, &["merge-base", &head, &after])?
                .trim()
                .to_string()
        }
    };
    if base == after {
        out::line(&format!("git quilt: nothing new was saved to '{task}'."));
        return Ok(());
    }
    let files = git::git(repo, &["diff", "--name-only", &base, &after])?;
    let files: Vec<&str> = files.lines().collect();
    let shown = files.iter().take(3).copied().collect::<Vec<_>>().join(", ");
    let more = if files.len() > 3 {
        format!(" and {} more", files.len() - 3)
    } else {
        String::new()
    };
    out::line(&format!(
        "git quilt: saved to '{task}': {} changed ({shown}{more}). Merge it with `git quilt merge {task}`.",
        if files.len() == 1 {
            "1 file".to_string()
        } else {
            format!("{} files", files.len())
        }
    ));
    Ok(())
}

fn warn(repo: &str, task: &str) -> Result<()> {
    for concern in status::concerns(repo, task, None)? {
        out::say(&concern);
    }
    Ok(())
}
