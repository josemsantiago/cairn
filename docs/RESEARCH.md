# Research basis

Cairn's design is grounded in a survey of the last ~10 months (Dec 2025 – Sep 2026)
of agent-systems research and shipped practice, run as two fleets of web-grounded
agents and then attacked by an adversarial reviewer who verified every citation
below resolves to a real paper or product. Where the research contradicts a
convenient design choice, we followed the research. The findings that shaped each
subsystem, with sources.

## The one finding everything rests on

**An agent's stated reason is not reliable evidence of why it acted.** Plausible
prose can coexist with near-zero causal influence on the decision; one 2026
intervention study found concept alignment raises the probability of a real causal
effect by only ~8% over baseline. Machine-checkable conclusions (an explicit
verdict tag) cut conclusion-to-action inconsistency from ~22% to ~1%.

- Concept alignment ≠ causal grounding: https://arxiv.org/abs/2609.23065
- Faithfulness gap in agents; verdict tags fix the measurement: https://arxiv.org/abs/2606.00476
- Causal attribution for agentic decisions: https://arxiv.org/pdf/2609.06445

**What Cairn does.** Explanations render deterministically from the recorded
scores, never from model narration; "decisive factors" are defined by ablation, a
checkable counterfactual; decisions carry a machine-checkable `verdict_token`, and
the gate reads the token, never prose.

## Determinism means a replayable control plane, not a deterministic model

The 2026 consensus: "deterministic agent" means a deterministic, replayable control
plane around inherently non-deterministic model calls. Bitwise-reproducible LLM
output is possible only with batch-invariant kernels you don't control over a hosted
API, so seed/`system_fingerprint` are explicitly best-effort.

- Two-layer model (deterministic workflow, non-deterministic activity): https://temporal.io/blog/of-course-you-can-build-dynamic-ai-agents-with-temporal
- Defeating nondeterminism in LLM inference: https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/
- Seed is best-effort: https://developers.openai.com/cookbook/examples/reproducible_outputs_with_the_seed_parameter

**What Cairn does.** Scheduling, routing, and gates are pure functions; model
output is captured and replayed by a journaled runner (a port over Temporal/DBOS/
Restate for later). We claim replay + scheduling determinism and say so plainly —
not new-run model determinism.

## Graph engineering, and why leerie's graph "isn't a graph"

The field separates the *execution/plan graph* (a control-flow DAG, LangGraph-style)
from the *state/knowledge graph* (a persistent, queryable, evolving store). leerie
had the first, thrown away each run; the critique that "the graph is just not a
graph" targets the missing second.

- Graph engineering as a discipline: https://arxiv.org/pdf/2608.21156
- LangGraph compiled StateGraph baseline: https://docs.langchain.com/oss/python/langgraph/overview
- Scheduler-theoretic DAG determinism: https://arxiv.org/pdf/2604.11378
- PROV-AGENT (W3C PROV for agent workflows): https://arxiv.org/abs/2508.02866

**What Cairn does.** A deterministic plan/schedule DAG (Kahn/Tarjan) plus a
persistent, typed provenance graph in the ledger. The code knowledge graph and
memory graph (below) extend the second kind.

## Routing is a cost lever, not a quality moat

The best-controlled 2026 benchmark shows learned and commercial routers frequently
fail to beat the single best model (OpenRouter auto reported at −24.7%). The
deterministic-friendly SOTA is label-plus-policy routing that adds models without
retraining and explains itself from the routing computation.

- LLMRouterBench (routers barely beat best single model): https://arxiv.org/html/2601.07206v1
- Arch-Router (policy-aligned, explainable): https://arxiv.org/abs/2506.16655
- Topaz (explanation generated from the routing computation): https://arxiv.org/html/2604.03527v1

**What Cairn does.** A rules-first, versioned policy table; no learned classifier in
v1; routing treated as a cost/permission lever; the route explained from its own
integer sub-scores. `decision_margin` is an escalation signal, not calibrated
confidence.

## Failures are specification/verification gaps; self-grading is unsafe

~79% of multi-agent failures are specification, coordination, or verification
problems, not model-capability limits, and LLM-as-judge is "reliable but not valid"
— single-judge gating is unsafe. The move is to verification-gated completion by a
heterogeneous panel.

- MAST failure taxonomy: https://arxiv.org/abs/2503.13657
- LLM-as-judge reliable-not-valid: https://arxiv.org/abs/2606.19544
- Verify-gated completion as admission control: https://arxiv.org/abs/2605.17998

**What Cairn does.** A dense, fail-closed gate that requires passes from more than
one model family and reads verdict tokens; a Cohen's-κ helper for calibration
against a gold set.

## Security: contain the agent, don't trust it

An autonomous coding agent is an untrusted, prompt-injectable executor. OWASP now
ships two standards for this, and a production indirect-injection attack (Mozilla
0DIN, Jun 2026) turned a benign-looking README into a `curl|bash` credential
exfil invisible to static analysis.

- OWASP Top 10 for Agentic Applications (ASI01–ASI10): https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/
- Mozilla 0DIN indirect injection in coding agents: https://www.helpnetsecurity.com/2026/06/29/mozilla-warns-of-indirect-prompt-injection-risk-in-ai-coding-agents/
- GitHub Agentic Autofix (self-validating, mandatory human merge): https://github.blog/changelog/2026-07-10-agentic-autofix-for-code-scanning-alerts-in-public-preview/

**What Cairn does.** Quarantine untrusted text (flag injection, fence it inert),
route external-content flows to review by default, fail closed on autonomy (never
autonomous for merge/deploy/delete/install, matched by family), open draft PRs only,
and drive decisions from structured fields rather than the untrusted body.

## Memory: continuity across runs, and the hard problem is forgetting

Long context solves capacity; memory solves continuity. Production factual memory
converged on bitemporal knowledge graphs with fact invalidation and provenance;
the frontier moved to *forgetting*, since stale memory is the dominant failure mode.

- Temporal knowledge graph memory (Zep/Graphiti): https://arxiv.org/abs/2501.13956
- Learning from past runs (agentic workflow memory): https://arxiv.org/abs/2409.07429
- Forgetting / memory eviction: https://mem0.ai/blog/memory-eviction-and-forgetting-in-ai-agents

**What Cairn does (roadmap).** A memory graph over the ledger that biases routing
from past outcomes, with explicit staleness guards. Deferred to Phase 3.

## Code knowledge graphs ground the work

Repo-level graphs (symbols, calls, imports, data flow) improve agent code edits, but
not unconditionally — dense or misused graphs can hurt ("the navigation paradox"),
so anchoring must be deterministic and scoped. MIT CSAIL's Breakpoint builds
difficulty from the real call graph, the clearest signal that code-graph structure,
not token context, is the right substrate.

- Breakpoint (call-graph-engineered eval, MIT CSAIL/Andreas): https://arxiv.org/abs/2506.00172
- Code Graph Model (CGM): https://arxiv.org/abs/2505.16901
- LocAgent (graph-guided localization): https://aclanthology.org/2025.acl-long.426/
- How much static structure do code agents need: https://arxiv.org/pdf/2606.26979

**What Cairn does (roadmap).** A code knowledge graph (stdlib `ast` first,
tree-sitter/CPG later) feeding the router's difficulty signal and change-impact
reasoning. Phase 2.

## Model portability and durable execution: what to build on

Provider portability settled into a three-layer shape (gateway wire format →
typed app SDK with a `providerOptions` escape hatch → neutral standards). Durable
execution became the defining production requirement for long-running agents.

- LiteLLM routing/failover: https://docs.litellm.ai/docs/routing
- Anthropic structured outputs / portable constrained decoding: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- Bedrock Converse (AWS unified interface + guardrails): https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_ConverseStream.html
- Temporal for agents: https://docs.temporal.io/ai
- Durable execution ≠ checkpointing: https://www.diagrid.io/blog/checkpoints-are-not-durable-execution-why-langgraph-crewai-google-adk-and-others-fall-short-for-production-agent-workflows

**What Cairn does.** A provider port preserving per-provider structured output and
billing mode; a journaled runner behind a port so Temporal/DBOS drops in later.

## Standards, autonomy, and infra integration

Interop consolidated under the Linux Foundation's Agentic AI Foundation (MCP for
tools, A2A for agent-to-agent, OpenTelemetry GenAI for traces). Autonomy is treated
as a per-action continuum with kill-switches distinct from circuit breakers; AWS
codified agent identity, discovery, and Cedar-based policy.

- Agentic AI Foundation: https://www.linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-agentic-ai-foundation
- MCP 2026-07-28 spec: https://blog.modelcontextprotocol.io/posts/2026-07-28/
- OpenTelemetry GenAI conventions (still pre-1.0): https://opentelemetry.io/blog/2026/genai-observability/
- AWS Agentic AI Lens (agent identity/permissions): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec03.html
- Kill-switch vs circuit breaker: https://runtimeai.io/blog/2026-05-12-kill-switch.html

**What Cairn does.** OTel GenAI spans and MCP/A2A adoption are on the roadmap;
capability manifests and fail-closed autonomy are in place now; AWS read-only
discovery and Cedar-style policy are Phase 2.

## Stylometry: lint, don't detect

Statistical AI-detection is dead as a gate (~39% on edited text, near-random after
one paraphrase). What survives is deterministic linting against a characterized
"AI slop" feature list, plus documented, fixable LLM test smells.

- Perplexity/burstiness detection fails: https://www.pangram.com/blog/why-perplexity-and-burstiness-fail-to-detect-ai
- Vale + vale-llm-slop enforcement pattern: https://github.com/Syntaf/vale-llm-slop
- LLM-generated test smells: https://arxiv.org/abs/2410.10628

**What Cairn does.** A deterministic prose + test-smell linter with named rules and
lines, enforced on Cairn's own code by a test.

## Honest caveats the review forced

- Determinism is replay + scheduling, not new-run model determinism.
- Explanations are faithful to the policy layer, not to a model's hidden reasoning.
- The verifier gate needs heterogeneous families; agreement among correlated
  same-family judges overstates accuracy exactly when they share a blind spot.
- `decision_margin` is not calibrated confidence.

## Open research question worth chasing

No benchmark exists for the *faithfulness of explanations for routing/gate
decisions* — the existing faithfulness metrics are QA-task-only and near-chance
off-domain. Building ground-truth intervention pairs for orchestration decisions is
a publishable contribution, and Cairn's deterministic policy layer is a clean
substrate for it.
