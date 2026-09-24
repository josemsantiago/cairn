from cairn.memory import Episode, Memory
from cairn.router import RouteRequest, Router, default_policy
from cairn.types import CapabilityManifest


def test_reliability_counts_passes_and_runs():
    m = Memory()
    m.record(Episode("r1", "code", "implementer", "GATE:pass", True, 1))
    m.record(Episode("r2", "code", "implementer", "GATE:reject", False, 2))
    assert m.agent_reliability("implementer") == {"runs": 2, "passes": 1}


def test_expire_ages_out_stale_memory():
    m = Memory()
    m.record(Episode("r1", "code", "implementer", "GATE:pass", True, 1))
    m.expire(before_ts=5)
    assert m.agent_reliability("implementer") == {"runs": 0, "passes": 0}
    assert m.agent_reliability("implementer", include_stale=True)["runs"] == 1


def test_memory_feeds_router_reliability():
    m = Memory()
    for i in range(5):
        m.record(Episode(f"r{i}", "code", "implementer", "GATE:pass", True, i))
    bench = {"implementer": CapabilityManifest(
        name="implementer", served=["code/write"], cost_class="mid",
        permission_scope=["edit"])}
    enriched = m.apply_reliability(bench)
    assert enriched["implementer"].reliability == {"runs": 5, "passes": 5}

    rec = Router(default_policy(), enriched).route(
        RouteRequest(run_id="r", domain="code", action="write"))
    chosen = next(c for c in rec.candidates if c.option == rec.chosen.option)
    assert chosen.sub_scores["reliability"] == 100  # 5/5 passes -> full bonus
