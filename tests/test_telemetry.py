"""Telemetry tests using in-memory exporters (no collector, Prometheus or Tempo needed).

Skipped automatically when OpenTelemetry is not installed.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from santa_agent.coordinator import SantaCoordinator
from services import DeliveryService, InventoryService, WeatherService
from telemetry import NoopInstrumentation, setup_telemetry

try:
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader  # noqa: F401
    from opentelemetry.sdk.trace.export import SpanExportResult
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.sdk.metrics.export import MetricExporter, MetricExportResult

    HAVE_OTEL = True
except ImportError:  # pragma: no cover
    HAVE_OTEL = False

DATA = Path(__file__).resolve().parent.parent / "data"
ENABLED = {"SANTA_TELEMETRY_ENABLED": "true", "SANTA_RUNTIME": "docker-sandbox"}


def run_mission(obs, inventory=None, weather=None):
    return SantaCoordinator(
        inventory=inventory or InventoryService.from_file(DATA / "inventory.json"),
        weather=weather or WeatherService.from_file(DATA / "weather.json"),
        delivery=DeliveryService(),
        out=lambda *_: None,
        instrumentation=obs,
    ).run(DATA / "gifts.json")


class DisabledTelemetryTests(unittest.TestCase):
    def test_disabled_by_default(self):
        self.assertIsInstance(setup_telemetry({}), NoopInstrumentation)
        self.assertFalse(setup_telemetry({"SANTA_TELEMETRY_ENABLED": "false"}).enabled)

    def test_mission_works_without_telemetry(self):
        obs = setup_telemetry({})
        s = run_mission(obs)
        self.assertEqual((s.planned, s.delivered, s.failed), (12, 12, 0))
        self.assertEqual(obs.shutdown(), {"traces": "disabled", "metrics": "disabled"})


if HAVE_OTEL:

    class CapturingMetricExporter(MetricExporter):
        """Keeps every exported batch in memory."""

        def __init__(self):
            super().__init__()
            self.batches = []

        def export(self, metrics_data, timeout_millis=10_000, **kwargs):
            self.batches.append(metrics_data)
            return MetricExportResult.SUCCESS

        def force_flush(self, timeout_millis=10_000):
            return True

        def shutdown(self, timeout_millis=30_000, **kwargs):
            pass

        def points(self):
            """{metric_name: [(attributes, value_or_count, sum)]} from the last batch."""
            out = {}
            for rm in self.batches[-1].resource_metrics:
                for sm in rm.scope_metrics:
                    for m in sm.metrics:
                        for p in m.data.data_points:
                            value = getattr(p, "value", None)
                            if value is None:
                                value = p.count
                            out.setdefault(m.name, []).append((dict(p.attributes), value, getattr(p, "sum", None)))
            return out

    class FailingSpanExporter(InMemorySpanExporter):
        def export(self, spans):
            return SpanExportResult.FAILURE


@unittest.skipUnless(HAVE_OTEL, "opentelemetry not installed")
class TracingTests(unittest.TestCase):
    def setUp(self):
        self.spans = InMemorySpanExporter()
        self.metrics = CapturingMetricExporter()
        self.obs = setup_telemetry(ENABLED, span_exporter=self.spans, metric_exporter=self.metrics)
        self.summary = run_mission(self.obs)
        self.status = self.obs.shutdown()

    def test_span_hierarchy(self):
        spans = self.spans.get_finished_spans()
        by_name = {}
        for s in spans:
            by_name.setdefault(s.name, []).append(s)
        self.assertEqual(len(by_name["santa.mission"]), 1)
        self.assertEqual(len(by_name["gift.process"]), 12)
        for name in ("inventory.check", "weather.check", "delivery.execute"):
            self.assertEqual(len(by_name[name]), 12, name)

        mission = by_name["santa.mission"][0]
        gift_ids = {g.context.span_id for g in by_name["gift.process"]}
        for g in by_name["gift.process"]:
            self.assertEqual(g.parent.span_id, mission.context.span_id)
        for name in ("inventory.check", "weather.check", "delivery.execute"):
            for s in by_name[name]:
                self.assertIn(s.parent.span_id, gift_ids)
        self.assertEqual(len({s.context.trace_id for s in spans}), 1)

    def test_span_attributes(self):
        spans = {s.name: s for s in self.spans.get_finished_spans()}
        mission = spans["santa.mission"].attributes
        self.assertEqual(mission["mission.gifts_planned"], 12)
        self.assertEqual(mission["sandbox.runtime"], "docker-sandbox")
        gift = spans["gift.process"].attributes
        for key in ("gift.id", "gift.recipient", "gift.city", "gift.item", "gift.priority", "gift.status"):
            self.assertIn(key, gift)
        self.assertIn("inventory.available", spans["inventory.check"].attributes)
        self.assertIn("inventory.stock_remaining", spans["inventory.check"].attributes)
        for key in ("weather.condition", "weather.temperature", "weather.delivery_safe"):
            self.assertIn(key, spans["weather.check"].attributes)
        for key in ("delivery.success", "delivery.status"):
            self.assertIn(key, spans["delivery.execute"].attributes)
        self.assertEqual(spans["santa.mission"].resource.attributes["service.name"], "santa-agent")

    def test_no_sensitive_env_in_spans(self):
        for s in self.spans.get_finished_spans():
            for key in list(s.attributes) + list(s.resource.attributes):
                self.assertNotRegex(key.lower(), r"token|secret|password|proxy|key$")

    def test_metrics(self):
        p = self.metrics.points()
        total = lambda name: sum(v for _, v, _ in p[name])  # noqa: E731
        self.assertEqual(total("santa_missions_total"), 1)
        self.assertEqual(total("santa_gifts_planned_total"), 12)
        self.assertEqual(total("santa_gifts_delivered_total"), 12)
        self.assertEqual(total("santa_inventory_checks_total"), 12)
        self.assertEqual(total("santa_weather_checks_total"), 12)
        self.assertEqual(total("santa_delivery_attempts_total"), 12)
        self.assertNotIn("santa_gifts_failed_total", p)
        self.assertEqual(total("santa_mission_duration_seconds"), 1)  # histogram count
        self.assertEqual(total("santa_gift_duration_seconds"), 12)
        self.assertEqual(total("santa_service_duration_seconds"), 36)
        self.assertGreater(p["santa_mission_duration_seconds"][0][2], 0)  # real elapsed sum

    def test_metric_labels_low_cardinality(self):
        for name, points in self.metrics.points().items():
            for attrs, _, _ in points:
                self.assertTrue(set(attrs) <= {"service", "status", "city", "reason", "outcome", "scenario"}, (name, attrs))

    def test_status_reported(self):
        self.assertTrue(self.status["traces"].startswith("enabled"))
        self.assertTrue(self.status["metrics"].startswith("enabled"))

    def test_dashboard_support_metrics(self):
        """The dashboard selects the latest mission by this gauge, and slow cities by `city`."""
        import time

        p = self.metrics.points()
        (attrs, value, _), = p["santa_mission_last_run_timestamp_seconds"]
        self.assertEqual(attrs, {"scenario": "happy-path", "status": "success"})
        self.assertAlmostEqual(value, time.time(), delta=60)
        cities = {a["city"] for a, _, _ in p["santa_service_duration_seconds"]}
        self.assertEqual(cities, {"Austin", "Houston", "Dallas", "Chicago"})


@unittest.skipUnless(HAVE_OTEL, "opentelemetry not installed")
class FailureTelemetryTests(unittest.TestCase):
    def test_failures_recorded(self):
        metrics = CapturingMetricExporter()
        spans = InMemorySpanExporter()
        obs = setup_telemetry(ENABLED, span_exporter=spans, metric_exporter=metrics)
        weather = WeatherService({"Austin": {"condition": "Clear", "delivery_safe": True},
                                  "Houston": {"condition": "Rain", "delivery_safe": True},
                                  "Dallas": {"condition": "Windy", "delivery_safe": True},
                                  "Chicago": {"condition": "Blizzard", "delivery_safe": False}})
        s = run_mission(obs, weather=weather)
        obs.shutdown()
        self.assertEqual((s.delivered, s.failed), (9, 3))
        p = metrics.points()
        self.assertEqual(sum(v for _, v, _ in p["santa_gifts_failed_total"]), 3)
        failures = {(a["service"], v) for a, v, _ in p["santa_service_failures_total"]}
        self.assertEqual(failures, {("weather", 3), ("delivery", 3)})
        errored = [x for x in spans.get_finished_spans() if not x.status.is_ok]
        self.assertEqual(sum(1 for x in errored if x.name == "gift.process"), 3)

    def test_export_failure_does_not_break_mission(self):
        obs = setup_telemetry(ENABLED, span_exporter=FailingSpanExporter(), metric_exporter=CapturingMetricExporter())
        s = run_mission(obs)
        status = obs.shutdown()
        self.assertEqual((s.planned, s.delivered, s.failed), (12, 12, 0))
        self.assertIn("export failed", status["traces"])

    def test_unreachable_collector(self):
        env = {**ENABLED, "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:9", "SANTA_OTLP_TIMEOUT_SECONDS": "1"}
        obs = setup_telemetry(env)
        s = run_mission(obs)
        status = obs.shutdown()
        self.assertEqual(s.delivered, 12)
        self.assertIn("export failed", status["traces"])


if __name__ == "__main__":
    unittest.main()
