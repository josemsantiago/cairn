"""The GitHub port: one protocol, an in-memory stub, and a thin real adapter.

Two safety properties are load-bearing here, not incidental:

1. `create_branch` is idempotent. Triggers retry, and a retried branch create
   must not fan out into duplicate branches or duplicate downstream PRs.
2. Draft-only-for-security: when a client is constructed with
   `security_mode=True`, `open_pull_request` refuses anything but a draft PR.
   An unattended remediation flow proposes; it does not publish.

`GitHubApp` is deliberately thin: it shapes requests and validates responses,
it does not embed an HTTP library. Sending is delegated to a `_transport`
callable that defaults to one that raises, so importing or unit-testing this
module never reaches the network. A caller who wants the real thing wires
`github_urllib_transport` (or their own) in explicitly.
"""

from __future__ import annotations

import itertools
from urllib.parse import quote
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, runtime_checkable

from ..errors import CairnError
from ..retry import send_with_retry


class GitHubError(CairnError):
    """A GitHub adapter call failed or was refused."""


class DraftRequired(GitHubError):
    """security_mode requires pull requests to be opened as drafts."""


# --- data ---------------------------------------------------------------

@dataclass(frozen=True)
class Issue:
    repo: str
    number: int
    title: str
    body: str = ""
    state: str = "open"
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class SecurityAlert:
    repo: str
    alert_id: str
    severity: str
    summary: str = ""
    state: str = "open"


@dataclass(frozen=True)
class Branch:
    repo: str
    name: str
    base_sha: str


@dataclass(frozen=True)
class PullRequest:
    repo: str
    number: int
    head: str
    base: str
    title: str
    body: str
    draft: bool


@dataclass(frozen=True)
class Comment:
    repo: str
    number: int
    body: str


def _require_draft(security_mode: bool, draft: bool, context: str) -> None:
    if security_mode and not draft:
        raise DraftRequired(
            f"{context}: security_mode requires draft=True, got draft=False"
        )


# --- port -----------------------------------------------------------------

@runtime_checkable
class GitHubClient(Protocol):
    def get_issue(self, repo: str, num: int) -> Issue: ...

    def list_security_alerts(self, repo: str) -> list[SecurityAlert]: ...

    def create_branch(self, repo: str, name: str, base_sha: str) -> Branch: ...

    def open_pull_request(
        self, repo: str, head: str, base: str, title: str, body: str, draft: bool
    ) -> PullRequest: ...

    def comment(self, repo: str, num: int, body: str) -> Comment: ...

    def add_label(self, repo: str, num: int, label: str) -> None: ...


# --- stub -------------------------------------------------------------------

class StubGitHub:
    """In-memory GitHubClient. Deterministic ids; every call is recorded.

    Seed `issues` and `alerts` at construction to control what get_issue and
    list_security_alerts return. `create_branch` is idempotent: the same
    (repo, name) pair always returns the branch first created for it, and
    never creates a second one.
    """

    def __init__(
        self,
        issues: Optional[dict[tuple[str, int], Issue]] = None,
        alerts: Optional[dict[str, list[SecurityAlert]]] = None,
        security_mode: bool = False,
    ) -> None:
        self._issues = dict(issues or {})
        self._alerts = {repo: list(items) for repo, items in (alerts or {}).items()}
        self.security_mode = security_mode
        self._branches: dict[tuple[str, str], Branch] = {}
        self._prs: dict[int, PullRequest] = {}
        self._pr_numbers = itertools.count(1)
        self.comments: list[Comment] = []
        self.labels: dict[tuple[str, int], set[str]] = {}
        self.calls: list[tuple[str, tuple, dict]] = []

    def _record(self, name: str, *args: object, **kwargs: object) -> None:
        self.calls.append((name, args, kwargs))

    def get_issue(self, repo: str, num: int) -> Issue:
        self._record("get_issue", repo, num)
        try:
            return self._issues[(repo, num)]
        except KeyError:
            raise GitHubError(f"no such issue {repo}#{num}") from None

    def list_security_alerts(self, repo: str) -> list[SecurityAlert]:
        self._record("list_security_alerts", repo)
        return list(self._alerts.get(repo, []))

    def create_branch(self, repo: str, name: str, base_sha: str) -> Branch:
        self._record("create_branch", repo, name, base_sha=base_sha)
        key = (repo, name)
        existing = self._branches.get(key)
        if existing is not None:
            return existing
        branch = Branch(repo=repo, name=name, base_sha=base_sha)
        self._branches[key] = branch
        return branch

    def open_pull_request(
        self, repo: str, head: str, base: str, title: str, body: str, draft: bool
    ) -> PullRequest:
        self._record(
            "open_pull_request", repo, head, base, title=title, body=body, draft=draft
        )
        _require_draft(self.security_mode, draft, f"{repo}: {head}->{base}")
        number = next(self._pr_numbers)
        pr = PullRequest(
            repo=repo, number=number, head=head, base=base,
            title=title, body=body, draft=draft,
        )
        self._prs[number] = pr
        return pr

    def comment(self, repo: str, num: int, body: str) -> Comment:
        self._record("comment", repo, num, body=body)
        c = Comment(repo=repo, number=num, body=body)
        self.comments.append(c)
        return c

    def add_label(self, repo: str, num: int, label: str) -> None:
        self._record("add_label", repo, num, label=label)
        self.labels.setdefault((repo, num), set()).add(label)


# --- real adapter -----------------------------------------------------------

@dataclass(frozen=True)
class HTTPRequest:
    method: str
    url: str
    headers: dict[str, str]
    json_body: Optional[dict] = None


Transport = Callable[[HTTPRequest], dict]


def _unwired_transport(request: HTTPRequest) -> dict:
    raise GitHubError(
        f"GitHubApp has no transport wired: refused to send "
        f"{request.method} {request.url}. Pass transport= to actually call GitHub."
    )


def github_urllib_transport(request: HTTPRequest) -> dict:
    """A real transport built on the standard library, imported lazily.

    Nothing in this module touches urllib until this function actually runs,
    so constructing or testing GitHubApp never pulls in networking machinery.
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
        return json.loads(resp.read().decode("utf-8"))


class GitHubApp:
    """Thin real GitHubClient. Shapes requests; `_transport` sends them.

    Takes a bring-your-own token. Defaults to `_unwired_transport`, which
    raises rather than touch the network — pass `transport=github_urllib_transport`
    (or a test double) to wire a real one.
    """

    def __init__(
        self,
        token: str,
        base_url: str = "https://api.github.com",
        transport: Optional[Transport] = None,
        security_mode: bool = False,
    ) -> None:
        if not token:
            raise ValueError("GitHubApp requires a token")
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._transport = transport or _unwired_transport
        self.security_mode = security_mode

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
        }

    @staticmethod
    def _repo_path(repo: str) -> str:
        # Percent-encode each segment so a stray character in an untrusted repo
        # name cannot alter the request path. Callers also validate the field.
        return "/".join(quote(seg, safe="") for seg in repo.split("/"))

    def get_issue(self, repo: str, num: int) -> Issue:
        resp = self._transport(HTTPRequest(
            "GET", f"{self._base_url}/repos/{self._repo_path(repo)}/issues/{num}", self._headers(),
        ))
        return Issue(
            repo=repo, number=resp["number"], title=resp["title"],
            body=resp.get("body") or "", state=resp.get("state", "open"),
            labels=tuple(label["name"] for label in resp.get("labels", [])),
        )

    def list_security_alerts(self, repo: str) -> list[SecurityAlert]:
        resp = self._transport(HTTPRequest(
            "GET", f"{self._base_url}/repos/{self._repo_path(repo)}/dependabot/alerts", self._headers(),
        ))
        items = resp if isinstance(resp, list) else resp.get("alerts", [])
        alerts = []
        for item in items:
            advisory = item.get("security_advisory", {})
            alerts.append(SecurityAlert(
                repo=repo, alert_id=str(item["number"]),
                severity=advisory.get("severity", "unknown"),
                summary=advisory.get("summary", ""),
                state=item.get("state", "open"),
            ))
        return alerts

    def create_branch(self, repo: str, name: str, base_sha: str) -> Branch:
        # Not idempotent on its own: the real API returns 422 if the ref exists.
        # Idempotency comes from the caller's DurableRunner step, not from here.
        self._transport(HTTPRequest(
            "POST", f"{self._base_url}/repos/{self._repo_path(repo)}/git/refs", self._headers(),
            {"ref": f"refs/heads/{name}", "sha": base_sha},
        ))
        return Branch(repo=repo, name=name, base_sha=base_sha)

    def open_pull_request(
        self, repo: str, head: str, base: str, title: str, body: str, draft: bool
    ) -> PullRequest:
        _require_draft(self.security_mode, draft, f"{repo}: {head}->{base}")
        resp = self._transport(HTTPRequest(
            "POST", f"{self._base_url}/repos/{self._repo_path(repo)}/pulls", self._headers(),
            {"title": title, "head": head, "base": base, "body": body, "draft": draft},
        ))
        return PullRequest(
            repo=repo, number=resp["number"], head=head, base=base,
            title=title, body=body, draft=draft,
        )

    def comment(self, repo: str, num: int, body: str) -> Comment:
        self._transport(HTTPRequest(
            "POST", f"{self._base_url}/repos/{self._repo_path(repo)}/issues/{num}/comments",
            self._headers(), {"body": body},
        ))
        return Comment(repo=repo, number=num, body=body)

    def add_label(self, repo: str, num: int, label: str) -> None:
        self._transport(HTTPRequest(
            "POST", f"{self._base_url}/repos/{self._repo_path(repo)}/issues/{num}/labels",
            self._headers(), {"labels": [label]},
        ))
