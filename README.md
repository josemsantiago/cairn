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
`durable` (a journaled step runner — replay, swappable for Temporal), `integrations`
(Jira + GitHub behind ports, draft-only for security writes), `triggers` (the trigger/
event bus with cron, plus the SRE-cron and CVE-to-branch flows), `govern` (budget
ceilings + kill switch), `codegraph` (a Python code knowledge graph with blast-radius),
`planner` (classify → decompose → schedule, with a plan cache), `memory` (run outcomes
feeding routing, with a staleness guard), `observe` (typed OTel-GenAI decision spans),
`discover` (read-only environment inventory), and `eval` (determinism, cost, and
injection red-team meters).

## Status

Phases 0–3 of the roadmap are implemented and tested (the spine, the CVE and SRE
triggers with guardrails, the code knowledge graph and planner, and memory +
observability), plus `cairn run`, which executes planned waves through headless Claude
Code sessions and was checked live on a small repository. What remains is infrastructure and evidence, not core design: a real
sandbox GitHub/Jira run, the microVM/egress/secrets hardening, swapping the journaled
runner for Temporal and SQLite for a graph DB (both behind ports), and evaluation
against SWE-bench Pro. See `docs/ROADMAP.md` for status, `docs/DECISIONS.md` for the
rationale, and `docs/RESEARCH.md` for the cited basis.

## Using Cairn from Claude Code

```bash
pip install -e .
cairn install-skill            # writes .claude/skills/cairn/SKILL.md; --user for every project
```

In Claude Code, type `/cairn fix the login bug, update docs, write a test`. The skill
has Claude Code run:

```bash
cairn plan "<task>" --json                          # waves, agent and model per subtask; launches nothing
cairn run "<task>" --test-cmd "pytest -q" --draft-pr --json   # plan, route, launch, check, deliver
cairn show [run-id]                                  # the run's decisions in order
cairn explain <decision-id>                          # why one decision was made
cairn run --resume <run-id>                          # continue a stopped run from its journal
```

`cairn run` launches each subtask as a headless session, `claude -p`, with the routed
model, the agent's instructions appended to the system prompt, and `--permission-mode
dontAsk`. Tools come from the agent's permission scope: read and edit tools, plus the one
test command for agents that edit. A session cannot commit, push, or open a pull
request, and each one is capped at its share of `--budget-usd`. Each result is checked
by the test command and by a separate read-only reviewer session; the gate needs both,
so without `--test-cmd` every result waits for a person. A failed wave stops the run.
With `--draft-pr` (and a clean working tree), a fully passed run is committed to
`cairn/<run-id>`, pushed, and opened as a draft pull request with `gh`; branch, push,
and draft are reversible, so the autonomy rules allow them once the gate has passed.
Merging always waits for a person. Without the flag, changes stay in the working tree.

State lives in `.cairn/` in the repository, which is ignored by git: `cairn.db` (ledger,
journal, plan cache, memory), `signing.key` (mode 0600) and `signing.pub`. Creating
`.cairn/STOP` stops a run before its next session.

## Running the tests

```bash
python3.11 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
.venv/bin/python -m pytest
```
