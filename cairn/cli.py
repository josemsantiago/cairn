"""`cairn` command line. Small on purpose — it wires existing pieces, no logic."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .app import default_stack
from .explain import explain
from .ledger import Ledger


def _demo_cve(args: argparse.Namespace) -> int:
    from .integrations import JiraIssue, StubGitHub, StubJira
    from .triggers import CVEAdvisory, CVEHandler

    stack = default_stack(":memory:")
    gh = StubGitHub(security_mode=True)
    jira = StubJira(issues={"SEC-1": JiraIssue(key="SEC-1", summary="cves", status="open")})
    handler = CVEHandler(github=gh, jira=jira, ledger=stack.ledger,
                         provenance=stack.provenance, router=stack.router)
    adv = CVEAdvisory(
        advisory_id="GHSA-demo", repo="acme/api", base_sha="abc123",
        package="leftpad", fixed_version="1.3.1", severity="critical",
        summary="Upgrade leftpad; the vulnerable range is < 1.3.1.",
        tracking_jira="SEC-1")
    result = handler.handle(adv)

    print(f"action: {result.action}")
    print(f"branch: {result.branch}   draft PR: #{result.pr_number}")
    print(f"review required: {result.review_required}")
    print("\n--- explanation ---")
    print(result.explanation)
    print("\n--- ledger ---")
    print(f"decisions recorded: {len(stack.ledger)}")
    print(f"chain verifies: {stack.ledger.verify_chain()}")
    return 0


def _verify_ledger(args: argparse.Namespace) -> int:
    from cryptography.hazmat.primitives import serialization

    led = Ledger(args.db)
    pub_path = Path(args.db).parent / "signing.pub"
    pub = serialization.load_pem_public_key(pub_path.read_bytes()) if pub_path.exists() else None
    try:
        led.verify_chain(pub)
    except Exception as e:
        print(f"TAMPER: {e}")
        return 1
    signed = "signatures checked" if pub else "no public key, hashes only"
    print(f"ok: {len(led)} decisions, chain intact ({signed})")
    return 0


def _explain(args: argparse.Namespace) -> int:
    led = Ledger(args.db)
    rec = led.get(args.decision_id)
    if rec is None:
        print(f"no such decision: {args.decision_id}")
        return 1
    print(explain(rec))
    return 0


def _print(report: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, indent=2))
        return
    print(f"{report['run_id']}  {report.get('status', 'planned')}  {report.get('reason', '')}".rstrip())
    for i, wave in enumerate(report["waves"], 1):
        print(f"wave {i}")
        for row in (r for r in report["subtasks"] if r["id"] in wave):
            verdict = row.get("verdict", f"margin {row.get('margin')}")
            print(f"  {row['id']}  {row['agent']} ({row['model']})  {verdict}")
    if "cost_usd" in report:
        print(f"cost ${report['cost_usd']:.2f}   ledger {report['ledger']}")
    if report.get("pr") or report.get("pr_reason"):
        print(f"draft PR {report.get('pr') or 'not opened: ' + report['pr_reason']}")


def _plan(args: argparse.Namespace) -> int:
    from .run import plan_task

    _print(plan_task(args.task, args.repo, args.band), args.json)
    return 0


def _run(args: argparse.Namespace) -> int:
    from .run import ClaudeCodeExecutor, RunOptions, StubExecutor, run_task

    if not args.task and not args.resume:
        print("give a task, or --resume RUN_ID")
        return 1
    if not args.test_cmd and not args.resume:
        print("no --test-cmd: the gate has one kind of checker, so results will need a person",
              file=sys.stderr)
    executor = StubExecutor() if args.executor == "stub" else ClaudeCodeExecutor(args.claude_bin)
    opts = RunOptions(test_cmd=args.test_cmd, budget_usd=args.budget_usd, jobs=args.jobs,
                      band=args.band, timeout=args.job_timeout, draft_pr=args.draft_pr)
    report = run_task(args.task, executor, args.repo, opts, resume=args.resume)
    _print(report, args.json)
    return 0 if report["status"] == "passed" else 2


def _show(args: argparse.Namespace) -> int:
    led = Ledger(str(Path(args.repo) / ".cairn" / "cairn.db"))
    recs = led.query()
    run_id = args.run_id or (recs[-1].run_id if recs else None)
    rows = [r for r in recs if r.run_id == run_id]
    if not rows:
        print("no decisions recorded")
        return 1
    if args.json:
        print(json.dumps([r.model_dump(mode="json") for r in rows], indent=2))
        return 0
    for r in rows:
        chosen = r.chosen.option if r.chosen else (r.outcome.status or "")
        print(f"{r.decision_id}  {r.verdict_token}  {chosen}")
    return 0


SKILL = """---
name: cairn
description: Run a multi-step engineering task through Cairn, which plans it, routes each subtask to a specialist agent, checks the result with tests and a reviewer, and records every decision. Use when the user asks to run work through Cairn.
allowed-tools: Bash(cairn *)
---

Cairn decides what runs. Your part is to start it, show the user the plan, and report what happened.

1. Find the repository's test command first. Without `--test-cmd`, every result needs a person.
2. Show the plan: `cairn plan "<task>" --json`. List each wave with its subtasks, agents, and models, then ask the user whether to go ahead.
3. Run it: `cairn run "<task>" --test-cmd "<test command>" --draft-pr --json`. It needs a clean working tree. Run it in the background when the task is large.
4. Report each subtask's verdict, cost, and decision ids, the run status, and the draft PR link. If the run stopped, say why and show `cairn show <run-id>`.
5. Answer why-questions with `cairn explain <decision-id>`. Continue a stopped run with `cairn run --resume <run-id>`.

Do not edit files while a run is going. Never merge the draft or mark it ready for review unless the user asks.
"""


def _install_skill(args: argparse.Namespace) -> int:
    base = Path.home() if args.user else Path(args.repo)
    target = base / ".claude" / "skills" / "cairn" / "SKILL.md"
    if target.exists() and not args.force:
        print(f"{target} exists; pass --force to replace it")
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(SKILL)
    print(f"wrote {target}. In Claude Code, type /cairn followed by the task.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cairn", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    demo = sub.add_parser("demo", help="run a self-contained flow")
    demo.add_argument("which", choices=["cve"])
    demo.set_defaults(fn=_demo_cve)

    ver = sub.add_parser("verify-ledger", help="verify a ledger's hash chain")
    ver.add_argument("db", nargs="?", default=".cairn/cairn.db")
    ver.set_defaults(fn=_verify_ledger)

    ex = sub.add_parser("explain", help="explain one decision")
    ex.add_argument("db", nargs="?", default=".cairn/cairn.db")
    ex.add_argument("decision_id")
    ex.set_defaults(fn=_explain)

    pl = sub.add_parser("plan", help="plan and route a task; launches nothing")
    pl.add_argument("task")
    pl.add_argument("--repo", default=".")
    pl.add_argument("--band", choices=["trivial", "small", "moderate", "large"])
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(fn=_plan)

    rn = sub.add_parser("run", help="plan, route, launch agents, check, and record")
    rn.add_argument("task", nargs="?")
    rn.add_argument("--resume", metavar="RUN_ID")
    rn.add_argument("--repo", default=".")
    rn.add_argument("--test-cmd")
    rn.add_argument("--budget-usd", type=float, default=5.0)
    rn.add_argument("--jobs", type=int, default=2, help="read-only subtasks run side by side")
    rn.add_argument("--band", choices=["trivial", "small", "moderate", "large"])
    rn.add_argument("--executor", choices=["claude", "stub"], default="claude")
    rn.add_argument("--claude-bin", default="claude")
    rn.add_argument("--job-timeout", type=int, default=1800)
    rn.add_argument("--draft-pr", action="store_true",
                    help="when every wave passes, commit to a new branch and open a draft PR")
    rn.add_argument("--json", action="store_true")
    rn.set_defaults(fn=_run)

    sh = sub.add_parser("show", help="list a run's decisions (latest run by default)")
    sh.add_argument("run_id", nargs="?")
    sh.add_argument("--repo", default=".")
    sh.add_argument("--json", action="store_true")
    sh.set_defaults(fn=_show)

    sk = sub.add_parser("install-skill", help="add /cairn to Claude Code")
    sk.add_argument("--user", action="store_true", help="install for all projects")
    sk.add_argument("--repo", default=".")
    sk.add_argument("--force", action="store_true")
    sk.set_defaults(fn=_install_skill)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
