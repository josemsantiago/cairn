# Design decisions

Short records of the calls that shaped Cairn and why. Each one survived a hostile
review of the blueprint; several exist *because* of it.

## D1 — The control plane is deterministic; the model is not

leerie already had deterministic scheduling (Kahn/Tarjan). We keep it and stop there
on the honesty line: routing, gating, and merging are pure functions of their inputs
and the policy version, and model outputs are captured and replayed. Replay reproduces
a recorded run. It does not make a fresh run on a novel task deterministic, and we do
not say it does. Over a hosted API the batching that causes temperature-0 nondeterminism
is out of our hands, so model-level determinism isn't on the table regardless.

## D2 — Explanations render from scores, deterministically; no LLM narration

The blueprint's "faithful by construction" was an overclaim: narrating scores with an
LLM reintroduces the faithfulness gap it was trying to avoid. So the explanation engine
is a template over the recorded integer scores, and "decisive factors" are defined by
ablation (zero a factor; did the winner change?). This is faithful to the *policy layer*
— the deterministic function that decided. It makes no claim about a model's internal
reasoning, which lives one layer down and is separately, and only partially, auditable.

## D3 — The ledger is hash-chained but erasable (crypto-shredding)

An immutable, signed, append-only record of decisions collides with a right-to-erasure
request. We resolve it by covering a *commitment* to sensitive content in the hash chain,
not the content itself. Sensitive payloads are encrypted under a per-record key; deleting
the key erases the payload while the chain still verifies. Decision records proper stay
low-PII by design (summaries and hashes, not raw values).

The commitment is an **HMAC keyed by that same per-record key**, not a plain hash of the
plaintext. A plain hash would survive `shred()` and let anyone confirm — or brute-force,
for low-entropy content like an email — the "deleted" data by re-hashing a guess. Keying
the commitment closes that oracle: once the key is shredded, the retained commitment
reveals nothing and cannot be reproduced.

Tamper-evidence has a matching caveat. A bare hash chain catches naive edits and
deletions but not a full recompute by someone with database write access. `default_stack`
therefore signs each entry with Ed25519 by default; detection then depends on the verifier
holding the public key and anchoring the head hash somewhere the writer cannot reach.

## D4 — The router is rules-first; no learned classifier in v1

The evidence (LLMRouterBench) is that learned routers barely beat the best single model
on quality and mainly save cost. So routing is a versioned, diffable policy table scoring
candidates on integer sub-scores, and the router is a cost-and-permission lever, not a
quality moat. A learned difficulty signal can be added later as an input, never as the
decision. `decision_margin` is the gap between the top two candidates — an escalation
trigger, not calibrated confidence, and nothing treats it as confidence.

## D5 — Untrusted input is contained, not trusted

Prompt injection was the top unaddressed risk in the review, and it is real: triggers
ingest attacker-controlled text while agents can write. The security layer quarantines
external text (flags injection signals, fences it inert for prompts) and the autonomy
layer makes review the hard default for any flow carrying untrusted content. Merge,
deploy, delete, and install are never autonomous. A CVE agent opens a *draft* PR; a human
merges.

## D6 — The verification gate is dense and heterogeneous, and reads verdict tokens

Same-family judges are correlated, so their agreement overstates accuracy exactly when
they share a blind spot. The gate therefore wants verifiers from different model families,
counts passes per family, and fails closed. It reads a machine-checkable verdict token,
never parses prose — the one decision the review called well-grounded (explicit-tag
conclusion-to-action inconsistency is ~1% vs ~22% for free text).

## D7 — Durable execution is a journaled runner behind a port

Standing up Temporal in an MVP is overkill, and the review warned against offering four
overlapping engines. So the durable substrate is a small journaled step runner (replay
completed steps, run only new ones) behind a narrow port. When the scale needs it, swap
in Temporal without touching callers.

## D8 — SQLite now, a graph database when it earns it

The ledger and provenance graph run on SQLite. Graph queries over it are enough for the
MVP, and a dedicated graph database is a real operational cost. We keep the graph model
typed and the storage behind the ledger API, so moving to KùzuDB/Neo4j later is a
storage change, not a redesign.

## D9 — `~/.claude/agents/*.md` are prompts, not capability manifests

The bench of specialist subagents exists, but the markdown files are Claude Code prompts
and tool allowlists — not the cost/autonomy/reliability metadata the router needs, and not
network-addressable services. So we author a capability manifest (derived from the
front-matter plus a small overrides file) and dispatch via the mechanisms we actually have
(Task / SendMessage), reserving A2A for when real endpoints exist.

## D10 — A real code graph, separate from the plan graph

The plan/schedule DAG describes one run's control flow and is thrown away after.
The code knowledge graph is persistent and queryable: symbols and calls, with a
transitive blast-radius query. Keeping them separate is the point the critique made
— conflating "the graph the run executes" with "the graph of what exists" is the
error that made leerie's graph "not a graph." Call resolution is name-based and so
an over-approximation, which is the safe direction for blast radius; a type-aware or
tree-sitter extractor swaps in behind the same graph.

## D11 — Memory feeds routing, and forgets on purpose

Past run outcomes are recorded as episodes and read back as per-agent reliability,
which the router already weights — so an agent that has passed gets routed more,
with no re-derivation. The failure mode is stale memory, not missing memory, so
episodes carry a logical timestamp and `expire()` ages them out; reliability
excludes stale episodes. Memory ages, it does not accrete.

## D12 — Ports now, heavier backends later

The durable runner, the ledger/provenance store, and memory are behind narrow
interfaces on purpose. The runner is a journaled replay engine that a Temporal or
DBOS backend replaces without touching callers; the SQLite-backed graph stays behind
the ledger API so a graph database (KùzuDB/Neo4j) is a storage swap, not a redesign.
We ship the minimum that proves the shape and upgrade when scale demands it, rather
than standing up four engines for a tool whose predecessor's sin was over-building.

## D13 — Observability is typed decision spans, not stream dumps

Every routing decision emits an OpenTelemetry-GenAI-shaped span carrying the verdict,
the chosen option, the margin, and the rule — the "why was this chosen" the standard
does not model — joined to the ledger by trace_id. The tracer is self-contained
(in-memory + NDJSON); a real OTLP exporter drops in behind a lazy import. Logs record
what happened; these spans record why, queryably.

## D14 — Claude Code is the executor; Cairn drives

The team works in Claude Code, so `/cairn` is the way in. But the Claude Code session
you type in does not run the loop: it starts `cairn`, and Cairn launches each subtask
as its own `claude -p` session. If the session drove, a model would choose what runs
next and the run could not be replayed or audited. With Cairn driving, scheduling,
tool grants, model choice, and gating stay in code, and every launch is recorded.
Agent instructions are appended from your own agents folder rather than selected with
`--agent`, because an agent file's tool list and model would override Cairn's grants
and hide the tool that returns schema-checked JSON (found in a live run).

## D15 — Contain agent code; do not trust narrower rules

An agent that can edit a repository and run its tests can run any code: a test helper,
a package script, a hook. A security review proved this with a test helper that forged
the reviewer's verdict in the journal. Narrowing permission rules cannot fix that, so
Cairn contains the code instead: state lives outside the repository, the commands the
agents' code reaches run in the OS sandbox (Seatbelt, bubblewrap) and sessions in
Claude Code's sandbox, both without credentials, Cairn's state, or network; the journal
refuses rows it did not write; delivery runs no repository hooks and leaves CI changes
to a person. Without a sandbox a run refuses to start, unless the person opts out.

## D16 — A run works in its own worktree

Each run gets branch `cairn/<run-id>` in a git worktree outside the checkout. The
person's checkout and their Claude Code session are never touched, two runs never
collide, and the pull request targets the branch the run started from. The cost is a
setup step for repositories whose dependencies live in the tree (`--setup`).

## D17 — The task is a checklist, and the last gate checks it

Each requirement in the task becomes one checklist line in the person's words, maps to
exactly one subtask (or the plan stops), and is checked against the whole change by a
final gate that needs the tests to agree. Per-subtask gates prove each piece is right;
only this one proves nothing was left out.

## D18 — Retry what is transient, nothing else

An overloaded API, a rate limit, or a dropped connection is retried with exponential
backoff and full jitter, three tries, each charged to the budget. A schema rejection, a
blocked report, or a failing test is not: trying again would spend money and hide the
signal. A rejected subtask gets one rework with the reasons, then a person decides.
A step that keeps failing is not recorded, so resuming the run tries it again. HTTP
writes are retried only on a rate limit, so a comment never posts twice.

## D19 — Two sandboxes, chosen by where the run happens

The OS sandbox (Seatbelt, bubblewrap) is the default: instant, no image, the tools
already installed, and the same mechanism Claude Code uses for the agents' own
commands. A container (Podman first, since it has no root daemon) is the choice when
results must match CI, on shared build machines, or on a Mac for a VM boundary. It
covers the commands Cairn runs; agent sessions keep Claude Code's sandbox. The
container never gets the runtime's socket, the home folder, or Cairn's state, which a
review showed is how a container stops being a sandbox.

## D20 — One run, one driver; every decision journaled before it is charged

An end-to-end review with concurrent runs found four ways two processes could
corrupt one record: two writers forking the ledger's hash chain (each read the same
previous hash), a resume racing a run still going in the same worktree, a budget stop
losing a session that was paid for but not yet recorded, and a trigger handler
retried after a transient failure minting a second decision for the same step. The
fixes are structural, not advisory: the ledger appends inside one BEGIN IMMEDIATE
transaction; a run holds a file lock for its whole life, so a second driver is refused;
a session is journaled before its cost is charged; and every decision a trigger handler
makes is a journaled step, so a retry, crash-restart, or redelivery replays it. A
journal that was written to by anything else marks the run as tainted, and that run
can never be resumed.
