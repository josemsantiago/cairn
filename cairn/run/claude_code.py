"""Run one routed subtask as a headless Claude Code session.

Cairn builds the argv, grants tools from the agent's permission scope, and checks
the returned JSON against its own schema. The session does one job and reports;
it never decides what runs next. The prompt goes in on stdin, so nothing a task
says can be parsed as a command-line flag.

The agent's instructions are appended to the system prompt rather than selected
with --agent: an agent file's own tool list and model would override Cairn's
grants and the routing policy, and its tool list also hides the tool Claude Code
uses to return schema-checked JSON.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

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

    def to_json(self) -> dict:
        return asdict(self)


class Executor(Protocol):
    def run(self, job: Job) -> JobResult: ...


def model_alias(model_id: str) -> str:
    for alias in ("haiku", "sonnet", "opus"):
        if alias in model_id:
            return alias
    return model_id


def tools_for(verbs: tuple[str, ...], test_cmd: Optional[str] = None) -> tuple[list[str], list[str]]:
    """(tools the session can see, permission rules that pre-approve them)."""
    tools: list[str] = []
    for verb in verbs:
        for tool in _VERB_TOOLS.get(verb, ()):
            if tool not in tools:
                tools.append(tool)
    allowed = [t for t in tools if t not in READ_TOOLS]
    # Running commands is narrowed to the one test command, and only for agents that edit.
    if test_cmd and "edit" in verbs and {"run_tests", "execute"} & set(verbs):
        tools.append("Bash")
        allowed.append(f"Bash({test_cmd})")
    return tools, allowed


def check_schema(obj: Any, schema: dict) -> Optional[str]:
    """Why `obj` fails Cairn's flat object schemas, or None if it passes."""
    if not isinstance(obj, dict):
        return "output is not an object"
    props = schema["properties"]
    for key in schema.get("required", ()):
        if key not in obj:
            return f"missing {key}"
    for key, value in obj.items():
        spec = props.get(key)
        if spec is None:
            return f"unexpected field {key}"
        if "enum" in spec and value not in spec["enum"]:
            return f"{key}={value!r} is not allowed"
        if spec.get("type") == "string" and not isinstance(value, str):
            return f"{key} must be a string"
        if spec.get("type") == "array" and not (
                isinstance(value, list) and all(isinstance(v, str) for v in value)):
            return f"{key} must be a list of strings"
    return None


def parse_result(returncode: int, stdout: str, schema: dict) -> JobResult:
    try:
        data = json.loads(stdout)
    except ValueError:
        return JobResult(False, reason=f"exit {returncode}; output is not JSON")
    usage = data.get("modelUsage") or {}
    meta = dict(
        cost_millicents=round(float(data.get("total_cost_usd") or 0.0) * 100_000),
        session_id=str(data.get("session_id") or ""),
        model_used=",".join(sorted(m.get("canonicalModel", k) for k, m in usage.items())),
        denials=len(data.get("permission_denials") or []),
    )
    if returncode != 0 or data.get("is_error") or data.get("subtype") != "success":
        return JobResult(False, reason=f"session failed: {data.get('subtype')} "
                                       f"({data.get('terminal_reason')})", **meta)
    output = data.get("structured_output")
    problem = check_schema(output, schema)
    if problem:
        return JobResult(False, reason=f"output rejected: {problem}", **meta)
    return JobResult(True, output=output, **meta)


def agent_role(agent: str, repo: str, agents_dir: str = "~/.claude/agents") -> str:
    """The body of the agent's .md file, project copy first. Front matter is dropped."""
    for base in (Path(repo) / ".claude" / "agents", Path(agents_dir).expanduser()):
        path = base / f"{agent}.md"
        if path.is_file():
            text = path.read_text()
            if text.startswith("---"):
                text = text.split("---", 2)[-1]
            return text.strip()
    return f"You are the {agent} specialist."


class ClaudeCodeExecutor:
    def __init__(self, claude_bin: str = "claude") -> None:
        self.claude_bin = claude_bin

    def argv(self, job: Job) -> list[str]:
        tools, allowed = tools_for(job.verbs, job.test_cmd)
        argv = [self.claude_bin, "-p",
                "--model", model_alias(job.model), "--effort", job.effort,
                "--output-format", "json", "--json-schema", json.dumps(job.schema),
                "--no-session-persistence", "--max-budget-usd", f"{job.budget_usd:.2f}",
                "--permission-mode", "dontAsk", "--tools", ",".join(tools)]
        if allowed:
            argv += ["--allowedTools", ",".join(allowed)]
        if job.role:
            argv += ["--append-system-prompt", job.role]
        return argv

    def run(self, job: Job) -> JobResult:
        env = {**os.environ, "CAIRN_RUN_ID": job.run_id, "CAIRN_SUBTASK_ID": job.subtask_id}
        try:
            proc = subprocess.run(self.argv(job), input=job.prompt, cwd=job.repo, env=env,
                                  capture_output=True, text=True, timeout=job.timeout)
        except subprocess.TimeoutExpired:
            return JobResult(False, reason=f"timed out after {job.timeout}s")
        except OSError as exc:
            return JobResult(False, reason=f"could not start {self.claude_bin}: {exc}")
        return parse_result(proc.returncode, proc.stdout, job.schema)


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
        return JobResult(True, output={"status": "done", "summary": "stub", "files_changed": []})
