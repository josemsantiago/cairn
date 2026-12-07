# Security

## What Cairn protects

Cairn runs AI agents that edit code and run commands, and it decides whether their
work is good enough to ship. The protections are about one question: can the code
being judged influence the judgment, or reach anything it should not?

| Risk | What stops it |
|---|---|
| Agent code forges a verdict | State lives outside the repository; agent code is sandboxed away from it; the journal refuses rows it did not write; the ledger is hash-chained and signed |
| Agent code steals credentials | The OS sandbox and Claude Code's sandbox refuse reads of `~/.ssh`, `~/.aws`, gh and cloud logins, token files, and untracked secret files; commands get an environment without your tokens; no network by default |
| Agent code persists or spreads | Writes go only to the run's worktree, temp folders, and Cairn's own cache folder, never your home's shared caches; no local sockets such as Docker or DNS; every command's process group ends with it |
| Agent code hijacks Cairn's git | Git is pinned to the folder recorded at worktree creation, with no hooks or filesystem monitors; a changed `.git` link stops the run |
| A late change slips past review | What is committed must be the exact tree that was tested and reviewed |
| A second driver corrupts a run | One process holds the run's lock; a resume of a run still going is refused; the ledger appends in one transaction, so two runs on one repository take turns |
| A forged journal row is replayed | The journal refuses rows it did not write, marks the run tainted, and refuses to resume it |
| A change runs code once pushed | Changes to CI, hooks, agent settings, CODEOWNERS, or `cairn.toml` are committed locally and need a person to push |
| The reviewer is misled | The diff is read with `--text`, fenced with a random id, never truncated (too big goes to a person); reviewer instructions come only from your own agents folder |
| A repository steers the sessions | Sessions load only your user settings, no MCP connectors, no auto memory, and the repository's CLAUDE.md as text from the starting commit; `cairn.toml` cannot turn the sandbox off, open the network, or pass environment variables, and `cairn plan` shows the commands it sets before you approve a run |
| Outside text steers a run | Ticket and advisory text is quarantined, fenced, and never drives a decision; untrusted input makes autonomy stricter |
| Anything is merged, deployed, or deleted unattended | Never: those always need a person |

## What it does not protect against

- **No sandbox.** If you pass `--no-sandbox`, agent code runs with your full access.
  Without `sandbox-exec` (macOS), bubblewrap (Linux), or `--sandbox container`, runs
  refuse to start otherwise. A container shares the host kernel on Linux; for code you
  have no reason to trust at all, run Cairn itself inside a VM.
- **Your own allow rules.** Sessions load your user settings, so a broad allow rule of
  yours widens what agents may run, inside the sandbox.
- **Network you allow.** `--test-network` lets agent code reach the network.
- **A determined model writing subtly wrong code.** The gate needs your tests and an
  independent reviewer to agree; it reduces this risk, it does not remove it. A person
  reviews and merges every pull request.
- **The signing key on a shared machine.** It is yours, mode 0600, outside the
  repository. Keeping it in a key manager is the next step.

## How this was checked

Two independent security reviews attacked the run path with working exploits: a test
helper forging the reviewer's verdict, a rewritten `.git` link running code outside the
sandbox, Docker and DNS through local sockets, a planted build-cache file, a non-ASCII
folder name disabling the profile, and a leftover process changing files after review.
Each is fixed, and each exploit is now a test that must stay blocked
(`tests/test_isolation.py`).

A third review ran two runs at once, killed sessions mid-flight, resumed runs
underneath live ones, and retried trigger handlers. It found a forked hash chain, a
resume race, a paid session lost to a budget stop, and duplicated trigger decisions.
Each is fixed and tested the same way.

## Reporting a problem

Report a vulnerability privately to the author, Jose Santiago Echevarria, at
jose.santiago.echevarria@outlook.com, rather than in a public issue.
Include the version, the command, and the smallest repository that reproduces it.
