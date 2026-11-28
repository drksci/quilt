"""A command with a private localhost: its own network, so two test runs never share a port.

Two agents that run the same test suite at once clash when the suite binds a fixed port on
127.0.0.1. A view cannot prevent that, because a view holds files and not sockets. A network
namespace holds sockets: in a new one, 127.0.0.1 is the command's own and there is no outside
network. That is right for a test run and wrong for an agent, so it is made for one command at a
time, never for a whole view.

The coarse tier, used wherever a private network cannot be made, is the command run as it is
without it. quilt says once that ports are shared, and never fails a command for that.

Linux only: `unshare -Urn` makes the namespace (a user namespace too, so no privilege is
needed, and nested inside a view's own), and a few lines of Python bring `lo` up with the
ioctl SIOCSIFFLAGS, since there may be no `ip` binary.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys

from .git import GitError

# Set to any non-empty value to make a private network count as unavailable. For tests of the
# fallback; there is no other reason to set it.
FORCE_SHARED = "QUILT_NO_ALONE"

# Runs inside the new namespace: bring `lo` up (SIOCGIFFLAGS, then SIOCSIFFLAGS with IFF_UP),
# then become the command. Exits 125 where `lo` cannot be brought up.
_UP = """
import fcntl, os, socket, struct, sys
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ask = struct.pack("16sH14s", b"lo", 0, b"")
    flags = struct.unpack("16sH14s", fcntl.ioctl(s, 0x8913, ask))[1]
    fcntl.ioctl(s, 0x8914, struct.pack("16sH14s", b"lo", flags | 1, b""))
except OSError:
    sys.exit(125)
try:
    os.execvp(sys.argv[1], sys.argv[1:])
except OSError as error:
    print(f"git quilt: Could not start the command: {error.strerror}.", file=sys.stderr)
    sys.exit(127)
"""

_probed: list[str | None] = []  # the problem, once found out; None when a private network works
_said = [False]


def said() -> bool:
    """Whether quilt has said, in this process, that ports are shared."""
    return _said[0]


def say(text: str) -> None:
    """Say that ports are shared. One message for the whole process, whichever asks first."""
    _said[0] = True
    print(f"git quilt: {text}", file=sys.stderr)


def _wrapper(argv: list[str]) -> list[str]:
    return ["unshare", "-Urn", sys.executable, "-I", "-S", "-c", _UP, *argv]


def problem() -> str | None:
    """Why a private network cannot be made here, or None when it can. Asked once."""
    if not _probed:
        _probed.append(_find_problem())
    return _probed[0]


def _find_problem() -> str | None:
    if os.environ.get(FORCE_SHARED):
        return f"{FORCE_SHARED} is set"
    if sys.platform != "linux":
        return f"a private network needs Linux, and this is {platform.system()}"
    if shutil.which("unshare") is None:
        return "the `unshare` command is missing (it is part of util-linux)"
    done = subprocess.run(_wrapper(["true"]), capture_output=True, check=False)
    if done.returncode == 0:
        return None
    why = done.stderr.decode("utf-8", "replace").strip().splitlines()
    return "the kernel refused a new network namespace" + (f" ({why[-1]})" if why else "")


def wrap(argv: list[str]) -> list[str]:
    """The command, run with a private localhost where one can be made, else as it is."""
    why = problem()
    if why is None:
        return _wrapper(argv)
    if not said():
        say(
            f"ports are shared here ({why}), so this ran without a private "
            "network. Two commands that bind the same port at once will clash."
        )
    return argv


def isolated() -> bool:
    """Whether a command wrapped now would have a private network."""
    return problem() is None


# What a command prints when it needed the outside network and had only its own localhost.
_OUTSIDE = re.compile(
    r"temporary failure in name resolution|name or service not known|nodename nor servname"
    r"|could not resolve host|failed to resolve|network is unreachable|no route to host"
    r"|getaddrinfo (failed|enotfound|eai_again)|\benotfound\b|\beai_again\b"
    r"|connection refused[^\n]*?(?:[^\d.]|^)(?:[0-9]{1,3}\.){3}[0-9]{1,3}"
    r"|connection refused[^\n]*?https?://[\w.-]+\.\w{2,}",
    re.IGNORECASE,
)


NEEDS_NETWORK = (
    "The check ran with a private network, and its output suggests it needed the outside "
    "one. Run it with the network: {run}."
)


def needed_outside(output: str) -> bool:
    """Whether a failed command's output suggests it needed the network it was not given."""
    if not isolated():
        return False
    for found in _OUTSIDE.finditer(output):
        text = found.group().lower()
        local = "127." in text or "localhost" in text or "[::1]" in text
        if not (text.startswith("connection refused") and local):
            return True
    return False


# What a command prints when a package it needs is not installed.
_MISSING = re.compile(
    r"no module named|modulenotfounderror|importerror: cannot import"
    r"|cannot find module|cannot find package|can't find crate|unresolved import"
    r"|package [\w./@-]+ is not in (?:the )?(?:go\.mod|std)|: command not found"
    r"|error: no matching package named",
    re.IGNORECASE,
)


def missing_dependency(output: str) -> bool:
    """Whether a failed command's output suggests that a package it needs is not installed."""
    return _MISSING.search(output) is not None


def run(argv: list[str]) -> int:
    """`git quilt alone -- COMMAND`: run it here, with a private localhost."""
    try:
        return subprocess.run(wrap(argv), check=False).returncode
    except OSError as error:
        raise GitError(f"Could not start the command: {error.strerror}.") from None
