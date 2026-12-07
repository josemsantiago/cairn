"""Estimate how big a requirement is, from the repository, before any agent runs.

Two signals, both countable and both recorded with the route:
- For any language, git: files whose path is named in the requirement, and the
  files that mention the identifiers it names (API_KEY, loadConfig, recon-generate).
- For Python, the code graph: how many functions transitively call a function the
  requirement names. That is the change's reach, which plain text search misses.

The counts feed `router.difficulty.band`. When nothing in the requirement can be
found in the repository, the band stays "small" and the source says so, rather
than pretending to a measurement that was not made.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ..router.difficulty import Signals, band

# Names worth looking up: a path, or an identifier with an underscore, a dot, a
# dash, or an inner capital. Plain words like "login" would match everything.
_NAME = re.compile(r"`([^`]+)`|([A-Za-z_][\w./-]*[\w])")
_PATHLIKE = re.compile(r"[/.]\w+$|/")
_GRAPH_LIMIT = 5000  # Python files; a bigger repo is sized from git alone


# Words that look like code even without punctuation: ALL_CAPS tokens such as
# SAVE10 or README, and a mix of letters and digits such as utf8 or v2api.
_CODELIKE = re.compile(r"^(?=.*[A-Z])[A-Z0-9]{3,}$|^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9]{4,}$")


def _names(text: str) -> list[str]:
    out = []
    for quoted, word in _NAME.findall(text):
        name = quoted or word
        if quoted or (len(name) >= 4 and re.search(r"[_./-]|[a-z][A-Z]", name)) or _CODELIKE.match(name):
            out.append(name)
    return list(dict.fromkeys(out))


def _git_lines(repo: str, *args: str) -> list[str]:
    try:
        out = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8",
                             errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return out.stdout.splitlines() if out.returncode in (0, 1) else []


def estimate(repo: str, text: str) -> tuple[str, str]:
    """(band, how it was found) for one requirement's text."""
    names = _names(text)
    tracked = _git_lines(repo, "ls-files")
    if not names or not tracked:
        return "small", "default: nothing in the requirement was found in the repository"
    touched: set[str] = set()
    reach = 0
    for name in names:
        if _PATHLIKE.search(name):
            hits = [f for f in tracked if f.endswith(name) or name in f]
            touched |= set(hits[:50])
            stem = Path(name).stem
            if hits and len(stem) >= 4:
                reach += max(0, len(_git_lines(repo, "grep", "-l", "-F", stem, "--")) - len(hits))
        else:
            touched |= set(_git_lines(repo, "grep", "-l", "-w", "-F", name, "--")[:200])
    reach += _python_reach(repo, names, tracked)
    if not touched and not reach:
        return "small", f"default: {', '.join(names[:3])} not found in the repository"
    sig = Signals(files=max(1, len(touched)), fan_out=reach)
    return band(sig), f"estimated: {len(touched)} files touched, reach {reach} ({', '.join(names[:3])})"


def _python_reach(repo: str, names: list[str], tracked: list[str]) -> int:
    py = [f for f in tracked if f.endswith(".py")]
    if not py or len(py) > _GRAPH_LIMIT:
        return 0
    from ..codegraph import build_python_graph, impact

    graph = build_python_graph(repo, py)
    ids = [sid for name in names for sid in graph.by_name(name.split(".")[-1])]
    return len(impact(graph, ids)) if ids else 0
