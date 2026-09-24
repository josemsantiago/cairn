"""Read-only discovery of the environment Cairn runs in.

The "designer" pass: inventory the repos, the specialist agent bench, the tools,
and (behind a port) the cloud account, so routing and planning are grounded in
what actually exists rather than assumptions. Everything here observes; nothing
changes state. Cloud access is a port so an AWS read-only adapter drops in
without the rest of the system depending on boto3.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Protocol
from urllib.parse import urlsplit, urlunsplit

from ..security import load_bench
from ..types import CapabilityManifest


@dataclass(frozen=True)
class RepoInfo:
    path: str
    name: str
    remote: Optional[str] = None
    branch: Optional[str] = None


class CloudDiscovery(Protocol):
    def inventory(self) -> dict: ...


@dataclass
class StubCloud:
    """A canned cloud inventory for tests and offline runs."""
    data: dict = field(default_factory=dict)

    def inventory(self) -> dict:
        return dict(self.data)


@dataclass
class Environment:
    repos: list[RepoInfo]
    bench: dict[str, CapabilityManifest]
    tools: list[str]
    cloud: dict


def _redact_remote(url: Optional[str]) -> Optional[str]:
    """Strip any embedded credentials from a remote URL before we store it.

    An https remote can carry a token (https://x-access-token:TOKEN@host/...).
    That must not flow into the environment snapshot or any log.
    """
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<unparseable remote redacted>"
    if parts.username or parts.password:
        netloc = parts.hostname or ""
        if parts.port:
            netloc += f":{parts.port}"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    return url


def _git(path: Path, *args: str) -> Optional[str]:
    try:
        out = subprocess.run(["git", "-C", str(path), *args],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def discover_repos(root: str | Path, max_depth: int = 2) -> list[RepoInfo]:
    root = Path(root).expanduser()
    found: list[RepoInfo] = []
    if not root.is_dir():
        return found
    for git_dir in sorted(root.glob("*/.git")) + ([root / ".git"] if (root / ".git").exists() else []):
        repo = git_dir.parent
        found.append(RepoInfo(
            path=str(repo), name=repo.name,
            remote=_redact_remote(_git(repo, "remote", "get-url", "origin")),
            branch=_git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        ))
    # dedup by path, deterministic order
    uniq = {r.path: r for r in found}
    return [uniq[p] for p in sorted(uniq)]


def discover(
    root: str | Path,
    agents_dir: str = "~/.claude/agents",
    overrides: "dict | str | None" = None,
    cloud: Optional[CloudDiscovery] = None,
    tools: Optional[list[str]] = None,
) -> Environment:
    bench = load_bench(agents_dir, overrides=overrides)
    return Environment(
        repos=discover_repos(root),
        bench=bench,
        tools=sorted(tools or []),
        cloud=cloud.inventory() if cloud is not None else {},
    )
