import pytest

from cairn.errors import CycleError, GraphError
from cairn.graph import Graph, Node, topological_waves
from cairn.types import EdgeKind, NodeKind


def _chain(*ids):
    g = Graph()
    for i in ids:
        g.add_node(Node(i, NodeKind.SUBTASK))
    return g


def test_waves_are_layers_of_independent_nodes():
    g = _chain("a", "b", "c", "d")
    g.add_edge("a", "c", EdgeKind.DEPENDS_ON)  # c depends on a
    g.add_edge("b", "c", EdgeKind.DEPENDS_ON)  # c depends on b
    g.add_edge("c", "d", EdgeKind.DEPENDS_ON)  # d depends on c
    assert topological_waves(g) == [["a", "b"], ["c"], ["d"]]


def test_scheduling_is_a_pure_function_of_the_graph():
    g = _chain("z", "y", "x")
    g.add_edge("x", "y", EdgeKind.DEPENDS_ON)
    g.add_edge("y", "z", EdgeKind.DEPENDS_ON)
    assert topological_waves(g) == topological_waves(g) == [["x"], ["y"], ["z"]]


def test_cycle_is_reported_with_its_nodes():
    g = _chain("a", "b")
    g.add_edge("a", "b", EdgeKind.DEPENDS_ON)
    g.add_edge("b", "a", EdgeKind.DEPENDS_ON)
    with pytest.raises(CycleError) as e:
        topological_waves(g)
    assert set(e.value.cycle) == {"a", "b"}


def test_dangling_edge_is_refused_at_insert():
    g = _chain("a")
    with pytest.raises(GraphError):
        g.add_edge("a", "ghost", EdgeKind.DEPENDS_ON)
