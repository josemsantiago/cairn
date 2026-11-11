"""`cairn doctor`: check, read-only, that everything Cairn talks to is reachable.

Nothing here writes, posts, or spends: version checks, `gh auth status`,
`aws sts get-caller-identity`, and one authenticated GET per Atlassian product.
A Slack webhook is only checked for presence, because testing it would post.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional

from .discover.environment import _redact_remote

OK, MISSING, FAILED = "ok", "missing", "failed"


def _cmd(*argv: str, cwd: str = ".") -> tuple[int, str]:
    try:
        out = subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    text = (out.stdout + out.stderr).strip()
    return out.returncode, text


def _last(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:160] if lines else ""


def checks(repo: str = ".", aws_profile: Optional[str] = None,
           env: Optional[dict] = None) -> list[tuple[str, str, str]]:
    env = os.environ if env is None else env
    rows: list[tuple[str, str, str]] = []

    code, text = _cmd("claude", "--version")
    rows.append(("claude", OK if code == 0 else FAILED,
                 _last(text) if code == 0 else "install Claude Code and run `claude` once to log in"))

    code, text = _cmd("git", "--version")
    rows.append(("git", OK if code == 0 else FAILED, _last(text)))
    code, top = _cmd("git", "rev-parse", "--show-toplevel", cwd=repo)
    if code == 0:
        _, origin = _cmd("git", "remote", "get-url", "origin", cwd=repo)
        rows.append(("repository", OK, f"{top}; origin {_redact_remote(origin) or 'not set'}"))
    else:
        rows.append(("repository", FAILED, "not a git repository; runs need one for worktrees and PRs"))

    from .run import sandbox
    found = sandbox.kind()
    rows.append(("sandbox", OK if found else FAILED,
                 {"seatbelt": "sandbox-exec (macOS)", "bwrap": "bubblewrap (Linux)"}.get(found)
                 or "install bubblewrap; without a sandbox, runs need --no-sandbox"))
    rt = sandbox.runtime()
    rows.append(("container", OK if rt else MISSING,
                 f"{rt} available for --sandbox container" if rt else "optional: Podman or Docker for --sandbox container"))

    if shutil.which("gh"):
        code, text = _cmd("gh", "auth", "status")
        rows.append(("github", OK if code == 0 else FAILED,
                     "gh is logged in" if code == 0 else "run `gh auth login`"))
    else:
        rows.append(("github", MISSING, "install the GitHub CLI (gh) for draft pull requests"))

    if env.get("CLAUDE_CODE_USE_BEDROCK") not in (None, "", "0"):
        region = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
        rows.append(("bedrock", OK if region else FAILED,
                     f"Claude runs on Bedrock in {region}" if region else "set AWS_REGION for Bedrock"))
    if shutil.which("aws"):
        from .discover.cloud import AwsCli
        try:
            who = AwsCli(profile=aws_profile or env.get("AWS_PROFILE")).identity()
            rows.append(("aws", OK, f"account {who['Account']} as {who['Arn']}"))
        except Exception as exc:
            hint = " (try `aws sso login`)" if "token" in str(exc).lower() or "expired" in str(exc).lower() else ""
            rows.append(("aws", FAILED, f"{_last(str(exc))}{hint}"))
    else:
        rows.append(("aws", MISSING, "AWS CLI not installed; only needed for discovery or Bedrock"))

    for name, factory, probe in (("jira", "jira_from_env", _jira_probe),
                                 ("confluence", "confluence_from_env", _confluence_probe)):
        try:
            from . import integrations
            client = getattr(integrations, factory)(env)
        except Exception as exc:
            rows.append((name, MISSING, str(exc)))
            continue
        try:
            rows.append((name, OK, probe(client)))
        except Exception as exc:
            rows.append((name, FAILED, _last(str(exc))))

    if env.get("SLACK_WEBHOOK_URL"):
        rows.append(("slack", OK, "webhook set (not tested, since that would post)"))
    elif env.get("SLACK_BOT_TOKEN"):
        rows.append(("slack", OK, "bot token set; pass a channel with --slack-channel or cairn.toml"))
    else:
        rows.append(("slack", MISSING, "set SLACK_WEBHOOK_URL to post run results"))
    return rows


def _jira_probe(client) -> str:
    from .integrations.jira import HTTPRequest
    me = client._transport(HTTPRequest("GET", f"{client._base_url}/rest/api/3/myself",
                                       client._headers()))
    return f"signed in as {me.get('displayName') or me.get('emailAddress') or 'unknown'}"


def _confluence_probe(client) -> str:
    return f"signed in as {client.whoami()}"


def render(rows: list[tuple[str, str, str]]) -> str:
    width = max(len(name) for name, _, _ in rows)
    return "\n".join(f"{name.ljust(width)}  {state.ljust(7)}  {detail}" for name, state, detail in rows)
