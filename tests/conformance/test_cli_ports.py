"""Ports: a command in a view has a localhost of its own and keeps the outside network."""

import os
import shlex
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path

import pytest
from conftest import without_notice
from test_cli_alone import BOTH, SHARED_NOTICE, free_port, held
from test_cli_plan import FILLS, fill, outline_files, write_plan, writes

PY = shlex.quote(sys.executable)
# Reads what a service on the machine says, or says why it could not.
ASK = """\
import socket, sys
try:
    s = socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=3)
    print(s.recv(100).decode())
except OSError as error:
    print("cannot reach:", error)
    sys.exit(1)
"""
NO_NET = {"QUILT_NO_ALONE": "1"}
OWN = os.readlink("/proc/self/ns/net") if os.path.exists("/proc/self/ns/net") else ""


@pytest.fixture
def need_ports(repo):
    """Skip where a command cannot be given a localhost of its own that keeps the network."""
    found = repo.json("init", "--json")
    if found["ports"] != "private":
        pytest.skip(f"no private ports with the network here: {found['ports_note']}")


@pytest.fixture
def asker(tmp_path):
    script = tmp_path / "ask.py"
    script.write_text(ASK)
    return f"{PY} {script}"


@contextmanager
def service(port):
    """Something on the machine's own loopback that answers, as a database or a proxy would."""
    stop = threading.Event()
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen()
    listener.settimeout(0.2)

    def serve():
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except OSError:
                continue
            with closing(conn):
                conn.sendall(b"from the machine")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        listener.close()


def test_two_views_hold_the_same_fixed_port_at_once_with_no_flag_given(repo, need_ports, tmp_path):
    script = tmp_path / "both.py"
    script.write_text(BOTH)
    port = free_port()

    def one(who, other):
        marks = (tmp_path / f"m-{who}", tmp_path / f"m-{other}")
        command = f"{PY} {script} {port} {marks[0]} {marks[1]}"
        return repo.quilt("run", f"v-{who}", "--", "sh", "-c", command)

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.submit(one, "a", "b"), pool.submit(one, "b", "a")
        for done in (first.result(), second.result()):
            assert done.code == 0 and done.out == "both bound\n", done.both
            assert SHARED_NOTICE not in done.err


def test_a_port_taken_on_the_machine_does_not_stop_a_view_binding_it(repo, need_ports):
    port = free_port()
    bind = f"{PY} -c \"import socket; socket.socket().bind(('127.0.0.1', {port}))\""
    with held(port):
        assert repo.quilt("run", "w", "--", "sh", "-c", bind).code == 0
        assert repo.quilt("run", "w", "--shared", "--", "sh", "-c", bind).code != 0


def test_a_view_has_a_network_of_its_own_and_a_route_out(repo, need_ports):
    script = "readlink /proc/self/ns/net; awk '$2 == \"00000000\"' /proc/net/route | wc -l"
    done = repo.sh("w", script)
    inside, routes = done.out.split()
    assert inside != OWN and int(routes) >= 1, done.both
    alone = repo.sh("w", script, "--alone").out.split()
    assert alone[0] != OWN and alone[1] == "0"  # alone has no way out
    shared = repo.sh("w", script, "--shared").out.split()
    assert shared[0] == OWN  # --shared is the machine's own network


def test_a_service_named_by_a_proxy_variable_on_the_machines_loopback_is_reachable(
    repo, need_ports, asker
):
    port = free_port()
    proxy = f"http://127.0.0.1:{port}"
    env = {name: proxy for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")}
    with service(port):
        done = repo.quilt("run", "w", "--", "sh", "-c", f"{asker} {port}", env=env)
        assert done.code == 0 and done.out == "from the machine\n", done.both


def test_other_loopback_services_stay_out_of_reach_unless_their_ports_are_named(
    repo, need_ports, asker
):
    port = free_port()
    ask = f"{asker} {port}"
    with service(port):
        shut = repo.quilt("run", "w", "--", "sh", "-c", ask)
        assert shut.code == 1 and "cannot reach" in shut.out
        named = repo.quilt("run", "w", "--", "sh", "-c", ask, env={"QUILT_HOST_PORTS": str(port)})
        assert named.out == "from the machine\n", named.both
        listed = f"1,{port},{port + 1}-{port + 2}"
        assert (
            repo.quilt("run", "w", "--", "sh", "-c", ask, env={"QUILT_HOST_PORTS": listed}).code
            == 0
        )
        other = repo.quilt("run", "w", "--", "sh", "-c", ask, env={"QUILT_HOST_PORTS": "1"})
        assert other.code == 1
        shared = repo.quilt("run", "w", "--shared", "--", "sh", "-c", ask)
        assert shared.out == "from the machine\n"


def test_a_list_of_ports_that_is_not_one_is_ignored_and_says_how_to_write_it(repo, need_ports):
    done = repo.quilt("run", "w", "--", "true", env={"QUILT_HOST_PORTS": "db;x"})
    assert done.code == 0 and "'db;x', which is not a list of ports" in done.err
    assert "QUILT_HOST_PORTS=5432,6379" in done.err


def test_what_a_view_binds_cannot_be_reached_from_the_machine(repo, need_ports, tmp_path):
    port = free_port()
    up, done_file = tmp_path / "up", tmp_path / "release"
    serve = (
        "import socket, os, time\n"
        f"s = socket.socket(); s.bind(('127.0.0.1', {port})); s.listen()\n"
        f"open({str(up)!r}, 'w').close()\n"
        f"for _ in range(100):\n"
        f"    if os.path.exists({str(done_file)!r}): break\n"
        "    time.sleep(0.1)\n"
    )
    script = tmp_path / "serve.py"
    script.write_text(serve)
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(repo.sh, "w", f"{PY} {script}")
        for _ in range(100):
            if up.exists():
                break
            time.sleep(0.1)
        assert up.exists()
        with closing(socket.socket()) as probe:
            probe.settimeout(2)
            assert probe.connect_ex(("127.0.0.1", port)) != 0
        done_file.write_text("")
        assert running.result().code == 0


def test_switch_gives_a_shell_a_network_of_its_own_unless_it_is_shared(repo, need_ports):
    ask = "readlink /proc/self/ns/net\nexit 3\n"
    done = repo.quilt("switch", "sw", "--tier", "copy", stdin=ask)
    assert done.code == 3 and done.out.strip() != OWN and done.out.strip() != ""
    shared = repo.quilt("switch", "sw", "--shared", "--tier", "copy", stdin=ask)
    assert shared.code == 3 and shared.out.strip() == OWN


def test_every_kind_of_view_gets_a_network_of_its_own(repo, need_ports):
    for tier in ("overlay", "copy", "checkout"):
        done = repo.sh(f"t-{tier}", "readlink /proc/self/ns/net", "--tier", tier)
        if done.code == 0:
            assert done.out.strip() != OWN, tier


def test_a_plans_fills_hold_the_same_port_at_once_and_shared_true_opts_out(
    repo, need_ports, tmp_path
):
    script = tmp_path / "both.py"
    script.write_text(BOTH)
    port = free_port()
    marks = {who: tmp_path / f"mark-{who}" for who in ("index", "query")}
    repo.put("search", outline_files())
    fills = []
    for who, file in (("index", "search_index.py"), ("query", "search_query.js")):
        other = marks["query" if who == "index" else "index"]
        body = f"{PY} {script} {port} {marks[who]} {other} || exit 9\n" + writes(
            {file: FILLS[file]}
        )
        fills.append(fill(f"search-{who}", body))
    plan = Path(write_plan(tmp_path, fills))
    done = repo.quilt("plan", str(plan))
    assert done.code == 0, done.both
    for marker in marks.values():
        marker.unlink()
    repo.put("search2", outline_files())  # the same again, on a branch the plan can fill
    shared = write_plan(tmp_path, fills, name="search2")
    Path(shared).write_text("shared = true\n" + Path(shared).read_text())
    with held(port):
        refused = repo.quilt("plan", shared)
        assert refused.code == 1, refused.both


def test_a_machine_with_no_pasta_runs_the_command_and_says_so_once(repo):
    done = repo.quilt("run", "w", "--", "sh", "-c", "echo ran; exit 3", env=NO_NET)
    assert done.code == 3 and done.out == "ran\n"
    assert done.err.count(SHARED_NOTICE) == 1
    assert "(QUILT_NO_ALONE is set)" in done.err and "Unset QUILT_NO_ALONE" in done.err


def test_a_pasta_that_fails_is_given_up_on_and_never_fails_the_command(repo, tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "pasta").write_text("#!/bin/sh\necho 'nothing doing' >&2\nexit 1\n")
    (fake / "pasta").chmod(0o755)
    env = {"PATH": f"{fake}:{os.environ['PATH']}"}
    done = repo.quilt("run", "w", "--", "sh", "-c", "echo ran; exit 4", env=env)
    if "`pasta`" not in done.err:  # the reason is not about pasta: not Linux, no unshare
        pytest.skip(f"pasta is not what decides here: {done.err.strip()}")
    assert done.code == 4 and done.out == "ran\n"
    assert done.err.count(SHARED_NOTICE) == 1
    assert (
        "could not start a network here (nothing doing)" in done.err or "not installed" in done.err
    )
    assert "--shared" in done.err


def test_a_command_that_asks_for_shared_ports_hears_nothing_about_them(repo):
    done = repo.quilt("run", "w", "--shared", "--", "echo", "ran", env=NO_NET)
    assert done.code == 0 and done.out == "ran\n" and done.err == ""


def test_alone_and_shared_together_are_refused_with_what_each_means(repo):
    done = repo.quilt("run", "w", "--alone", "--shared", "--", "true")
    assert done.code == 1 and "opposite things" in done.err
    assert "neither for a private localhost that keeps the outside network" in done.err
    assert repo.views() == []


def test_status_init_and_timing_say_what_ports_a_view_has(repo, need_ports):
    first = repo.sh("w", "echo x >> notes.txt", "--timing")
    assert "git quilt: commands get private ports (pasta) and the outside network" in first.err
    assert "private ports" in repo.quilt("status").out
    assert repo.json("status", "--json")["ports"] == "private"
    assert "ports                private" in repo.quilt("init").out
    shared = repo.quilt("run", "w", "--timing", "--shared", "--", "true")
    assert "commands get shared ports (--shared) and the outside network" in shared.err
    alone = repo.quilt("run", "w", "--timing", "--alone", "--", "true")
    assert "commands get private ports and no outside network (--alone)" in alone.err


def test_where_ports_are_shared_status_and_init_say_why(repo):
    repo.quilt("run", "w", "--shared", "--", "sh", "-c", "echo x >> notes.txt")
    status = repo.quilt("status", env=NO_NET)
    assert "view: " in status.out and ", shared ports" in status.out
    found = repo.quilt("init", "--json", env=NO_NET)
    assert '"ports": "shared"' in found.out and "QUILT_NO_ALONE is set" in found.out


def test_the_briefing_inside_a_view_says_which_it_is(repo):
    script = f"{shlex.quote(repo.binary)} brief"
    shared = repo.quilt("run", "w", "--shared", "--", "sh", "-c", script, env=NO_NET)
    assert "Ports are shared on this machine" in shared.out


def test_git_works_on_the_repository_in_a_view_with_private_ports_and_nothing_is_printed(
    repo, need_ports
):
    script = "git status --short; echo x >> notes.txt; git add -A; git commit -qm more; git log -1"
    done = repo.sh("w", script)
    assert done.code == 0, done.both
    assert without_notice(done.err) == "", done.err  # no chatter from pasta
    assert "more" in done.out and repo.git("log", "-1", "--format=%s", "w") == "more"
    assert repo.quilt("run", "w", "--", "true").code == 0


def test_a_pasta_that_prints_when_it_starts_is_not_trusted(repo, tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "pasta").write_text(
        '#!/bin/sh\necho "Couldn\'t configure user mappings" >&2\n'
        'while [ "$1" != "--" ]; do shift; done; shift\nexec "$@"\n'
    )
    (fake / "pasta").chmod(0o755)
    env = {"PATH": f"{fake}:{os.environ['PATH']}"}
    done = repo.quilt("run", "w", "--", "sh", "-c", "echo ran", env=env)
    if "`pasta`" not in done.err:  # the reason is not about pasta: not Linux, no unshare
        pytest.skip(f"pasta is not what decides here: {done.err.strip()}")
    assert done.code == 0 and done.out == "ran\n"
    assert "`pasta` " in done.err and "Couldn't configure user mappings" in done.err
    assert without_notice(done.err) == "" and done.err.count("Couldn't configure") == 1
