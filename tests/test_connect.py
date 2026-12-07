import json

import pytest

from cairn.integrations import JiraCloud, SlackError, slack_from_env
from cairn.integrations.confluence import Confluence
from cairn.integrations.jira import adf_text
from cairn.run import Targets, notify

REPORT = {"run_id": "run-1", "status": "passed", "reason": "", "task": "Fix the bug",
          "checklist": [{"index": 0, "item": "Fix the bug", "status": "done", "where": "app.py"}],
          "pr": "https://github.com/acme/api/pull/7", "cost_usd": 0.47}


class FakeJira:
    def __init__(self):
        self.calls = []

    def comment(self, key, body):
        self.calls.append(("comment", key, body))

    def link_pr(self, key, url):
        self.calls.append(("link", key, url))


def test_jira_comments_go_out_as_atlassian_documents():
    sent = []
    jira = JiraCloud("https://acme.atlassian.net", "me@acme.com", "t", transport=sent.append)
    jira.comment("PROJ-1", "Line one\nLine two")
    body = sent[0].json_body["body"]
    assert body["type"] == "doc" and adf_text(body) == "Line one\nLine two"


def test_an_outcome_is_posted_once_even_when_the_run_is_resumed(tmp_path):
    jira = FakeJira()
    targets = Targets(jira="PROJ-123")
    first = notify(REPORT, str(tmp_path), targets, {"jira": jira})
    again = notify(REPORT, str(tmp_path), targets, {"jira": jira})
    assert (first["jira"], again["jira"]) == ("sent", "already sent")
    assert [c[0] for c in jira.calls] == ["comment", "link"]


def test_a_bad_issue_key_is_refused_before_anything_is_sent(tmp_path):
    result = notify(REPORT, str(tmp_path), Targets(jira="proj 123; DROP"), {"jira": FakeJira()})
    assert result["jira"].startswith("not sent")


def test_slack_webhooks_must_point_at_slack():
    with pytest.raises(SlackError):
        slack_from_env(env={"SLACK_WEBHOOK_URL": "https://evil.example/hook"})


def test_confluence_pages_escape_what_they_publish():
    sent = []
    page = Confluence("https://acme.atlassian.net", "me@acme.com", "t",
                      send=lambda *a: sent.append(a) or {"_links": {"webui": "/x"}})
    page.create_page("ENG", "Run", ["<script>alert(1)</script>"])
    assert "&lt;script&gt;" in sent[0][3]["body"]["storage"]["value"]


def test_a_failed_link_does_not_repost_the_comment_on_resume(tmp_path):
    class FlakyJira(FakeJira):
        def link_pr(self, key, url):
            if not any(c[0] == "link-failed" for c in self.calls):  # the first try fails, later ones work
                self.calls.append(("link-failed", key, url))
                raise RuntimeError("Jira is down")
            super().link_pr(key, url)
    jira = FlakyJira()
    first = notify(REPORT, str(tmp_path), Targets(jira="PROJ-123"), {"jira": jira})
    second = notify(REPORT, str(tmp_path), Targets(jira="PROJ-123"), {"jira": jira})
    assert first["jira"].startswith("not sent") and second["jira"] == "sent"
    assert [c[0] for c in jira.calls].count("comment") == 1, jira.calls
