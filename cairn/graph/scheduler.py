"""Deterministic scheduling: cycle detection, then waves.

Two guarantees the caller can rely on:

- The same graph always yields the same waves, in the same order. Ties break on
  sorted node id, so the schedule is a pure function of the graph.
- A cycle is reported as a concrete node list, not a vague failure. We run
  Tarjan's SCC over the dependency edges; any component larger than one node is
  a cycle and raises CycleError before scheduling.

This is scheduling determinism. It says nothing about what a model returns at a
node — that is captured and replayed, never regenerated (see durable.runner).
"""

from __future__ import annotations

from ..errors import CycleError
from .model import Graph


def strongly_connected_components(adjacency: dict[str, list[str]]) -> list[list[str]]:
    """Tarjan's SCC, iterative, deterministic order.

    `adjacency[n]` lists the nodes n points to. Components come back with their
    members sorted, and the component list is sorted by smallest member, so the
    result is stable across runs.
    """
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    counter = 0
    out: list[list[str]] = []

    def nodes_in_order() -> list[str]:
        return sorted(adjacency)

    for root in nodes_in_order():
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            node, child_i = work[-1]
            if child_i == 0:
                index[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            succ = sorted(adjacency.get(node, []))
            if child_i < len(succ):
                work[-1] = (node, child_i + 1)
                nxt = succ[child_i]
                if nxt not in index:
                    work.append((nxt, 0))
                elif nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            else:
                if low[node] == index[node]:
                    comp: list[str] = []
                    while True:
                        w = stack.pop()
                        on_stack.discard(w)
                        comp.append(w)
                        if w == node:
                            break
                    out.append(sorted(comp))
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])

    return sorted(out, key=lambda c: c[0])


def find_cycle(graph: Graph) -> list[str] | None:
    """Return one cycle's nodes if the dependency graph has any, else None."""
    deps = graph.dependency_adjacency()
    # adjacency for SCC: predecessor -> [dependents]
    forward: dict[str, list[str]] = {n: [] for n in deps}
    for node, preds in deps.items():
        for p in preds:
            forward[p].append(node)
    for comp in strongly_connected_components(forward):
        if len(comp) > 1:
            return comp
    return None


def topological_waves(graph: Graph) -> list[list[str]]:
    """Kahn's algorithm, batched into waves of mutually independent nodes.

    Wave 0 is every node with no unmet dependency; wave 1 is everything freed by
    wave 0; and so on. Nodes within a wave are sorted and safe to run in
    parallel. Raises CycleError if the graph cannot be fully scheduled.
    """
    cycle = find_cycle(graph)
    if cycle is not None:
        raise CycleError(cycle)

    deps = graph.dependency_adjacency()
    remaining = {n: set(preds) for n, preds in deps.items()}
    scheduled: set[str] = set()
    waves: list[list[str]] = []

    while len(scheduled) < len(remaining):
        ready = sorted(
            n for n, preds in remaining.items()
            if n not in scheduled and preds <= scheduled
        )
        if not ready:
            # Unreachable given the cycle check passed; kept as a hard invariant.
            stuck = sorted(set(remaining) - scheduled)
            raise CycleError(stuck)
        waves.append(ready)
        scheduled.update(ready)

    return waves
