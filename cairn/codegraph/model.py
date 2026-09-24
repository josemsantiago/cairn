"""A code knowledge graph: symbols and the relations between them.

This is the persistent, queryable graph the critique asked for — not a per-run
plan DAG. Nodes are code symbols (module, class, function, method); edges are
`contains`, `imports`, `calls`, and `extends`. The one query that earns its keep
for orchestration is `blast_radius`: everything transitively affected by changing
a symbol, which grounds the router's difficulty signal in real structure instead
of a guess.

Call resolution is name-based and therefore an over-approximation (a call to
`run()` links to every `run` in the repo). That is deliberate: for blast radius an
upper bound is the safe direction, and precise resolution needs type inference the
MVP does not attempt. Swap in a tree-sitter or type-aware extractor behind the same
graph later.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Symbol:
    id: str        # "func:pkg/mod.py:foo", "class:pkg/mod.py:Bar", "module:pkg/mod.py"
    kind: str      # module | class | function | method
    name: str
    file: str
    lineno: int


class CodeGraph:
    def __init__(self) -> None:
        self._symbols: dict[str, Symbol] = {}
        self._edges: list[tuple[str, str, str]] = []
        self._by_name: dict[str, list[str]] = {}

    def add_symbol(self, sym: Symbol) -> None:
        if sym.id not in self._symbols:
            self._symbols[sym.id] = sym
            self._by_name.setdefault(sym.name, []).append(sym.id)

    def add_edge(self, src: str, dst: str, kind: str) -> None:
        self._edges.append((src, dst, kind))

    def symbol(self, sym_id: str) -> Symbol | None:
        return self._symbols.get(sym_id)

    def by_name(self, name: str) -> list[str]:
        return sorted(self._by_name.get(name, []))

    @property
    def symbols(self) -> list[Symbol]:
        return [self._symbols[i] for i in sorted(self._symbols)]

    def file_symbols(self, file: str) -> list[Symbol]:
        return sorted((s for s in self._symbols.values() if s.file == file),
                      key=lambda s: s.id)

    def callees(self, sym_id: str) -> list[str]:
        return sorted({d for s, d, k in self._edges if k == "calls" and s == sym_id})

    def callers(self, sym_id: str) -> list[str]:
        return sorted({s for s, d, k in self._edges if k == "calls" and d == sym_id})

    def blast_radius(self, sym_id: str) -> set[str]:
        """Every symbol that transitively calls `sym_id` — the change's reach."""
        seen: set[str] = set()
        queue = deque([sym_id])
        while queue:
            current = queue.popleft()
            for caller in self.callers(current):
                if caller not in seen:
                    seen.add(caller)
                    queue.append(caller)
        return seen


def impact(graph: CodeGraph, symbol_ids: list[str]) -> set[str]:
    """Union of blast radii for a set of changed symbols."""
    out: set[str] = set()
    for sid in symbol_ids:
        out |= graph.blast_radius(sid)
    return out


def change_summary(graph: CodeGraph, symbol_ids: list[str]) -> dict:
    """Countable signals a router can turn into a difficulty band.

    `fan_out` is the size of the blast radius — the real structural signal the
    router should band on, in place of a guess.
    """
    impacted = impact(graph, symbol_ids)
    files = {s.file for sid in symbol_ids if (s := graph.symbol(sid))}
    files |= {s.file for iid in impacted if (s := graph.symbol(iid))}
    return {"files": len(files), "fan_out": len(impacted),
            "impacted": sorted(impacted)}
