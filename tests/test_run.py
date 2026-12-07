import json
import stat
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization

from cairn.cli import main
from cairn.run import home_for
from conftest import make_repo
from cairn.ledger import Ledger
from cairn.run import (
    REVIEW_SCHEMA, WRITER_SCHEMA, ClaudeCodeExecutor, Job, JobResult, RunOptions, StubExecutor,
    parse_result, plan_task, run_task, tools_for,
)

TASK = "Fix the login bug, update docs, write a test"
PASS_CMD = f"{sys.executable} -c pass"

FAKE_CLAUDE = """#!{python}
import json, os, re, sys
prompt = sys.stdin.read()
schema = sys.argv[sys.argv.index("--json-schema") + 1]
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({{"argv": sys.argv[1:], "prompt": prompt}}) + "\\n")
fails = int(os.environ.get("FAKE_FAIL_FIRST", "0"))
if fails:
    with open(os.environ["FAKE_LOG"]) as fh:
        if sum(1 for _ in fh) <= fails:
            print(json.dumps({{"type": "result", "subtype": "error_during_execution", "is_error": True,
                              "api_error_status": 529, "result": "Overloaded", "total_cost_usd": 0}}))
            sys.exit(1)
if "verdict" in schema:
    out = {{"verdict": os.environ.get("FAKE_REVIEW", "pass"), "reason": "fake"}}
elif '"index"' in schema:
    out = {{"summary": "checked", "items": [
        {{"index": int(i), "status": os.environ.get("FAKE_ACCEPT", "done"), "where": "a.py"}}
        for i in re.findall(r"^\\s*\\[(\\d+)\\]", prompt, re.M)]}}
else:
    out = {{"status": "done", "summary": "did it", "files_changed": ["a.py"]}}
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False,
                  "structured_output": out, "session_id": "s-1", "total_cost_usd": 0.03,
                  "modelUsage": {{"m": {{"canonicalModel": "claude-sonnet-5"}}}},
                  "permission_denials": []}}))
"""


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    import cairn.run.orchestrate as orchestrate
    monkeypatch.setattr(orchestrate, "_sleep", lambda seconds: None)


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    import cairn.run.claude_code as claude_code
    # The fake reads its script from FAKE_* variables; let them through the allowlist.
    monkeypatch.setattr(claude_code, "_ENV_PREFIXES", claude_code._ENV_PREFIXES + ("FAKE_",))
    path = tmp_path / "claude"
    path.write_text(FAKE_CLAUDE.format(python=sys.executable))
    path.chmod(0o755)
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_LOG", str(log))
    repo = make_repo(tmp_path / "repo")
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
    assert argv[argv.index("--allowedTools") + 1] == "Edit(/**),Write(/**),Bash(pytest -q)"
    assert "--dangerously-skip-permissions" not in argv, "the prompt travels on stdin"


def test_a_sandboxed_session_may_pass_arguments_to_the_test_command():
    from cairn.run.sandbox import Policy, session_settings
    job = _job(settings=session_settings(Policy(work="."), True))
    argv = ClaudeCodeExecutor().argv(job)
    assert argv[argv.index("--allowedTools") + 1].endswith("Bash(pytest -q),Bash(pytest -q *)")


def test_sessions_load_only_your_settings():
    argv = ClaudeCodeExecutor().argv(_job())
    assert argv[argv.index("--setting-sources") + 1] == "user"


def test_sessions_get_no_mcp_connectors():
    argv = ClaudeCodeExecutor().argv(_job())
    assert "--strict-mcp-config" in argv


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


def test_without_a_test_command_the_gate_needs_a_person(repo):
    report = run_task(TASK, StubExecutor(), str(repo))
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
    home_for(repo).stop.touch()
    halted = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    assert broke["status"] == "stopped", broke["reason"]
    assert halted["reason"] == "STOP file present", halted["reason"]


def test_key_is_private_and_the_chain_verifies_across_runs(repo):
    for _ in range(2):
        run_task(TASK, StubExecutor(), str(repo), RunOptions(test_cmd=PASS_CMD))
    home = home_for(str(repo)).data
    pub = serialization.load_pem_public_key((home / "signing.pub").read_bytes())
    assert stat.S_IMODE((home / "signing.key").stat().st_mode) == 0o600
    assert Ledger(str(home / "cairn.db")).verify_chain(pub)


def test_install_skill_does_not_overwrite(tmp_path, capsys):
    assert main(["install-skill", "--project", "--repo", str(tmp_path)]) == 0
    assert (tmp_path / ".claude" / "skills" / "cairn" / "reference.md").read_text().startswith("# Operating Cairn")
    assert main(["install-skill", "--project", "--repo", str(tmp_path)]) == 1
    assert "exists" in capsys.readouterr().out


def test_plan_json_is_machine_readable(tmp_path, capsys):
    main(["plan", TASK, "--repo", str(tmp_path), "--json"])
    assert json.loads(capsys.readouterr().out)["waves"] == [["s0"], ["s1", "s2"]]


def _git_repo(tmp_path):
    origin = tmp_path / "origin.git"
    return make_repo(tmp_path / "work", origin), origin


def _writing_stub(repo):
    def respond(job):
        if job.schema is not WRITER_SCHEMA:
            return StubExecutor().run(job)
        (Path(job.repo) / f"{job.subtask_id}.txt").write_text("change\n")
        return JobResult(True, output={"status": "done", "summary": "wrote", "files_changed": []})
    return StubExecutor(respond)


def test_a_passed_run_lands_as_a_draft_pr(tmp_path, monkeypatch):
    import subprocess
    repo, origin = _git_repo(tmp_path)
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f"#!{sys.executable}\nimport json, sys\nassert '--draft' in sys.argv\n"
                  f"open({str(tmp_path / 'gh.json')!r}, 'w').write(json.dumps(sys.argv))\n"
                  "print('https://github.com/acme/api/pull/7')\n")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}:{__import__('os').environ['PATH']}")
    report = run_task(TASK, _writing_stub(repo), str(repo), RunOptions(test_cmd=PASS_CMD, draft_pr=True))
    heads = subprocess.run(["git", "ls-remote", "--heads", str(origin)], capture_output=True, text=True).stdout
    assert report["pr"] == "https://github.com/acme/api/pull/7", report["pr_reason"]
    assert f"refs/heads/cairn/{report['run_id']}" in heads
    assert Ledger(home_for(str(repo)).db).get(f"{report['run_id']}:deliver").verdict_token == "DELIVER:draft_pr"
    gh_argv = json.loads((tmp_path / "gh.json").read_text())
    body = gh_argv[gh_argv.index("--body") + 1]
    assert "- [x] Fix the login bug" in body, body


def test_a_run_never_touches_your_checkout(tmp_path):
    import subprocess
    repo, _ = _git_repo(tmp_path)
    (repo / "app.py").write_text("x = 2\n")  # work in progress the run must not see or change
    report = run_task(TASK, _writing_stub(repo), str(repo), RunOptions(test_cmd=PASS_CMD))
    branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo,
                            capture_output=True, text=True).stdout.strip()
    assert (repo / "app.py").read_text() == "x = 2\n" and not (repo / "s0.txt").exists()
    assert branch != report["branch"], "your checkout stays on its own branch"
    assert "not part of this run" in report["note"]


def test_transient_launch_failures_are_retried(fake_claude, monkeypatch):
    executor, repo, calls = fake_claude
    monkeypatch.setenv("FAKE_FAIL_FIRST", "2")
    report = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    assert report["status"] == "passed", report["reason"]
    assert report["subtasks"][0]["launches"] == 3, "two overloaded launches, then success"


def test_a_persistent_outage_stops_and_resume_tries_again(fake_claude, monkeypatch):
    executor, repo, calls = fake_claude
    monkeypatch.setenv("FAKE_FAIL_FIRST", "3")
    stopped = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    monkeypatch.delenv("FAKE_FAIL_FIRST")
    resumed = run_task(None, executor, repo, resume=stopped["run_id"])
    assert stopped["status"] == "stopped" and "after 3 attempts" in stopped["reason"], stopped["reason"]
    assert resumed["status"] == "passed", resumed["reason"]


def test_a_rejected_subtask_gets_one_rework_with_the_reasons(repo):
    reviews = []

    def respond(job):
        if job.schema is REVIEW_SCHEMA:
            reviews.append(job)
            first = sum(1 for r in reviews if r.subtask_id == job.subtask_id.replace(".2", "")) == 1
            verdict = "reject" if job.subtask_id == "s0-review" and first else "pass"
            return JobResult(True, output={"verdict": verdict, "reason": "misses the null case"})
        return StubExecutor().run(job)

    executor = StubExecutor(respond)
    report = run_task(TASK, executor, str(repo), RunOptions(test_cmd=PASS_CMD))
    rework = [j for j in executor.calls if j.subtask_id == "s0" and "previously" in j.prompt or
              j.subtask_id == "s0" and "previous attempt" in j.prompt]
    assert report["status"] == "passed", report["reason"]
    assert rework and "misses the null case" in rework[0].prompt
    assert report["subtasks"][0]["decision"].endswith(":gate:s0.2:1")


def test_the_final_check_names_missing_requirements(fake_claude, monkeypatch):
    executor, repo, _ = fake_claude
    monkeypatch.setenv("FAKE_ACCEPT", "missing")
    report = run_task(TASK, executor, repo, RunOptions(test_cmd=PASS_CMD))
    assert report["status"] == "needs_review"
    assert "Fix the login bug" in report["reason"], report["reason"]


def test_every_requirement_maps_to_a_subtask():
    from cairn.planner import Planner, PlanError
    task = "Add rate limiting to the login endpoint, rename API_KEY to SERVICE_KEY, and update the changelog"
    plan = Planner().plan(task)
    covered = {i for s in plan.subtasks for i in s.covers}
    assert plan.checklist[1] == "Rename API_KEY to SERVICE_KEY"
    assert covered == set(range(len(plan.checklist)))
    with pytest.raises(PlanError, match="no subtask covers"):
        Planner(decomposer=lambda t, cats: []).plan(task)


def test_a_finished_run_cannot_be_resumed_but_says_where_its_work_is(repo):
    first = run_task(TASK, _writing_stub(repo), str(repo), RunOptions(test_cmd=PASS_CMD))
    with pytest.raises(Exception, match="already finished.*cairn/run-"):
        run_task(None, StubExecutor(), str(repo), resume=first["run_id"])


def test_a_failed_pull_request_says_the_branch_is_pushed(tmp_path, monkeypatch):
    repo, origin = _git_repo(tmp_path)
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f"#!{sys.executable}\nimport sys\nprint('no GitHub host', file=sys.stderr)\nsys.exit(1)\n")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}:{__import__('os').environ['PATH']}")
    report = run_task(TASK, _writing_stub(repo), str(repo), RunOptions(test_cmd=PASS_CMD, draft_pr=True))
    record = Ledger(home_for(str(repo)).db).get(f"{report['run_id']}:deliver")
    assert report["pushed"] and "branch is pushed" in report["pr_reason"], report["pr_reason"]
    assert record is not None and record.verdict_token == "DELIVER:not_opened"


def test_stop_refuses_when_nothing_is_running_and_clears_a_stale_stop(repo, capsys):
    home = home_for(str(repo))
    home.data.mkdir(parents=True, exist_ok=True)
    home.stop.touch()
    assert main(["stop", "--repo", str(repo)]) == 1
    assert not home.stop.exists(), "a stale STOP file would halt the next run"
    report = run_task(TASK, StubExecutor(), str(repo), RunOptions(test_cmd=PASS_CMD))
    assert report["status"] == "passed", report["reason"]


def test_size_estimate_recognises_code_like_words(repo):
    from cairn.run.sizing import _names
    (repo / "README.md").write_text("# app\n")
    assert _names("Document the SAVE10 code in the README") == ["SAVE10", "README"]
