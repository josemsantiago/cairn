import json
import stat
import sys

import pytest
from cryptography.hazmat.primitives import serialization

from cairn.cli import main
from cairn.ledger import Ledger
from cairn.run import (
    REVIEW_SCHEMA, WRITER_SCHEMA, ClaudeCodeExecutor, Job, RunOptions, StubExecutor,
    parse_result, plan_task, run_task, tools_for,
)

TASK = "Fix the login bug, update docs, write a test"
PASS_CMD = f"{sys.executable} -c pass"

FAKE_CLAUDE = """#!{python}
import json, os, sys
prompt = sys.stdin.read()
schema = sys.argv[sys.argv.index("--json-schema") + 1]
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({{"argv": sys.argv[1:], "prompt": prompt}}) + "\\n")
if "verdict" in schema:
    out = {{"verdict": os.environ.get("FAKE_REVIEW", "pass"), "reason": "fake"}}
else:
    out = {{"status": "done", "summary": "did it", "files_changed": ["a.py"]}}
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False,
                  "structured_output": out, "session_id": "s-1", "total_cost_usd": 0.03,
                  "modelUsage": {{"m": {{"canonicalModel": "claude-sonnet-5"}}}},
                  "permission_denials": []}}))
"""


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    path = tmp_path / "claude"
    path.write_text(FAKE_CLAUDE.format(python=sys.executable))
    path.chmod(0o755)
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_LOG", str(log))
    repo = tmp_path / "repo"
    repo.mkdir()
    calls = lambda: [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return ClaudeCodeExecutor(str(path)), str(repo), calls


def _job(**kw):
    base = dict(run_id="r", subtask_id="s0", agent="implementer", model="claude-sonnet-5",
                effort="medium", prompt="-p --dangerously-skip-permissions", verbs=("read", "edit", "execute"),
                repo=".", budget_usd=1.0, schema=WRITER_SCHEMA, test_cmd="pytest -q")
    return Job(**{**base, **kw})


def test_argv_is_fail_closed_and_keeps_the_prompt_off_the_command_line():
    argv = ClaudeCodeExecutor().argv(_job())
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert argv[argv.index("--tools") + 1] == "Read,Grep,Glob,Edit,Write,Bash"
    assert argv[argv.index("--allowedTools") + 1] == "Edit,Write,Bash(pytest -q)"
    assert "--dangerously-skip-permissions" not in argv, "the prompt travels on stdin"


def test_unknown_verbs_grant_no_tools():
    assert tools_for(("create_branch", "deploy", "comment")) == ([], [])


def test_output_that_breaks_the_schema_is_rejected():
    bad = json.dumps({"subtype": "success", "structured_output": {"status": "merged"}})
    result = parse_result(0, bad, WRITER_SCHEMA)
    assert result.reason.startswith("output rejected"), result.reason


def test_planned_subtasks_route_to_their_specialists(tmp_path):
    plan = plan_task(TASK, str(tmp_path))
    agents = {s["id"]: s["agent"] for s in plan["subtasks"]}
    assert plan["waves"] == [["s0"], ["s1", "s2"]]
    assert agents == {"s0": "implementer", "s1": "docs-engineer", "s2": "test-engineer"}


def test_run_passes_when_tests_and_reviewer_agree(fake_claude):
    executor, repo, calls = fake_claude
    report = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    reviews = [c for c in calls() if "verdict" in c["argv"][c["argv"].index("--json-schema") + 1]]
    assert report["status"] == "passed", report["reason"]
    assert len(reviews) == len(report["subtasks"]), "one read-only review per subtask"
    assert all(c["argv"][c["argv"].index("--tools") + 1] == "Read,Grep,Glob" for c in reviews)


def test_without_a_test_command_the_gate_needs_a_person(tmp_path):
    report = run_task(TASK, StubExecutor(), str(tmp_path))
    assert report["status"] == "needs_review", report["status"]


def test_a_rejected_wave_stops_later_waves(fake_claude, monkeypatch):
    executor, repo, _ = fake_claude
    monkeypatch.setenv("FAKE_REVIEW", "reject")
    report = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    verdicts = [s["verdict"] for s in report["subtasks"]]
    assert verdicts == ["reject", "not started", "not started"]


def test_resume_replays_instead_of_relaunching(fake_claude):
    executor, repo, calls = fake_claude
    first = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    launched = len(calls())
    again = run_task(None, executor, repo, resume=first["run_id"])
    assert len(calls()) == launched, "no session relaunched on resume"
    assert again["status"] == first["status"]


def test_budget_and_stop_file_halt_the_run(fake_claude, tmp_path):
    executor, repo, calls = fake_claude
    broke = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD, budget_usd=0.01))
    (tmp_path / "repo" / ".cairn" / "STOP").touch()
    halted = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    assert broke["status"] == "stopped", broke["reason"]
    assert halted["reason"] == "STOP file present", halted["reason"]


def test_key_is_private_and_the_chain_verifies_across_runs(tmp_path):
    for _ in range(2):
        run_task(TASK, StubExecutor(), str(tmp_path), RunOptions(test_cmd=PASS_CMD))
    home = tmp_path / ".cairn"
    pub = serialization.load_pem_public_key((home / "signing.pub").read_bytes())
    assert stat.S_IMODE((home / "signing.key").stat().st_mode) == 0o600
    assert Ledger(str(home / "cairn.db")).verify_chain(pub)


def test_install_skill_does_not_overwrite(tmp_path, capsys):
    assert main(["install-skill", "--repo", str(tmp_path)]) == 0
    assert main(["install-skill", "--repo", str(tmp_path)]) == 1
    assert "exists" in capsys.readouterr().out


def test_plan_json_is_machine_readable(tmp_path, capsys):
    main(["plan", TASK, "--repo", str(tmp_path), "--json"])
    assert json.loads(capsys.readouterr().out)["waves"] == [["s0"], ["s1", "s2"]]
