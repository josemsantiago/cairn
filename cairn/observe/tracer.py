"""Structured decision spans, joined to the ledger by trace_id.

The observability the ask called for: not stream dumps, but typed spans following
the OpenTelemetry GenAI conventions (`gen_ai.*`), plus the one thing that standard
does not model — *why* a route or gate went the way it did. A decision span
carries the verdict, the winning option, the margin, and the rule, so the trace
answers "why was subtask X routed here" without opening a log file.

The tracer is self-contained (in-memory + NDJSON). A real OTLP exporter drops in
behind `OtelExporter`, lazily importing opentelemetry so this module never
requires it.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from ..types import DecisionRecord

_GENAI_OP = {
    "route": "invoke_agent", "gate": "execute_tool", "classify": "chat",
    "decompose": "chat", "trigger": "invoke_agent", "merge": "execute_tool",
    "remediate": "invoke_agent",
}


@dataclass(frozen=True)
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_id: Optional[str]
    attributes: dict
    ts: int


class Tracer:
    def __init__(self, sink: Optional[Callable[[Span], None]] = None) -> None:
        self._spans: list[Span] = []
        self._sink = sink
        self._counter = 0

    def span(self, name: str, *, trace_id: str, attributes: Optional[dict] = None,
             parent_id: Optional[str] = None) -> Span:
        self._counter += 1
        sp = Span(name=name, trace_id=trace_id or "no-trace",
                  span_id=f"span-{self._counter}", parent_id=parent_id,
                  attributes=attributes or {}, ts=self._counter)
        self._spans.append(sp)
        if self._sink is not None:
            self._sink(sp)
        return sp

    def decision_span(self, record: DecisionRecord) -> Span:
        attrs = {
            "gen_ai.operation.name": _GENAI_OP.get(record.decision_type.value, "chat"),
            "cairn.decision_id": record.decision_id,
            "cairn.decision_type": record.decision_type.value,
            "cairn.verdict": record.verdict_token,
        }
        if record.chosen is not None:
            attrs["cairn.chosen"] = record.chosen.option
            attrs["cairn.margin"] = record.chosen.decision_margin
        if record.model is not None:
            attrs["gen_ai.request.model"] = record.model.id
        if record.policy is not None:
            attrs["cairn.rule"] = record.policy.rule_id
            attrs["cairn.rule_version"] = record.policy.rule_version
        if record.cost.input_tokens or record.cost.output_tokens:
            attrs["gen_ai.usage.input_tokens"] = record.cost.input_tokens
            attrs["gen_ai.usage.output_tokens"] = record.cost.output_tokens
        return self.span(f"decision:{record.decision_type.value}",
                         trace_id=record.trace_id or record.run_id,
                         attributes=attrs, parent_id=record.parent_decision_id)

    @property
    def spans(self) -> list[Span]:
        return list(self._spans)

    def to_ndjson(self) -> str:
        return "\n".join(json.dumps(asdict(s), sort_keys=True) for s in self._spans)


class OtelExporter:
    """Forward spans to a real OTLP endpoint. Lazily imports opentelemetry."""

    def __init__(self, service_name: str = "cairn") -> None:
        from opentelemetry import trace  # lazy
        self._tracer = trace.get_tracer(service_name)

    def __call__(self, span: Span) -> None:
        with self._tracer.start_as_current_span(span.name) as otel_span:
            for key, value in span.attributes.items():
                otel_span.set_attribute(key, value)
