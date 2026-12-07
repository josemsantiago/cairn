"""Run one routed subtask as a headless Claude Code session.

Cairn builds the argv, grants tools from the agent's permission scope, and checks
the returned JSON against its own schema. The session does one job and reports;
it never decides what runs next. The prompt goes in on stdin, so nothing a task
says can be parsed as a command-line flag.

The agent's instructions are appended to the system prompt rather than selected
with --agent: an agent file's own tool list and model would override Cairn's
grants and the routing policy, and its tool list also hides the tool Claude Code
uses to return schema-checked JSON.

Each session sees only the MCP servers Cairn passes (none), loads only your own
user settings (not the repository's hooks or settings), runs its Bash inside
Claude Code's sandbox with the policy from `sandbox.py`, gets an allowlisted
environment, and runs in its own process group, so a timeout or a STOP file ends
the session and everything it started. File edits are scoped to the worktree.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from ..errors import CairnError
from ..retry import TRANSIENT_HTTP

READ_TOOLS = ("Read", "Grep", "Glob")
# Cairn verbs -> Claude Code tools. Verbs not listed (create_branch, comment,
# deploy, ...) grant nothing: Cairn does those itself, or nobody does.
_VERB_TOOLS = {"read": READ_TOOLS, "scan": READ_TOOLS, "edit": READ_TOOLS + ("Edit", "Write")}

WRITER_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"enum": ["done", "blocked"]},
        "summary": {"type": "string"},
        "files_changed": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "summary", "files_changed"],
    "additionalProperties": False,
}
ACCEPTANCE_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {"index": {"type": "integer"}, "status": {"enum": ["done", "missing"]},
                           "where": {"type": "string"}},
            "required": ["index", "status", "where"],
            "additionalProperties": False}},
        "summary": {"type": "string"},
    },
    "required": ["items", "summary"],
    "additionalProperties": False,
}
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"enum": ["pass", "escalate", "reject"]}, "reason": {"type": "string"}},
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Job:
    run_id: str
    subtask_id: str
    agent: str
    model: str
    effort: str
    prompt: str
    verbs: tuple[str, ...]
    repo: str
    budget_usd: float
    schema: dict
    test_cmd: Optional[str] = None
    timeout: int = 1800
    role: str = ""  # the agent's instructions, from its .md file
    stop_file: str = ""  # if this file appears, the session is ended
    checks: tuple[str, ...] = ()  # extra commands the agent may run, such as lint
    pass_env: tuple[str, ...] = ()  # extra environment variable names to pass through
    settings: str = ""  # Claude Code --settings JSON: the sandbox policy for this session
    role_file: str = ""  # instructions to append, written outside the worktree
    env: dict = field(default_factory=dict)  # extra environment, such as Cairn's cache folders

    @property
    def edits(self) -> bool:
        return "edit" in self.verbs


@dataclass
class JobResult:
    ok: bool
    output: dict = field(default_factory=dict)
    reason: str = ""
    cost_millicents: int = 0  # integer, so the journal can hash it
    session_id: str = ""
    model_used: str = ""
    denials: int = 0
    transient: bool = False  # worth another try: overloaded, rate limited, API timeout
    attempts: int = 1
    interrupted: bool = False  # ended by the STOP file; not recorded, so resume reruns it
    denied: list = field(default_factory=list)  # tools the session asked for and was refused

    def to_json(self) -> dict:
        return asdict(self)


_TRANSIENT_MARKERS = ("overloaded", "rate limit", "rate_limit", "429", "529", "timed out",
                      "econnreset", "service unavailable", "bad gateway")


class Executor(Protocol):
    def run(self, job: Job) -> JobResult: ...


def model_alias(model_id: str) -> str:
    for alias in ("haiku", "sonnet", "opus"):
        if alias in model_id:
            return alias
    return model_id


# Environment a session or test command gets: what tools need to run, plus model
# auth. API tokens for GitHub, Jira, Slack, and the like stay with Cairn.
_ENV_NAMES = frozenset({"PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TERM", "TMPDIR",
                        "TZ", "PWD", "COLORTERM", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS",
                        "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME",
                        "VIRTUAL_ENV", "JAVA_HOME", "GOPATH", "GOROOT", "NVM_DIR", "PYENV_ROOT",
                        "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy"})
_ENV_PREFIXES = ("LC_", "CLAUDE_CODE_", "ANTHROPIC_", "CONDA_", "MISE_", "ASDF_")
_CLOUD_PREFIXES = {"CLAUDE_CODE_USE_BEDROCK": ("AWS_",),
                   "CLAUDE_CODE_USE_VERTEX": ("GOOGLE_", "CLOUD_ML_", "VERTEX_")}


def clean_env(extra: tuple[str, ...] = (), source: Optional[dict] = None,
              for_commands: bool = False) -> dict:
    """The allowlisted environment. AWS settings pass only when Claude runs on Bedrock.

    for_commands drops model credentials too: tests and checks never need them.
    """
    source = dict(os.environ if source is None else source)
    prefixes = [p for p in _ENV_PREFIXES
                if not (for_commands and p in ("CLAUDE_CODE_", "ANTHROPIC_"))]
    for flag, more in _CLOUD_PREFIXES.items():
        if source.get(flag) not in (None, "", "0") and not for_commands:
            prefixes += more
    return {k: v for k, v in source.items()
            if k in _ENV_NAMES or k in extra or k.startswith(tuple(prefixes))}


def run_group(argv: list[str], *, cwd: str, env: dict, timeout: int, stdin: str = "",
              stop_file: str = "") -> tuple[Optional[int], str, str, str]:
    """Run argv in its own process group. Returns (code, stdout, stderr, why_ended).

    why_ended is "" on a normal exit, "timeout", or "stopped". On either of the
    last two, the whole group is killed, test workers and all.
    """
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace",
                            start_new_session=True)
    deadline = time.monotonic() + timeout
    feed: Optional[str] = stdin
    try:
        while True:
            try:
                out, err = proc.communicate(input=feed, timeout=2)
                return proc.returncode, out, err, ""
            except subprocess.TimeoutExpired:
                feed = None
                why = ("stopped" if stop_file and os.path.exists(stop_file)
                       else "timeout" if time.monotonic() > deadline else "")
                if why:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.wait(5)
                    except (ProcessLookupError, subprocess.TimeoutExpired):
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(proc.pid, signal.SIGKILL)
                    out, err = proc.communicate()
                    return None, out, err, why
    finally:
        # The session runs in its own process group, so a Ctrl-C in the terminal never
        # reaches it; ending the group here means an interrupted run stops spending.
        _end_group(proc.pid)


_RULE_UNSAFE = set("*(),\n\r`$;&|<>")


def safe_command(cmd: str) -> str:
    """A command that can go into a permission rule as written, or an error."""
    if not cmd.strip() or _RULE_UNSAFE & set(cmd):
        raise CairnError(f"command {cmd!r} has characters a permission rule cannot hold; "
                         "wrap it in a script or a package.json entry instead")
    return cmd.strip()


def _end_group(pgid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)


def command_rules(cmd: str, prefix: bool = True) -> list[str]:
    """Allow a command as given; with prefix, also with extra arguments such as one test file.

    The prefix form lets flags like `-exec` through, so it is granted only when the
    session's Bash runs in the sandbox, which contains whatever the command does.
    """
    cmd = safe_command(cmd)
    return [f"Bash({cmd})", f"Bash({cmd} *)"] if prefix else [f"Bash({cmd})"]


def tools_for(verbs: tuple[str, ...], test_cmd: Optional[str] = None,
              checks: tuple[str, ...] = (), sandboxed: bool = True) -> tuple[list[str], list[str]]:
    """(tools the session can see, permission rules that pre-approve them)."""
    tools: list[str] = []
    for verb in verbs:
        for tool in _VERB_TOOLS.get(verb, ()):
            if tool not in tools:
                tools.append(tool)
    # Edits are scoped to the session's working directory, the run's worktree.
    allowed = [f"{t}(/**)" for t in tools if t not in READ_TOOLS]
    # Running commands is narrowed to the test command and the declared checks,
    # and only for agents that edit.
    commands = [c for c in (test_cmd, *checks) if c]
    if commands and "edit" in verbs and {"run_tests", "execute"} & set(verbs):
        tools.append("Bash")
        for cmd in commands:
            allowed += command_rules(cmd, prefix=sandboxed)
    return tools, allowed


def check_schema(obj: Any, schema: dict, where: str = "output") -> Optional[str]:
    """Why `obj` fails one of Cairn's own schemas, or None if it passes.

    Covers what those schemas use: objects with required and no extra fields,
    arrays, strings, integers, and enums.
    """
    if "enum" in schema:
        return None if obj in schema["enum"] else f"{where}={obj!r} is not allowed"
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(obj, dict):
            return f"{where} is not an object"
        props = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in obj:
                return f"missing {where}.{key}" if where != "output" else f"missing {key}"
        for key, value in obj.items():
            if key not in props:
                return f"unexpected field {key}"
            problem = check_schema(value, props[key], key)
            if problem:
                return problem
        return None
    if kind == "array":
        if not isinstance(obj, list):
            return f"{where} must be a list"
        for i, value in enumerate(obj):
            problem = check_schema(value, schema.get("items", {}), f"{where}[{i}]")
            if problem:
                return problem
        return None
    if kind == "string" and not isinstance(obj, str):
        return f"{where} must be a string"
    if kind == "integer" and (not isinstance(obj, int) or isinstance(obj, bool)):
        return f"{where} must be an integer"
    return None


def parse_result(returncode: int, stdout: str, schema: dict) -> JobResult:
    try:
        data = json.loads(stdout)
    except ValueError:
        text = stdout[-400:].lower()
        return JobResult(False, reason=f"exit {returncode}; output is not JSON",
                         transient=any(m in text for m in _TRANSIENT_MARKERS))
    if not isinstance(data, dict):
        return JobResult(False, reason=f"exit {returncode}; output is not a JSON object")
    usage = data.get("modelUsage") or {}
    meta = dict(
        cost_millicents=round(float(data.get("total_cost_usd") or 0.0) * 100_000),
        session_id=str(data.get("session_id") or ""),
        model_used=",".join(sorted(m.get("canonicalModel", k) for k, m in usage.items())),
        denials=len(data.get("permission_denials") or []),
        denied=sorted({str(d.get("tool_name", "?")) if isinstance(d, dict) else str(d)
                       for d in data.get("permission_denials") or []})[:10],
    )
    if returncode != 0 or data.get("is_error") or data.get("subtype") != "success":
        status = data.get("api_error_status")
        text = str(data.get("result") or "").lower()
        transient = status in TRANSIENT_HTTP or any(m in text for m in _TRANSIENT_MARKERS)
        return JobResult(False, reason=f"session failed: {data.get('subtype')} "
                                       f"({data.get('terminal_reason')}"
                                       f"{f', HTTP {status}' if status else ''})",
                         transient=transient, **meta)
    output = data.get("structured_output")
    problem = check_schema(output, schema)
    if problem:
        return JobResult(False, reason=f"output rejected: {problem}", **meta)
    return JobResult(True, output=output, **meta)


def agent_role(agent: str, repo: str = "", agents_dir: str = "~/.claude/agents") -> str:
    """The body of your own agent file, front matter dropped.

    Only your agents folder is read. A repository's copy is ignored, so a branch
    cannot rewrite the reviewer's instructions, and a symlink pointing anywhere
    else is refused, so the file cannot smuggle another file into a prompt.
    """
    base = Path(agents_dir).expanduser()
    path = base / f"{agent}.md"
    if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(base.resolve()):
        text = path.read_text()
        if text.startswith("---"):
            text = text.split("---", 2)[-1]
        return text.strip()
    return f"You are the {agent} specialist."


class ClaudeCodeExecutor:
    def __init__(self, claude_bin: str = "claude") -> None:
        self.claude_bin = claude_bin

    def argv(self, job: Job) -> list[str]:
        sandboxed = '"enabled": true' in job.settings
        tools, allowed = tools_for(job.verbs, job.test_cmd, job.checks, sandboxed)
        argv = [self.claude_bin, "-p",
                "--model", model_alias(job.model), "--effort", job.effort,
                "--output-format", "json", "--json-schema", json.dumps(job.schema),
                "--no-session-persistence", "--max-budget-usd", f"{job.budget_usd:.2f}",
                "--setting-sources", "user", "--disable-slash-commands", "--strict-mcp-config",
                "--permission-mode", "dontAsk", "--tools", ",".join(tools)]
        if job.settings:
            argv += ["--settings", job.settings]
        if allowed:
            argv += ["--allowedTools", ",".join(allowed)]
        if job.role_file:
            argv += ["--append-system-prompt-file", job.role_file]
        elif job.role:
            argv += ["--append-system-prompt", job.role]
        return argv

    def run(self, job: Job) -> JobResult:
        env = {**clean_env(job.pass_env), "CAIRN_RUN_ID": job.run_id,
               "CAIRN_SUBTASK_ID": job.subtask_id,
               # Claude Code strips its own credentials from the commands it runs.
               "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB": "1", **job.env}
        try:
            code, out, _, why = run_group(self.argv(job), cwd=job.repo, env=env,
                                          timeout=job.timeout, stdin=job.prompt,
                                          stop_file=job.stop_file)
        except OSError as exc:
            return JobResult(False, reason=f"could not start {self.claude_bin}: {exc}")
        if why == "stopped":
            return JobResult(False, reason="stopped by .cairn/STOP; resume to continue",
                             interrupted=True)
        if why == "timeout":
            return JobResult(False, reason=f"timed out after {job.timeout}s")
        return parse_result(code, out, job.schema)


class StubExecutor:
    """Offline stand-in: every writer finishes, every reviewer passes, unless told otherwise."""

    def __init__(self, respond: Optional[Callable[[Job], JobResult]] = None) -> None:
        self.calls: list[Job] = []
        self._respond = respond

    def run(self, job: Job) -> JobResult:
        self.calls.append(job)
        if self._respond is not None:
            return self._respond(job)
        if job.schema is REVIEW_SCHEMA:
            return JobResult(True, output={"verdict": "pass", "reason": "stub review"})
        if job.schema is ACCEPTANCE_SCHEMA:
            indexes = [int(m) for m in re.findall(r"^\s*\[(\d+)\]", job.prompt, re.MULTILINE)]
            return JobResult(True, output={"summary": "stub acceptance", "items": [
                {"index": i, "status": "done", "where": "stub"} for i in indexes]})
        return JobResult(True, output={"status": "done", "summary": "stub", "files_changed": []})
