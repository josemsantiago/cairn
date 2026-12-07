# Cairn

**Coordinated Agents with Inspectable, Replayable Nodes.** An orchestrator you call
from Claude Code. Its own code, not the AI model, decides what each agent does, so
every run can be reproduced, audited, and explained.

You type `/cairn fix the login bug, update docs, write a test`. Cairn turns that into
a checklist you confirm, plans and routes the work, runs each piece as its own
sandboxed Claude Code session, has your tests and an independent reviewer check every
result, and delivers a draft pull request with a signed record of every decision.
A person always reviews and merges.

Created by Jose Santiago Echevarria as part of their research work. Licensed for use
by AidFinder; any other use requires a license agreement. See
[Authorship and license](#authorship-and-license).

---

## Quick start

```bash
git clone https://github.com/josemsantiago/cairn.git && cd cairn
pip install -e .            # Python 3.11+
cairn install-skill         # adds /cairn to Claude Code for you (--project for the repository)
gh auth login               # for draft pull requests
cairn doctor                # checks claude, git, gh, the sandbox, AWS, Jira, Confluence, Slack
```

Then, in Claude Code, inside a git repository:

```
/cairn fix the login bug, update docs, write a test
```

Claude Code shows the plan, its checklist, and the commands it will run, asks you to
confirm, starts the run in the background, and reports back with the result and the
link to the draft.

Assistants that work in this repository read [CLAUDE.md](CLAUDE.md) or
[AGENTS.md](AGENTS.md). The guide they follow to run Cairn for you is
[cairn/data/operator.md](cairn/data/operator.md); `install-skill` installs it beside
the skill, so it is available in every repository.

## What happens when you type /cairn

| Step | What happens | What is saved |
|---|---|---|
| 1. Plan | The task becomes a checklist, one line per requirement in your words. Each requirement maps to exactly one subtask, or the plan stops. Subtasks are ordered into waves. | The plan and checklist, in the plan cache and the ledger |
| 2. Size and route | Each subtask's reach is estimated from the repository, and the routing rules pick an agent and a model. | A signed route decision with every candidate and score |
| 3. Write | Each subtask runs as its own `claude -p` session in the run's git worktree, with only the tools its agent is allowed. | The session's result in the journal |
| 4. Check | Your tests and checks, plus a read-only reviewer session, must agree. A reject gets one rework with the reasons; a second goes to a person. | A signed gate decision with each verdict and reason |
| 5. Accept | After the last wave, a final gate checks every checklist item against the whole change, and the tests must pass on that final tree. | A signed gate decision per run |
| 6. Deliver | The exact tree that was tested and reviewed is committed to `cairn/<run-id>` and, with `--draft-pr`, opened as a draft against your branch. | A signed delivery decision |
| 7. Report | Claude Code shows the verdicts, cost, and decision ids; Jira, Slack, and Confluence get the outcome if configured. | Nothing new |

Your checkout and your Claude Code session are never touched: each run works in its
own worktree. Uncommitted changes in your checkout are not part of a run.

## Commands

| Command | What it does |
|---|---|
| `/cairn <task>` | In Claude Code: plan, confirm, run, report |
| `cairn plan "<task>" [--json]` | Checklist, subtasks, waves, agents, models, sizes, and commands. Launches nothing |
| `cairn run "<task>" --test-cmd CMD` | Plan, route, launch, check, record, and deliver |
| `  --check CMD`, `--setup CMD` | More gate checks such as lint or typecheck; an install step for the fresh worktree |
| `  --draft-pr`, `--jira KEY`, `--slack`, `--confluence SPACE` | Deliver and report |
| `  --budget-usd 5`, `--band B` | The run's cost cap, retries included; a size override |
| `  --sandbox container --image IMG` | Run the gate commands in a container instead of the OS sandbox |
| `cairn log` / `cairn stop` | Progress so far; end the current session and stop |
| `cairn run --resume ID [--accept s1]` | Continue a stopped run; a person may accept a rejected subtask |
| `cairn show [ID]` / `cairn explain ID` | A run's decisions; why one was made, in plain words |
| `cairn verify-ledger [--pubkey F]` | Re-check every hash and signature |
| `cairn doctor` / `cairn discover --aws` | Check every connection; list repositories and the AWS account, read-only |

Commands that work on a repository take `--repo DIR`; `discover` takes `--root DIR`.

## Configuration

Settings a team shares go in `cairn.toml` at the repository root. Flags win over the
file. A full example is in [`examples/cairn.toml`](examples/cairn.toml).

```toml
[run]
test_cmd = "pnpm test"
checks = ["pnpm run typecheck", "pnpm run lint"]
setup = "pnpm install --frozen-lockfile"
draft_pr = true

[notify]
slack = true
confluence_space = "ENG"
```

Tokens never go in the file; they come from your environment. The file cannot turn
the sandbox off, open the network, or pass environment variables to agent code; only
your own flags can. `cairn plan` shows the commands the file sets before you approve
a run.

## Connections

| Service | How Cairn signs in | What Cairn does |
|---|---|---|
| Claude Code | Your Claude Code login, or Bedrock with your AWS settings | Runs one headless session per subtask and per review |
| GitHub | `gh auth login` | Pushes `cairn/<run-id>` and opens a draft pull request. Never merges |
| Jira | `ATLASSIAN_URL`, `ATLASSIAN_EMAIL`, `ATLASSIAN_API_TOKEN` | Comments the outcome and checklist, links the pull request |
| Confluence | The same Atlassian token | Publishes a page per run outcome with every gate's explanation |
| Slack | `SLACK_WEBHOOK_URL`, or `SLACK_BOT_TOKEN` with a channel | Posts one message per outcome |
| AWS | Your AWS CLI or SDK credentials, including SSO | Read-only account discovery; Bedrock for Claude when you use it |

Agents never see these tokens. Rate limits are retried with backoff on every call; a
write is never repeated after a server error, so nothing posts twice, and every notice
is keyed by run and outcome so a resumed run does not post again.

## Sandboxes: which to use when

An agent that can edit a repository and run its tests can run any code it likes, so
Cairn contains that code instead of trusting a narrower rule. The agents' own sessions
always run their commands in Claude Code's sandbox. The commands Cairn runs itself
(tests, checks, setup) run in one of these:

| Sandbox | Use it for | Why |
|---|---|---|
| Seatbelt (`sandbox-exec`) | Everyday runs on a Mac (the default) | Instant, no image, your installed tools |
| bubblewrap | Everyday runs on Linux (the default) | The same, and the mechanism Claude Code uses for agent commands |
| Container (Podman or Docker) | Matching CI, CI and shared build machines, a VM boundary on a Mac, unattended runs | A pinned toolchain from the repository's image, resource limits, a read-only root |

Every sandbox applies the same policy: writes only to the run's worktree, temp folders,
and Cairn's own cache; no reading your credentials, tokens, shell history, `.env`
files, or Cairn's state; no network and no local sockets unless you pass
`--test-network`. A self-test must fail to read Cairn's state before a run starts.
Without a sandbox, a run refuses to start unless you pass `--no-sandbox`. Podman is
preferred over Docker because it runs without a root daemon; with Docker, Cairn never
mounts the Docker socket, your home folder, or its state into the container.

What else protects the run, and what it does not protect against, is in
[SECURITY.md](SECURITY.md).

## Explainability

Every decision (plan, route, gate, delivery) is written as one row before the action
it allows, hash-chained to the row before it and signed with an Ed25519 key kept
outside the repository.

```bash
cairn show                          # a run's decisions in order
cairn explain run-7f3a:route:s2:1   # why, in plain words, from the stored numbers
cairn verify-ledger                 # every hash and signature, plus the key's fingerprint
```

An explanation is filled from the stored numbers by a fixed template, never written by
a model, so it cannot drift from the decision. A factor is called decisive only if,
without it, the winner would lose its lead.

## What Cairn claims, stated honestly

- **The control plane is deterministic; the model is not.** Scheduling, routing,
  gating, and delivery are pure functions of their inputs and the policy version. What
  a model returns is captured and replayed on resume, never regenerated. That gives
  you reproducibility of a recorded run, which is weaker than making a fresh run
  deterministic, and Cairn does not claim the latter.
- **Explanations are faithful to the policy layer, not to a model's reasoning.** They
  explain why Cairn chose an agent or passed a gate, not why a model wrote what it wrote.
- **Containment is structural.** Outside text never decides what runs, agent code runs
  sandboxed, and merge, deploy, delete, and install always need a person. Detection
  (quarantine) is a tripwire on top, not the protection.
- **The routing margin is an escalation signal, not a probability.**

## Architecture

`cairn/` is plain Python with three core dependencies (pydantic, cryptography, PyYAML).

| Area | Modules |
|---|---|
| Decide | `planner` (checklist, subtasks, waves, plan cache), `router` (versioned policy, integer scores), `codegraph` (Python call graph), `run/sizing` (reach from git, any language) |
| Execute | `run` (Claude Code executor, run loop, sandbox, state, notifications), `verify` (fail-closed gate), `security` (autonomy rules, quarantine, capabilities), `retry`, `govern` (budget, kill switch) |
| Record | `ledger` (signed hash chain, provenance graph, erasure), `durable` (journal and replay), `explain` (templates, faithfulness audit), `memory`, `observe` (OpenTelemetry spans) |
| Connect | `integrations` (GitHub, Jira, Slack, Confluence), `triggers` (cron and webhooks, the CVE and SLO workflows), `discover` (repositories, AWS), `providers` (Anthropic, OpenAI, Bedrock), `doctor` |

State lives outside the repository in `~/.local/state/cairn/<repo>-<hash>/`, readable
only by you (`CAIRN_STATE_DIR` moves it): the ledger, journal, plan cache, memory,
signing key, run logs, worktrees, and cache. Design decisions and their reasons are in
[docs/DECISIONS.md](docs/DECISIONS.md), the research behind them in
[docs/RESEARCH.md](docs/RESEARCH.md), and what is next in
[docs/ROADMAP.md](docs/ROADMAP.md).

## Development

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

The suite never calls a model; a fake `claude` and stub clients stand in. Sandbox tests
run where `sandbox-exec`, `bwrap`, or a container runtime with `python:3.11-slim` is
present, and are skipped elsewhere. One test enforces the project's own writing-style
rules on its documentation.

## Authorship and license

Cairn was created by **Jose Santiago Echevarria** as part of their research work on
deterministic, auditable orchestration of AI coding agents. See [AUTHORS.md](AUTHORS.md).

Copyright (c) 2026 Jose Santiago Echevarria. All rights reserved. AidFinder is licensed
to use, copy, and modify Cairn for its internal purposes under the terms in
[LICENSE](LICENSE). Any other use, including by any other person or organization,
redistribution, or offering Cairn as a service, requires a separate written license
agreement with the author. Contact: jose.santiago.echevarria@outlook.com

## Acknowledgements

Wave scheduling over capability tags follows an idea from leerie. The research Cairn
draws on is cited in [docs/RESEARCH.md](docs/RESEARCH.md).
