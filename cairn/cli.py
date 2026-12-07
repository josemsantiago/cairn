"""`cairn` command line. Small on purpose — it wires existing pieces, no logic."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
from pathlib import Path

from .app import default_stack
from .errors import CairnError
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


def _db(args: argparse.Namespace) -> str:
    """The ledger to read: --db if given, else this repository's state."""
    from .run.state import home_for

    return args.db or home_for(args.repo).db


def _verify_ledger(args: argparse.Namespace) -> int:
    from cryptography.hazmat.primitives import serialization

    from .run.state import fingerprint

    db = _db(args)
    led = Ledger(db)
    pub_path = Path(args.pubkey) if args.pubkey else Path(db).parent / "signing.pub"
    raw = pub_path.read_bytes() if pub_path.exists() else None
    pub = serialization.load_pem_public_key(raw) if raw else None
    try:
        led.verify_chain(pub)
    except Exception as e:
        print(f"TAMPER: {e}")
        return 1
    signed = (f"signatures checked with key {fingerprint(raw)}; compare it with a copy kept "
              f"elsewhere, or pass --pubkey" if raw else "no public key, hashes only")
    print(f"ok: {len(led)} decisions, chain intact ({signed})")
    return 0


def _explain(args: argparse.Namespace) -> int:
    led = Ledger(_db(args))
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
    if report.get("commands") and any(report["commands"].get(k) for k in ("tests", "checks", "setup")):
        c = report["commands"]
        print(f"commands from {c['from']}: tests {c['tests'] or '-'}; checks {', '.join(c['checks']) or '-'}; "
              f"setup {c['setup'] or '-'}")
    if report.get("checklist"):
        print("checklist")
        for item in report["checklist"]:
            mark = item.get("status") or "covered by " + ", ".join(item.get("covered_by", []))
            where = f" ({item['where']})" if item.get("where") else ""
            print(f"  [{item['index']}] {item['item']}  {mark}{where}")
    for i, wave in enumerate(report["waves"], 1):
        print(f"wave {i}")
        for row in (r for r in report["subtasks"] if r["id"] in wave):
            verdict = row.get("verdict") or f"margin {row.get('margin')}, {row.get('band', 'small')} ({row.get('band_source', '')})"
            if row.get("reworked"):
                verdict += " after one rework"
            if row.get("accepted_by"):
                verdict += f", accepted by {row['accepted_by']}"
            print(f"  {row['id']}  {row['agent']} ({row['model']})  {verdict}")
    if "cost_usd" in report:
        print(f"cost ${report['cost_usd']:.2f}   ledger {report['ledger']}")
    if report.get("pr") or report.get("pr_reason"):
        print(f"draft PR {report.get('pr') or 'not opened: ' + report['pr_reason']}")
        if report.get("pr_reason") and report.get("branch"):
            print(f"branch {report['branch']}{' (pushed)' if report.get('pushed') else ''}")
    elif report.get("status") == "passed" and report.get("branch"):
        print(f"branch {report['branch']} (compare with: git diff {report.get('base') or 'HEAD'}...{report['branch']})")
    if report.get("worktree"):
        print(f"work in progress {report['worktree']}")
    for target, result in (report.get("notified") or {}).items():
        print(f"{target} {result}")
    if report.get("note"):
        print(report["note"])


def _config(repo: str) -> dict:
    """Settings from cairn.toml at the repository root. Flags on the command line win.

    Only behavior lives here (commands, budgets, where to notify); tokens and
    webhook URLs come from the environment, never from a file in the repository.
    Turning the sandbox off or opening the network is not accepted from the file.
    """
    import tomllib

    path = Path(repo) / "cairn.toml"
    if not path.is_file():
        return {}
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    flat = dict(data.get("run", {}))
    flat.update({f"notify_{k}": v for k, v in data.get("notify", {}).items()})
    return flat


def _pick(args: argparse.Namespace, cfg: dict, name: str, default=None):
    value = getattr(args, name, None)
    if value not in (None, [], False):
        return value
    return cfg.get(name, default)


def _plan(args: argparse.Namespace) -> int:
    from .run import plan_task

    report = plan_task(args.task, args.repo, args.band)
    cfg = _config(args.repo)
    # What a run would execute, including anything cairn.toml sets, shown before you approve it.
    report["commands"] = {"tests": cfg.get("test_cmd"), "checks": list(cfg.get("checks", [])),
                          "setup": cfg.get("setup"), "from": "cairn.toml" if cfg else "flags only"}
    _print(report, args.json)
    return 0


def _run(args: argparse.Namespace) -> int:
    from .run import ClaudeCodeExecutor, RunOptions, StubExecutor, Targets, notify, run_task

    if not args.task and not args.resume:
        print("give a task, or --resume RUN_ID")
        return 1
    cfg = _config(args.repo)
    test_cmd = _pick(args, cfg, "test_cmd")
    if not test_cmd and not args.resume:
        print("no --test-cmd: the gate has one kind of checker, so results will need a person",
              file=sys.stderr)
    dev = getattr(args, "executor", "claude")
    executor = StubExecutor() if dev == "stub" else ClaudeCodeExecutor(getattr(args, "claude_bin", "claude"))
    opts = RunOptions(
        test_cmd=test_cmd, budget_usd=float(_pick(args, cfg, "budget_usd", 5.0)),
        jobs=int(_pick(args, cfg, "jobs", 2)), band=_pick(args, cfg, "band"),
        timeout=int(_pick(args, cfg, "job_timeout", cfg.get("timeout", 1800))),
        draft_pr=bool(_pick(args, cfg, "draft_pr", False)),
        checks=list(_pick(args, cfg, "check", cfg.get("checks", []))),
        setup=_pick(args, cfg, "setup"), test_timeout=int(_pick(args, cfg, "test_timeout", 1800)),
        pass_env=list(args.pass_env or []),  # flags only: a variable is a credential until shown otherwise
        # A repository's file may not weaken containment: only your own flags can.
        sandbox=not args.no_sandbox, test_network=bool(args.test_network),
        # A container is at least as strict as the OS sandbox, so the file may choose it.
        sandbox_kind=args.sandbox or (cfg.get("sandbox") if cfg.get("sandbox") in ("auto", "container") else "auto"),
        image=_pick(args, cfg, "image"),
        network_domains=list(cfg.get("network_domains", [])))
    progress = None if args.quiet else (lambda line: print(line, file=sys.stderr, flush=True))
    # A SIGTERM (a closed terminal, a job scheduler) ends like Ctrl-C: sessions are
    # stopped, nothing half-done is recorded, and the run can be resumed.
    def _term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)
    try:
        report = run_task(args.task, executor, args.repo, opts, resume=args.resume,
                          on_event=progress, accept=tuple(args.accept or ()),
                          budget_usd=args.budget_usd if args.resume else None)
    except KeyboardInterrupt:
        print("\ninterrupted; sessions were stopped. Continue with cairn run --resume <run-id>",
              file=sys.stderr)
        return 130
    targets = Targets(
        jira=args.jira, slack=bool(_pick(args, cfg, "slack", cfg.get("notify_slack", False))),
        slack_channel=_pick(args, cfg, "slack_channel", cfg.get("notify_slack_channel")),
        confluence_space=_pick(args, cfg, "confluence", cfg.get("notify_confluence_space")),
        confluence_parent=cfg.get("notify_confluence_parent"))
    if targets.any() and report["status"] != "stopped":
        report["notified"] = notify(report, args.repo, targets)
    _print(report, args.json)
    return 0 if report["status"] == "passed" else 2


def _stop(args: argparse.Namespace) -> int:
    from .run.state import open_home

    home, _ = open_home(args.repo)
    logs = sorted(home.runs.glob("*.log"), key=lambda f: f.stat().st_mtime) if home.runs.is_dir() else []
    last = logs[-1].read_text().rstrip().splitlines()[-1:] if logs else []
    # The run's last line is "<time> <run-id> <status>...": only that line ends a run.
    ended = bool(last) and re.search(rf"^\S+ {re.escape(logs[-1].stem)} (passed|needs_review|stopped|failed)\b", last[0])
    if not last or ended:
        home.stop.unlink(missing_ok=True)  # a stale STOP would halt the next run
        print("no run is going; nothing to stop")
        return 1
    home.stop.touch()
    print(f"Cairn will end the current session and stop {logs[-1].stem}. "
          f"Continue with cairn run --resume {logs[-1].stem}.")
    return 0


def _log(args: argparse.Namespace) -> int:
    from .run.state import home_for

    runs = home_for(args.repo).runs
    logs = sorted(runs.glob("*.log"), key=lambda f: f.stat().st_mtime) if runs.is_dir() else []
    path = runs / f"{args.run_id}.log" if args.run_id else (logs[-1] if logs else None)
    if not path or not path.is_file():
        print("no run log yet")
        return 1
    print(path.read_text().rstrip())
    return 0


def _doctor(args: argparse.Namespace) -> int:
    from .doctor import FAILED, checks, render

    rows = checks(args.repo, args.aws_profile)
    print(render(rows))
    required = {"claude", "git", "repository", "sandbox"}
    return 1 if any(name in required and state == FAILED for name, state, _ in rows) else 0


def _discover(args: argparse.Namespace) -> int:
    from .discover import discover_repos

    report: dict = {"repos": [r.__dict__ for r in discover_repos(args.root)]}
    if args.aws:
        try:
            try:
                from .discover.cloud import AwsReadOnly
                import boto3  # noqa: F401
                report["aws"] = AwsReadOnly(profile=args.aws_profile,
                                            region=args.aws_region or "us-east-1").inventory()
            except ImportError:
                from .discover.cloud import AwsCli
                report["aws"] = AwsCli(profile=args.aws_profile, region=args.aws_region).inventory()
        except Exception as exc:  # expired SSO, no credentials, no CLI: one line, not a traceback
            last = str(exc).strip().splitlines()[-1:] or [str(exc)]
            raise CairnError(f"aws: {last[0][:200]} (try `aws sso login`, then `cairn doctor`)") from exc
    print(json.dumps(report, indent=2, default=str))
    return 0


def _show(args: argparse.Namespace) -> int:
    led = Ledger(_db(args))
    recs = led.query()
    run_id = args.run_id or (recs[-1].run_id if recs else None)
    rows = [r for r in recs if r.run_id == run_id]
    if not rows:
        print("[]" if args.json else (f"no run {args.run_id}" if args.run_id else "no runs yet"))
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
description: Run, watch, stop, resume, or explain multi-step engineering work through Cairn, which plans it, routes each subtask to a specialist agent, checks the result with tests and a reviewer, and records every decision.
disable-model-invocation: true
allowed-tools: Bash(cairn plan *), Bash(cairn log *), Bash(cairn show *), Bash(cairn explain *), Bash(cairn doctor *)
---

Cairn decides what runs. Your part is to start it, show the person the plan, report what happened, and explain decisions from its record. The full guide is in reference.md beside this file; read it before anything not covered here.

What the person asked for decides what to run:
- A task: the five steps below.
- "status" or "how is it going": `cairn log`.
- "stop": `cairn stop`. "resume" or "continue": `cairn run --resume <run-id>`; add `--accept <subtask>` only if the person says they reviewed it and accept it.
- "why" or "explain": `cairn show <run-id>`, then `cairn explain <decision-id>`, read back in plain words.
- "doctor" or a connection problem: `cairn doctor`.

For a task:
1. Find the repository's test command, its required checks (lint, typecheck), and any install step a fresh checkout needs, in cairn.toml or else in CLAUDE.md, CONTRIBUTING, and package or build files. Without a test command, every result needs a person.
2. Show the plan: `cairn plan "<task>" --json`. Show its checklist and which subtask covers each line, each wave with its agents, models, and sizes, and its `commands`, which come from cairn.toml and will run on the person's machine. Ask them to confirm; if a requirement is wrong or missing, reword the task and plan again.
3. Run it in the background: `cairn run "<task>" --test-cmd "<cmd>" --check "<cmd>" --setup "<cmd>" --draft-pr --json`. Leave out flags cairn.toml sets; add `--jira KEY` when they name a ticket. Read the command back before they approve it. Cairn works in its own git worktree, so their checkout is never touched.
4. While it runs, summarize changes from `cairn log` every minute or two.
5. Report the checklist with each item done or missing, each subtask's verdict, the cost, the decision ids, the status, and the draft PR link or branch. If it did not pass, say why and what the person can do next (reference.md lists each case).

Never add --no-sandbox or --test-network unless the person asks for it. Never merge the draft or mark it ready for review unless they ask.
"""


def _install_skill(args: argparse.Namespace) -> int:
    base = Path(args.repo) if args.project else Path.home()
    folder = base / ".claude" / "skills" / "cairn"
    for part in (folder / "SKILL.md", *folder.parents):
        if part == base:
            break
        if part.is_symlink():
            print(f"{part} is a symlink; refusing to write through it")
            return 1
    target = folder / "SKILL.md"
    if target.exists() and not args.force:
        print(f"{target} exists; pass --force to replace it")
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    guide = (Path(__file__).parent / "data" / "operator.md").read_text()
    for name, text in (("SKILL.md", SKILL), ("reference.md", guide)):
        if (folder / name).is_symlink():
            print(f"{folder / name} is a symlink; refusing to write through it")
            return 1
        (folder / name).write_text(text)
    print(f"wrote {folder}. In Claude Code, type /cairn followed by the task.")
    if args.project:
        print("Commit it to share /cairn with everyone who works in this repository.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cairn", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    demo = sub.add_parser("demo", help="run a self-contained flow")
    demo.add_argument("which", choices=["cve"])
    demo.set_defaults(fn=_demo_cve)

    ver = sub.add_parser("verify-ledger", help="verify a ledger's hash chain")
    ver.add_argument("--db", help="a ledger file; default: this repository's")
    ver.add_argument("--repo", default=".")
    ver.add_argument("--pubkey", help="the public key to check signatures with")
    ver.set_defaults(fn=_verify_ledger)

    ex = sub.add_parser("explain", help="explain one decision")
    ex.add_argument("decision_id")
    ex.add_argument("--db", help="a ledger file; default: this repository's")
    ex.add_argument("--repo", default=".")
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
    rn.add_argument("--budget-usd", type=float, help="spending cap in dollars (default 5); on resume, raises it")
    rn.add_argument("--jobs", type=int, help="read-only subtasks run side by side (default 2)")
    rn.add_argument("--check", action="append", metavar="CMD",
                    help="another gate command, such as lint or typecheck; repeatable")
    rn.add_argument("--setup", metavar="CMD", help="run once in the fresh worktree, such as an install")
    rn.add_argument("--test-timeout", type=int, help="seconds for each gate command (default 1800)")
    rn.add_argument("--pass-env", action="append", metavar="NAME",
                    help="let tests and agents see this environment variable; repeatable")
    rn.add_argument("--accept", action="append", metavar="SUBTASK",
                    help="on resume: a person accepts this failed subtask (or 'acceptance')")
    rn.add_argument("--jira", metavar="KEY", help="comment the outcome on this issue and link the PR")
    rn.add_argument("--slack", action="store_true", help="post the outcome to Slack")
    rn.add_argument("--slack-channel")
    rn.add_argument("--confluence", metavar="SPACE", help="publish the run report in this space")
    rn.add_argument("--quiet", action="store_true", help="no progress lines on stderr")
    rn.add_argument("--band", choices=["trivial", "small", "moderate", "large"])
    if os.environ.get("CAIRN_DEV") == "1":  # for Cairn's own development and offline demos
        rn.add_argument("--executor", choices=["claude", "stub"], default="claude")
        rn.add_argument("--claude-bin", default="claude")
    rn.add_argument("--sandbox", choices=["auto", "container"],
                    help="auto: Seatbelt or bubblewrap; container: Podman or Docker with --image")
    rn.add_argument("--image", help="container image for --sandbox container (default: .devcontainer)")
    rn.add_argument("--no-sandbox", action="store_true",
                    help="run agent-controlled code without a sandbox (not recommended)")
    rn.add_argument("--test-network", action="store_true",
                    help="let tests, checks, and agent commands reach the network")
    rn.add_argument("--job-timeout", type=int, help="seconds for each agent session (default 1800)")
    rn.add_argument("--draft-pr", action="store_true",
                    help="when every wave passes, commit to a new branch and open a draft PR")
    rn.add_argument("--json", action="store_true")
    rn.set_defaults(fn=_run)

    sh = sub.add_parser("show", help="list a run's decisions (latest run by default)")
    sh.add_argument("run_id", nargs="?")
    sh.add_argument("--repo", default=".")
    sh.add_argument("--json", action="store_true")
    sh.add_argument("--db", help="a ledger file; default: this repository's")
    sh.set_defaults(fn=_show)

    st = sub.add_parser("stop", help="end the current session and stop the run")
    st.add_argument("--repo", default=".")
    st.set_defaults(fn=_stop)

    lg = sub.add_parser("log", help="progress of a run (latest by default)")
    lg.add_argument("run_id", nargs="?")
    lg.add_argument("--repo", default=".")
    lg.set_defaults(fn=_log)

    dr = sub.add_parser("doctor", help="check, read-only, that every connection works")
    dr.add_argument("--repo", default=".")
    dr.add_argument("--aws-profile")
    dr.set_defaults(fn=_doctor)

    dc = sub.add_parser("discover", help="list repositories, and with --aws the account")
    dc.add_argument("--root", default=".")
    dc.add_argument("--aws", action="store_true")
    dc.add_argument("--aws-profile")
    dc.add_argument("--aws-region")
    dc.set_defaults(fn=_discover)

    sk = sub.add_parser("install-skill", help="add /cairn to Claude Code")
    sk.add_argument("--project", action="store_true",
                    help="install into this repository instead of for you only")
    sk.add_argument("--repo", default=".")
    sk.add_argument("--force", action="store_true")
    sk.set_defaults(fn=_install_skill)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except CairnError as exc:
        print(f"cairn: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
