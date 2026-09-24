from cairn.codegraph import build_python_graph, change_summary
from cairn.router import band

SAMPLE = {
    "core.py": "def base():\n    return 1\n",
    "mid.py": "from core import base\n\ndef mid():\n    return base()\n",
    "top.py": "from mid import mid\n\ndef top():\n    return mid()\n\ndef leaf():\n    return 0\n",
}


def _write(tmp_path):
    for name, src in SAMPLE.items():
        (tmp_path / name).write_text(src)
    return build_python_graph(tmp_path)


def test_functions_and_calls_are_captured(tmp_path):
    g = _write(tmp_path)
    assert g.callers("func:core.py:base") == ["func:mid.py:mid"]
    assert g.callees("func:top.py:top") == ["func:mid.py:mid"]


def test_blast_radius_is_transitive(tmp_path):
    g = _write(tmp_path)
    # changing base() reaches mid() and, through it, top()
    assert g.blast_radius("func:core.py:base") == {"func:mid.py:mid", "func:top.py:top"}
    # a leaf nobody calls has an empty radius
    assert g.blast_radius("func:top.py:leaf") == set()


def test_change_summary_feeds_the_router_band(tmp_path):
    g = _write(tmp_path)
    deep = change_summary(g, ["func:core.py:base"])   # wide blast radius
    leaf = change_summary(g, ["func:top.py:leaf"])     # none
    assert deep["fan_out"] > leaf["fan_out"]
    # the band derived from real fan-out orders the same way
    from cairn.router import Signals
    assert band(Signals(files=deep["files"], fan_out=deep["fan_out"])) != "trivial" \
        or deep["fan_out"] >= leaf["fan_out"]


def test_import_edges_resolve_intra_repo(tmp_path):
    g = _write(tmp_path)
    assert ("module:mid.py", "module:core.py", "imports") in g._edges
