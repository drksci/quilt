"""A command in a view gets its own localhost and keeps the outside network.

Two agents that run the same test suite at once clash when it binds a fixed port on 127.0.0.1,
and a view holds files, not sockets. `alone` fixes that by giving a command a network namespace
with nothing outside it, which suits a test run and not an agent, whose own process needs the
network. This module gives every command in a view a namespace of its own that is still joined to
the outside network, so nobody has to choose.

The mechanism is `pasta`, from the passt package. It runs a command in a new user and network
namespace and relays the namespace's connections through ordinary sockets of the calling user,
so it needs no privilege. quilt starts it as `unshare -Urm pasta ... -- COMMAND`, inside the view's
own namespaces. What the command sees:

- `127.0.0.1` is its own. Nothing else on the machine holds, or can reach, a port it binds.
- The machine's addresses, routes and name servers are copied, so the outside network works.
- Ports on the machine's own loopback are not reachable, with two kinds of exception that need
  no setting: the host and port named by a proxy variable (`HTTPS_PROXY` and the like) when it is
  on loopback, since an agent's own traffic may depend on it, and the ports in `QUILT_HOST_PORTS`
  (a comma-separated list such as `5432,6379`). Each is forwarded to the same port on the
  command's own `127.0.0.1`.
- A name server on loopback (systemd-resolved's 127.0.0.53) is replaced for the command by an
  address that pasta forwards to the machine's own resolver.
- Nothing the command binds is reachable from the machine or from another view.

The coarse tier, used wherever this cannot be done, is the command run as it is: ports shared.
quilt says once that they are, and why, and never fails a command because it could not isolate it.
"""

from __future__ import annotations

import contextlib
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from . import alone
from .git import GitError

# What a command in a view is given. PRIVATE is the default.
PRIVATE, ALONE, SHARED = "private", "alone", "shared"

HOST_PORTS = "QUILT_HOST_PORTS"
# The address a command inside uses for the machine's own resolver, where that is on loopback.
RESOLVER = "169.254.1.1"

_PROXIES = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")
_PORT_LIST = re.compile(r"^\d+(-\d+)?(,\d+(-\d+)?)*$")
_DEFAULT_PORT = {"http": 80, "https": 443, "socks5": 1080, "socks5h": 1080, "socks": 1080}

# The first thing in the new namespaces: where the machine's resolver is on loopback, lay a
# resolv.conf over /etc/resolv.conf (argument 1; empty when there is nothing to change), then
# become pasta, which runs the rest as the command.
_START = """
r=$1; shift
if [ -n "$r" ]; then
  f=$(mktemp) && printf '%s\\n' "$r" > "$f" && mount --bind "$f" /etc/resolv.conf
  c=$?; rm -f "$f"; [ $c = 0 ] || exit 125
fi
exec pasta -f -q -4 --config-net -t none -u none -U none "$@"
"""
# Runs in pasta's namespace, round the command. pasta exits 0 when its command is killed by a
# signal, so the command is not run in its place: this shell reports how it ended.
_INNER = '"$@"; exit $?'
# The probe: the namespace is not the machine's own (argument 1), and `lo` is there.
_CHECK = '[ "$(readlink /proc/self/ns/net)" != "$1" ] && grep -q "lo:" /proc/net/dev'

_probed: list[str | None] = []  # the problem, once found out; None when it works


def choose(alone_asked: bool, shared_asked: bool) -> str:
    """What `--alone` and `--shared` ask for, as one word."""
    if alone_asked and shared_asked:
        raise GitError(
            "`--alone` and `--shared` ask for opposite things. Use `--alone` for a private "
            "localhost with no outside network, `--shared` for the machine's own ports, or "
            "neither for a private localhost that keeps the outside network."
        )
    return ALONE if alone_asked else SHARED if shared_asked else PRIVATE


def problem() -> str | None:
    """Why a command here cannot have its own localhost and the network, or None when it can."""
    if not _probed:
        _probed.append(_find_problem())
    return _probed[0]


def _find_problem() -> str | None:
    if os.environ.get(alone.FORCE_SHARED):
        return f"{alone.FORCE_SHARED} is set"
    if sys.platform != "linux":
        return f"a private localhost with the network needs Linux, and this is {platform.system()}"
    if shutil.which("unshare") is None:
        return "the `unshare` command is missing (it is part of util-linux)"
    if shutil.which("pasta") is None:
        return "`pasta` is not installed"
    try:
        host = os.readlink("/proc/self/ns/net")
    except OSError:
        return "this system does not show its network namespaces under /proc"
    argv = _command(["sh", "-c", _CHECK, "quilt", host])
    with tempfile.TemporaryFile() as said:
        # A new session, so that whatever a failing pasta leaves behind is found and ended.
        child = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=said,
            start_new_session=True,
        )  # fmt: skip
        try:
            code: int | None = child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            with contextlib.suppress(OSError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait()
        if code == 0:
            return None
        said.seek(0)
        lines = [
            line.strip()
            for line in said.read().decode("utf-8", "replace").splitlines()
            if line.strip() and "to syslog" not in line
        ]
    if code is None:
        return "`pasta` did not start a network within 15 seconds"
    return "`pasta` could not start a network here" + (f" ({lines[-1]})" if lines else "")


def _command(argv: list[str]) -> list[str]:
    """The command, run in a namespace of its own that is joined to the outside network."""
    resolv = _resolv()
    forward = ["--dns-forward", RESOLVER] if resolv else []
    ports = ",".join(_host_ports()) or "none"
    return [
        "unshare", "-Urm", "sh", "-c", _START, "quilt", resolv,
        "-T", ports, *forward, "--", "sh", "-c", _INNER, "quilt", *argv,
    ]  # fmt: skip


def _resolv() -> str:
    """The /etc/resolv.conf to show a command, when the machine's own names a loopback server."""
    try:
        with open("/etc/resolv.conf", encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return ""
    loopback = re.compile(r"^\s*nameserver\s+(127\.\S*|::1)\s*$")
    if not any(loopback.match(line) for line in lines):
        return ""
    out: list[str] = []
    for line in lines:
        if loopback.match(line):
            line = f"nameserver {RESOLVER}"
            if line in out:
                continue
        out.append(line)
    return "\n".join(out)


def _host_ports() -> list[str]:
    """Ports on the machine's loopback that a command may still reach, as pasta spells them."""
    found: list[str] = []
    for name in _PROXIES:
        value = os.environ.get(name)
        if not value:
            continue
        try:
            parts = urlsplit(value if "://" in value else f"http://{value}")
            host, port = parts.hostname, parts.port or _DEFAULT_PORT.get(parts.scheme)
        except ValueError:
            continue
        if host and port and (host == "localhost" or host == "::1" or host.startswith("127.")):
            found.append(str(port))
    listed = os.environ.get(HOST_PORTS, "").replace(" ", "")
    if listed and not _PORT_LIST.match(listed):
        _warn(
            f"{HOST_PORTS} is '{listed}', which is not a list of ports. Use numbers or ranges "
            f"separated by commas, for example {HOST_PORTS}=5432,6379. It is ignored."
        )
    elif listed:
        found.append(listed)
    return list(dict.fromkeys(found))


_warned: set[str] = set()


def _warn(text: str) -> None:
    if text not in _warned:
        _warned.add(text)
        print(f"git quilt: {text}", file=sys.stderr)


def wrap(argv: list[str]) -> list[str]:
    """The command with its own localhost and the outside network, or as it is where it cannot."""
    why = problem()
    if why is None:
        return _command(argv)
    if not alone.said():
        alone.say(
            f"ports are shared here ({why}), so two views that bind the same port at once "
            f"will clash. {_advice(why)}"
        )
    return argv


def _advice(why: str) -> str:
    if "pasta" in why and "not installed" in why:
        return (
            "Install passt, which provides `pasta`, to give each view its own localhost, or "
            "pass --shared to stop this message."
        )
    if alone.FORCE_SHARED in why:
        return f"Unset {alone.FORCE_SHARED} to give each view its own localhost."
    if "unshare" in why:
        return "Install util-linux to give each view its own localhost."
    if "needs Linux" in why:
        return "Run quilt on Linux, or in WSL 2, to give each view its own localhost."
    return (
        "Run `pasta --version` to see whether it works here, or pass --shared to stop this message."
    )


def kind(net: str = PRIVATE) -> str:
    """What a command in a view gets, in plain words, for `status` and `--timing`."""
    if net == SHARED:
        return "shared ports (--shared), the outside network"
    if net == ALONE:
        why = alone.problem()
        if why:
            return f"shared ports ({why}), the outside network"
        return "private ports and no outside network (--alone)"
    why = problem()
    if why:
        return f"shared ports ({why}), the outside network"
    return "private ports (pasta), the outside network kept"


def note() -> str:
    """Why ports are private or shared in a view here, for `git quilt init`."""
    return problem() or "pasta gives each command its own localhost and keeps the outside network"
