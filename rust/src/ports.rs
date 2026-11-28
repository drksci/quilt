//! A command in a view gets its own localhost and keeps the outside network.
//!
//! Two agents that run the same test suite at once clash when it binds a fixed port on 127.0.0.1,
//! and a view holds files, not sockets. `alone` fixes that by giving a command a network namespace
//! with nothing outside it, which suits a test run and not an agent, whose own process needs the
//! network. This module gives every command in a view a namespace of its own that is still joined
//! to the outside network, so nobody has to choose.
//!
//! The mechanism is `pasta`, from the passt package. It runs a command in a new user and network
//! namespace and relays the namespace's connections through ordinary sockets of the calling user,
//! so it needs no privilege. quilt starts it as `unshare -Urm pasta ... -- COMMAND`, inside the
//! view's own namespaces. What the command sees:
//!
//! - `127.0.0.1` is its own. Nothing else on the machine holds, or can reach, a port it binds.
//! - The machine's addresses, routes and name servers are copied, so the outside network works.
//! - Ports on the machine's own loopback are not reachable, with two kinds of exception that need
//!   no setting: the host and port named by a proxy variable (`HTTPS_PROXY` and the like) when it
//!   is on loopback, since an agent's own traffic may depend on it, and the ports in
//!   `QUILT_HOST_PORTS` (a comma-separated list such as `5432,6379`). Each is forwarded to the
//!   same port on the command's own `127.0.0.1`.
//! - A name server on loopback (systemd-resolved's 127.0.0.53) is replaced for the command by an
//!   address that pasta forwards to the machine's own resolver.
//! - Nothing the command binds is reachable from the machine or from another view.
//!
//! The coarse tier, used wherever this cannot be done, is the command run as it is: ports shared.
//! quilt says once that they are, and why, and never fails a command because it could not isolate
//! it.

use std::process::{Command, Stdio};
use std::sync::OnceLock;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use crate::alone;
use crate::error::{Error, Result};
use crate::out;

/// What a command in a view is given. `Private` is the default.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Net {
    /// Its own localhost, with the outside network kept.
    Private,
    /// Its own localhost and no outside network: a test run.
    Alone,
    /// The machine's own ports.
    Shared,
}

pub const HOST_PORTS: &str = "QUILT_HOST_PORTS";
/// The address a command inside uses for the machine's own resolver, where that is on loopback.
const RESOLVER: &str = "169.254.1.1";

const PROXIES: [&str; 6] = [
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
];

/// The first thing in the new namespaces: where the machine's resolver is on loopback, lay a
/// resolv.conf over /etc/resolv.conf (argument 1; empty when there is nothing to change), then
/// become pasta, which runs the rest as the command.
const START: &str = r#"
r=$1; shift
if [ -n "$r" ]; then
  f=$(mktemp) && printf '%s\n' "$r" > "$f" && mount --bind "$f" /etc/resolv.conf
  c=$?; rm -f "$f"; [ $c = 0 ] || exit 125
fi
exec pasta -f -q -4 --config-net -t none -u none -U none "$@"
"#;
/// Runs in pasta's namespace, round the command. pasta exits 0 when its command is killed by a
/// signal, so the command is not run in its place: this shell reports how it ended.
const INNER: &str = r#""$@"; exit $?"#;
/// The probe: the namespace is not the machine's own (argument 1), and `lo` is there.
const CHECK: &str = r#"[ "$(readlink /proc/self/ns/net)" != "$1" ] && grep -q "lo:" /proc/net/dev"#;

static PROBED: OnceLock<Option<String>> = OnceLock::new();
static WARNED: AtomicBool = AtomicBool::new(false);

/// What `--alone` and `--shared` ask for, as one word.
pub fn choose(alone_asked: bool, shared_asked: bool) -> Result<Net> {
    if alone_asked && shared_asked {
        return Err(Error::new(
            "`--alone` and `--shared` ask for opposite things. Use `--alone` for a private localhost with no outside network, `--shared` for the machine's own ports, or neither for a private localhost that keeps the outside network.",
        ));
    }
    Ok(if alone_asked {
        Net::Alone
    } else if shared_asked {
        Net::Shared
    } else {
        Net::Private
    })
}

/// Why a command here cannot have its own localhost and the network, or None when it can.
pub fn problem() -> Option<&'static str> {
    PROBED.get_or_init(find_problem).as_deref()
}

fn find_problem() -> Option<String> {
    if std::env::var_os(alone::FORCE_SHARED).is_some_and(|v| !v.is_empty()) {
        return Some(format!("{} is set", alone::FORCE_SHARED));
    }
    if !cfg!(target_os = "linux") {
        let name = if cfg!(target_os = "macos") {
            "macOS"
        } else {
            "this system"
        };
        return Some(format!(
            "a private localhost with the network needs Linux, and this is {name}"
        ));
    }
    if crate::view::which("unshare").is_none() {
        return Some("the `unshare` command is missing (it is part of util-linux)".into());
    }
    if crate::view::which("pasta").is_none() {
        return Some("`pasta` is not installed".into());
    }
    let Ok(host) = std::fs::read_link("/proc/self/ns/net") else {
        return Some("this system does not show its network namespaces under /proc".into());
    };
    let full = command(&[
        "sh".into(),
        "-c".into(),
        CHECK.into(),
        "quilt".into(),
        host.to_string_lossy().into_owned(),
    ]);
    probe(&full)
}

/// Run the probe in a new process group, so that whatever a failing pasta leaves behind is found
/// and ended, with a limit on how long it may take.
fn probe(full: &[String]) -> Option<String> {
    use std::io::{Read, Seek, SeekFrom};
    use std::os::unix::process::CommandExt;
    let mut said = tempfile::tempfile().ok()?;
    let child = Command::new(&full[0])
        .args(&full[1..])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::from(said.try_clone().ok()?))
        .process_group(0)
        .spawn();
    let mut child = match child {
        Ok(child) => child,
        Err(error) => {
            return Some(format!(
                "`pasta` could not start a network here ({})",
                crate::view::strerror(&error)
            ));
        }
    };
    let started = Instant::now();
    let code = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status.code()),
            Ok(None) if started.elapsed() > Duration::from_secs(15) => break None,
            Ok(None) => std::thread::sleep(Duration::from_millis(5)),
            Err(_) => break Some(None),
        }
    };
    end_group(child.id() as i32);
    let _ = child.wait();
    match code {
        Some(Some(0)) => None,
        None => Some("`pasta` did not start a network within 15 seconds".into()),
        Some(_) => {
            let mut text = String::new();
            let _ = said.seek(SeekFrom::Start(0));
            let _ = said.read_to_string(&mut text);
            let last = text
                .lines()
                .map(str::trim)
                .rfind(|l| !l.is_empty() && !l.contains("to syslog"));
            Some(match last {
                Some(line) => format!("`pasta` could not start a network here ({line})"),
                None => "`pasta` could not start a network here".into(),
            })
        }
    }
}

#[cfg(unix)]
fn end_group(pid: i32) {
    unsafe extern "C" {
        fn kill(pid: i32, signal: i32) -> i32;
    }
    // SAFETY: a plain system call; a negative pid names the process group made for the probe.
    unsafe { kill(-pid, 9) };
}

#[cfg(not(unix))]
fn end_group(_pid: i32) {}

/// The command, run in a namespace of its own that is joined to the outside network.
fn command(argv: &[String]) -> Vec<String> {
    let resolv = resolv();
    let ports = {
        let found = host_ports();
        if found.is_empty() {
            "none".to_string()
        } else {
            found.join(",")
        }
    };
    let mut full: Vec<String> = ["unshare", "-Urm", "sh", "-c", START, "quilt"]
        .map(String::from)
        .to_vec();
    let forward = !resolv.is_empty();
    full.push(resolv);
    full.extend(["-T".to_string(), ports]);
    if forward {
        full.extend(["--dns-forward".to_string(), RESOLVER.to_string()]);
    }
    full.extend(["--", "sh", "-c", INNER, "quilt"].map(String::from));
    full.extend(argv.iter().cloned());
    full
}

fn is_loopback_server(line: &str) -> bool {
    let mut words = line.split_whitespace();
    matches!(
        (words.next(), words.next(), words.next()),
        (Some("nameserver"), Some(addr), None) if addr.starts_with("127.") || addr == "::1"
    )
}

/// The /etc/resolv.conf to show a command, when the machine's own names a loopback server.
fn resolv() -> String {
    let Ok(bytes) = std::fs::read("/etc/resolv.conf") else {
        return String::new();
    };
    let text = String::from_utf8_lossy(&bytes);
    if !text.lines().any(is_loopback_server) {
        return String::new();
    }
    let mut out: Vec<String> = Vec::new();
    for line in text.lines() {
        if is_loopback_server(line) {
            let replaced = format!("nameserver {RESOLVER}");
            if !out.contains(&replaced) {
                out.push(replaced);
            }
        } else {
            out.push(line.to_string());
        }
    }
    out.join("\n")
}

/// The port of a proxy URL when its host is this machine's loopback.
fn proxy_port(value: &str) -> Option<String> {
    let (scheme, rest) = value.split_once("://").unwrap_or(("http", value));
    let authority = rest.split(['/', '?', '#']).next()?;
    let host_port = authority.rsplit('@').next()?;
    let (host, port) = if let Some(inner) = host_port.strip_prefix('[') {
        let (host, after) = inner.split_once(']')?;
        (host, after.strip_prefix(':'))
    } else {
        match host_port.rsplit_once(':') {
            Some((host, port)) => (host, Some(port)),
            None => (host_port, None),
        }
    };
    if !(host == "localhost" || host == "::1" || host.starts_with("127.")) {
        return None;
    }
    let default = match scheme {
        "http" => Some(80),
        "https" => Some(443),
        "socks" | "socks5" | "socks5h" => Some(1080),
        _ => None,
    };
    let port: u32 = match port {
        Some(text) => text.parse().ok()?,
        None => default?,
    };
    (1..=65535).contains(&port).then(|| port.to_string())
}

fn port_list(text: &str) -> bool {
    !text.is_empty()
        && text.split(',').all(|part| {
            let mut ends = part.split('-');
            let (a, b, c) = (ends.next(), ends.next(), ends.next());
            let digits = |s: Option<&str>| {
                s.is_some_and(|s| !s.is_empty() && s.bytes().all(|c| c.is_ascii_digit()))
            };
            digits(a) && (b.is_none() || digits(b)) && c.is_none()
        })
}

/// Ports on the machine's loopback that a command may still reach, as pasta spells them.
fn host_ports() -> Vec<String> {
    let mut found: Vec<String> = Vec::new();
    for name in PROXIES {
        if let Some(port) = std::env::var(name).ok().and_then(|v| proxy_port(&v))
            && !found.contains(&port)
        {
            found.push(port);
        }
    }
    let listed: String = std::env::var(HOST_PORTS)
        .unwrap_or_default()
        .chars()
        .filter(|c| *c != ' ')
        .collect();
    if listed.is_empty() {
    } else if port_list(&listed) {
        if !found.contains(&listed) {
            found.push(listed);
        }
    } else if !WARNED.swap(true, Ordering::SeqCst) {
        out::say(&format!(
            "{HOST_PORTS} is '{listed}', which is not a list of ports. Use numbers or ranges separated by commas, for example {HOST_PORTS}=5432,6379. It is ignored."
        ));
    }
    found
}

/// The command with its own localhost and the outside network, or as it is where it cannot.
pub fn wrap(argv: &[String]) -> Vec<String> {
    match problem() {
        None => command(argv),
        Some(why) => {
            if !alone::said() {
                alone::say(&format!(
                    "ports are shared here ({why}), so two views that bind the same port at once will clash. {}",
                    advice(why)
                ));
            }
            argv.to_vec()
        }
    }
}

fn advice(why: &str) -> String {
    if why.contains("pasta") && why.contains("not installed") {
        "Install passt, which provides `pasta`, to give each view its own localhost, or pass --shared to stop this message.".into()
    } else if why.contains(alone::FORCE_SHARED) {
        format!(
            "Unset {} to give each view its own localhost.",
            alone::FORCE_SHARED
        )
    } else if why.contains("unshare") {
        "Install util-linux to give each view its own localhost.".into()
    } else if why.contains("needs Linux") {
        "Run quilt on Linux, or in WSL 2, to give each view its own localhost.".into()
    } else {
        "Run `pasta --version` to see whether it works here, or pass --shared to stop this message."
            .into()
    }
}

/// What a command in a view gets, in plain words, for `--timing`.
pub fn kind(net: Net) -> String {
    match net {
        Net::Shared => "shared ports (--shared) and the outside network".into(),
        Net::Alone => match alone::problem() {
            Some(why) => format!("shared ports ({why}) and the outside network"),
            None => "private ports and no outside network (--alone)".into(),
        },
        Net::Private => match problem() {
            Some(why) => format!("shared ports ({why}) and the outside network"),
            None => "private ports (pasta) and the outside network".into(),
        },
    }
}

/// Why ports are private or shared in a view here, for `git quilt init`.
pub fn note() -> String {
    problem().map_or_else(
        || "pasta gives each command its own localhost and keeps the outside network".into(),
        str::to_string,
    )
}

/// `private` or `shared`.
pub fn word() -> &'static str {
    if problem().is_some() {
        "shared"
    } else {
        "private"
    }
}
