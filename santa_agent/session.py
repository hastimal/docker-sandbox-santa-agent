"""Incremental mission session: one call processes one gift.

Used by the game server. It builds the mission exactly like batch mode
(`python -m santa_agent`): same loader, planner, services, chaos injector,
retry policy, coordinator and telemetry. It just advances one gift per call
and keeps the mission (and its santa.mission span) open in between.
"""

from __future__ import annotations

import os
import time
from typing import Callable, Mapping

from chaos import apply_chaos, load_scenarios, select_scenario
from services import DeliveryService, InventoryService, WeatherService
from telemetry import setup_telemetry

from .coordinator import GiftOutcome, SantaCoordinator
from .paths import repo_path
from .retry import RetryPolicy


class SessionError(Exception):
    """Invalid request for the current session state (maps to HTTP 409)."""


def available_scenarios(env: Mapping[str, str] | None = None) -> dict[str, str]:
    scenarios = load_scenarios(repo_path("SANTA_CHAOS_FILE", env))
    return {name: sc.description for name, sc in scenarios.items()}


class MissionSession:
    def __init__(
        self,
        scenario: str,
        env: Mapping[str, str] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        telemetry_factory: Callable[..., object] = setup_telemetry,
    ):
        env = os.environ if env is None else env
        scenarios = load_scenarios(repo_path("SANTA_CHAOS_FILE", env))
        self.scenario = select_scenario(scenarios, scenario)  # ValueError if unknown
        retry = RetryPolicy.resolve(env, self.scenario.retry.max_retries, self.scenario.retry.delay_ms)
        inventory, weather, delivery = apply_chaos(
            self.scenario,
            InventoryService.from_file(repo_path("SANTA_INVENTORY_FILE", env)),
            WeatherService.from_file(repo_path("SANTA_WEATHER_FILE", env)),
            DeliveryService(),
            sleep=sleep,
        )
        # Fresh telemetry per mission: each mission is its own service instance,
        # exactly like a batch run, so dashboards never mix missions.
        self.obs = telemetry_factory(env)
        self.lines: list[str] = []
        self.coordinator = SantaCoordinator(
            inventory, weather, delivery, out=self.lines.append, instrumentation=self.obs,
            retry=retry, scenario=self.scenario.name, sleep=sleep,
        )
        self.run = self.coordinator.begin(repo_path("SANTA_GIFTS_FILE", env), live=True)
        self.telemetry_status: dict = {}
        self.obs.flush()

    # -- commands -------------------------------------------------------------
    def next(self) -> dict:
        if self.run.done:
            raise SessionError("mission complete; start a new mission")
        self.lines.clear()
        outcome = self.coordinator.step(self.run)
        log = list(self.lines)
        if self.run.done:
            self.lines.clear()
            self.coordinator.finish(self.run)
            self.telemetry_status = self.obs.shutdown()
        else:
            self.obs.flush()
        return {"gift": outcome_to_dict(outcome), "log": log, "state": self.state()}

    def abort(self) -> None:
        """End an unfinished mission (recorded as status=aborted) and flush telemetry."""
        if not self.run.finished:
            self.lines.clear()
            self.coordinator.finish(self.run, status="aborted")
            self.telemetry_status = self.obs.shutdown()

    # -- state ----------------------------------------------------------------
    def state(self) -> dict:
        s, run = self.summary, self.run
        processed = run.index
        nxt = run.next_gift
        return {
            "active": True,
            "scenario": self.scenario.name,
            "description": self.scenario.description,
            "planned": s.planned,
            "processed": processed,
            "remaining": s.planned - processed,
            "delivered": s.delivered,
            "failed": s.failed,
            "attempts": s.delivery_attempts,
            "retries": s.retries,
            "chaos_injections": s.chaos_injections,
            "inventory_checks": s.inventory_checks,
            "weather_checks": s.weather_checks,
            # Live: share of processed gifts delivered. At the end equals delivered/planned.
            "success_rate": round(100 * s.delivered / processed) if processed else None,
            "failures": s.failure_reasons,
            "done": run.done,
            "finished": run.finished,
            "mission_seconds": round(run.seconds, 3) if run.finished else None,
            "next_gift": None if nxt is None else {"id": nxt.gift_id, "city": nxt.city, "item": nxt.gift,
                                                   "recipient": nxt.recipient},
            "stops": [{"id": g.gift_id, "city": g.city, "item": g.gift} for g in run.plan],
            "trace_id": self.obs.trace_id(run.mission),
            "telemetry": self.telemetry_status or ({"traces": "enabled", "metrics": "enabled"}
                                                   if self.obs.enabled else {"traces": "disabled", "metrics": "disabled"}),
        }

    @property
    def summary(self):
        return self.run.summary


def outcome_to_dict(o: GiftOutcome) -> dict:
    g = o.gift
    return {
        "gift": {"id": g.gift_id, "recipient": g.recipient, "city": g.city, "item": g.gift,
                 "priority": g.priority.value},
        "inventory": {"available": o.inventory.available, "stock_remaining": o.inventory.stock_remaining,
                      "code": o.inventory.code, "chaos": list(o.inventory.chaos)},
        "weather": {"condition": o.weather.condition, "temperature": o.weather.temperature,
                    "safe": o.weather.delivery_safe, "code": o.weather.code, "chaos": list(o.weather.chaos)},
        "attempts": [{"attempt": d.attempt, "status": d.delivery_status, "success": d.success, "code": d.code,
                      "retryable": d.retryable, "chaos": list(d.chaos)} for d in o.attempts],
        "delivered": o.delivery.success,
        "reason": o.delivery.code,
        "retries": o.retries,
    }
