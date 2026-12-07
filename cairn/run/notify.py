"""Tell people how a run ended: a Jira comment and PR link, a Slack message, a Confluence page.

Each target is optional and configured by the person running Cairn. Every post
is keyed in the journal by run, target, and outcome, so resuming a run never
posts the same news twice, while a run that later passes still says so.
A failure to notify never changes the run's result; it is reported beside it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from ..durable import DurableRunner, idempotency_key
from ..explain import explain
from ..ledger import Ledger
from .state import open_home

_JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9_]{0,30}-\d{1,9}$")


@dataclass
class Targets:
    jira: Optional[str] = None  # an issue key, such as PROJ-123
    slack: bool = False
    slack_channel: Optional[str] = None
    confluence_space: Optional[str] = None
    confluence_parent: Optional[str] = None

    def any(self) -> bool:
        return bool(self.jira or self.slack or self.confluence_space)


def summary(report: dict) -> list[str]:
    items = report.get("checklist") or []
    done = sum(1 for i in items if i.get("status") == "done")
    # A fixed phrase per outcome, never raw test output, which code under test controls.
    words = {"passed": "passed", "needs_review": "needs a person", "stopped": "stopped",
             "failed": "failed"}.get(report["status"], report["status"])
    lines = [f"Cairn {report['run_id']} {words}."]
    if items:
        lines.append(f"Checklist: {done} of {len(items)} done.")
        lines += [f"[{'x' if i.get('status') == 'done' else ' '}] {i['item']}" for i in items]
    if report.get("pr"):
        lines.append(f"Draft pull request: {report['pr']}")
    elif report.get("branch") and report["status"] == "passed":
        lines.append(f"Branch: {report['branch']}")
    lines.append(f"Cost: ${report.get('cost_usd', 0):.2f}. Decisions: cairn show {report['run_id']}")
    return lines


def notify(report: dict, repo: str, targets: Targets, clients: Optional[dict] = None) -> dict:
    """Send the outcome to each configured target. Returns {target: "sent" | reason}."""
    clients = clients or {}
    db = open_home(repo)[0].db
    journal = DurableRunner(db)
    outcome = f"{report['status']}:{report.get('pr') or ''}"
    lines = summary(report)
    results: dict[str, str] = {}

    def once(target: str, send) -> None:
        key = idempotency_key("notify", report["run_id"], target, outcome)
        if journal.get(key):
            results[target] = "already sent"
            return
        try:
            journal.step(key, lambda: send() or True)
            results[target] = "sent"
        except Exception as exc:  # a failed notice is reported, never fatal
            results[target] = f"not sent: {exc}"

    if targets.jira:
        if not _JIRA_KEY.match(targets.jira):
            results["jira"] = f"not sent: {targets.jira!r} is not an issue key like PROJ-123"
        else:
            def to_jira() -> None:
                from ..integrations import jira_from_env
                client = clients.get("jira") or jira_from_env()

                def write(part: str, fn) -> None:  # one journal step per Jira write
                    journal.step(idempotency_key("notify", report["run_id"], "jira", part, outcome),
                                 lambda: (fn(), True)[1])
                write("comment", lambda: client.comment(targets.jira, "\n".join(lines)))
                if report.get("pr"):
                    write("link", lambda: client.link_pr(targets.jira, report["pr"]))
            once("jira", to_jira)

    if targets.slack:
        def to_slack() -> None:
            from ..integrations import slack_from_env
            client = clients.get("slack") or slack_from_env(targets.slack_channel)
            client.send("\n".join(lines))
        once("slack", to_slack)

    if targets.confluence_space:
        def to_confluence() -> None:
            from ..integrations import confluence_from_env
            client = clients.get("confluence") or confluence_from_env()
            ledger = Ledger(db)
            gates = [r for r in ledger.query(run_id=report["run_id"], decision_type="gate")]
            body = lines + ["Why each check decided what it did:"] + [explain(r) for r in gates]
            title = f"Cairn {report['run_id']}: {' '.join(report.get('task', '').split())[:120]}"
            results["confluence_url"] = client.create_page(
                targets.confluence_space, title, body, targets.confluence_parent)
        once("confluence", to_confluence)

    return results
