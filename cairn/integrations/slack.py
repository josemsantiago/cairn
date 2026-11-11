"""Slack: post one message per run outcome. Outbound only; Cairn never reads Slack.

Two ways in, both from the environment, never from the repository:
- SLACK_WEBHOOK_URL, an incoming webhook bound to one channel, or
- SLACK_BOT_TOKEN plus a channel, through chat.postMessage (scope chat:write).
A POST is retried only on a rate limit, so a message is never posted twice.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

from ..errors import CairnError
from ..retry import send_with_retry


class SlackError(CairnError):
    """Slack refused the message, or is not configured."""


def _post(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8", **headers})

    def send() -> dict:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed Slack hosts
            body = resp.read().decode() or "{}"
        return json.loads(body) if body.strip().startswith("{") else {"ok": body.strip() == "ok"}
    return send_with_retry("POST", send)


def escape(text: str) -> str:
    """Slack's own escaping, so no text can ping a channel or disguise a link."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class Slack:
    webhook_url: Optional[str] = None
    bot_token: Optional[str] = None
    channel: Optional[str] = None
    post: Callable[[str, dict, dict], dict] = _post

    def send(self, text: str) -> None:
        text = escape(text)
        if self.webhook_url:
            self.post(self.webhook_url, {"text": text, "unfurl_links": False, "unfurl_media": False}, {})
            return
        if not (self.bot_token and self.channel):
            raise SlackError("set SLACK_WEBHOOK_URL, or SLACK_BOT_TOKEN and a channel")
        resp = self.post("https://slack.com/api/chat.postMessage",
                         {"channel": self.channel, "text": text, "unfurl_links": False,
                          "unfurl_media": False},
                         {"Authorization": f"Bearer {self.bot_token}"})
        if not resp.get("ok"):
            raise SlackError(f"Slack refused the message: {resp.get('error', 'unknown error')}")


def slack_from_env(channel: Optional[str] = None, env: Optional[dict] = None) -> Slack:
    env = os.environ if env is None else env
    hook, token = env.get("SLACK_WEBHOOK_URL"), env.get("SLACK_BOT_TOKEN")
    if hook and not hook.startswith("https://hooks.slack.com/"):
        raise SlackError("SLACK_WEBHOOK_URL must be an https://hooks.slack.com/ address")
    if not hook and not token:
        raise SlackError("set SLACK_WEBHOOK_URL, or SLACK_BOT_TOKEN and a channel")
    return Slack(webhook_url=hook, bot_token=token, channel=channel or env.get("SLACK_CHANNEL"))
