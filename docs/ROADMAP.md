# Roadmap

What exists, and what it grows into. The MVP is the load-bearing spine plus one
real trigger; everything else hangs off interfaces already in place.

## Phase 0 — the spine (done)

Built and tested (122 tests). Each module sits behind a typed interface.

- **Graph + scheduler** — typed graph, Kahn waves, Tarjan cycle detection. Deterministic.
- **Decision ledger + provenance** — append-only, hash-chained, HMAC-committed sensitive
  payloads with crypto-shredding, Ed25519 signing, queryable by run/subtask/node/trace.
- **Router** — rules-first, versioned policy; integer sub-scores; records candidates, margin,
  rule version. Pure function of its inputs.
- **Explanation + faithfulness** — deterministic templated explanations; ablation-based
  decisive factors; intervention auditor that reconstructs the winner.
- **Providers** — one port over Anthropic / OpenAI / Bedrock / a deterministic stub; integer
  cost accounting; keys from env or args.
- **Security** — quarantine (injection flagging + spotlighting), fail-closed autonomy tiers,
  capability manifests loaded from `~/.claude/agents` + an authored overrides file.
- **Verify gate** — dense, fail-closed, heterogeneous verifiers read by verdict token; Cohen's κ.
- **Style gate** — deterministic prose + test-smell linting; the codebase passes its own gate.
- **Durable runner** — journaled replay + idempotency keys, behind a port.
- **Integrations** — GitHub + Jira ports with in-memory stubs (draft-only for security); thin
  real adapters with a transport seam.
- **CVE trigger** — advisory → quarantine → route → gate → draft PR → ledger + explanation,
  idempotent and injection-aware.

## Phase 1 — live-wire and harden  (software done; infra remains)

Done: the trigger/event bus, cron scheduling, the SRE cron trigger, budget +
kill-switch guardrails, and gated live-smoke tests for the provider adapters.
Remaining (infra, not code): a real sandbox GitHub/Jira account run, the
gVisor/microVM upgrade, the egress proxy, and the secrets broker.

Original scope:

- Real GitHub/Jira adapters exercised against a sandbox account; contract tests behind a flag.
- The **SRE cron trigger** (scheduled SLO verification → Jira incident + optional draft
  remediation) — the second trigger, reusing the CVE machinery.
- A **trigger/event bus**: cron + webhook ingestion (GitHub, Jira automation, advisory feeds).
- Autonomy guardrails that bite: per-run dollar/step ceilings, a kill-switch that revokes the
  scoped token, canary + auto-rollback for anything world-changing.
- Sandboxing upgrade: container → gVisor/microVM for acting workers; default-deny egress proxy;
  a secrets broker so the agent host holds no long-lived credentials.
- Provider live smoke tests (one real call per provider, gated, not in the default suite).

## Phase 2 — grounding and environment awareness  (done)

Done: the code knowledge graph (blast-radius grounding the router's difficulty),
the classify -> decompose -> schedule planner with a content-addressed plan cache,
and read-only environment discovery (repos, agent bench, tools, AWS behind a port).
Remaining refinement: deeper planner/code-graph coupling (map a subtask's files to
symbols for a per-subtask band) and live AWS discovery against a real account.

Original scope:

- **Code knowledge graph** (tree-sitter / code-property-graph): symbols, calls, imports,
  blast-radius. Feeds the router's difficulty signal and the planner's decomposition.
- **Environment discovery** ("the designer"): read-only inventory of repos, the agent bench,
  MCP tools, CI, and an AWS account (IAM read-only) → the capability catalog the router uses.
- Planner/decomposition phase (classify → decompose → schedule) writing plans into the graph,
  with a content-addressed **plan cache** for replay.

## Phase 3 — memory, scale, and evidence  (memory + observability done)

Done: persistent memory (episodes -> per-agent reliability -> routing, with a
staleness guard) and typed OTel-GenAI decision spans joined to the ledger.
Remaining: swapping the journaled runner for Temporal and SQLite for a graph DB
(both already behind ports), evaluation against SWE-bench Pro + a κ gold set, and
the faithfulness-ground-truth research below.

Original scope:

- **Persistent memory**: learn from PR outcomes and past plans to bias routing; temporal
  memory graph with retrieval + forgetting and stale-memory guards.
- Swap the journaled runner for **Temporal** and the SQLite graph for an embedded graph DB,
  behind the same ports.
- **Eval harness** against SWE-bench Pro (contamination-resistant) and a private held-out set;
  router baselines ("always mid", "best single"); gate κ against a human gold set.
- The open research question the hostile review named: **faithfulness ground-truth pairs for
  routing/gate decisions** — no benchmark exists; building one is publishable.

## Phase 4 — run from Claude Code  (done)

- `/cairn` skill and `cairn plan | run | log | stop | show | explain | doctor | discover`.
- Each subtask as a sandboxed `claude -p` session in the run's own worktree; state
  outside the repository; a guarded journal; delivery as a draft PR against the base.
- Checklist planning with a final acceptance gate; one rework per rejected subtask;
  retries with backoff for transient failures; size estimated from the repository.
- Jira comments and PR links, Slack messages, Confluence run pages; `cairn.toml`.
- Checked live end to end, including a crash and resume.

Also done: `--sandbox container` (Podman or Docker) for the commands Cairn runs, with
the repository's image, no network, no capabilities, and a read-only root. A third
end-to-end review (concurrent runs, stop and resume under load, trigger retries) is
fixed and tested: ledger appends in one transaction, a per-run lock, journal-before-
charge, journaled trigger decisions, a tainted-run marker, Ctrl-C cleanup.

Next: a live run against real Jira, Confluence, and Slack workspaces; the signing key in
a key manager; a model-backed decomposer behind the existing hook, with the coverage
check kept; a bubblewrap run on Linux CI; and, for the unattended CVE and SLO workflows,
running each whole agent session in a throwaway container.

## Deferred deliberately

Multi-repo run groups, a web UI for the ledger, and a full A2A endpoint layer wait until the
single-repo, single-trigger path is proven in real use.
