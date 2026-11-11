"""Confluence Cloud: publish a run's report as a page, for readers outside the repo.

Uses the same Atlassian site and API token as Jira (ATLASSIAN_URL, ATLASSIAN_EMAIL,
ATLASSIAN_API_TOKEN), through the REST content API in storage format. Cairn
only creates pages; it never edits or deletes one. All text is HTML-escaped.
"""

from __future__ import annotations

import base64
import html
import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

from ..errors import CairnError
from ..retry import send_with_retry


class ConfluenceError(CairnError):
    """Confluence refused the page, or is not configured."""


def _send(method: str, url: str, headers: dict, body: Optional[dict] = None) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 method=method, headers=headers)

    def once() -> dict:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - caller's own site
            return json.loads(resp.read() or b"{}")
    return send_with_retry(method, once)


@dataclass
class Confluence:
    base_url: str
    email: str
    api_token: str
    send: Callable[..., dict] = _send

    def _headers(self) -> dict:
        basic = base64.b64encode(f"{self.email}:{self.api_token}".encode()).decode()
        return {"Authorization": f"Basic {basic}", "Accept": "application/json",
                "Content-Type": "application/json"}

    def create_page(self, space: str, title: str, paragraphs: list[str],
                    parent_id: Optional[str] = None) -> str:
        """Create a page from plain-text paragraphs. Returns its URL."""
        body = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)
        payload = {"type": "page", "title": title[:255], "space": {"key": space},
                   "body": {"storage": {"value": body, "representation": "storage"}}}
        if parent_id:
            payload["ancestors"] = [{"id": str(parent_id)}]
        base = self.base_url.rstrip("/")
        resp = self.send("POST", f"{base}/wiki/rest/api/content", self._headers(), payload)
        link = resp.get("_links", {})
        return f"{link.get('base', base + '/wiki')}{link.get('webui', '')}"

    def whoami(self) -> str:
        resp = self.send("GET", f"{self.base_url.rstrip('/')}/wiki/rest/api/user/current",
                         self._headers())
        return resp.get("displayName") or resp.get("email") or "unknown"


def confluence_from_env(env: Optional[dict] = None) -> Confluence:
    env = os.environ if env is None else env
    url = env.get("CONFLUENCE_URL") or env.get("ATLASSIAN_URL")
    email = env.get("CONFLUENCE_EMAIL") or env.get("ATLASSIAN_EMAIL")
    token = env.get("CONFLUENCE_API_TOKEN") or env.get("ATLASSIAN_API_TOKEN")
    if not (url and email and token):
        raise ConfluenceError("set ATLASSIAN_URL, ATLASSIAN_EMAIL, and ATLASSIAN_API_TOKEN for Confluence")
    if not url.startswith("https://"):
        raise ConfluenceError("the Confluence URL must use https")
    return Confluence(url, email, token)
