//! quilt as tools for an agent, over the Model Context Protocol on stdio.
//!
//! A harness starts `git quilt mcp` and calls the tools below. Each answer is the same text a
//! person sees from the matching command. The server keeps no state of its own: everything is read
//! from, and written to, the repository's refs.
//!
//! Messages are JSON-RPC 2.0, one per line.

use std::io::BufRead;

use serde_json::{Map, Value, json};

use crate::error::{Error, Result};
use crate::{VERSION, locks, merge, out, status, survey, task, view};

const PROTOCOLS: [&str; 3] = ["2025-06-18", "2025-03-26", "2024-11-05"];
const TASK: &str =
    "The branch to work on, made if new: letters, digits, dots, dashes, underscores.";
const PATH: &str = "Path from the repository root.";

fn text(properties: &[(&str, &str)], required: Option<&[&str]>) -> Value {
    let props: Map<String, Value> = properties
        .iter()
        .map(|(k, v)| (k.to_string(), json!({"type": "string", "description": v})))
        .collect();
    let required: Vec<&str> = match required {
        Some(r) => r.to_vec(),
        None => properties.iter().map(|(k, _)| *k).collect(),
    };
    json!({"type": "object", "properties": props, "required": required})
}

fn tools() -> Value {
    json!([
        {
            "name": "quilt_status",
            "description": "Show every branch in flight, what each changes, the locks and patches, and where two branches overlap. Call this before starting work and before finishing.",
            "inputSchema": text(&[], None),
        },
        {
            "name": "quilt_brief",
            "description": "How to work in this repository with quilt, fitted to the rule files, tools, pipelines and check commands found in it. Read this first.",
            "inputSchema": text(&[], None),
        },
        {
            "name": "quilt_lock",
            "description": "Assign a function (path::Name) to a branch before writing it, so other branches build against it and leave it alone. The function need not exist yet.",
            "inputSchema": text(&[("task", TASK), ("surface", "A function as path::Name, or a path.")], None),
        },
        {
            "name": "quilt_show",
            "description": "Read a file as a branch has it.",
            "inputSchema": text(&[("task", TASK), ("path", PATH)], None),
        },
        {
            "name": "quilt_add",
            "description": "Add a file's whole new content to a branch. The edit becomes a commit on the branch. The answer says if it touches something locked or changed elsewhere.",
            "inputSchema": text(&[("task", TASK), ("path", PATH), ("content", "The file's full content.")], None),
        },
        {
            "name": "quilt_run",
            "description": "Run a shell command (tests, a build) against a branch's files, with the repository's installed dependencies. Returns the output and the exit status.",
            "inputSchema": text(&[("task", TASK), ("command", "The command line, run by sh.")], None),
        },
        {
            "name": "quilt_merge",
            "description": "Merge a finished branch. It is merged onto the current head, the repository's check is run on the result if a signature changed, and only then does the branch move. A refusal says exactly what to do.",
            "inputSchema": text(&[("task", TASK)], None),
        },
        {
            "name": "quilt_survey",
            "description": "Measure how this repository's history collides by file, by unit and by kind of file.",
            "inputSchema": text(&[("commits", "Commits to read, default 200.")], Some(&[])),
        },
    ])
}

/// A string argument, or the message Python gave for a missing one.
fn arg(args: &Value, key: &str) -> Result<String> {
    match args.get(key) {
        Some(Value::String(s)) => Ok(s.clone()),
        Some(Value::Null) | None => Err(Error::new(format!(
            "The argument '{key}' is missing. Send it and call again."
        ))),
        Some(other) => Ok(other.to_string()),
    }
}

fn call(repo: &str, name: &str, args: &Value) -> Result<String> {
    match name {
        "quilt_status" => {
            let mut found = status::status(repo, None)?;
            status::with_ports(&mut found);
            Ok(status::render(&found))
        }
        "quilt_brief" => Ok(status::brief(&status::first_look(repo)?)),
        "quilt_lock" => {
            let (branch, surface) = (arg(args, "task")?, arg(args, "surface")?);
            task::reference(&branch)?;
            locks::take(
                repo,
                &branch,
                std::slice::from_ref(&surface),
                locks::TASK,
                None,
            )?;
            Ok(format!("Assigned {surface} to '{branch}'."))
        }
        "quilt_show" => {
            let (branch, path) = (arg(args, "task")?, arg(args, "path")?);
            Ok(String::from_utf8_lossy(&task::read(repo, &branch, &path)?).into_owned())
        }
        "quilt_add" => {
            let (branch, path, content) = (
                arg(args, "task")?,
                arg(args, "path")?,
                arg(args, "content")?,
            );
            let commit = task::write(repo, &branch, &path, Some(content.as_bytes()))?;
            let mut said = vec![format!(
                "Committed to '{branch}' as {}.",
                &commit[..12.min(commit.len())]
            )];
            said.extend(status::concerns(repo, &branch, None)?);
            Ok(said.join("\n"))
        }
        "quilt_run" => {
            let (branch, command) = (arg(args, "task")?, arg(args, "command")?);
            let (code, output) = view::run_captured(
                repo,
                &branch,
                &["sh".into(), "-c".into(), command],
                None,
                None,
                &[],
                crate::ports::Net::Private,
            )?;
            let first = format!("{}\n[exit status {code}]", output.trim_end());
            let mut said = vec![first.trim_start().to_string()];
            said.extend(status::concerns(repo, &branch, None)?);
            Ok(said.join("\n"))
        }
        "quilt_merge" => merge::merge(repo, &arg(args, "task")?, None, true, false, false, false),
        "quilt_survey" => {
            let count = match args.get("commits") {
                Some(Value::Number(n)) => n.as_u64().unwrap_or(200) as usize,
                Some(Value::String(s)) => s.trim().parse().unwrap_or(200),
                _ => 200,
            };
            let count = if count == 0 { 200 } else { count };
            Ok(survey::render(&survey::survey(repo, "HEAD", count, 8)?))
        }
        _ => Err(Error::new(format!(
            "There is no tool named {name}. List the tools with tools/list."
        ))),
    }
}

/// Answer requests until the input closes.
pub fn serve(repo: &str) -> Result<i32> {
    let stdin = std::io::stdin();
    for line in stdin.lock().lines() {
        let line = line?;
        if line.trim().is_empty() {
            continue;
        }
        let Ok(message) = serde_json::from_str::<Value>(&line) else {
            send(&error(
                Value::Null,
                -32700,
                "That line is not JSON. Send one object per line.",
            ));
            continue;
        };
        if let Some(answer) = answer(repo, &message) {
            send(&answer);
        }
    }
    Ok(0)
}

fn send(value: &Value) {
    out::line(&out::compact(value));
}

fn answer(repo: &str, message: &Value) -> Option<Value> {
    let key = message.get("id").cloned().filter(|k| !k.is_null())?; // a notification takes no answer
    let method = message.get("method").and_then(Value::as_str).unwrap_or("");
    let params = message
        .get("params")
        .filter(|p| p.is_object())
        .cloned()
        .unwrap_or(json!({}));
    Some(match method {
        "initialize" => {
            let asked = params
                .get("protocolVersion")
                .and_then(Value::as_str)
                .unwrap_or("");
            let version = if PROTOCOLS.contains(&asked) {
                asked
            } else {
                PROTOCOLS[0]
            };
            result(
                key,
                json!({
                    "protocolVersion": version,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "quilt", "version": VERSION},
                    "instructions": "Several agents share this repository, each on its own branch. Call quilt_brief first. Change files with quilt_add, run commands with quilt_run, see what other branches touch with quilt_status, and finish with quilt_merge.",
                }),
            )
        }
        "ping" => result(key, json!({})),
        "tools/list" => result(key, json!({"tools": tools()})),
        "tools/call" => {
            let name = params.get("name").and_then(Value::as_str).unwrap_or("");
            let arguments = params
                .get("arguments")
                .filter(|a| a.is_object())
                .cloned()
                .unwrap_or(json!({}));
            let (text, failed) = match call(repo, name, &arguments) {
                Ok(text) => (text, false),
                Err(error) => (error.0, true),
            };
            result(
                key,
                json!({"content": [{"type": "text", "text": text}], "isError": failed}),
            )
        }
        _ => error(
            key,
            -32601,
            &format!("quilt does not answer {method}. It answers tools/list and tools/call."),
        ),
    })
}

fn result(key: Value, result: Value) -> Value {
    json!({"jsonrpc": "2.0", "id": key, "result": result})
}

fn error(key: Value, code: i64, message: &str) -> Value {
    json!({"jsonrpc": "2.0", "id": key, "error": {"code": code, "message": message}})
}
