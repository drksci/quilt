"""alone: a command with a private localhost, so two test runs never clash on a port."""

import shlex
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

import pytest
from test_cli_plan import outline_plan

# Binds a fixed port on 127.0.0.1 and exits 0, or says why it could not and exits 1.
BIND = """\
import socket, sys
s = socket.socket()
try:
    s.bind(("127.0.0.1", int(sys.argv[1])))
except OSError as error:
    print("cannot bind:", error)
    sys.exit(1)
print("bound")
"""
# Binds the port, then stays until the other has bound it too: it can only end if both hold the
# same port at the same moment.
BOTH = """\
import os, socket, sys, time
port, mine, other = int(sys.argv[1]), sys.argv[2], sys.argv[3]
s = socket.socket()
try:
    s.bind(("127.0.0.1", port))
except OSError as error:
    print("cannot bind:", error)
    sys.exit(1)
open(mine, "w").close()
for _ in range(100):
    if os.path.exists(other):
        print("both bound")
        sys.exit(0)
    time.sleep(0.1)
print("alone on the port")
sys.exit(3)
"""
SHARED_NOTICE = "ports are shared here"
SIGNATURE = ("lib.py", "def alpha(x)", "def alpha(x, y)")


def free_port() -> int:
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def held(port):
    """A port in use on this machine's own localhost, as another agent's test server would hold."""
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", port))
        s.listen()
        yield


@pytest.fixture
def need_alone(repo):
    """Skip where a private network cannot be made, as on a machine with no user namespaces."""
    done = repo.quilt("alone", "--", "true")
    if SHARED_NOTICE in done.err:
        pytest.skip(f"no private network on this machine: {done.err.strip()}")


@pytest.fixture
def binder(tmp_path):
    script = tmp_path / "bind.py"
    script.write_text(BIND)
    return f"{shlex.quote(sys.executable)} {script}"


def test_a_command_run_alone_binds_a_port_that_is_taken_on_the_machine(repo, need_alone, binder):
    port = free_port()
    with held(port):
        plain = repo.quilt("run", "w", "--shared", "--", "sh", "-c", f"{binder} {port}")
        assert plain.code == 1 and "cannot bind" in plain.out
        alone = repo.quilt("run", "w", "--alone", "--", "sh", "-c", f"{binder} {port}")
        assert alone.code == 0 and alone.out == "bound\n" and alone.err == ""
        here = repo.quilt("alone", "--", "sh", "-c", f"{binder} {port}")
        assert here.code == 0 and here.out == "bound\n" and here.err == ""


def test_two_commands_in_two_views_hold_the_same_port_at_once_only_when_alone(
    repo, need_alone, tmp_path
):
    script = tmp_path / "both.py"
    script.write_text(BOTH)
    port = free_port()

    def go(flags, label):
        def one(who, other):
            marks = (tmp_path / f"{label}-{who}", tmp_path / f"{label}-{other}")
            command = f"{shlex.quote(sys.executable)} {script} {port} {marks[0]} {marks[1]}"
            return repo.quilt("run", f"{label}-{who}", *flags, "--", "sh", "-c", command)

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.submit(one, "a", "b"), pool.submit(one, "b", "a")
            return first.result(), second.result()

    for done in go(["--alone"], "alone"):
        assert done.code == 0 and done.out == "both bound\n", done.both
    sharing = go(["--shared"], "plain")
    assert any(done.code != 0 for done in sharing), "the machine's own ports were not shared"
    assert any("cannot bind" in done.out for done in sharing)


def test_alone_passes_the_commands_exit_status_and_output_through(repo, need_alone):
    done = repo.quilt("alone", "--", "sh", "-c", "echo said; echo err >&2; exit 7")
    assert (done.code, done.out, done.err) == (7, "said\n", "err\n")
    assert repo.quilt("alone", "--", "sh", "-c", "cat /proc/net/dev").out.count(":") >= 1


def test_an_agent_inside_a_view_can_run_a_test_alone_and_keeps_its_own_network(
    repo, need_alone, binder
):
    port = free_port()
    with held(port):
        quilt = shlex.quote(repo.binary)
        script = f"{binder} {port}; echo outer=$?; {quilt} alone -- {binder} {port}"
        done = repo.quilt("run", "w", "--shared", "--", "sh", "-c", script)
        assert done.code == 0, done.both
        assert "cannot bind" in done.out and "outer=1" in done.out
        assert done.out.endswith("bound\n")


def test_alone_with_no_command_says_what_to_type(repo):
    done = repo.quilt("alone")
    assert done.code == 1 and "git quilt alone -- pytest" in done.err


# --- where a private network cannot be made --------------------------------------------------

NO_NET = {"QUILT_NO_ALONE": "1"}  # makes quilt treat a private network as unavailable, for tests


def test_where_no_private_network_can_be_made_the_command_runs_and_quilt_says_so_once(repo):
    done = repo.quilt("alone", "--", "sh", "-c", "echo ran; exit 3", env=NO_NET)
    assert done.code == 3 and done.out == "ran\n"
    assert done.err.count(SHARED_NOTICE) == 1 and done.err.endswith("will clash.\n")
    assert "git quilt: ports are shared here (" in done.err
    # said once for the repository: the next command, with the same reason, does not repeat it
    again = repo.quilt("run", "w", "--alone", "--", "echo", "ran", env=NO_NET)
    assert again.code == 0 and again.out == "ran\n" and SHARED_NOTICE not in again.err
    # it is remembered under .git/quilt, so forgetting it says it again
    (repo.path / ".git" / "quilt" / "noted").unlink()
    third = repo.quilt("run", "w", "--alone", "--", "echo", "ran", env=NO_NET)
    assert third.err.count(SHARED_NOTICE) == 1


def test_a_failed_private_network_never_fails_a_check_and_the_merge_says_so_once(repo):
    repo.change("sig", *SIGNATURE)
    done = repo.quilt("merge", "sig", "--check", "echo checked", env=NO_NET)
    assert done.code == 0 and "Tests passed first" in done.out
    assert done.err.count(SHARED_NOTICE) == 1


def test_a_machine_that_has_a_private_network_says_nothing_about_ports(repo, need_alone):
    done = repo.quilt("run", "w", "--alone", "--", "true")
    assert done.code == 0 and SHARED_NOTICE not in done.both


# --- checks run alone ------------------------------------------------------------------------


def test_the_merge_check_runs_alone_unless_it_is_told_to_be_shared(repo, need_alone, binder):
    port = free_port()
    check = f"{binder} {port}"
    repo.change("sig", *SIGNATURE)
    with held(port):
        done = repo.quilt("merge", "sig", "--check", check)
        assert done.code == 0 and "Tests passed first" in done.out, done.both
    repo.change("sig2", "lib.py", "def beta(x)", "def beta(x, y)")
    with held(port):
        shared = repo.quilt("merge", "sig2", "--check", check, "--shared")
        assert (
            shared.code == 1
            and "cannot bind" in shared.err
            and "so nothing was merged" in (shared.err)
        )
        assert "private network" not in shared.err


def test_the_plans_check_on_the_outline_runs_alone_and_a_plan_can_ask_to_be_shared(
    repo, need_alone, tmp_path, binder
):
    port = free_port()
    check = f"touch {tmp_path}/checked; {binder} {port}"
    with held(port):
        plan = outline_plan(repo, tmp_path, check=check)
        assert repo.quilt("plan", plan).code == 0
        shared = tmp_path / "shared"
        shared.mkdir()
        again = outline_plan(repo, shared, check=check, branch="search2")
        plan_file = Path(again)
        plan_file.write_text("shared = true\n" + plan_file.read_text())
        done = repo.quilt("plan", again)
        assert done.code == 1
        assert "fails on the outline in 'search2'" in done.out


def test_a_check_that_needed_the_outside_network_says_how_to_run_it_with_the_network(
    repo, need_alone
):
    repo.change("sig", *SIGNATURE)
    check = "echo 'Temporary failure in name resolution'; exit 1"
    done = repo.quilt("merge", "sig", "--check", check)
    assert done.code == 1 and "ran with a private network" in done.err
    assert "`git quilt merge sig --shared`" in done.err
    shared = repo.quilt("merge", "sig", "--check", check, "--shared")
    assert shared.code == 1 and "private network" not in shared.err
    plain = repo.quilt("merge", "sig", "--check", "echo broken; exit 1")
    assert "private network" not in plain.err  # a failure that says nothing about the network


def test_a_check_with_no_private_network_gives_no_advice_about_one(repo):
    repo.change("sig", *SIGNATURE)
    check = "echo 'Temporary failure in name resolution'; exit 1"
    done = repo.quilt("merge", "sig", "--check", check, env=NO_NET)
    assert done.code == 1 and "private network" not in done.err.split("ports are shared")[0]
    assert "--shared" not in done.err
