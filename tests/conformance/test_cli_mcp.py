"""mcp: JSON-RPC over stdio, one message per line, with each tool called at least once."""

import json
import re
import subprocess

MERGED = r"Merged 'm' into main as [0-9a-f]{8}\."
TOOLS = [
    "quilt_status",
    "quilt_brief",
    "quilt_lock",
    "quilt_show",
    "quilt_add",
    "quilt_run",
    "quilt_merge",
    "quilt_survey",
]


def serve(repo, messages, raw=""):
    """Send the messages, close the input, and return the answers by id (None for no id)."""
    lines = "".join(json.dumps(m) + "\n" for m in messages) + raw
    done = subprocess.run(
        [repo.binary, "mcp"],
        cwd=repo.path,
        input=lines,
        capture_output=True,
        text=True,
        env=repo.env(),
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert all(a["jsonrpc"] == "2.0" for a in answers)
    return {a["id"]: a for a in answers}


def request(key, method, params=None):
    message = {"jsonrpc": "2.0", "id": key, "method": method}
    return {**message, "params": params} if params is not None else message


def call(repo, name, **arguments):
    """One tool call in a fresh session: the text it answered and whether it was an error."""
    answer = serve(repo, [request(1, "tools/call", {"name": name, "arguments": arguments})])[1]
    (item,) = answer["result"]["content"]
    assert item["type"] == "text"
    return item["text"], answer["result"]["isError"]


def test_initialize_names_the_server_and_agrees_a_protocol_version(repo):
    answer = serve(repo, [request(1, "initialize", {"protocolVersion": "2025-03-26"})])[1]
    result = answer["result"]
    assert result["protocolVersion"] == "2025-03-26"
    assert result["serverInfo"]["name"] == "quilt" and result["serverInfo"]["version"]
    assert "tools" in result["capabilities"]
    assert "quilt_brief" in result["instructions"]


def test_initialize_with_a_version_it_does_not_know_answers_with_one_it_does(repo):
    answer = serve(repo, [request(1, "initialize", {"protocolVersion": "1999-01-01"})])[1]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", answer["result"]["protocolVersion"])
    assert answer["result"]["protocolVersion"] != "1999-01-01"


def test_tools_list_gives_each_tool_a_name_a_description_and_an_object_schema(repo):
    answers = serve(repo, [request(1, "initialize", {}), request(2, "tools/list")])
    listed = answers[2]["result"]["tools"]
    assert [tool["name"] for tool in listed] == TOOLS
    for tool in listed:
        assert tool["description"] and tool["inputSchema"]["type"] == "object"
    schema = {tool["name"]: tool["inputSchema"] for tool in listed}
    assert set(schema["quilt_add"]["properties"]) == {"task", "path", "content"}
    assert set(schema["quilt_lock"]["properties"]) == {"task", "surface"}
    assert set(schema["quilt_show"]["required"]) == {"task", "path"}
    assert schema["quilt_status"]["properties"] == {} and schema["quilt_survey"]["required"] == []


def test_a_notification_gets_no_answer_and_ping_gets_an_empty_result(repo):
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    answers = serve(repo, [note, request(1, "ping")])
    assert list(answers) == [1] and answers[1]["result"] == {}


def test_an_unknown_method_is_a_json_rpc_error_that_names_what_is_answered(repo):
    answer = serve(repo, [request(1, "bogus")])[1]
    assert answer["error"]["code"] == -32601
    assert "bogus" in answer["error"]["message"] and "tools/list" in answer["error"]["message"]


def test_a_line_that_is_not_json_is_a_parse_error_and_the_server_carries_on(repo):
    answers = serve(repo, [], raw="not json\n" + json.dumps(request(7, "ping")) + "\n")
    assert (
        answers[None]["error"]["code"] == -32700
        and "one object per line" in (answers[None]["error"]["message"])
    )
    assert answers[7]["result"] == {}


def test_blank_lines_are_ignored_and_the_server_exits_zero_when_input_closes(repo):
    assert serve(repo, [], raw="\n\n") == {}


def test_an_unknown_tool_is_an_error_result_that_says_to_list_the_tools(repo):
    text, failed = call(repo, "nope")
    assert failed and "There is no tool named nope" in text and "tools/list" in text


def test_a_missing_argument_is_an_error_result_that_names_it(repo):
    text, failed = call(repo, "quilt_show")
    assert failed and "'task' is missing" in text and "call again" in text


def test_quilt_status_answers_what_the_status_command_prints(repo):
    repo.edit("b", "echo x >> notes.txt")
    text, failed = call(repo, "quilt_status")
    assert not failed
    assert re.search(r"b  1 edit, 1 file, idle \d+ s", text)
    assert re.match(r"main  [0-9a-f]{8}\n", text) and "notes.txt::<top>" in text


def test_quilt_brief_answers_what_the_brief_command_prints(repo):
    text, failed = call(repo, "quilt_brief")
    assert not failed and text == repo.quilt("brief").out.rstrip("\n")


def test_quilt_lock_assigns_a_function_to_a_branch_that_need_not_exist(repo):
    text, failed = call(repo, "quilt_lock", task="filler", surface="lib.py::gamma")
    assert not failed and text == "Assigned lib.py::gamma to 'filler'."
    assert "lib.py::gamma  not written yet, for filler" in repo.quilt("status").out
    again, failed = call(repo, "quilt_lock", task="other", surface="lib.py::gamma")
    assert failed and "assigned to 'filler'" in again


def test_quilt_add_commits_a_whole_file_to_a_branch_and_leaves_the_checkout_alone(repo):
    text, failed = call(repo, "quilt_add", task="m", path="new/file.py", content="x = 1\n")
    assert not failed and re.match(r"Committed to 'm' as [0-9a-f]{12}\.", text)
    assert repo.show("m", "new/file.py") == "x = 1"
    assert not (repo.path / "new").exists() and repo.git("status", "--porcelain") == ""
    assert repo.git("symbolic-ref", "HEAD") == "refs/heads/main"


def test_quilt_add_says_when_the_edit_touches_something_locked(repo):
    repo.quilt("lock", "lib.py")
    text, failed = call(repo, "quilt_add", task="m", path="lib.py", content="x = 1\n")
    assert not failed and "Committed to 'm'" in text
    assert "locked by Pat, so this branch cannot merge with that change" in text


def test_quilt_add_refuses_a_path_outside_the_repository(repo):
    text, failed = call(repo, "quilt_add", task="m", path="../x", content="x")
    assert failed and "not a path inside the repository" in text


def test_quilt_show_reads_a_file_as_the_branch_has_it(repo):
    call(repo, "quilt_add", task="m", path="notes.txt", content="changed\n")
    assert call(repo, "quilt_show", task="m", path="notes.txt") == ("changed\n", False)
    assert call(repo, "quilt_show", task="fresh", path="notes.txt") == ("one\n", False)
    text, failed = call(repo, "quilt_show", task="m", path="missing.txt")
    assert failed and "does not exist on branch 'm'" in text


def test_quilt_run_runs_a_command_on_the_branch_and_reports_its_output_and_status(repo):
    text, failed = call(
        repo, "quilt_run", task="r", command="echo hello; echo kept > k.txt; exit 3"
    )
    assert not failed and text == "hello\n[exit status 3]"
    assert repo.show("r", "k.txt") == "kept"
    ok, _ = call(repo, "quilt_run", task="r", command="cat k.txt")
    assert ok == "kept\n[exit status 0]"


def test_quilt_merge_merges_a_branch_and_a_refusal_is_an_error_result(repo):
    call(repo, "quilt_add", task="m", path="notes.txt", content="one\nmore\n")
    text, failed = call(repo, "quilt_merge", task="m")
    assert not failed and re.match(MERGED, text) and "No tests needed" in text
    assert repo.blob("main", "notes.txt") == "one\nmore\n"
    refused, failed = call(repo, "quilt_merge", task="ghost")
    assert failed and "There is no branch 'ghost'" in refused


def test_quilt_survey_reports_how_history_collides(repo):
    repo.write("lib.py", repo.blob("main", "lib.py") + "\n\ndef gamma(x):\n    return x\n")
    repo.commit("second")
    text, failed = call(repo, "quilt_survey", commits="50")
    assert not failed and re.match(r"2 commits, window of 8, 1 pairs", text)
    assert "shape of commits" in text


def test_quilt_add_keeps_the_mode_of_a_file_it_replaces(repo):
    repo.write("go.sh", "#!/bin/sh\necho ran\n", 0o755)
    repo.commit("add a script")
    text, failed = call(repo, "quilt_add", task="m", path="go.sh", content="#!/bin/sh\necho two\n")
    assert not failed, text
    assert repo.git("ls-tree", "m", "go.sh").startswith("100755")
    assert repo.show("m", "go.sh") == "#!/bin/sh\necho two"


def test_quilt_add_of_content_the_file_already_has_makes_no_commit(repo):
    text, failed = call(repo, "quilt_add", task="same", path="notes.txt", content="one\n")
    assert not failed and text.startswith("Committed to 'same'")
    assert repo.branches() == ["main"]  # nothing was recorded, so no branch was made


def test_edits_stack_on_a_branch_and_branches_do_not_see_each_other(repo):
    call(repo, "quilt_add", task="a", path="notes.txt", content="two\n")
    call(repo, "quilt_add", task="a", path="new/b.txt", content="b\n")
    call(repo, "quilt_add", task="b", path="notes.txt", content="other\n")
    assert repo.git("rev-list", "--count", "main..a") == "2"
    assert call(repo, "quilt_show", task="a", path="new/b.txt") == ("b\n", False)
    assert call(repo, "quilt_show", task="b", path="notes.txt") == ("other\n", False)
    text, failed = call(repo, "quilt_show", task="b", path="new/b.txt")
    assert failed and "does not exist on branch 'b'" in text


def test_quilt_errors_say_what_to_do_next(repo):
    text, failed = call(repo, "quilt_show", task="one", path="missing.txt")
    assert failed and "List its files with" in text
    text, failed = call(repo, "quilt_add", task="one")
    assert failed and "is missing. Send it and call again." in text
