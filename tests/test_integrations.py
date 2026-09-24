from __future__ import annotations

import pytest

from cairn.integrations.github import (
    DraftRequired,
    GitHubApp,
    GitHubClient,
    GitHubError,
    Issue,
    SecurityAlert,
    StubGitHub,
)
from cairn.integrations.jira import (
    JiraClient,
    JiraCloud,
    JiraError,
    JiraIssue,
    StubJira,
)

REPO = "acme/widgets"
BASE_SHA = "deadbeef"


# --- StubGitHub --------------------------------------------------------------

def test_create_branch_is_idempotent():
    gh = StubGitHub()
    first = gh.create_branch(REPO, "fix/123", BASE_SHA)
    second = gh.create_branch(REPO, "fix/123", BASE_SHA)
    assert first == second
    assert len(gh._branches) == 1, "same name must not create a second branch"


def test_create_branch_different_names_are_distinct():
    gh = StubGitHub()
    a = gh.create_branch(REPO, "fix/1", BASE_SHA)
    b = gh.create_branch(REPO, "fix/2", BASE_SHA)
    assert a.name != b.name
    assert len(gh._branches) == 2


def test_open_pull_request_rejects_non_draft_in_security_mode():
    gh = StubGitHub(security_mode=True)
    with pytest.raises(DraftRequired):
        gh.open_pull_request(REPO, "fix/123", "main", "Fix it", "body", draft=False)


def test_open_pull_request_allows_draft_in_security_mode():
    gh = StubGitHub(security_mode=True)
    pr = gh.open_pull_request(REPO, "fix/123", "main", "Fix it", "body", draft=True)
    assert pr.draft is True


def test_open_pull_request_allows_non_draft_outside_security_mode():
    gh = StubGitHub(security_mode=False)
    pr = gh.open_pull_request(REPO, "fix/123", "main", "Fix it", "body", draft=False)
    assert pr.draft is False


def test_open_pull_request_numbers_are_deterministic_and_sequential():
    gh = StubGitHub()
    first = gh.open_pull_request(REPO, "a", "main", "t1", "b1", draft=True)
    second = gh.open_pull_request(REPO, "b", "main", "t2", "b2", draft=True)
    assert (first.number, second.number) == (1, 2)


def test_comment_is_recorded():
    gh = StubGitHub()
    gh.comment(REPO, 42, "looks good")
    assert len(gh.comments) == 1
    assert gh.comments[0].body == "looks good"
    assert ("comment", (REPO, 42), {"body": "looks good"}) in gh.calls


def test_add_label_is_recorded():
    gh = StubGitHub()
    gh.add_label(REPO, 42, "security")
    assert gh.labels[(REPO, 42)] == {"security"}
    assert ("add_label", (REPO, 42), {"label": "security"}) in gh.calls


def test_get_issue_returns_seeded_issue():
    issue = Issue(repo=REPO, number=7, title="Bug")
    gh = StubGitHub(issues={(REPO, 7): issue})
    assert gh.get_issue(REPO, 7) == issue


def test_get_issue_unknown_raises():
    gh = StubGitHub()
    with pytest.raises(GitHubError):
        gh.get_issue(REPO, 999)


def test_list_security_alerts_returns_seeded_alerts():
    alert = SecurityAlert(repo=REPO, alert_id="1", severity="high")
    gh = StubGitHub(alerts={REPO: [alert]})
    assert gh.list_security_alerts(REPO) == [alert]


def test_stub_github_satisfies_protocol():
    assert isinstance(StubGitHub(), GitHubClient)


# --- GitHubApp: no network ----------------------------------------------------

def test_github_app_requires_token():
    with pytest.raises(ValueError):
        GitHubApp(token="")


def test_github_app_default_transport_refuses_network():
    app = GitHubApp(token="fake-token")
    with pytest.raises(GitHubError):
        app.get_issue(REPO, 1)


def test_github_app_satisfies_protocol():
    assert isinstance(GitHubApp(token="fake-token"), GitHubClient)


def test_github_app_open_pull_request_rejects_non_draft_in_security_mode():
    app = GitHubApp(token="fake-token", security_mode=True)
    with pytest.raises(DraftRequired):
        app.open_pull_request(REPO, "fix/1", "main", "t", "b", draft=False)


def test_github_app_open_pull_request_calls_transport_when_wired():
    calls = []

    def fake_transport(request):
        calls.append(request)
        return {"number": 9}

    app = GitHubApp(token="fake-token", transport=fake_transport)
    pr = app.open_pull_request(REPO, "fix/1", "main", "t", "b", draft=True)
    assert pr.number == 9
    assert len(calls) == 1, "exactly one request should be sent"
    assert calls[0].method == "POST"


# --- StubJira ------------------------------------------------------------

def test_transition_is_recorded_and_updates_status():
    issue = JiraIssue(key="PROJ-1", summary="Do thing", status="To Do")
    jira = StubJira(issues={"PROJ-1": issue})
    t = jira.transition("PROJ-1", "In Progress")
    assert t.to_status == "In Progress"
    assert jira.transitions == [t]
    assert jira.get_issue("PROJ-1").status == "In Progress"


def test_link_pr_is_recorded():
    jira = StubJira()
    jira.link_pr("PROJ-1", "https://github.com/acme/widgets/pull/9")
    assert jira.linked_prs["PROJ-1"] == ["https://github.com/acme/widgets/pull/9"]
    assert (
        "link_pr", ("PROJ-1",), {"pr_url": "https://github.com/acme/widgets/pull/9"}
    ) in jira.calls


def test_create_subtask_keys_are_deterministic():
    jira = StubJira()
    first = jira.create_subtask("PROJ-1", "part one")
    second = jira.create_subtask("PROJ-1", "part two")
    assert (first.key, second.key) == ("PROJ-1-SUB1", "PROJ-1-SUB2")


def test_comment_is_recorded_jira():
    jira = StubJira()
    jira.comment("PROJ-1", "automated update")
    assert jira.comments[0].body == "automated update"


def test_get_issue_unknown_raises_jira():
    jira = StubJira()
    with pytest.raises(JiraError):
        jira.get_issue("PROJ-404")


def test_stub_jira_satisfies_protocol():
    assert isinstance(StubJira(), JiraClient)


# --- JiraCloud: no network -----------------------------------------------

def test_jira_cloud_requires_api_token():
    with pytest.raises(ValueError):
        JiraCloud(base_url="https://acme.atlassian.net", email="a@acme.com", api_token="")


def test_jira_cloud_default_transport_refuses_network():
    client = JiraCloud(
        base_url="https://acme.atlassian.net", email="a@acme.com", api_token="fake",
    )
    with pytest.raises(JiraError):
        client.get_issue("PROJ-1")


def test_jira_cloud_satisfies_protocol():
    client = JiraCloud(
        base_url="https://acme.atlassian.net", email="a@acme.com", api_token="fake",
    )
    assert isinstance(client, JiraClient)


def test_repo_path_percent_encodes_each_segment():
    # owner/repo stays readable; any stray character is encoded, not interpolated raw
    assert GitHubApp._repo_path("acme/api") == "acme/api"
    assert GitHubApp._repo_path("a b/c#d") == "a%20b/c%23d"


def test_jira_cloud_percent_encodes_the_issue_key():
    captured = []

    def ft(req):
        captured.append(req)
        return {}

    jc = JiraCloud(base_url="https://x.atlassian.net", email="a@b.c",
                   api_token="t", transport=ft)
    jc.comment("OPS-1/../evil", "hi")
    assert "%2F" in captured[0].url
    assert "/../" not in captured[0].url
