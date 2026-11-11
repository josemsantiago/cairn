"""The Jira port: one protocol, an in-memory stub, and a thin real adapter.

Mirrors `cairn.integrations.github`: `JiraCloud` shapes requests and leaves
sending to a `_transport` seam that defaults to raising, so this module never
touches the network on its own. `StubJira` records every call so tests can
assert on what an automation actually did to a ticket without a live Jira.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from typing import Callable, Optional, Protocol, runtime_checkable
from urllib.parse import quote

from ..errors import CairnError
from ..retry import send_with_retry


def _seg(value: object) -> str:
    """Percent-encode a path segment so an untrusted issue key can't retarget the
    request (matches GitHubApp._repo_path)."""
    return quote(str(value), safe="")


class JiraError(CairnError):
    """A Jira adapter call failed or referenced an unknown issue."""


# --- data ---------------------------------------------------------------

@dataclass(frozen=True)
class JiraIssue:
    key: str
    summary: str
    status: str
    issue_type: str = "Task"
    description: str = ""


@dataclass(frozen=True)
class JiraComment:
    key: str
    body: str


@dataclass(frozen=True)
class JiraTransition:
    key: str
    to_status: str


@dataclass(frozen=True)
class JiraSubtask:
    parent_key: str
    key: str
    summary: str


# --- port -----------------------------------------------------------------

@runtime_checkable
class JiraClient(Protocol):
    def get_issue(self, key: str) -> JiraIssue: ...

    def transition(self, key: str, to_status: str) -> JiraTransition: ...

    def comment(self, key: str, body: str) -> JiraComment: ...

    def create_subtask(self, parent_key: str, summary: str) -> JiraSubtask: ...

    def link_pr(self, key: str, pr_url: str) -> None: ...


# --- stub -------------------------------------------------------------------

class StubJira:
    """In-memory JiraClient. Deterministic subtask keys; every call is recorded.

    Seed `issues` at construction to control what get_issue returns.
    `transition` updates the seeded issue's status in place (by replacement,
    the dataclass is frozen) so a later get_issue reflects it.
    """

    def __init__(self, issues: Optional[dict[str, JiraIssue]] = None) -> None:
        self._issues = dict(issues or {})
        self._subtask_seq = itertools.count(1)
        self.transitions: list[JiraTransition] = []
        self.comments: list[JiraComment] = []
        self.subtasks: list[JiraSubtask] = []
        self.linked_prs: dict[str, list[str]] = {}
        self.calls: list[tuple[str, tuple, dict]] = []

    def _record(self, name: str, *args: object, **kwargs: object) -> None:
        self.calls.append((name, args, kwargs))

    def get_issue(self, key: str) -> JiraIssue:
        self._record("get_issue", key)
        try:
            return self._issues[key]
        except KeyError:
            raise JiraError(f"no such issue {key}") from None

    def transition(self, key: str, to_status: str) -> JiraTransition:
        self._record("transition", key, to_status=to_status)
        issue = self._issues.get(key)
        if issue is not None:
            self._issues[key] = replace(issue, status=to_status)
        t = JiraTransition(key=key, to_status=to_status)
        self.transitions.append(t)
        return t

    def comment(self, key: str, body: str) -> JiraComment:
        self._record("comment", key, body=body)
        c = JiraComment(key=key, body=body)
        self.comments.append(c)
        return c

    def create_subtask(self, parent_key: str, summary: str) -> JiraSubtask:
        self._record("create_subtask", parent_key, summary=summary)
        key = f"{parent_key}-SUB{next(self._subtask_seq)}"
        subtask = JiraSubtask(parent_key=parent_key, key=key, summary=summary)
        self.subtasks.append(subtask)
        return subtask

    def link_pr(self, key: str, pr_url: str) -> None:
        self._record("link_pr", key, pr_url=pr_url)
        self.linked_prs.setdefault(key, []).append(pr_url)


# --- real adapter -----------------------------------------------------------

def adf(text: str) -> dict:
    """Plain text as an Atlassian Document, which Jira Cloud's v3 API requires."""
    paragraphs = [p for p in text.split("\n") if p.strip()] or [""]
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": p}] if p else []}
        for p in paragraphs]}


def adf_text(doc: object) -> str:
    """The readable text of an Atlassian Document (or a plain string, unchanged)."""
    if isinstance(doc, str) or doc is None:
        return doc or ""
    out: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if node.get("type") == "text":
                out.append(str(node.get("text", "")))
            for child in node.get("content", []) or []:
                walk(child)
            if node.get("type") in ("paragraph", "heading", "listItem"):
                out.append("\n")
    walk(doc)
    return "".join(out).strip()


def jira_from_env(env: Optional[dict] = None) -> "JiraCloud":
    """A live client from ATLASSIAN_URL, ATLASSIAN_EMAIL, and ATLASSIAN_API_TOKEN."""
    import os

    env = os.environ if env is None else env
    url = env.get("JIRA_URL") or env.get("ATLASSIAN_URL")
    email = env.get("JIRA_EMAIL") or env.get("ATLASSIAN_EMAIL")
    token = env.get("JIRA_API_TOKEN") or env.get("ATLASSIAN_API_TOKEN")
    if not (url and email and token):
        raise JiraError("set ATLASSIAN_URL, ATLASSIAN_EMAIL, and ATLASSIAN_API_TOKEN for Jira")
    return JiraCloud(url, email, token, transport=jira_urllib_transport)


@dataclass(frozen=True)
class HTTPRequest:
    method: str
    url: str
    headers: dict[str, str]
    json_body: Optional[dict] = None


Transport = Callable[[HTTPRequest], dict]


def _unwired_transport(request: HTTPRequest) -> dict:
    raise JiraError(
        f"JiraCloud has no transport wired: refused to send "
        f"{request.method} {request.url}. Pass transport= to actually call Jira."
    )


def jira_urllib_transport(request: HTTPRequest) -> dict:
    """A real transport built on the standard library, imported lazily.

    Nothing in this module touches urllib until this function actually runs,
    so constructing or testing JiraCloud never pulls in networking machinery.
    """
    import json
    import urllib.request

    data = json.dumps(request.json_body).encode("utf-8") if request.json_body else None
    req = urllib.request.Request(
        request.url, data=data, headers=request.headers, method=request.method
    )
    return send_with_retry(request.method, lambda: _open(req))


def _open(req) -> dict:
    import json
    import urllib.request

    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - BYO transport, opt-in
        body = resp.read()
        return json.loads(body) if body else {}


class JiraCloud:
    """Thin real JiraClient. Shapes requests; `_transport` sends them.

    Takes a bring-your-own email + API token (Jira Cloud basic auth).
    Defaults to `_unwired_transport`, which raises rather than touch the
    network — pass `transport=jira_urllib_transport` (or a test double) to
    wire a real one.
    """

    def __init__(
        self,
        base_url: str,
        email: str,
        api_token: str,
        transport: Optional[Transport] = None,
    ) -> None:
        if not api_token:
            raise ValueError("JiraCloud requires an api_token")
        self._base_url = base_url.rstrip("/")
        self._email = email
        self._api_token = api_token
        self._transport = transport or _unwired_transport

    def _headers(self) -> dict[str, str]:
        import base64

        basic = base64.b64encode(f"{self._email}:{self._api_token}".encode()).decode()
        return {
            "Authorization": f"Basic {basic}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def get_issue(self, key: str) -> JiraIssue:
        resp = self._transport(HTTPRequest(
            "GET", f"{self._base_url}/rest/api/3/issue/{_seg(key)}", self._headers(),
        ))
        fields = resp.get("fields", {})
        return JiraIssue(
            key=resp["key"],
            summary=fields.get("summary", ""),
            status=fields.get("status", {}).get("name", ""),
            issue_type=fields.get("issuetype", {}).get("name", "Task"),
            description=adf_text(fields.get("description")),
        )

    def transition(self, key: str, to_status: str) -> JiraTransition:
        """`to_status` is the Jira transition id, per the Jira Cloud API.

        Callers that hold a human-readable status name must resolve it to a
        transition id first (e.g. via the `/transitions` GET); this adapter
        does not guess one on the caller's behalf.
        """
        self._transport(HTTPRequest(
            "POST", f"{self._base_url}/rest/api/3/issue/{_seg(key)}/transitions",
            self._headers(), {"transition": {"id": to_status}},
        ))
        return JiraTransition(key=key, to_status=to_status)

    def comment(self, key: str, body: str) -> JiraComment:
        self._transport(HTTPRequest(
            "POST", f"{self._base_url}/rest/api/3/issue/{_seg(key)}/comment",
            self._headers(), {"body": adf(body)},
        ))
        return JiraComment(key=key, body=body)

    def create_subtask(self, parent_key: str, summary: str) -> JiraSubtask:
        resp = self._transport(HTTPRequest(
            "POST", f"{self._base_url}/rest/api/3/issue", self._headers(),
            {"fields": {
                "parent": {"key": parent_key},
                "summary": summary,
                "issuetype": {"name": "Sub-task"},
            }},
        ))
        return JiraSubtask(parent_key=parent_key, key=resp["key"], summary=summary)

    def link_pr(self, key: str, pr_url: str) -> None:
        self._transport(HTTPRequest(
            "POST", f"{self._base_url}/rest/api/3/issue/{_seg(key)}/remotelink",
            self._headers(), {"object": {"url": pr_url, "title": pr_url}},
        ))
