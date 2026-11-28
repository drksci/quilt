"""quilt as tools for an agent, over the Model Context Protocol on stdio.

A harness starts `git quilt mcp` and calls the tools below. Each answer is
the same text a person sees from the matching command. The server keeps no
state of its own: everything is read from, and written to, the repository's
refs.

Messages are JSON-RPC 2.0, one per line.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable

from . import __version__, locks, task, view
from . import merge as merges
from . import status as statuses
from .git import GitError
from .survey import survey

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")


def _text(properties: dict[str, str], required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": {k: {"type": "string", "description": v} for k, v in properties.items()},
        "required": list(properties) if required is None else required,
    }


TASK = "The branch to work on, made if new: letters, digits, dots, dashes, underscores."
PATH = "Path from the repository root."
TOOLS = [
    {
        "name": "quilt_status",
        "description": "Show every branch in flight, what each changes, the locks and patches, and "
        "where two branches overlap. Call this before starting work and before finishing.",
        "inputSchema": _text({}),
    },
    {
        "name": "quilt_brief",
        "description": "How to work in this repository with quilt, fitted to the rule files, "
        "tools, pipelines and check commands found in it. Read this first.",
        "inputSchema": _text({}),
    },
    {
        "name": "quilt_lock",
        "description": "Assign a function (path::Name) to a branch before writing it, so other "
        "branches build against it and leave it alone. The function need not exist yet.",
        "inputSchema": _text({"task": TASK, "surface": "A function as path::Name, or a path."}),
    },
    {
        "name": "quilt_show",
        "description": "Read a file as a branch has it.",
        "inputSchema": _text({"task": TASK, "path": PATH}),
    },
    {
        "name": "quilt_add",
        "description": "Add a file's whole new content to a branch. The edit becomes a commit on "
        "the branch. The answer says if it touches something locked or changed elsewhere.",
        "inputSchema": _text({"task": TASK, "path": PATH, "content": "The file's full content."}),
    },
    {
        "name": "quilt_run",
        "description": "Run a shell command (tests, a build) against a branch's files, with the "
        "repository's installed dependencies. Returns the output and the exit status.",
        "inputSchema": _text({"task": TASK, "command": "The command line, run by sh."}),
    },
    {
        "name": "quilt_merge",
        "description": "Merge a finished branch. It is merged onto the current "
        "head, the repository's check is run on the result if a signature changed, and only then "
        "does the branch move. "
        "A refusal says exactly what to do.",
        "inputSchema": _text({"task": TASK}),
    },
    {
        "name": "quilt_survey",
        "description": "Measure how this repository's history collides by file, by unit and by "
        "kind of file.",
        "inputSchema": _text({"commits": "Commits to read, default 200."}, required=[]),
    },
]


def call(repo: str, name: str, args: dict) -> str:
    from .cli import render  # here, because cli imports this module

    if name == "quilt_status":
        return statuses.render(statuses.with_ports(statuses.status(repo)))
    if name == "quilt_brief":
        return statuses.brief(statuses.first_look(repo))
    if name == "quilt_lock":
        task.ref(args["task"])
        locks.take(repo, args["task"], [args["surface"]])
        return f"Assigned {args['surface']} to '{args['task']}'."
    if name == "quilt_show":
        return task.read(repo, args["task"], args["path"]).decode("utf-8", "replace")
    if name == "quilt_add":
        commit = task.write(repo, args["task"], args["path"], args["content"].encode())
        said = [f"Committed to '{args['task']}' as {commit[:12]}."]
        return "\n".join(said + statuses.concerns(repo, args["task"]))
    if name == "quilt_run":
        code, output = view.run_captured(repo, args["task"], ["sh", "-c", args["command"]])
        said = [f"{output.rstrip()}\n[exit status {code}]".lstrip()]
        return "\n".join(said + statuses.concerns(repo, args["task"]))
    if name == "quilt_merge":
        return merges.merge(repo, args["task"])
    if name == "quilt_survey":
        return render(survey(repo, "HEAD", int(args.get("commits") or 200)))
    raise GitError(f"There is no tool named {name}. List the tools with tools/list.")


def serve(repo: str, lines=None, send: Callable[[str], None] | None = None) -> int:
    """Answer requests until the input closes."""
    lines = sys.stdin if lines is None else lines
    send = send or (lambda text: print(text, flush=True))
    for line in lines:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            send(
                json.dumps(_error(None, -32700, "That line is not JSON. Send one object per line."))
            )
            continue
        answer = _answer(repo, message)
        if answer is not None:
            send(json.dumps(answer))
    return 0


def _answer(repo: str, message: dict) -> dict | None:
    key, method, params = message.get("id"), message.get("method"), message.get("params") or {}
    if key is None:  # a notification, which takes no answer
        return None
    if method == "initialize":
        asked = params.get("protocolVersion")
        return _result(
            key,
            {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "quilt", "version": __version__},
                "instructions": "Several agents share this repository, each on its own branch. "
                "Call quilt_brief first. Change files with quilt_add, run commands with "
                "quilt_run, see what other branches touch with quilt_status, and finish with "
                "quilt_merge.",
            },
        )
    if method == "ping":
        return _result(key, {})
    if method == "tools/list":
        return _result(key, {"tools": TOOLS})
    if method == "tools/call":
        try:
            text, failed = call(repo, params.get("name", ""), params.get("arguments") or {}), False
        except GitError as error:
            text, failed = str(error), True
        except KeyError as error:
            text, failed = f"The argument {error} is missing. Send it and call again.", True
        return _result(key, {"content": [{"type": "text", "text": text}], "isError": failed})
    return _error(
        key, -32601, f"quilt does not answer {method}. It answers tools/list and tools/call."
    )


def _result(key, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": key, "result": result}


def _error(key, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": key, "error": {"code": code, "message": message}}
