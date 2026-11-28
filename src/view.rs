//! A view: a task's tree made real on disk, so that a command can run in it.
//!
//! The task's branch is the truth and a view is a cache of it. A view is a linked worktree whose
//! files are not checked out but borrowed from the main checkout, so untracked dependencies and
//! build output come along. Four tiers, finest first, and quilt takes the finest the machine
//! supports without being told:
//!
//! - overlay: an overlayfs mount over the main checkout and at its path, inside a user and mount
//!   namespace. Linux 5.11 or later. Only the command sees the mount; the written layer is kept
//!   between commands.
//! - clone: a copy-on-write copy of the main checkout, made file by file with the `reflink-copy`
//!   crate: APFS on macOS, Btrfs or XFS on Linux. If one file cannot be cloned, the whole clone is
//!   refused and quilt makes a plain copy instead, so a clone view is never a half-copy.
//! - copy: a plain copy of the main checkout. Works on any filesystem, and costs the time and
//!   space of the copy.
//! - checkout: a plain linked worktree with no dependencies. Never chosen automatically.
//!
//! A clone or a copy sits at a path of its own, and dependencies often record the absolute path
//! they were installed at. So the main checkout's path, wherever a text file among the copied
//! dependencies records it, is rewritten to the view's path.
//!
//! In each tier the tracked files are then reset to the task's commit, which rewrites only the
//! files that differ from the main checkout.

use std::collections::{BTreeSet, HashMap};
use std::fs;
use std::io::Read;
use std::os::unix::fs::{MetadataExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{LazyLock, Mutex};
use std::time::{Instant, SystemTime};

use crate::alone;
use crate::bail;
use crate::error::{Error, Result};
use crate::git::git;
use crate::out;
use crate::ports::{self, Net, Order};
use crate::task;

pub const OVERLAY: &str = "overlay";
pub const CLONE: &str = "clone";
pub const COPY: &str = "copy";
pub const CHECKOUT: &str = "checkout";
/// Set for every command in a view, to the branch it is on.
pub const INSIDE: &str = "QUILT_BRANCH";
pub const TIERS: [&str; 4] = [OVERLAY, CLONE, COPY, CHECKOUT];

// The copied index was written for other inodes. Size and time are enough to tell which files the
// reset has to rewrite.
const QUIET_STAT: [&str; 4] = [
    "-c",
    "core.checkStat=minimal",
    "-c",
    "core.trustctime=false",
];

// What happens around every command in a view. The view has its task's branch checked out, so Git
// commands in it act on that branch. On the way in, the files are made to match the branch: it
// may have moved while nobody was in the view, and in an overlay the files beneath may have
// changed, or new ones appeared, when something was merged. Ignored files are left alone. On the
// way out, everything the command wrote that Git does not ignore is committed to the branch.
// Commits the command made itself are simply there. `busy` exists while a command runs, so a view
// that was cut off mid-command, or left in the middle of a merge, is recognised and kept.
const SESSION: &str = r#"
G="git -c core.checkStat=minimal -c core.trustctime=false"
synced=$1; busy=$1.busy; shift
if [ ! -e "$busy" ]; then
  $G reset -q --hard && $G clean -fdq || exit 125
  $G rev-parse HEAD > "$synced"
elif [ "$(cat "$synced" 2>/dev/null)" != "$($G rev-parse HEAD)" ]; then exit 124
fi
: > "$busy"
"$@"; code=$?
merging=$($G rev-parse --git-path MERGE_HEAD); rebasing=$($G rev-parse --git-path rebase-merge)
if [ -e "$merging" ] || [ -d "$rebasing" ]; then
  echo "git quilt: a merge is unfinished in this view. It is left exactly as it is." >&2
  echo "git quilt: settle it and commit, with further commands on this branch." >&2
  exit $code
fi
$G add -A || exit 125
tree=$($G write-tree) || exit 125
if [ "$tree" != "$($G rev-parse 'HEAD^{tree}')" ]; then
  made=$($G commit-tree "$tree" -p HEAD -m "Save work from the view") || exit 125
  $G update-ref -m "quilt: save" HEAD "$made" || exit 125
fi
$G rev-parse HEAD > "$synced"
rm -f "$busy"
exit $code
"#;

// The overlay is mounted on the main checkout's own path, inside a user and mount namespace, so
// every absolute path recorded in a virtual environment or a build cache leads into the view. The
// real Git directory is bound to a second path first, because the overlay hides it.
const MOUNT: &str = concat!(
    "mount --bind \"$1\" \"$2\" ",
    "&& mount -t overlay overlay -o \"lowerdir=$3,upperdir=$4,workdir=$5,userxattr\" \"$3\" ",
    "&& cd \"$3\" && shift 5 || exit 125\n"
);

const WINDOWS_DRIVE: &str = "this repository is on the Windows drive (under /mnt), where views are slow and cannot be cloned or overlaid. Clone it into the Linux filesystem instead, for example `git clone <url> ~/repo`.";

#[derive(Debug, Clone)]
pub struct View {
    pub tier: String,
    /// Everything the view owns.
    pub root: PathBuf,
    /// Where a command runs; for overlay, the main checkout's path inside the mount.
    pub tree: PathBuf,
    /// Seconds, when this call created the view.
    pub made_in: Option<f64>,
}

/// Point a view's `.git` file back at the repository if a command that was cut off left it
/// pointing at the path it used inside its mount. That path is gone, and nothing Git does in the
/// view works until the file names the real one again.
fn mend_pointer(upper: &Path, common: &str) -> Result<()> {
    let pointer = upper.join(".git");
    let Ok(now) = fs::read_to_string(&pointer) else {
        return Ok(());
    };
    let aimed = now.trim().strip_prefix("gitdir: ").unwrap_or("");
    if aimed.is_empty() || Path::new(aimed).exists() {
        return Ok(());
    }
    let wanted = pointer.to_string_lossy();
    let Ok(admins) = fs::read_dir(Path::new(common).join("worktrees")) else {
        return Ok(());
    };
    for admin in admins.flatten() {
        let names = fs::read_to_string(admin.path().join("gitdir")).unwrap_or_default();
        if names.trim() == wanted {
            fs::write(&pointer, format!("gitdir: {}\n", admin.path().display()))?;
            break;
        }
    }
    Ok(())
}

/// Where a repository's Git directory is and where its main checkout is. Neither moves while a
/// command runs, and finding them takes two Git calls, which one command asks for a dozen times.
type Places = Mutex<HashMap<String, (PathBuf, PathBuf)>>;
static PLACES: LazyLock<Places> = LazyLock::new(|| Mutex::new(HashMap::new()));

fn places(repo: &str) -> Result<(PathBuf, PathBuf)> {
    if let Some(found) = PLACES.lock().unwrap_or_else(|e| e.into_inner()).get(repo) {
        return Ok(found.clone());
    }
    let top = git(
        repo,
        &["rev-parse", "--path-format=absolute", "--git-common-dir"],
    )?;
    let listing = git(repo, &["-C", top.trim(), "worktree", "list", "--porcelain"])?;
    let first = listing.lines().next().unwrap_or("");
    let found = (
        PathBuf::from(top.trim()),
        PathBuf::from(first.strip_prefix("worktree ").unwrap_or(first)),
    );
    PLACES
        .lock()
        .unwrap_or_else(|e| e.into_inner())
        .insert(repo.to_string(), found.clone());
    Ok(found)
}

pub fn main_checkout(repo: &str) -> Result<PathBuf> {
    Ok(places(repo)?.1)
}

pub fn views_dir(repo: &str) -> Result<PathBuf> {
    Ok(places(repo)?.0.join("quilt").join("views"))
}

/// The finest tier this machine and filesystem support.
pub fn pick(repo: &str) -> Result<&'static str> {
    let home = views_dir(repo)?;
    fs::create_dir_all(&home)?;
    let main = main_checkout(repo)?;
    if overlay_problem(&main, &home).is_none() {
        return Ok(OVERLAY);
    }
    if clone_problem(&home).is_none() {
        return Ok(CLONE);
    }
    Ok(COPY)
}

/// Make the task's view, and its branch if new, started from `start` or the main line.
pub fn materialise(
    repo: &str,
    task: &str,
    tier: Option<&str>,
    start: Option<&str>,
) -> Result<View> {
    task::reference(task)?;
    let root = views_dir(repo)?.join(task);
    let marker = root.join("tier");
    if marker.exists() {
        let view = view_of(repo, read_trim(&marker).as_str(), &root)?;
        if tier.is_none_or(|t| t == view.tier) {
            return Ok(view); // brought up to date on the way in to each command
        }
        remove(repo, task)?;
    }
    // Git's config and worktree records take one writer at a time.
    let home = views_dir(repo)?;
    fs::create_dir_all(&home)?;
    let held = fs::File::create(home.join(".lock"))?;
    held.lock()?;
    make(repo, task, tier, start, &root, &marker)
}

fn read_trim(path: &Path) -> String {
    fs::read_to_string(path)
        .map(|s| s.trim().to_string())
        .unwrap_or_default()
}

fn make(
    repo: &str,
    task: &str,
    tier: Option<&str>,
    start: Option<&str>,
    root: &Path,
    marker: &Path,
) -> Result<View> {
    if marker.exists() {
        // another process made it while this one waited
        return view_of(repo, &read_trim(marker), root);
    }
    let chosen = tier.is_some();
    let tier: String = match tier {
        Some(t) => t.to_string(),
        None => pick(repo)?.to_string(),
    };
    if !TIERS.contains(&tier.as_str()) {
        bail!(
            "'{tier}' is not a kind of view. Use one of: {}.",
            TIERS.join(", ")
        );
    }
    if chosen {
        // a kind asked for by name is checked first, so a refusal can say why
        if let Some(problem) = problem(repo, &tier)? {
            return Err(Error::new(refusal(repo, task, &tier, &problem, true)));
        }
    }
    let started = Instant::now();
    let main = main_checkout(repo)?;
    let mut view = view_of(repo, &tier, root)?;
    fs::create_dir_all(root)?;
    // The view checks the task's branch out, and makes the branch on first use.
    let new = task::tip(repo, task)?.is_none();
    if let Some(start) = start {
        if !new {
            bail!(
                "Branch '{task}' exists already, so it cannot be started from '{start}'. Leave out --from to carry on with it."
            );
        }
        if task::tip(repo, start)?.is_none() {
            bail!("There is no branch '{start}' to start from. See `git quilt status`.");
        }
    }
    let built = build(repo, task, &tier, start, new, root, &main, &view);
    if let Err(error) = built {
        remove(repo, task)?;
        if tier == CLONE && !chosen {
            // the probe passed, but a file would not clone
            out::say(&format!(
                "a file could not be cloned ({error}). Making a plain copy instead."
            ));
            return make(repo, task, Some(COPY), start, root, marker);
        }
        return Err(Error::new(refusal(repo, task, &tier, &error.0, false)));
    }
    if (tier == COPY || tier == CHECKOUT) && !chosen && on_windows_drive(&main) {
        out::say(WINDOWS_DRIVE);
    }
    if let Some(start) = start {
        // Git's own record of where a branch belongs: its upstream
        git(
            repo,
            &[
                "branch",
                "--quiet",
                &format!("--set-upstream-to={start}"),
                task,
            ],
        )?;
    }
    fs::write(marker, format!("{tier}\n"))?;
    view.made_in = Some(started.elapsed().as_secs_f64());
    Ok(view)
}

#[allow(clippy::too_many_arguments)]
fn build(
    repo: &str,
    task: &str,
    tier: &str,
    start: Option<&str>,
    new: bool,
    root: &Path,
    main: &Path,
    view: &View,
) -> Result<()> {
    let tree = view.tree.to_string_lossy().to_string();
    let base;
    let branch: Vec<&str> = if new {
        base = match start {
            Some(start) => start.to_string(),
            None => task::base(repo)?,
        };
        vec!["-b", task, &base]
    } else {
        vec![task]
    };
    if tier == CHECKOUT {
        let mut args = vec!["worktree", "add", "--quiet", tree.as_str()];
        args.extend(&branch);
        git(repo, &args)?;
        return Ok(());
    }
    // A worktree with no files: `.git` here is a file, and in an overlay it hides the main
    // checkout's `.git` directory beneath it.
    let held = if tier == OVERLAY {
        root.join("upper")
    } else {
        view.tree.clone()
    };
    let held_text = held.to_string_lossy().to_string();
    let mut args = vec![
        "worktree",
        "add",
        "--quiet",
        "--no-checkout",
        held_text.as_str(),
    ];
    args.extend(&branch);
    git(repo, &args)?;
    let index = git(
        &held_text,
        &["rev-parse", "--path-format=absolute", "--git-path", "index"],
    )?;
    fs::copy(index_of(main)?, index.trim())?;
    if tier == OVERLAY {
        fs::create_dir(root.join("work"))?;
    } else {
        copy_into(main, &view.tree, tier)?;
        relocate(repo, main, &view.tree)?;
        let mut reset = QUIET_STAT.to_vec();
        reset.extend(["reset", "--quiet", "--hard"]);
        git(&tree, &reset)?;
    }
    Ok(())
}

/// Run a command in the task's view and return its exit status.
pub fn run(
    repo: &str,
    task: &str,
    argv: &[String],
    tier: Option<&str>,
    start: Option<&str>,
    net: Net,
) -> Result<i32> {
    Ok(spawn(
        repo,
        task,
        argv,
        tier,
        start,
        &[],
        How {
            captured: false,
            net,
        },
    )?
    .0)
}

/// Run a command in the task's view and return its exit status and its output.
pub fn run_captured(
    repo: &str,
    task: &str,
    argv: &[String],
    tier: Option<&str>,
    start: Option<&str>,
    env: &[(String, String)],
    net: Net,
) -> Result<(i32, String)> {
    let how = How {
        captured: true,
        net,
    };
    let (code, output) = spawn(repo, task, argv, tier, start, env, how)?;
    Ok((code, String::from_utf8_lossy(&output).into_owned()))
}

/// How a command is run: whether its output is kept, and what network it gets.
#[derive(Clone, Copy)]
struct How {
    captured: bool,
    net: Net,
}

fn spawn(
    repo: &str,
    task: &str,
    argv: &[String],
    tier: Option<&str>,
    start: Option<&str>,
    extra: &[(String, String)],
    how: How,
) -> Result<(i32, Vec<u8>)> {
    let view = materialise(repo, task, tier, start)?;
    let synced = view.root.join("synced");
    if let Ok(inside) = std::env::var(INSIDE) {
        bail!(
            "This is already the view of '{inside}', and a view cannot open another. Leave it first, or ask whoever started this session."
        );
    }
    let mut env: Vec<(String, String)> = Vec::new();
    if !task::has_identity(repo) {
        env.extend(
            task::IDENTITY
                .iter()
                .map(|(k, v)| (k.to_string(), v.to_string())),
        );
    }
    env.push((INSIDE.to_string(), task.to_string()));
    env.extend(extra.iter().cloned());
    // Only the command is isolated where it can be: the saving before and after it is Git's, and
    // keeps the network. In the pasta-first order the whole session runs in pasta's namespaces.
    let order = if how.net == Net::Private {
        ports::order(repo)
    } else {
        None
    };
    let private = how.net == Net::Alone || order.is_some();
    env.push((
        ports::PORTS_ENV.to_string(),
        if private { "private" } else { "shared" }.to_string(),
    ));
    let argv = &match (how.net, order) {
        (Net::Alone, _) => alone::wrap(argv),
        (Net::Private, Some(Order::UnshareFirst)) => ports::inner(argv),
        _ => argv.to_vec(),
    };
    let pasta_first = order == Some(Order::PastaFirst);

    let mut cmd;
    let _bound; // kept until the command ends: the overlay reaches the Git directory through it
    let mut restore: Option<(PathBuf, String)> = None;
    if view.tier != OVERLAY {
        let mut core: Vec<String> = ["sh", "-c", SESSION, "quilt"].map(String::from).to_vec();
        core.push(synced.to_string_lossy().into_owned());
        core.extend(argv.iter().cloned());
        if pasta_first {
            core = ports::outer(&core);
        }
        cmd = Command::new(&core[0]);
        cmd.args(&core[1..]).current_dir(&view.tree);
        _bound = None;
    } else {
        let upper = view.root.join("upper");
        let upper_text = upper.to_string_lossy().to_string();
        let common = git(
            repo,
            &["rev-parse", "--path-format=absolute", "--git-common-dir"],
        )?;
        let common = common.trim().to_string();
        mend_pointer(&upper, &common)?;
        let admin = git(
            &upper_text,
            &["rev-parse", "--path-format=absolute", "--git-dir"],
        )?;
        let admin = admin.trim().to_string();
        let pointer = upper.join(".git");
        let outside = fs::read_to_string(&pointer)?;
        let bound = tempfile::Builder::new().prefix("quilt-git-").tempdir()?;
        let bound_text = bound.path().to_string_lossy().to_string();
        // Inside the mount the Git directory is reached through `bound`.
        fs::write(
            &pointer,
            format!("gitdir: {bound_text}/{}\n", relative(&admin, &common)),
        )?;
        let inside = format!(
            "{bound_text}/{}",
            relative(&synced.to_string_lossy(), &common)
        );
        let mut core: Vec<String> = vec!["sh".into(), "-c".into(), format!("{MOUNT}{SESSION}")];
        core.push("quilt".into());
        for path in [
            &common,
            &bound_text,
            &view.tree.to_string_lossy().into_owned(),
            &upper.to_string_lossy().into_owned(),
            &view.root.join("work").to_string_lossy().into_owned(),
            &inside,
        ] {
            core.push(path.clone());
        }
        core.extend(argv.iter().cloned());
        let full: Vec<String> = if pasta_first {
            ports::outer(&core)
        } else {
            ["unshare", "-Urm"]
                .map(String::from)
                .into_iter()
                .chain(core)
                .collect()
        };
        cmd = Command::new(&full[0]);
        cmd.args(&full[1..]);
        restore = Some((pointer, outside));
        _bound = Some(bound);
    }
    cmd.envs(env.iter().map(|(k, v)| (k, v)));
    let result = run_command(cmd, how.captured);
    if let Some((pointer, outside)) = restore {
        fs::write(pointer, outside)?;
    }
    let (code, output) = result
        .map_err(|e| Error::new(format!("Could not start the command: {}.", strerror(&e))))?;
    if code == 124 {
        bail!(
            "The view of '{task}' holds work that was never saved, and the branch has since moved. Look at it under {}, then discard it with `git quilt clean {task}` and run this again.",
            view.root.display()
        );
    }
    if code == 127 && view.tier == CHECKOUT {
        out::say(&format!(
            "a checkout view starts without dependencies. Install them in it first, for example `git quilt run {task} -- npm install`."
        ));
    }
    Ok((code, output))
}

fn run_command(mut cmd: Command, captured: bool) -> std::io::Result<(i32, Vec<u8>)> {
    if !captured {
        let status = cmd.status()?;
        return Ok((exit_code(status), vec![]));
    }
    let (mut reader, writer) = std::io::pipe()?;
    cmd.stdin(Stdio::null())
        .stdout(writer.try_clone()?)
        .stderr(writer);
    let mut child = cmd.spawn()?;
    drop(cmd); // the parent's copies of the pipe's write end must close, or the read never ends
    let mut output = Vec::new();
    reader.read_to_end(&mut output)?;
    Ok((exit_code(child.wait()?), output))
}

pub fn exit_code(status: std::process::ExitStatus) -> i32 {
    use std::os::unix::process::ExitStatusExt;
    status
        .code()
        .unwrap_or_else(|| -status.signal().unwrap_or(1))
}

/// The text of an I/O error without Rust's " (os error N)" tail.
pub fn strerror(error: &std::io::Error) -> String {
    let text = error.to_string();
    match text.rfind(" (os error") {
        Some(at) => text[..at].to_string(),
        None => text,
    }
}

/// `path` relative to `from`, for paths that both begin with a shared root.
fn relative(path: &str, from: &str) -> String {
    let path: Vec<&str> = path.split('/').filter(|p| !p.is_empty()).collect();
    let from: Vec<&str> = from.split('/').filter(|p| !p.is_empty()).collect();
    let shared = path.iter().zip(&from).take_while(|(a, b)| a == b).count();
    let mut parts: Vec<&str> = vec![".."; from.len() - shared];
    parts.extend(&path[shared..]);
    if parts.is_empty() {
        ".".into()
    } else {
        parts.join("/")
    }
}

/// The kind of view a task has on disk, or None when it has none.
pub fn tier_of(repo: &str, task: &str) -> Result<Option<String>> {
    let marker = views_dir(repo)?.join(task).join("tier");
    Ok(marker.exists().then(|| read_trim(&marker)))
}

pub fn remove(repo: &str, task: &str) -> Result<()> {
    let root = views_dir(repo)?.join(task);
    for held in [root.join("upper"), root.join("tree")] {
        if held.join(".git").exists() {
            // If Git refuses, the directory goes below and the prune clears its record.
            let _ = git(
                repo,
                &["worktree", "remove", "--force", &held.to_string_lossy()],
            );
        }
    }
    let work = root.join("work").join("work"); // overlayfs leaves this without any permission bits
    if work.exists() {
        let _ = fs::set_permissions(&work, fs::Permissions::from_mode(0o700));
    }
    let _ = fs::remove_dir_all(&root);
    git(repo, &["worktree", "prune"])?;
    Ok(())
}

fn view_of(repo: &str, tier: &str, root: &Path) -> Result<View> {
    let tree = if tier == OVERLAY {
        main_checkout(repo)?
    } else {
        root.join("tree")
    };
    Ok(View {
        tier: tier.into(),
        root: root.into(),
        tree,
        made_in: None,
    })
}

fn index_of(main: &Path) -> Result<String> {
    let index = git(
        &main.to_string_lossy(),
        &["rev-parse", "--path-format=absolute", "--git-path", "index"],
    )?;
    Ok(index.trim().to_string())
}

/// True inside WSL when the checkout is on a Windows drive, mounted under /mnt.
fn on_windows_drive(main: &Path) -> bool {
    let release = fs::read_to_string("/proc/sys/kernel/osrelease").unwrap_or_default();
    release.to_lowercase().contains("microsoft") && main.starts_with("/mnt")
}

/// Copy everything in the main checkout but `.git` into `tree`.
///
/// A clone makes each file a reflink, and refuses at the first one that will not clone, so that
/// the caller can make a plain copy and no view is half a copy. Both tiers keep modes and times,
/// and recreate directories and symbolic links. Sockets, pipes and device files are left out: a
/// copy of one would not be the same thing.
fn copy_into(main: &Path, tree: &Path, tier: &str) -> Result<()> {
    let mut made: Vec<(PathBuf, PathBuf)> = Vec::new(); // directories, whose times are set last
    let mut pending: Vec<(PathBuf, PathBuf)> = Vec::new();
    for entry in fs::read_dir(main)? {
        let entry = entry?;
        if entry.file_name() != ".git" {
            pending.push((entry.path(), tree.join(entry.file_name())));
        }
    }
    while let Some((source, target)) = pending.pop() {
        let info = fs::symlink_metadata(&source)?;
        let kind = info.file_type();
        if kind.is_symlink() {
            symlink(fs::read_link(&source)?, &target)?;
            let _ = filetime::set_symlink_file_times(&target, accessed(&info), modified(&info));
        } else if kind.is_dir() {
            fs::create_dir(&target)?;
            for entry in fs::read_dir(&source)? {
                let entry = entry?;
                pending.push((entry.path(), target.join(entry.file_name())));
            }
            made.push((source, target));
        } else if kind.is_file() {
            if tier == CLONE {
                clone_file(&source, &target)?;
            } else {
                fs::copy(&source, &target)?;
            }
            copy_stat(&source, &target)?;
        }
    }
    for (source, target) in made.into_iter().rev() {
        copy_stat(&source, &target)?;
    }
    Ok(())
}

/// A file's times as the copy should carry them. A filesystem that cannot say gives "now".
fn accessed(info: &fs::Metadata) -> filetime::FileTime {
    filetime::FileTime::from_system_time(info.accessed().unwrap_or_else(|_| SystemTime::now()))
}

fn modified(info: &fs::Metadata) -> filetime::FileTime {
    filetime::FileTime::from_system_time(info.modified().unwrap_or_else(|_| SystemTime::now()))
}

fn copy_stat(source: &Path, target: &Path) -> Result<()> {
    let info = fs::metadata(source)?;
    filetime::set_file_times(target, accessed(&info), modified(&info))?;
    fs::set_permissions(target, fs::Permissions::from_mode(info.mode() & 0o7777))?;
    Ok(())
}

fn clone_file(source: &Path, target: &Path) -> Result<()> {
    if fs::metadata(source)?.len() == 0 {
        fs::File::create(target)?; // nothing to share
        return Ok(());
    }
    reflink_copy::reflink(source, target).map_err(|e| {
        Error::new(format!(
            "{} cannot be cloned: {}",
            source.display(),
            strerror(&e)
        ))
    })
}

/// Rewrite the main checkout's path to the view's, in the copied untracked text files.
fn relocate(repo: &str, main: &Path, tree: &Path) -> Result<usize> {
    let tracked_text = git(repo, &["ls-files"])?;
    let tracked: BTreeSet<&str> = tracked_text
        .lines()
        .map(|l| l.split('/').next().unwrap_or(l))
        .collect();
    let mut roots = Vec::new();
    for entry in fs::read_dir(tree)? {
        let entry = entry?;
        let name = entry.file_name().to_string_lossy().to_string();
        if name != ".git" && !tracked.contains(name.as_str()) {
            roots.push(entry.path());
        }
    }
    if roots.is_empty() {
        return Ok(0);
    }
    let (old, new) = (
        main.to_string_lossy().to_string(),
        tree.to_string_lossy().to_string(),
    );
    // -I leaves binary files alone and -F takes the path literally. The names come back separated
    // by NUL: spelt --null, because BSD grep on macOS reads -Z as "decompress".
    let found = Command::new("grep")
        .args(["-rlIF", "--null", "-e", &old])
        .args(&roots)
        .output()
        .map(|o| o.stdout)
        .unwrap_or_default();
    let mut count = 0;
    for name in found.split(|b| *b == 0).filter(|n| !n.is_empty()) {
        use std::os::unix::ffi::OsStrExt;
        let path = PathBuf::from(std::ffi::OsStr::from_bytes(name));
        if fs::symlink_metadata(&path)?.file_type().is_symlink() {
            continue;
        }
        let was = fs::metadata(&path)?;
        fs::write(
            &path,
            replace(&fs::read(&path)?, old.as_bytes(), new.as_bytes()),
        )?;
        // caches judge by time
        filetime::set_file_times(&path, accessed(&was), modified(&was))?;
        count += 1;
    }
    Ok(count)
}

fn replace(data: &[u8], old: &[u8], new: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(data.len());
    let mut at = 0;
    while at < data.len() {
        if data[at..].starts_with(old) {
            out.extend_from_slice(new);
            at += old.len();
        } else {
            out.push(data[at]);
            at += 1;
        }
    }
    out
}

fn clone_problem(home: &Path) -> Option<String> {
    let (probe, copy) = (home.join(".probe"), home.join(".probe2"));
    let _ = fs::write(&probe, "x");
    let made = reflink_copy::reflink(&probe, &copy);
    let _ = fs::remove_file(&probe);
    let _ = fs::remove_file(&copy);
    made.err().map(|e| {
        format!(
            "the filesystem under {} cannot clone files ({})",
            home.display(),
            strerror(&e)
        )
    })
}

/// Why an unprivileged overlay mount is not possible here, or None when it is.
fn overlay_problem(main: &Path, home: &Path) -> Option<String> {
    if !cfg!(target_os = "linux") {
        return Some(format!(
            "an overlay mount needs Linux, and this is {}",
            std::env::consts::OS
        ));
    }
    if which("unshare").is_none() {
        return Some("the `unshare` command is missing (it is part of util-linux)".into());
    }
    let scratch = tempfile::tempdir_in(home).ok()?;
    let names = ["upper", "work", "merged"];
    for name in names {
        fs::create_dir(scratch.path().join(name)).ok()?;
    }
    let probe =
        r#"mount -t overlay overlay -o "lowerdir=$1,upperdir=$2,workdir=$3,userxattr" "$4""#;
    let done = Command::new("unshare")
        .args(["-Urm", "sh", "-c", probe, "quilt"])
        .arg(main)
        .args(names.map(|n| scratch.path().join(n)))
        .output()
        .ok()?;
    // The kernel leaves `work/work` with no permissions at all. An ordinary user cannot
    // delete it until it is opened up, and a probe left behind would show as a view.
    let inner = scratch.path().join("work").join("work");
    let _ = fs::set_permissions(&inner, fs::Permissions::from_mode(0o700));
    let _ = scratch.close();
    if done.status.success() {
        return None;
    }
    let text = String::from_utf8_lossy(&done.stderr);
    let why = text.trim().lines().last().map(str::to_string);
    Some(format!(
        "the kernel refused an unprivileged overlay mount{}. Linux 5.11 or later is needed, and a container may switch user namespaces off",
        why.map(|w| format!(" ({w})")).unwrap_or_default()
    ))
}

pub fn which(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path)
        .map(|dir| dir.join(name))
        .find(|p| p.is_file())
}

/// Why a kind of view asked for by name cannot be made on this machine, if it cannot.
fn problem(repo: &str, tier: &str) -> Result<Option<String>> {
    let home = views_dir(repo)?;
    fs::create_dir_all(&home)?;
    Ok(match tier {
        OVERLAY => overlay_problem(&main_checkout(repo)?, &home),
        CLONE => clone_problem(&home),
        _ => None,
    })
}

/// A refusal that names the next thing to type: the next coarser kind of view.
fn refusal(repo: &str, task: &str, tier: &str, why: &str, probed: bool) -> String {
    let index = TIERS.iter().position(|t| *t == tier).unwrap_or(0);
    let coarser = (tier != CHECKOUT).then(|| TIERS[index + 1]);
    let head = if probed {
        format!("No {tier} view here: {why}")
    } else {
        format!("Could not make a {tier} view: {why}")
    };
    let Some(coarser) = coarser else {
        return format!("{head}\nCheck that the disk has room, then run the command again.");
    };
    let mut advice = format!(
        "\nUse a coarser kind: `git quilt run {task} --tier {coarser} -- COMMAND`, or leave out --tier and quilt takes the finest that works. `git quilt status` shows which that is."
    );
    let on_drive = main_checkout(repo)
        .map(|m| on_windows_drive(&m))
        .unwrap_or(false);
    if (tier == CLONE || tier == COPY) && on_drive {
        let mut chars = WINDOWS_DRIVE.chars();
        let first = chars
            .next()
            .map(|c| c.to_uppercase().collect::<String>())
            .unwrap_or_default();
        advice.push_str(&format!("\n{first}{}", chars.as_str()));
    }
    head + &advice
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn relative_paths_climb_out_of_the_shared_root() {
        assert_eq!(relative("/r/.git/worktrees/x", "/r/.git"), "worktrees/x");
        assert_eq!(relative("/r/.git", "/r/.git/quilt"), "..");
        assert_eq!(relative("/a/b", "/a/b"), ".");
    }

    #[test]
    fn a_path_is_replaced_wherever_it_occurs() {
        assert_eq!(replace(b"x/old/y /old", b"/old", b"/new"), b"x/new/y /new");
    }

    #[test]
    fn a_plain_copy_keeps_files_links_and_directories_but_not_git() {
        let scratch = tempfile::tempdir().unwrap();
        let (main, tree) = (scratch.path().join("main"), scratch.path().join("tree"));
        fs::create_dir_all(main.join(".git")).unwrap();
        fs::create_dir_all(main.join("deps/pkg")).unwrap();
        fs::create_dir(&tree).unwrap();
        fs::write(main.join("deps/pkg/a.txt"), "a").unwrap();
        symlink("pkg/a.txt", main.join("deps/link")).unwrap();
        copy_into(&main, &tree, COPY).unwrap();
        assert_eq!(
            fs::read_to_string(tree.join("deps/pkg/a.txt")).unwrap(),
            "a"
        );
        assert_eq!(
            fs::read_link(tree.join("deps/link")).unwrap(),
            Path::new("pkg/a.txt")
        );
        assert!(!tree.join(".git").exists());
    }
}
