# Ports

Two agents run the test suite at the same moment, and the suite starts a server on port 8765. With a worktree each, the second run cannot listen. With quilt, each run has a `localhost` of its own.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/ports-dark.svg"><img alt="With a worktree each, two agents share one port and the second run waits or fails. With quilt each command has a localhost of its own." src="img/ports-light.svg" width="100%"></picture>

## The scene

Many test suites start something real: a web server on a fixed port, a database file, a cache. That is fine for one developer. It is not fine for four agents who each run the tests whenever they change something, on the same machine, at the same time.

A worktree each separates the files. It does not separate the network: every worktree's `127.0.0.1` is the same one. Neither does a view on its own, because a view holds files, not sockets.

In this run the suite writes a relative `test.db`, writes an absolute `/tmp/…shared.db`, then listens on port 8765.

## With a worktree each

```console
# two agents at once, each in its own worktree: python3 tests/test_server.py
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
cannot listen on port 8765: [Errno 98] Address already in use
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
cannot listen on port 8765: [Errno 98] Address already in use
```

## With quilt

Each test command runs inside a network namespace of its own, where `127.0.0.1` belongs to that command alone:

```console
# two agents at once, each in its own view: git quilt run … -- git quilt alone -- python3 tests/test_server.py
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
listening on port 8765
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
listening on port 8765
```

Both servers listen on 8765, and neither can see the other.

## What it shows, and what it does not

- The port clash is gone. Every command in a view now gets a private `localhost` that keeps the outside network, and `git quilt alone` gives one with no outside network at all. Every check quilt runs is run that way.
- The file outside the repository is still shared, in both runs: `/tmp/…shared.db` shows 2 rows. A view separates the repository, not the whole disk. Read such paths from an environment variable in the tests, and give each agent its own.
- Private ports need Linux and `pasta`, from the passt package. Elsewhere quilt runs the command with the machine's ports and says once that they are shared.
- Tested by the conformance tests; not yet timed on WordPress or seen in a run with real agents.

The mechanism is in [Workspace: ports](layers/workspace.md#ports). Source: [Scenario 14](scenarios.md#14-agents-test-runs-need-the-same-port-or-the-same-database-file).
