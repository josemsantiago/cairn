"""Load the agent bench from the `.md` subagent prompts under ~/.claude/agents.

The front-matter (name, description, tools) tells us what a subagent prompt
*is*; it does not tell us the router-facing fields (served, cost_class,
autonomy, reliability) an operator actually wants to author and version. So
this loader produces a first-guess CapabilityManifest per file and then lets
an `overrides` mapping — hand-authored, checked into the repo — replace any
field. The guess is deliberately conservative: unknown tools count as
read/write in the vaguest sense, and autonomy defaults to REVIEW so a new
agent never accidentally starts acting unattended.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

import yaml

from ..types import AutonomyTier, CapabilityManifest

_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)

_TOOL_SCOPE: dict[str, str] = {
    "read": "read", "grep": "read", "glob": "read",
    "bash": "execute",
    "edit": "edit", "write": "edit", "notebookedit": "edit", "multiedit": "edit",
    "websearch": "web", "webfetch": "web",
    "task": "delegate",
}

# domain -> keywords looked for in the agent's name + description
_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "security": ("security", "vulnerab", "cve", "injection", "exploit"),
    "review": ("review", "critic"),
    "design": ("architect", "design"),
    "tests": ("test",),
    "deps": ("dependency", "depend"),
    "docs": ("docs", "documentation"),
    "prose": ("stylist", "journal", "prose", "writing"),
    "spec": ("requirements", "spec"),
    "code": ("implement", "engineer", "code", "frontend", "backend", "performance", "devops"),
}


def _parse_front_matter(text: str) -> dict[str, Any]:
    """Best-effort YAML front-matter parse. Missing or malformed -> {}."""
    m = _FRONT_MATTER.match(text)
    if not m:
        return {}
    try:
        data = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _permission_scope(tools_field: Any) -> list[str]:
    if isinstance(tools_field, str):
        names = [t.strip() for t in tools_field.split(",") if t.strip()]
    elif isinstance(tools_field, list):
        names = [str(t).strip() for t in tools_field if str(t).strip()]
    else:
        names = []
    scopes: list[str] = []
    for name in names:
        scope = _TOOL_SCOPE.get(name.lower(), name.lower())
        if scope not in scopes:
            scopes.append(scope)
    return scopes


def _guess_domain(name: str, description: str) -> Optional[str]:
    haystack = f"{name} {description}".lower()
    for domain, keywords in _DOMAIN_KEYWORDS.items():
        if any(k in haystack for k in keywords):
            return domain
    return None


def _guess_served(name: str, description: str, read_only: bool) -> list[str]:
    domain = _guess_domain(name, description)
    if domain is None:
        return []
    action = "verify" if read_only else "write"
    return [f"{domain}/{action}"]


def _guess_autonomy(description: str) -> AutonomyTier:
    return AutonomyTier.READ_ONLY if "read-only" in description.lower() else AutonomyTier.REVIEW


def _manifest_from_file(path: Path) -> CapabilityManifest:
    front_matter = _parse_front_matter(path.read_text(encoding="utf-8", errors="replace"))
    name = str(front_matter.get("name") or path.stem)
    description = str(front_matter.get("description") or "")
    read_only = _guess_autonomy(description) is AutonomyTier.READ_ONLY
    return CapabilityManifest(
        name=name,
        served=_guess_served(name, description, read_only),
        permission_scope=_permission_scope(front_matter.get("tools")),
        autonomy=_guess_autonomy(description),
        source=str(path),
    )


def _apply_override(manifest: CapabilityManifest, override: dict[str, Any]) -> CapabilityManifest:
    data = manifest.model_dump()
    for field in ("served", "cost_class", "autonomy", "reliability", "model_pref", "dispatch"):
        if field in override:
            data[field] = override[field]
    return CapabilityManifest(**data)


def _load_overrides(overrides: Any) -> dict[str, dict[str, Any]]:
    if overrides is None:
        return {}
    if isinstance(overrides, (str, Path)):
        p = Path(overrides).expanduser()
        if not p.is_file():
            return {}
        loaded = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        return loaded if isinstance(loaded, dict) else {}
    if isinstance(overrides, dict):
        return overrides
    raise TypeError(f"overrides must be a dict, path, or None, got {type(overrides)!r}")


def load_bench(
    agents_dir: str | Path = "~/.claude/agents",
    overrides: dict[str, dict[str, Any]] | str | Path | None = None,
) -> dict[str, CapabilityManifest]:
    """Load every `*.md` subagent prompt under `agents_dir` into a manifest map.

    Files without a parseable front-matter still get an entry (name from the
    filename, no served domains, REVIEW autonomy) rather than being dropped —
    an unrecognized agent should be invisible to the router by having nothing
    to serve, not by silently disappearing from the bench.
    """
    root = Path(agents_dir).expanduser()
    override_map = _load_overrides(overrides)

    bench: dict[str, CapabilityManifest] = {}
    if root.is_dir():
        for path in sorted(root.glob("*.md")):
            manifest = _manifest_from_file(path)
            if manifest.name in override_map:
                manifest = _apply_override(manifest, override_map[manifest.name])
            bench[manifest.name] = manifest

    # overrides may also introduce agents with no `.md` file on disk yet.
    for name, override in override_map.items():
        if name not in bench:
            bench[name] = _apply_override(CapabilityManifest(name=name), override)

    return bench
