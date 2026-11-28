//! A command with a private localhost: its own network, so two test runs never share a port.
//!
//! Two agents that run the same test suite at once clash when the suite binds a fixed port on
//! 127.0.0.1. A view cannot prevent that, because a view holds files and not sockets. A network
//! namespace holds sockets: in a new one, 127.0.0.1 is the command's own and there is no outside
//! network. That is right for a test run and wrong for an agent, so it is made for one command at
//! a time, never for a whole view.
//!
//! The coarse tier, used wherever a private network cannot be made, is the command run as it is
//! without it. quilt says once that ports are shared, and never fails a command for that.
//!
//! Linux only: `unshare -Urn` makes the namespace (a user namespace too, so no privilege is
//! needed, and nested inside a view's own), and `git-quilt alone --up` brings `lo` up with the
//! ioctl SIOCSIFFLAGS, since there may be no `ip` binary, then becomes the command.

use std::path::PathBuf;
use std::process::Command;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicBool, Ordering};

use regex::Regex;

use crate::error::{Error, Result};
use crate::out;

/// Set to any non-empty value to make a private network count as unavailable. For tests of the
/// fallback; there is no other reason to set it.
pub const FORCE_SHARED: &str = "QUILT_NO_ALONE";

/// What a check's message says when it seems to have needed the outside network.
pub const NEEDS_NETWORK: &str = "The check ran with a private network, and its output suggests it needed the outside one. Run it with the network:";

static PROBED: OnceLock<Option<String>> = OnceLock::new();
static SAID: AtomicBool = AtomicBool::new(false);

/// Whether quilt has said, in this process, that ports are shared.
pub fn said() -> bool {
    SAID.load(Ordering::SeqCst)
}

static REPO: OnceLock<String> = OnceLock::new();

/// The repository this command works in, so that a note about it is made once for the repository.
pub fn in_repository(repo: &str) {
    let _ = REPO.set(repo.to_string());
}

/// Whether this note was made in this repository before, and if not, remember it. A note is kept
/// with its reason in `.git/quilt/noted`, so a changed reason is said again.
fn noted_before(text: &str) -> bool {
    let Some(repo) = REPO.get() else {
        return false;
    };
    let Ok(views) = crate::view::views_dir(repo) else {
        return false;
    };
    let Some(file) = views.parent().map(|d| d.join("noted")) else {
        return false;
    };
    let known = std::fs::read_to_string(&file).unwrap_or_default();
    if known.lines().any(|l| l == text) {
        return true;
    }
    if let Some(dir) = file.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let _ = std::fs::write(&file, format!("{known}{text}\n"));
    false
}

/// Say that ports are shared. One message for the whole process, whichever asks first, and one
/// for the repository until the reason changes.
pub fn say(text: &str) {
    SAID.store(true, Ordering::SeqCst);
    if !text.contains('\n') && noted_before(text) {
        return;
    }
    out::say(text);
}

fn wrapper(argv: &[String]) -> Vec<String> {
    let me = std::env::current_exe().unwrap_or_else(|_| PathBuf::from("git-quilt"));
    let mut full: Vec<String> = ["unshare", "-Urn"].map(String::from).to_vec();
    full.push(me.to_string_lossy().into_owned());
    full.extend(["alone", "--up", "--"].map(String::from));
    full.extend(argv.iter().cloned());
    full
}

/// Why a private network cannot be made here, or None when it can. Asked once.
pub fn problem() -> Option<&'static str> {
    PROBED.get_or_init(find_problem).as_deref()
}

fn find_problem() -> Option<String> {
    if std::env::var_os(FORCE_SHARED).is_some_and(|v| !v.is_empty()) {
        return Some(format!("{FORCE_SHARED} is set"));
    }
    if !cfg!(target_os = "linux") {
        let name = if cfg!(target_os = "macos") {
            "macOS"
        } else {
            "this system"
        };
        return Some(format!("a private network needs Linux, and this is {name}"));
    }
    if crate::view::which("unshare").is_none() {
        return Some("the `unshare` command is missing (it is part of util-linux)".into());
    }
    let full = wrapper(&["true".to_string()]);
    match Command::new(&full[0])
        .args(&full[1..])
        .stdin(std::process::Stdio::null())
        .output()
    {
        Ok(done) if done.status.success() => None,
        Ok(done) => {
            let said = String::from_utf8_lossy(&done.stderr);
            let why = said.trim().lines().last().unwrap_or("");
            Some(if why.is_empty() {
                "the kernel refused a new network namespace".into()
            } else {
                format!("the kernel refused a new network namespace ({why})")
            })
        }
        Err(error) => Some(format!(
            "the kernel refused a new network namespace ({})",
            crate::view::strerror(&error)
        )),
    }
}

/// The command, run with a private localhost where one can be made, else as it is.
pub fn wrap(argv: &[String]) -> Vec<String> {
    match problem() {
        None => wrapper(argv),
        Some(why) => {
            if !said() {
                say(&format!(
                    "ports are shared here ({why}), so this ran without a private network. Two commands that bind the same port at once will clash."
                ));
            }
            argv.to_vec()
        }
    }
}

/// Whether a command wrapped now would have a private network.
pub fn isolated() -> bool {
    problem().is_none()
}

/// Whether a failed command's output suggests it needed the network it was not given.
pub fn needed_outside(output: &str) -> bool {
    static OUTSIDE: OnceLock<Regex> = OnceLock::new();
    let pattern = OUTSIDE.get_or_init(|| {
        Regex::new(concat!(
            r"(?i)temporary failure in name resolution|name or service not known",
            r"|nodename nor servname|could not resolve host|failed to resolve",
            r"|network is unreachable|no route to host",
            r"|getaddrinfo (failed|enotfound|eai_again)|\benotfound\b|\beai_again\b",
            r"|connection refused[^\n]*?(?:[^\d.]|^)(?:[0-9]{1,3}\.){3}[0-9]{1,3}",
            r"|connection refused[^\n]*?https?://[\w.-]+\.\w{2,}",
        ))
        .expect("the pattern is fixed")
    });
    isolated() && outside_hit(pattern, output)
}

/// Whether a failed command's output suggests that a package it needs is not installed.
pub fn missing_dependency(output: &str) -> bool {
    static MISSING: OnceLock<Regex> = OnceLock::new();
    MISSING
        .get_or_init(|| {
            Regex::new(concat!(
                r"(?i)no module named|modulenotfounderror|importerror: cannot import",
                r"|cannot find module|cannot find package|can't find crate|unresolved import",
                r"|package [\w./@-]+ is not in (?:the )?(?:go\.mod|std)|: command not found",
                r"|error: no matching package named",
            ))
            .expect("the pattern is fixed")
        })
        .is_match(output)
}

/// A match that is not about this machine's own address.
fn outside_hit(pattern: &Regex, output: &str) -> bool {
    pattern.find_iter(output).any(|found| {
        let text = found.as_str().to_lowercase();
        let local = text.contains("127.") || text.contains("localhost") || text.contains("[::1]");
        !(text.starts_with("connection refused") && local)
    })
}

/// `git quilt alone -- COMMAND`: run it here, with a private localhost.
pub fn run(argv: &[String]) -> Result<i32> {
    let full = wrap(argv);
    let done = Command::new(&full[0])
        .args(&full[1..])
        .status()
        .map_err(|e| {
            Error::new(format!(
                "Could not start the command: {}.",
                crate::view::strerror(&e)
            ))
        })?;
    Ok(crate::view::exit_code(done))
}

/// The inside half, already in the new namespace: bring `lo` up, then become the command. Exits
/// 125 where `lo` cannot be brought up.
pub fn up(argv: &[String]) -> Result<i32> {
    if bring_up().is_err() {
        return Ok(125);
    }
    use std::os::unix::process::CommandExt;
    let Some((first, rest)) = argv.split_first() else {
        return Ok(0);
    };
    let error = Command::new(first).args(rest).exec();
    out::say(&format!(
        "Could not start the command: {}.",
        crate::view::strerror(&error)
    ));
    Ok(127)
}

#[cfg(target_os = "linux")]
fn bring_up() -> std::io::Result<()> {
    use std::os::raw::{c_int, c_ulong, c_void};
    unsafe extern "C" {
        fn socket(domain: c_int, kind: c_int, protocol: c_int) -> c_int;
        fn ioctl(fd: c_int, request: c_ulong, ...) -> c_int;
        fn close(fd: c_int) -> c_int;
    }
    const AF_INET: c_int = 2;
    const SOCK_DGRAM: c_int = 2;
    const SIOCGIFFLAGS: c_ulong = 0x8913;
    const SIOCSIFFLAGS: c_ulong = 0x8914;
    const IFF_UP: u16 = 1;
    // struct ifreq: a 16-byte name, then a union of which the flags are the first two bytes.
    let mut request = [0u8; 40];
    request[..2].copy_from_slice(b"lo");
    let ask = |fd: c_int, code: c_ulong, request: &mut [u8; 40]| {
        // SAFETY: `request` is a 40-byte `struct ifreq` that outlives the call.
        let done = unsafe { ioctl(fd, code, request.as_mut_ptr() as *mut c_void) };
        if done < 0 {
            Err(std::io::Error::last_os_error())
        } else {
            Ok(())
        }
    };
    // SAFETY: plain system calls; the descriptor is closed below on every path.
    let fd = unsafe { socket(AF_INET, SOCK_DGRAM, 0) };
    if fd < 0 {
        return Err(std::io::Error::last_os_error());
    }
    let made = (|| {
        ask(fd, SIOCGIFFLAGS, &mut request)?;
        let flags = u16::from_ne_bytes([request[16], request[17]]) | IFF_UP;
        request[16..18].copy_from_slice(&flags.to_ne_bytes());
        ask(fd, SIOCSIFFLAGS, &mut request)
    })();
    // SAFETY: `fd` is the descriptor opened above.
    unsafe { close(fd) };
    made
}

#[cfg(not(target_os = "linux"))]
fn bring_up() -> std::io::Result<()> {
    Err(std::io::Error::other("a private network needs Linux"))
}
