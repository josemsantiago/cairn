"""A typed, validated orchestration graph.

Nodes and edges are typed (types.NodeKind / EdgeKind). The graph refuses
dangling edges at insert time, so a malformed plan fails before it schedules
anything rather than halfway through a run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from ..errors import GraphError
from ..types import EdgeKind, NodeKind


@dataclass(frozen=True)
class Node:
    id: str
    kind: NodeKind
    attrs: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    kind: EdgeKind


class Graph:
    def __init__(self) -> None:
        self._nodes: dict[str, Node] = {}
        self._edges: list[Edge] = []

    def add_node(self, node: Node) -> Node:
        if node.id in self._nodes:
            raise GraphError(f"duplicate node id: {node.id}")
        self._nodes[node.id] = node
        return node

    def add_edge(self, src: str, dst: str, kind: EdgeKind) -> Edge:
        for end in (src, dst):
            if end not in self._nodes:
                raise GraphError(f"edge references unknown node: {end}")
        if src == dst and kind is EdgeKind.DEPENDS_ON:
            raise GraphError(f"self-dependency on {src}")
        edge = Edge(src, dst, kind)
        self._edges.append(edge)
        return edge

    def node(self, node_id: str) -> Node:
        try:
            return self._nodes[node_id]
        except KeyError:
            raise GraphError(f"unknown node: {node_id}") from None

    @property
    def nodes(self) -> list[Node]:
        return [self._nodes[i] for i in sorted(self._nodes)]

    @property
    def edges(self) -> list[Edge]:
        return list(self._edges)

    def node_ids(self) -> list[str]:
        return sorted(self._nodes)

    def edges_of_kind(self, kind: EdgeKind) -> list[Edge]:
        return [e for e in self._edges if e.kind is kind]

    def dependency_adjacency(self) -> dict[str, list[str]]:
        """dst -> sorted list of nodes it depends on (via DEPENDS_ON edges).

        A DEPENDS_ON edge src->dst means dst depends on src, so src must run
        first. We return, per node, the predecessors it waits on.
        """
        deps: dict[str, set[str]] = {i: set() for i in self._nodes}
        for e in self._edges:
            if e.kind is EdgeKind.DEPENDS_ON:
                deps[e.dst].add(e.src)
        return {k: sorted(v) for k, v in deps.items()}

    def subgraph(self, node_ids: Iterable[str]) -> "Graph":
        keep = set(node_ids)
        g = Graph()
        for i in sorted(keep):
            g.add_node(self._nodes[i])
        for e in self._edges:
            if e.src in keep and e.dst in keep:
                g.add_edge(e.src, e.dst, e.kind)
        return g
