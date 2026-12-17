"""Instrumentation facade used by the Santa coordinator.

`Instrumentation` wraps mission, gift and service steps with spans, timing and
metrics. `NoopInstrumentation` has the same interface and needs no
OpenTelemetry packages, so the mission works with telemetry disabled.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Iterator


class Step:
    """Handle yielded for each instrumented step; the caller reports the outcome."""

    def __init__(self, span: Any = None):
        self.span = span
        self.ok = True
        self.reason: str | None = None
        self.seconds = 0.0
        self.retries = 0
        self.values: dict[str, Any] = {}

    def set(self, **attrs: Any) -> None:
        """Set span attributes; `__` in a keyword becomes `.` (gift__status -> gift.status)."""
        for key, value in attrs.items():
            if value is None:
                continue
            name = key.replace("__", ".")
            self.values[name] = value
            if self.span is not None:
                self.span.set_attribute(name, value)

    def result(self, ok: bool, reason: str | None = None) -> None:
        self.ok, self.reason = ok, reason


class NoopInstrumentation:
    enabled = False

    @contextmanager
    def _step(self) -> Iterator[Step]:
        step = Step()
        start = time.perf_counter()
        try:
            yield step
        finally:
            step.seconds = time.perf_counter() - start

    def mission(self, planned: int, scenario: str = "happy-path"):
        return self._step()

    def gift(self, gift: Any):
        return self._step()

    def service(self, service: str, operation: str, city: str, attempt: int | None = None):
        return self._step()

    def chaos(self, service: str, effect: str, city: str) -> None:
        pass

    def retry(self, city: str, reason: str | None) -> None:
        pass

    def shutdown(self) -> dict:
        return {"traces": "disabled", "metrics": "disabled"}


class Instrumentation(NoopInstrumentation):
    enabled = True

    def __init__(self, tracer: Any, metrics: Any, base_attrs: dict[str, str], on_shutdown=None):
        self.tracer = tracer
        self.metrics = metrics
        self.base_attrs = base_attrs
        self._on_shutdown = on_shutdown

    @contextmanager
    def _span(self, name: str, attrs: dict) -> Iterator[Step]:
        from opentelemetry.trace import Status, StatusCode

        with self.tracer.start_as_current_span(name, attributes={**self.base_attrs, **attrs}) as span:
            step = Step(span)
            start = time.perf_counter()
            try:
                yield step
            finally:
                step.seconds = time.perf_counter() - start
                span.set_attribute("duration.seconds", step.seconds)
                if not step.ok:
                    span.set_status(Status(StatusCode.ERROR, step.reason or "failed"))

    @contextmanager
    def mission(self, planned: int, scenario: str = "happy-path") -> Iterator[Step]:
        attrs = {"mission.gifts_planned": planned, "chaos.scenario": scenario}
        with self._span("santa.mission", attrs) as step:
            yield step
        failed = int(step.values.get("mission.gifts_failed", 0))
        self.metrics.record_mission(step.seconds, planned, failed, scenario)

    @contextmanager
    def gift(self, gift: Any) -> Iterator[Step]:
        attrs = {
            "gift.id": gift.gift_id,
            "gift.recipient": gift.recipient,
            "gift.city": gift.city,
            "gift.item": gift.gift,
            "gift.priority": gift.priority.value,
        }
        with self._span("gift.process", attrs) as step:
            yield step
        self.metrics.record_gift(step.seconds, gift.city, step.ok, step.reason, step.retries)

    @contextmanager
    def service(self, service: str, operation: str, city: str, attempt: int | None = None) -> Iterator[Step]:
        attrs = {"santa.service": service, "gift.city": city}
        if attempt is not None:
            attrs["delivery.attempt"] = attempt
        with self._span(f"{service}.{operation}", attrs) as step:
            yield step
        self.metrics.record_service(service, step.seconds, step.ok, city, step.reason)

    def chaos(self, service: str, effect: str, city: str) -> None:
        from opentelemetry import trace

        trace.get_current_span().add_event("chaos.injected", {"chaos.service": service, "chaos.effect": effect})
        self.metrics.record_chaos(service, effect, city)

    def retry(self, city: str, reason: str | None) -> None:
        from opentelemetry import trace

        trace.get_current_span().add_event("delivery.retry", {"retry.reason": reason or "unknown"})
        self.metrics.record_retry(city, reason)

    def shutdown(self) -> dict:
        return self._on_shutdown() if self._on_shutdown else {}
