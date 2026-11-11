"""Sandboxes for the code an agent controls.

An agent that can edit a repository and run its tests can run any code it
likes: a test helper, a package script, a build hook. Narrowing the tool rules
cannot change that, so Cairn contains it instead. Everything such code can touch
runs sandboxed:

- Agent sessions: Claude Code's own sandbox for Bash, plus Read and Edit deny
  rules for the same paths, set per session with --settings.
- The test, check, and setup commands Cairn runs itself: the OS sandbox,
  Seatbelt (sandbox-exec) on macOS and bubblewrap on Linux.

One policy for both:
- Writes go only to the run's worktree, temp folders, and Cairn's own per-repository
  cache folder. Shared caches in your home folder are never writable, because a
  planted file there would run the next time you use that tool yourself.
- Cairn's state and the worktree's .git link can be neither read nor written.
- Credentials, tokens, and shell history cannot be read.
- No network, and no local sockets (Docker, DNS, the session bus), unless the
  person running Cairn allows the network.

Paths reach Seatbelt as parameters, never spliced into the profile text, so a
folder name in any script cannot weaken a rule. Before a run starts, a self-test
must fail to read Cairn's state from inside the sandbox, or the run does not start.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import CairnError

HOME = Path.home()
# Credentials, tokens, and history a test has no business reading.
SECRET_PATHS = (".ssh", ".aws", ".config/gh", ".netrc", ".gnupg", ".docker", ".kube",
                ".config/gcloud", ".azure", ".npmrc", ".pypirc", ".git-credentials", ".config/hub",
                "Library/Keychains", ".claude.json", ".claude/.credentials.json", ".zsh_history",
                ".bash_history", ".python_history", ".node_repl_history", ".psql_history",
                ".config/op", ".password-store", ".vault-token", ".terraform.d")


class SandboxUnavailable(CairnError):
    """No sandbox on this machine, and the run did not opt out of one."""


@dataclass
class Policy:
    work: str  # the run's worktree: read and write, except its .git link
    deny: list = field(default_factory=list)  # more absolute paths to refuse reading
    protect: list = field(default_factory=list)  # paths to refuse writing, even inside work
    cache: str = ""  # Cairn's own writable cache folder for this repository
    network: bool = False
    domains: list = field(default_factory=list)  # for agent Bash, when network is on

    def deny_read(self) -> list[str]:
        return [str(HOME / p) for p in SECRET_PATHS] + [str(Path(d)) for d in self.deny]

    def allow_write(self) -> list[str]:
        temp = {tempfile.gettempdir(), "/tmp", "/private/tmp", "/private/var/folders"}
        return [self.work, *sorted(temp), *([self.cache] if self.cache else [])]


def cache_env(cache: str) -> dict:
    """Point common tools at Cairn's cache folder instead of shared ones in your home."""
    if not cache:
        return {}
    c = Path(cache)
    return {"XDG_CACHE_HOME": str(c / "xdg"), "PIP_CACHE_DIR": str(c / "pip"),
            "UV_CACHE_DIR": str(c / "uv"), "npm_config_cache": str(c / "npm"),
            "npm_config_store_dir": str(c / "pnpm-store"), "YARN_CACHE_FOLDER": str(c / "yarn"),
            "GRADLE_USER_HOME": str(c / "gradle"), "GOCACHE": str(c / "go-build"),
            "PYTHONPYCACHEPREFIX": str(c / "pycache"), "PRE_COMMIT_HOME": str(c / "pre-commit")}


def kind() -> str:
    """"seatbelt", "bwrap", or "" when this machine has no supported sandbox."""
    system = platform.system()
    if system == "Darwin" and shutil.which("sandbox-exec"):
        return "seatbelt"
    if system == "Linux" and shutil.which("bwrap"):
        return "bwrap"
    return ""


def _real(path: str) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return path


def seatbelt(policy: Policy) -> tuple[str, list[str]]:
    """(profile, -D parameters). Every path is a parameter, so no path is ever parsed as SBPL."""
    params: list[str] = []

    def ref(path: str) -> str:
        name = f"P{len(params) // 2}"
        params.extend([name, _real(path)])
        return f'(param "{name}")'

    lines = ["(version 1)", "(allow default)"]
    if not policy.network:
        lines.append("(deny network*)")  # sockets of every kind: TCP, UDP, DNS, unix
    reads = " ".join(f"(subpath {ref(p)})" for p in policy.deny_read())
    lines += [f"(deny file-read* {reads})", "(deny file-write*)"]
    writes = " ".join(f"(subpath {ref(p)})" for p in policy.allow_write())
    lines.append(f'(allow file-write* {writes} (literal "/dev/null") (literal "/dev/tty") '
                 '(literal "/dev/dtracehelper") (regex #"^/dev/fd/"))')
    if policy.protect:  # last, so it wins over the worktree allow above
        lines.append("(deny file-write* " + " ".join(f"(subpath {ref(p)})" for p in policy.protect) + ")")
    flags = []
    for i in range(0, len(params), 2):
        flags += ["-D", f"{params[i]}={params[i + 1]}"]
    return "\n".join(lines) + "\n", flags


def bwrap_args(policy: Policy) -> list[str]:
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--tmpfs", "/run", "--die-with-parent", "--new-session",
            "--unshare-pid", "--unshare-ipc"]
    if os.path.islink("/var/run") is False and os.path.isdir("/var/run"):
        args += ["--tmpfs", "/var/run"]
    if policy.network and os.path.isdir("/run/systemd/resolve"):
        args += ["--ro-bind", "/run/systemd/resolve", "/run/systemd/resolve"]  # DNS, for setup only
    for path in policy.allow_write():
        if not path.startswith(("/tmp", "/private")) and os.path.isdir(path):
            args += ["--bind", path, path]
    for path in policy.deny_read():
        if os.path.isdir(path):
            args += ["--tmpfs", path]
        elif os.path.exists(path):
            args += ["--ro-bind", "/dev/null", path]
    for path in policy.protect:
        if os.path.exists(path):
            args += ["--ro-bind", path, path]
    if not policy.network:
        args.append("--unshare-net")
    return args + ["--chdir", policy.work, "--"]


def wrap(argv: list[str], policy: Policy, mode: str) -> list[str]:
    """argv run inside the sandbox. mode is kind(), or "off" when the run opted out."""
    if mode == "off":
        return argv
    if mode == "seatbelt":
        profile, flags = seatbelt(policy)
        return ["sandbox-exec", "-p", profile, *flags, *argv]
    if mode == "bwrap":
        return [*bwrap_args(policy), *argv]
    raise SandboxUnavailable("no sandbox is available on this machine")


def _rule_path(path: str) -> str:
    """A permission-rule path: //absolute, or ~/ under home."""
    real = _real(path)
    home = str(HOME)
    return "~" + real[len(home):] if real.startswith(home + os.sep) else "/" + real


def session_settings(policy: Policy, sandboxed: bool) -> str:
    """Claude Code --settings for an agent session: Bash in the same policy, and Read and
    Edit denied the same paths, since the Bash sandbox does not cover those tools."""
    reads = [f"Read({_rule_path(p)}/**)" for p in policy.deny_read()] + \
            [f"Read({_rule_path(p)})" for p in policy.deny_read()]
    writes = [f"{tool}({_rule_path(p)})" for p in policy.protect for tool in ("Edit", "Write")] + \
             [f"{tool}({_rule_path(p)}/**)" for p in policy.protect for tool in ("Edit", "Write")]
    settings: dict = {"permissions": {"deny": reads + writes}}
    if not sandboxed:
        settings["sandbox"] = {"enabled": False}
        return json.dumps(settings)
    settings["sandbox"] = {
        "enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
        "network": {"allowedDomains": list(policy.domains) if policy.network else []},
        "filesystem": {"denyRead": policy.deny_read(), "allowWrite": policy.allow_write(),
                       "denyWrite": list(policy.protect)},
    }
    return json.dumps(settings)


def resolve(required: bool) -> str:
    """The sandbox to use: kind(), or "off" only when the run opted out."""
    found = kind()
    if found:
        return found
    if required:
        raise SandboxUnavailable(
            "no sandbox found (sandbox-exec on macOS, bwrap on Linux). Install bubblewrap, "
            "or pass --no-sandbox to run agent-controlled code with your full access.")
    return "off"


def self_test(policy: Policy, mode: str, secret: str) -> None:
    """Fail closed unless the sandbox really hides `secret` and blocks writing beside it."""
    if mode == "off":
        return
    probe = ("import sys\nfor p in sys.argv[1:]:\n    try:\n        open(p).read()\n"
             "        print('LEAK', p)\n    except OSError:\n        pass\n")
    argv = wrap([sys.executable, "-c", probe, secret, str(HOME / ".ssh" / "config")], policy, mode)
    out = subprocess.run(argv, cwd=policy.work, capture_output=True, text=True, timeout=60)
    if "LEAK" in out.stdout:
        raise SandboxUnavailable(f"the {mode} sandbox did not hide Cairn's state on this machine; "
                                 "refusing to run")


def secret_files(top: str, limit: int = 2000) -> list[str]:
    """Untracked secret files in the main checkout, such as .env, to hide from agents.

    Fails closed: if the walk cannot finish, the run does not start.
    """
    from .orchestrate import _SECRET_FILE  # one definition of what looks like a secret

    found: list[str] = []
    for root, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv", "venv", "__pycache__")]
        rel = os.path.relpath(root, top)
        for name in files:
            path = name if rel == "." else f"{rel}/{name}"
            if _SECRET_FILE.search(path):
                found.append(os.path.join(root, name))
                if len(found) >= limit:
                    raise SandboxUnavailable(f"more than {limit} secret-looking files in {top}; "
                                             "move them out of the repository before running")
    return found
