from cairn.observe import Tracer
from cairn.router import RouteRequest, Router, default_policy
from cairn.types import CapabilityManifest


def _route():
    caps = {"implementer": CapabilityManifest(
        name="implementer", served=["code/write"], cost_class="mid",
        permission_scope=["edit"])}
    return Router(default_policy(), caps).route(
        RouteRequest(run_id="t1", domain="code", action="write", trace_id="t1"))


def test_decision_span_carries_the_why_and_joins_by_trace():
    rec = _route()
    seen = []
    span = Tracer(sink=seen.append).decision_span(rec)
    assert span.trace_id == "t1"
    assert span.attributes["cairn.verdict"] == "ROUTE:implementer"
    assert "cairn.margin" in span.attributes
    assert span.attributes["gen_ai.operation.name"] == "invoke_agent"
    assert seen == [span]


def test_ndjson_export_is_one_line_per_span():
    tr = Tracer()
    tr.span("a", trace_id="x")
    tr.span("b", trace_id="x")
    assert len(tr.to_ndjson().splitlines()) == 2
