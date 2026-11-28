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
mod plan;
mod status;
mod survey;
mod task;
mod units;
mod view;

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
    },
    /// open a shell on a branch, made if new; no checkout is switched
    Switch {
        task: String,
        #[command(flatten)]
        tier: Tier,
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
        /// give the command a private localhost, so it cannot clash on a port
        #[arg(long)]
        alone: bool,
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
    /// lock a file, directory or function against every branch, or assign it to one branch
    #[command(visible_alias = "assign")]
    Lock {
        /// a path, or a function as PATH::NAME; all or none
        #[arg(required = true)]
        surface: Vec<String>,
        /// assign it to a branch to fill (`git quilt assign` is the same command)
        #[arg(long = "for", value_name = "BRANCH")]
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
    /// run a plan file: declare patches, fill them in parallel, merge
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
    match cli.command {
        Command::Status { json } => {
            let found = status::status(repo, None)?;
            if json {
                out::json(&found);
            } else {
                out::line(&status::render(&found));
            }
        }
        Command::Switch { task, tier } => {
            let shell = std::env::var("SHELL").unwrap_or_else(|_| "sh".into());
            let code = view::run(
                repo,
                &task,
                &[shell],
                tier.tier.as_deref(),
                tier.start.as_deref(),
                false,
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
            argv,
        } => {
            if argv.is_empty() {
                return Err(Error::new(
                    "no command given. Put it after `--`, as in `git quilt run BRANCH -- make test`, or open a shell with `git quilt switch BRANCH`.",
                ));
            }
            let (kind, start) = (tier.tier.as_deref(), tier.start.as_deref());
            if timing {
                let made = view::materialise(repo, &task, kind, start)?;
                let took = match made.made_in {
                    None => "reused".to_string(),
                    Some(secs) => format!("made in {secs:.3} s"),
                };
                out::say(&format!("{} view {took}", made.tier));
            }
            let fresh = if task::tip(repo, &task)?.is_none() {
                start
            } else {
                None
            };
            let code = view::run(repo, &task, &argv, kind, fresh, alone)?;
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
        Command::Lock { surface, task } => {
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

fn warn(repo: &str, task: &str) -> Result<()> {
    for concern in status::concerns(repo, task, None)? {
        out::say(&concern);
    }
    Ok(())
}
