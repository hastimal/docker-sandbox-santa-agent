"""Metrics setup and the Santa metric instruments.

Labels are deliberately low-cardinality (service, status, city, reason);
gift IDs and recipients only appear in traces.
"""

from __future__ import annotations

import time

from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.metrics import Meter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    MetricExporter,
    MetricExportResult,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource

# Real (unpadded) latencies are sub-millisecond to seconds.
DURATION_BUCKETS = (0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1, 5, 10, 30)


class TrackingMetricExporter(MetricExporter):
    """Wraps an exporter and remembers whether any export failed."""

    def __init__(self, inner: MetricExporter):
        super().__init__(
            preferred_temporality=inner._preferred_temporality,
            preferred_aggregation=inner._preferred_aggregation,
        )
        self.inner = inner
        self.failures = 0
        self.exported = 0

    def export(self, metrics_data, timeout_millis: float = 10_000, **kwargs) -> MetricExportResult:
        try:
            result = self.inner.export(metrics_data, timeout_millis=timeout_millis, **kwargs)
        except Exception:
            result = MetricExportResult.FAILURE
        if result == MetricExportResult.SUCCESS:
            self.exported += 1
        else:
            self.failures += 1
        return result

    def force_flush(self, timeout_millis: float = 10_000) -> bool:
        return self.inner.force_flush(timeout_millis)

    def shutdown(self, timeout_millis: float = 30_000, **kwargs) -> None:
        self.inner.shutdown(timeout_millis=timeout_millis, **kwargs)


def build_meter_provider(
    resource: Resource, endpoint: str, timeout_s: float, exporter: MetricExporter | None = None,
    export_interval_ms: int = 60_000,
) -> tuple[MeterProvider, TrackingMetricExporter]:
    inner = exporter or OTLPMetricExporter(endpoint=f"{endpoint.rstrip('/')}/v1/metrics", timeout=timeout_s)
    tracking = TrackingMetricExporter(inner)
    # Long interval: a mission is short, and shutdown() flushes the final values.
    reader = PeriodicExportingMetricReader(tracking, export_interval_millis=export_interval_ms)
    views = [View(instrument_name="santa_*_duration_seconds",
                  aggregation=ExplicitBucketHistogramAggregation(DURATION_BUCKETS))]
    return MeterProvider(resource=resource, metric_readers=[reader], views=views), tracking


class SantaMetrics:
    def __init__(self, meter: Meter):
        c = meter.create_counter
        h = meter.create_histogram
        self.missions = c("santa_missions_total", description="Santa missions run")
        self.gifts_planned = c("santa_gifts_planned_total", description="Gifts planned")
        self.gifts_delivered = c("santa_gifts_delivered_total", description="Gifts delivered")
        self.gifts_failed = c("santa_gifts_failed_total", description="Gifts that failed")
        self.inventory_checks = c("santa_inventory_checks_total", description="Inventory checks")
        self.weather_checks = c("santa_weather_checks_total", description="Weather checks")
        self.delivery_attempts = c("santa_delivery_attempts_total", description="Delivery attempts")
        self.service_failures = c("santa_service_failures_total", description="Negative service results")
        self.mission_duration = h("santa_mission_duration_seconds", unit="s", description="Mission duration")
        self.gift_duration = h("santa_gift_duration_seconds", unit="s", description="Per-gift processing duration")
        self.service_duration = h("santa_service_duration_seconds", unit="s", description="Service call duration")
        self.delivery_retries = c("santa_delivery_retries_total", description="Delivery retries")
        self.gifts_retried = c("santa_gifts_retried_total", description="Gifts that needed at least one retry")
        self.chaos_injections = c("santa_chaos_injections_total", description="Chaos effects injected")
        # Each mission is its own OTel service instance (Prometheus `instance` label).
        # This gauge marks when each instance finished, so dashboards can select
        # the latest mission with `and on(instance)` instead of mixing runs.
        self.mission_last_run = meter.create_gauge(
            "santa_mission_last_run_timestamp_seconds", unit="s",
            description="Unix time the mission finished (one series per mission instance)")
        self._service_counters = {
            "inventory": self.inventory_checks,
            "weather": self.weather_checks,
            "delivery": self.delivery_attempts,
        }

    def record_service(self, service: str, seconds: float, ok: bool, city: str, reason: str | None) -> None:
        status = "ok" if ok else "failed"
        self._service_counters[service].add(1, {"city": city, "status": status})
        self.service_duration.record(seconds, {"service": service, "status": status, "city": city})
        if not ok:
            self.service_failures.add(1, {"service": service, "city": city, "reason": reason or "unknown"})

    def record_gift(self, seconds: float, city: str, delivered: bool, reason: str | None, retries: int = 0) -> None:
        status = "delivered" if delivered else "failed"
        self.gift_duration.record(seconds, {"city": city, "status": status})
        if delivered:
            self.gifts_delivered.add(1, {"city": city})
        else:
            self.gifts_failed.add(1, {"city": city, "reason": reason or "unknown"})
        if retries:
            self.gifts_retried.add(1, {"city": city, "outcome": status})

    def record_retry(self, city: str, reason: str | None) -> None:
        self.delivery_retries.add(1, {"city": city, "reason": reason or "unknown"})

    def record_chaos(self, service: str, effect: str, city: str) -> None:
        self.chaos_injections.add(1, {"service": service, "reason": effect, "city": city})

    def record_mission_started(self, scenario: str) -> None:
        # Marks this instance as the newest mission as soon as it starts, so a
        # mission played step by step (the game) shows up live as "Latest mission".
        self.mission_last_run.set(time.time(), {"scenario": scenario, "status": "running"})

    def record_mission(self, seconds: float, planned: int, failed: int, scenario: str = "happy-path",
                       status: str | None = None) -> None:
        status = status or ("success" if failed == 0 else "partial")
        self.missions.add(1, {"status": status, "scenario": scenario})
        self.gifts_planned.add(planned)
        self.mission_duration.record(seconds, {"status": status, "scenario": scenario})
        self.mission_last_run.set(time.time(), {"scenario": scenario, "status": status})
