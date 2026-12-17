"""Deterministic chaos and failure injection for the Santa workflow."""

from .config import (
    DEFAULT_SCENARIO,
    MODES,
    ChaosScenario,
    load_scenarios,
    resolve_scenario_name,
    select_scenario,
)
from .injector import apply_chaos

__all__ = [
    "DEFAULT_SCENARIO",
    "MODES",
    "ChaosScenario",
    "apply_chaos",
    "load_scenarios",
    "resolve_scenario_name",
    "select_scenario",
]
