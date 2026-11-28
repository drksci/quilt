"""A part that never merged is reported as its own figure, and the run is not resolved."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_real  # noqa: E402
import bench_real_pages  # noqa: E402
import bench_table  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def repo_with_branches(tmp_path):
    """main, a branch that merged, and a branch that did not."""
    here = tmp_path / "r"
    here.mkdir()
    git(here, "init", "-q", "-b", "main")
    (here / "a.txt").write_text("a\n")
    git(here, "add", "-A")
    git(here, "commit", "-qm", "start")
    for name in ("merged", "lost"):
        git(here, "checkout", "-q", "-b", name, "main")
        (here / f"{name}.txt").write_text(f"{name}\n")
        git(here, "add", "-A")
        git(here, "commit", "-qm", name)
    git(here, "checkout", "-q", "main")
    git(here, "merge", "-q", "--no-ff", "-m", "merge", "merged")
    return here


def test_a_part_whose_branch_the_main_line_does_not_hold_is_left_out(tmp_path):
    here = repo_with_branches(tmp_path)
    arm = SimpleNamespace(steps=[])
    # a branch that merged, one that did not, one that is gone, and an empty name for no plan
    assert bench_real.left_out(arm, str(here), ["merged", "lost", "deleted", ""]) == ["lost"]


def test_a_part_the_plan_log_names_as_unmerged_is_left_out_even_when_its_branch_is_gone(tmp_path):
    here = repo_with_branches(tmp_path)
    steps = [
        {"phase": "unmerged", "who": "part-3", "ok": False},
        {"phase": "unmerged", "who": "part-3", "ok": False},
        {"phase": "merge", "who": "part-1", "ok": True},
    ]
    assert bench_real.left_out(SimpleNamespace(steps=steps), str(here), ["merged"]) == ["part-3"]


def arm_result(**more):
    base = {
        "steps": [
            {"phase": "orchestrate", "seconds": 1.0, "ok": True},
            {"phase": "fill", "seconds": 2.0, "ok": True},
            {"phase": "merge", "seconds": 1.0, "ok": True},
        ],
        "wall_seconds": 4.0,
        "main_passes": True,
    }
    return base | more


def test_the_table_counts_a_run_with_an_unmerged_part_as_not_resolved_though_main_passes():
    lost = bench_table.measure(arm_result(parts_unmerged=1, resolved=False), 4)
    assert lost["resolved"] == 0 and lost["unmerged"] == 1 and lost["score"] == 0
    whole = bench_table.measure(arm_result(parts_unmerged=0, resolved=True), 4)
    assert whole["resolved"] == 1 and whole["unmerged"] == 0 and whole["score"] > 0


def test_results_written_before_the_figure_existed_still_read_as_they_did():
    old = bench_table.measure(arm_result(), 4)
    assert old["resolved"] == 1 and old["unmerged"] == 0
    failed = bench_table.measure(arm_result(main_passes=False), 4)
    assert failed["resolved"] == 0


def test_the_pages_file_carries_the_unmerged_parts_and_a_resolved_verdict():
    final = {"phase": "final check", "ok": True, "said": "5 passed", "output": '{"passed": 5}'}
    arm = arm_result(parts_unmerged=1, unmerged=["part-2"], resolved=False)
    arm["steps"].append(final)
    seen = bench_real_pages.judged(arm)
    assert seen["ok"] is False and seen["unmerged"] == ["part-2"] and seen["passed"] == 5
    older = arm_result()
    older["steps"].append(final)
    assert bench_real_pages.judged(older)["ok"] is True


def test_the_leaderboard_markdown_has_a_column_for_unmerged_parts():
    board = {
        "about": {"agents": 4, "pairs": 6},
        "tasks": [],
        "rows": [
            {
                "system": "quilt",
                "agent": None,
                "short": None,
                "method": "default",
                "resolved": 0,
                "tasks": 1,
                "unmerged": 1,
                "interference": 0.0,
                "slowdown": 1.0,
                "disk": 1.0,
                "dollars": None,
                "score": 0,
            }
        ],
    }
    lines = bench_table.markdown(board).splitlines()
    head = [c.strip() for c in lines[-3].strip("|").split("|")]
    row = [c.strip() for c in lines[-1].strip("|").split("|")]
    assert "Unmerged parts ↓" in head
    assert row[head.index("Unmerged parts ↓")] == "1" and row[head.index("Resolved ↑")] == "0/1"


def test_the_pages_that_are_already_published_still_read():
    for name in ("results-real.json", "results-live.json", "results.json"):
        run = json.loads((ROOT / "docs" / "pages" / name).read_text())
        for scenario in run["scenarios"]:
            for arm in ("quilt", "worktree"):
                if "withheld" in scenario:
                    assert bench_table.measure(scenario[arm], len(scenario["agents"]))


def test_the_wordpress_databases_a_killed_run_left_are_dropped_between_arms(tmp_path, monkeypatch):
    import bench_tasks

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "mysql").write_text(
        '#!/bin/sh\necho "$@" >> "$LOG"\n'
        'case "$*" in *"SHOW DATABASES"*) printf "wp_one\\nwp_two\\n";; esac\n'
    )
    (bin_dir / "mysql").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("LOG", str(tmp_path / "log"))
    wordpress = bench_tasks.TASKS["wp-secrets-hardening"]
    assert bench_real.drop_test_databases(wordpress) == ["wp_one", "wp_two"]
    said = (tmp_path / "log").read_text()
    assert "DROP DATABASE IF EXISTS `wp_one`" in said and "DROP DATABASE IF EXISTS `wp_two`" in said
    assert "wordpress_test" not in said  # the tests' own database is not named
    # a task that does not use the runner touches no database
    (tmp_path / "log").unlink()
    assert bench_real.drop_test_databases(bench_tasks.TASKS["httpx-proxy"]) == []
    assert not (tmp_path / "log").exists()
