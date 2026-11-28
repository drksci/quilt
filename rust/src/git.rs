//! The few Git reads quilt needs, through the git command itself.

use std::collections::BTreeSet;
use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

use crate::bail;
use crate::error::{Error, Result};

pub const NULL: &str = "0000000000000000000000000000000000000000";

#[derive(Debug, Clone)]
pub struct Change {
    pub path: String,
    pub old: Option<String>,
    pub new: Option<String>,
}

#[derive(Debug, Clone)]
pub struct Commit {
    pub sha: String,
    pub changes: Vec<Change>,
}

pub struct Done {
    pub code: i32,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

fn command(repo: &str, args: &[&str], env: &[(&str, &str)]) -> Command {
    let mut cmd = Command::new("git");
    cmd.args(["-C", repo, "-c", "core.quotePath=false"])
        .args(args);
    for (key, value) in env {
        cmd.env(key, value);
    }
    cmd
}

/// Run git and wait for it, feeding it `stdin`.
pub fn run(repo: &str, args: &[&str], stdin: Option<&[u8]>, env: &[(&str, &str)]) -> Result<Done> {
    let mut cmd = command(repo, args, env);
    cmd.stdout(Stdio::piped()).stderr(Stdio::piped());
    cmd.stdin(if stdin.is_some() {
        Stdio::piped()
    } else {
        Stdio::null()
    });
    let mut child = cmd.spawn().map_err(|e| {
        if e.kind() == std::io::ErrorKind::NotFound {
            Error::new("git is not installed. Install Git, then run this again.")
        } else {
            Error::from(e)
        }
    })?;
    let writer = stdin.map(|data| {
        let mut pipe = child.stdin.take().expect("piped");
        let data = data.to_vec();
        std::thread::spawn(move || {
            let _ = pipe.write_all(&data);
        })
    });
    let done = child.wait_with_output()?;
    if let Some(writer) = writer {
        let _ = writer.join();
    }
    Ok(Done {
        code: done.status.code().unwrap_or(-1),
        stdout: done.stdout,
        stderr: done.stderr,
    })
}

/// Run git in a repository and return its output as bytes.
pub fn raw_with(
    repo: &str,
    args: &[&str],
    stdin: Option<&[u8]>,
    env: &[(&str, &str)],
) -> Result<Vec<u8>> {
    let done = run(repo, args, stdin, env)?;
    if done.code != 0 {
        let why = String::from_utf8_lossy(&done.stderr).trim().to_string();
        if why.contains("not a git repository") {
            bail!("{repo} is not a Git repository. Run this inside one, or pass -C.");
        }
        if why.contains("ambiguous argument 'HEAD'")
            || why.contains("bad revision 'HEAD'")
            || why.contains("does not have any commits yet")
        {
            bail!("This repository has no commit yet. Make a first commit, then run this again.");
        }
        if why.contains("unknown revision") || why.contains("bad revision") {
            bail!("Git does not know that revision. Check it with `git log`.\n{why}");
        }
        return Err(Error::new(why));
    }
    Ok(done.stdout)
}

pub fn raw(repo: &str, args: &[&str]) -> Result<Vec<u8>> {
    raw_with(repo, args, None, &[])
}

pub fn git(repo: &str, args: &[&str]) -> Result<String> {
    Ok(lossy(&raw(repo, args)?))
}

pub fn git_with(
    repo: &str,
    args: &[&str],
    stdin: Option<&[u8]>,
    env: &[(&str, &str)],
) -> Result<String> {
    Ok(lossy(&raw_with(repo, args, stdin, env)?))
}

/// Run git where a non-zero exit is an answer and not a failure.
pub fn attempt(repo: &str, args: &[&str], env: &[(&str, &str)]) -> Result<(i32, String)> {
    let done = run(repo, args, None, env)?;
    Ok((done.code, lossy(&done.stdout)))
}

pub fn lossy(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).into_owned()
}

/// The last `count` non-merge commits reachable from `rev`, oldest first.
pub fn history(repo: &str, rev: &str, count: usize) -> Result<Vec<Commit>> {
    let n = format!("-n{count}");
    let text = git(
        repo,
        &[
            "log",
            "--no-merges",
            &n,
            "--format=commit %H",
            "--raw",
            "--no-abbrev",
            "--no-renames",
            "--root",
            rev,
            "--",
        ],
    )?;
    let mut commits: Vec<Commit> = Vec::new();
    for line in text.lines() {
        if let Some(sha) = line.strip_prefix("commit ") {
            commits.push(Commit {
                sha: sha.to_string(),
                changes: vec![],
            });
        } else if line.starts_with(':')
            && let Some(change) = parse_change(line)
            && let Some(last) = commits.last_mut()
        {
            last.changes.push(change);
        }
    }
    commits.reverse();
    Ok(commits)
}

/// The files that differ between two commits.
pub fn changes(repo: &str, old: &str, new: &str) -> Result<Vec<Change>> {
    let text = git(
        repo,
        &[
            "diff-tree",
            "-r",
            "--raw",
            "--no-abbrev",
            "--no-renames",
            old,
            new,
        ],
    )?;
    Ok(text.lines().filter_map(parse_change).collect())
}

fn parse_change(line: &str) -> Option<Change> {
    let (meta, path) = line.split_once('\t')?;
    let mut fields = meta.get(1..)?.split_whitespace();
    let (old_mode, new_mode, old, new) = (
        fields.next()?,
        fields.next()?,
        fields.next()?,
        fields.next()?,
    );
    if old_mode == "160000" || new_mode == "160000" {
        return None; // a submodule pointer, not a file
    }
    let some = |sha: &str| (sha != NULL).then(|| sha.to_string());
    Some(Change {
        path: path.to_string(),
        old: some(old),
        new: some(new),
    })
}

/// The paths the repository itself marks `linguist-generated` in `.gitattributes`.
pub fn marked_generated(repo: &str, rev: &str, paths: &BTreeSet<String>) -> BTreeSet<String> {
    if paths.is_empty() {
        return BTreeSet::new();
    }
    let mut input = paths
        .iter()
        .cloned()
        .collect::<Vec<_>>()
        .join("\0")
        .into_bytes();
    input.push(0);
    let Ok(text) = raw_with(
        repo,
        &[
            "check-attr",
            "--source",
            rev,
            "-z",
            "--stdin",
            "linguist-generated",
        ],
        Some(&input),
        &[],
    ) else {
        return BTreeSet::new(); // a Git before 2.40 cannot read attributes from a revision
    };
    let fields: Vec<&[u8]> = text.split(|b| *b == 0).collect();
    let mut set = BTreeSet::new();
    let mut i = 0;
    while i + 2 < fields.len() {
        let value = lossy(fields[i + 2]);
        if value == "set" || value == "true" {
            set.insert(lossy(fields[i]));
        }
        i += 3;
    }
    set
}

/// Read blobs through one long-lived `git cat-file --batch`.
pub struct Blobs {
    child: Child,
    input: Option<ChildStdin>,
    output: BufReader<ChildStdout>,
}

impl Blobs {
    pub fn new(repo: &str) -> Result<Self> {
        let mut child = Command::new("git")
            .args(["-C", repo, "cat-file", "--batch"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        let input = child.stdin.take();
        let output = BufReader::new(child.stdout.take().expect("piped"));
        Ok(Blobs {
            child,
            input,
            output,
        })
    }

    pub fn read(&mut self, sha: &str) -> Result<Vec<u8>> {
        let missing = || {
            Error::new(format!(
                "Git has no object {sha}. Fetch the full history, then run again."
            ))
        };
        let input = self.input.as_mut().ok_or_else(missing)?;
        input.write_all(format!("{sha}\n").as_bytes())?;
        input.flush()?;
        let mut head = String::new();
        self.output.read_line(&mut head)?;
        let parts: Vec<&str> = head.split_whitespace().collect();
        if parts.len() != 3 {
            return Err(missing());
        }
        let size: usize = parts[2].parse().map_err(|_| missing())?;
        let mut data = vec![0u8; size];
        self.output.read_exact(&mut data)?;
        let mut newline = [0u8; 1];
        self.output.read_exact(&mut newline)?;
        Ok(data)
    }
}

impl Drop for Blobs {
    fn drop(&mut self) {
        drop(self.input.take());
        let _ = self.child.wait();
    }
}
