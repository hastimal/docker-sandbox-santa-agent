"""Telemetry bootstrap for the Santa agent.

Configuration (environment):
  SANTA_TELEMETRY_ENABLED       true/false (default false)
  OTEL_EXPORTER_OTLP_ENDPOINT   OTLP/HTTP base URL (default http://localhost:4318)
  OTEL_SERVICE_NAME             service.name resource attribute (default santa-agent)
  SANTA_RUNTIME                 sandbox.runtime attribute (default local)
  SANTA_OTLP_TIMEOUT_SECONDS    export timeout (default 5)

Only these explicit, non-sensitive values are attached to telemetry.
"""

from __future__ import annotations

import logging
import os
import uuid
from typing import Mapping

from .instrumentation import Instrumentation, NoopInstrumentation

__all__ = ["Instrumentation", "NoopInstrumentation", "setup_telemetry"]


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def setup_telemetry(
    env: Mapping[str, str] | None = None, span_exporter=None, metric_exporter=None
) -> NoopInstrumentation:
    env = os.environ if env is None else env
    if not _truthy(env.get("SANTA_TELEMETRY_ENABLED")):
        return NoopInstrumentation()
    try:
        from opentelemetry.sdk.resources import Resource

        from .metrics import SantaMetrics, build_meter_provider
        from .tracing import build_tracer_provider
    except ImportError as exc:
        print(f"⚠️  Telemetry requested but OpenTelemetry is not installed ({exc.name}); continuing without it.")
        return NoopInstrumentation()

    # Exporter errors are reported once in the mission footer, not as tracebacks.
    logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)

    endpoint = env.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "http://localhost:4318"
    timeout_s = float(env.get("SANTA_OTLP_TIMEOUT_SECONDS") or 5)
    runtime = env.get("SANTA_RUNTIME") or "local"
    resource = Resource.create({
        "service.name": env.get("OTEL_SERVICE_NAME") or "santa-agent",
        # One instance per mission: dashboards tell missions apart by this id,
        # including several missions played in one long-running game server.
        "service.instance.id": str(uuid.uuid4()),
        "sandbox.runtime": runtime,
        "deployment.environment": env.get("SANTA_ENV") or "local",
    })
    export_ms = int(env.get("SANTA_METRICS_EXPORT_INTERVAL_MS") or 60_000)
    tracer_provider, span_tracker = build_tracer_provider(resource, endpoint, timeout_s, span_exporter)
    meter_provider, metric_tracker = build_meter_provider(resource, endpoint, timeout_s, metric_exporter, export_ms)

    def shutdown() -> dict:
        for provider in (tracer_provider, meter_provider):
            try:
                provider.shutdown()
            except Exception:
                pass

        def state(tracker) -> str:
            if tracker.failures:
                return f"export failed (is the collector reachable at {endpoint}?)"
            return f"enabled → {endpoint}"

        return {"traces": state(span_tracker), "metrics": state(metric_tracker)}

    def flush() -> None:
        """Push spans and metrics now (used by the game between gifts)."""
        for provider in (tracer_provider, meter_provider):
            try:
                provider.force_flush(timeout_millis=int(timeout_s * 1000))
            except Exception:
                pass

    instrumentation = Instrumentation(
        tracer=tracer_provider.get_tracer("santa_agent"),
        metrics=SantaMetrics(meter_provider.get_meter("santa_agent")),
        base_attrs={"service.name": resource.attributes["service.name"], "sandbox.runtime": runtime},
        on_shutdown=shutdown,
    )
    instrumentation.flush = flush
    return instrumentation
