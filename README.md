# Cairn

A deterministic, explainability-first orchestrator for software-engineering agents.

Cairn is a successor to [leerie](https://github.com/enricai/leerie). leerie's core
instinct is right — the program owns control flow, the model only writes at nodes —
and Cairn keeps it. What Cairn adds is the part leerie leaves out: a queryable record
of *why* every decision was made, a real router, model portability, scheduled and
event-driven work, and a security boundary that assumes the agent is holding
untrusted input.

The name is the point. A cairn is an append-only stack of stones that marks a path.
The decision ledger is exactly that, and it is the product.

## What Cairn claims, stated honestly

The hardest thing to get right here is not the engineering — it's not overselling it.
So, precisely:

- **The control plane is deterministic; the model is not.** Scheduling, routing, gates,
  and merges are pure functions of their inputs and the policy version. The same plan
  always schedules into the same waves; the same request under the same policy always
  routes the same way. What a model returns at a node is *captured and replayed*, never
  regenerated — that gives you reproducibility of a recorded run, which is a different
  and weaker thing than making a fresh run on a novel task deterministic. Cairn does not
  pretend to the latter (over a hosted API you don't control batching, so bit-identical
  model output isn't available anyway).

- **Explanations are faithful to the policy layer, not to a model's hidden reasoning.**
  Every routing and gate decision is rendered from the integer scores that actually
  drove it — by a template, with no LLM narration step. "Decisive factors" are computed
  by ablation: a factor is decisive if zeroing it erases the winner's lead, which is a
  counterfactual you can check. A separate auditor verifies that claim by intervention.
  This is sound because the decision function is deterministic; it says nothing about a
  model's internals, and it doesn't claim to.

- **Untrusted input is contained architecturally, not trusted behaviorally.** Triggers
  read Jira tickets, GitHub issues, and CVE advisories — attacker-controlled text — while
  agents can write branches and PRs. That is the lethal trifecta. Cairn quarantines
  external text, and any flow carrying it is review-gated by default; world-changing
  verbs (merge, deploy, delete, install) are never autonomous.

## Architecture

The heart (`cairn/`):

- `canon` — canonical serialization + content hashing. Refuses floats; the ledger's
  tamper-evidence depends on stable bytes.
- `graph` — a typed graph and a deterministic scheduler (Kahn waves, Tarjan cycle
  detection). Ported from leerie's soundest idea.
- `ledger` — the append-only, hash-chained decision store. Queryable by run/subtask/
  node/trace. Sensitive payloads are encrypted per-record and can be *shredded* (delete
  the key) without breaking the chain — an audit trail that still honors erasure.
- `router` — rules-first, versioned policy. Scores candidates on integer sub-scores and
  records candidates, margin, and rule version. No learned classifier: routing is a cost
  and permission lever, and the evidence says a learned router barely beats the best
  single model on quality.
- `explain` — deterministic explanation rendering + an intervention-based faithfulness
  auditor.

The modules around it: `providers` (one interface over Anthropic / OpenAI / Bedrock /
a deterministic stub, BYO key), `security` (quarantine, capability manifests, autonomy
enforcement), `verify` (a dense, fail-closed gate that reads verdict tokens from
heterogeneous verifiers), `style` (deterministic prose and test-smell linting),
`durable` (a journaled step runner — replay, swappable for Temporal; a guarded mode
refuses rows it did not write), `integrations` (GitHub and Jira behind ports, draft-only
for security writes, plus Slack and Confluence for run reports), `retry` (one backoff
policy for every transient failure), `run` (the Claude Code executor, the run loop,
sizing, sandboxing, state, and notifications), `doctor` (read-only connection checks),
`triggers` (the trigger/
event bus with cron, plus the SRE-cron and CVE-to-branch flows), `govern` (budget
ceilings + kill switch), `codegraph` (a Python code knowledge graph with blast-radius),
`planner` (classify → decompose → schedule, with a plan cache), `memory` (run outcomes
feeding routing, with a staleness guard), `observe` (typed OTel-GenAI decision spans),
`discover` (read-only inventory of repositories and, through boto3 or the AWS CLI, the
AWS account), and `eval` (determinism, cost, and injection red-team meters).

## Status

Phases 0–3 of the roadmap are implemented and tested (the spine, the CVE and SRE
triggers with guardrails, the code knowledge graph and planner, and memory +
observability), plus `cairn run`, which executes planned waves through sandboxed
headless Claude Code sessions with retries, one rework per rejected subtask, a final
checklist gate, and delivery as a draft pull request. It was checked live end to end on
a small repository, including a crash and resume. Jira, Slack, and Confluence clients
are tested against fakes; a live run against real Atlassian and Slack workspaces is
next. What remains beyond that is infrastructure and evidence, not core design:
key-manager storage for the signing key, swapping the journaled runner for Temporal and
SQLite for a graph DB (both behind ports), and evaluation against SWE-bench Pro. See
`docs/ROADMAP.md`, `docs/DECISIONS.md`, and `docs/RESEARCH.md`.

## Using Cairn from Claude Code

```bash
pip install -e .
cairn install-skill        # adds /cairn for you; --project installs it into the repository
cairn doctor               # read-only check of claude, git, gh, the sandbox, AWS, Jira, Confluence, Slack
```

In Claude Code, type `/cairn fix the login bug, update docs, write a test`. Claude Code
shows Cairn's plan and its checklist (one line per requirement), asks you to confirm,
then starts the run in the background and reports back. You approve the `cairn run`
command itself, so you see exactly which test and check commands will run.

```bash
cairn plan "<task>" --json                     # checklist, subtasks, waves, agents, models; launches nothing
cairn run "<task>" --test-cmd "pytest -q" --draft-pr     # plan, route, launch, check, deliver
cairn log [run-id]                             # progress so far
cairn stop                                     # end the current session and stop
cairn run --resume <run-id> [--accept s1]      # continue; a person may accept a rejected subtask
cairn show [run-id]                            # the run's decisions in order
cairn explain <decision-id>                    # why one decision was made
cairn verify-ledger                            # re-check every hash and signature
```

Settings a team shares go in `cairn.toml` at the repository root (see
`examples/cairn.toml`): the test command, extra checks such as lint and typecheck, a
setup step such as `pnpm install --frozen-lockfile`, the budget, and where to report.
Flags win over the file. Tokens never go in the file; they come from the environment.

What a run does:

- **Plans.** The task becomes a checklist, one line per requirement in your words. Each
  requirement maps to exactly one subtask, or the plan stops before anything runs. Each
  subtask's size is estimated from the repository (files that mention the names it
  uses, and for Python, how far the call graph reaches), which picks the model.
- **Works in its own worktree.** The run gets branch `cairn/<run-id>` cut from your
  current commit, in a git worktree outside your checkout, so your checkout and your
  Claude Code session are never touched. Uncommitted changes are not part of the run.
- **Launches each subtask as `claude -p`** with the routed model, your agent's
  instructions plus the repository's CLAUDE.md (read once from the starting commit),
  only your own user settings, no MCP connectors, `--permission-mode dontAsk`, edits
  scoped to the worktree, and Bash limited to the test and check commands.
- **Gates each subtask** with your test command and checks plus a read-only reviewer
  session, which must agree. A reject gets one rework with the reasons; a second reject
  stops the run for a person. Test results are cached by tree, so an unchanged tree is
  never re-tested. After the last wave, a final gate checks every checklist item
  against the whole change.
- **Delivers.** On a full pass the work is committed to its branch; with `--draft-pr`
  it is pushed and opened as a draft against the branch you started from. A change to
  CI, hooks, or agent settings is committed but not pushed: a person reviews and pushes
  it. Merging always waits for a person.
- **Retries what is transient.** Overloaded or rate-limited sessions, GitHub and Jira
  rate limits, and network errors on push are retried with exponential backoff and
  jitter, up to three tries, each charged to the budget. If they persist the run stops
  without recording the failed step, so `--resume` tries it again.
- **Reports** with `--jira KEY` (a comment and a link to the PR), `--slack`, and
  `--confluence SPACE` (a page with every gate's explanation). Each outcome is posted
  once, even across resumes.

## What contains the agents

An agent that can edit a repository and run its tests can run any code it likes, so
Cairn contains that code rather than trusting a narrower rule:

- Cairn's state lives outside the repository, in `~/.local/state/cairn/<repo>-<hash>/`
  (mode 0700; `CAIRN_STATE_DIR` moves it): the ledger, journal, plan cache, memory,
  signing key, and run logs.
- Agent sessions run their Bash in Claude Code's sandbox; the test, check, and setup
  commands run in the OS sandbox (`sandbox-exec` on macOS, bubblewrap on Linux). Both
  refuse reads of `~/.ssh`, `~/.aws`, gh and cloud logins, token files, shell history,
  untracked secret files such as `.env`, and Cairn's state; writes go only to the
  worktree, temp folders, and Cairn's own cache folder (never the shared caches in your
  home, where a planted file would run the next time you use that tool); the worktree's
  `.git` link and Cairn's state cannot be written; there is no network and no local
  socket (Docker, DNS) unless you pass `--test-network`. Paths reach the sandbox as
  parameters, and a self-test must fail to read Cairn's state before a run starts.
  Without a sandbox, a run refuses to start unless you pass `--no-sandbox`.
- Sessions and commands get an allowlisted environment, without your GitHub, Jira,
  Slack, or AWS tokens; only your own `--pass-env` flags add to it, never `cairn.toml`.
  Cairn's own git and gh calls are pinned to the git folder recorded when the worktree
  was created, run no hooks or filesystem monitors, and stop if the `.git` link changes.
- The journal refuses any row it did not write itself during the run, so code under
  review cannot forge a verdict. What is committed must be the exact tree that was
  tested and reviewed, so a process a test leaves behind cannot add a file afterwards;
  every command's process group ends with it.
- The reviewer sees the change with `--text`, inside a fence with a random id, so a
  `.gitattributes` line or a fake closing tag cannot hide or end it. A change too big
  for one review goes to a person.

See `SECURITY.md` for what this does and does not protect against.

## Running the tests

```bash
python3.11 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
.venv/bin/python -m pytest
```

The suite never calls a model; a fake `claude` and stub clients stand in. The sandbox
tests run where `sandbox-exec` or `bwrap` exists and are skipped elsewhere.
