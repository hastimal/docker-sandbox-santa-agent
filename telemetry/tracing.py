"""Tracing setup: TracerProvider exporting spans over OTLP/HTTP."""

from __future__ import annotations

from typing import Any

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult


class TrackingSpanExporter(SpanExporter):
    """Wraps an exporter and remembers whether any export failed."""

    def __init__(self, inner: SpanExporter):
        self.inner = inner
        self.failures = 0
        self.exported = 0

    def export(self, spans) -> SpanExportResult:
        try:
            result = self.inner.export(spans)
        except Exception:  # never let telemetry break the mission
            result = SpanExportResult.FAILURE
        if result == SpanExportResult.SUCCESS:
            self.exported += len(spans)
        else:
            self.failures += 1
        return result

    def shutdown(self) -> None:
        self.inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self.inner.force_flush(timeout_millis)


def build_tracer_provider(
    resource: Resource, endpoint: str, timeout_s: float, exporter: SpanExporter | None = None
) -> tuple[TracerProvider, TrackingSpanExporter]:
    inner: Any = exporter or OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces", timeout=timeout_s)
    tracking = TrackingSpanExporter(inner)
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(tracking))
    return provider, tracking
