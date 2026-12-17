"""Retry policy for retryable delivery failures."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

DEFAULT_MAX_RETRIES = 2
DEFAULT_DELAY_MS = 100


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int = DEFAULT_MAX_RETRIES
    delay_ms: int = DEFAULT_DELAY_MS  # fixed (deterministic) delay between attempts

    @property
    def max_attempts(self) -> int:
        return self.max_retries + 1

    def should_retry(self, retryable: bool, attempt: int) -> bool:
        return retryable and attempt < self.max_attempts

    @classmethod
    def resolve(cls, env: Mapping[str, str] | None = None, max_retries=None, delay_ms=None) -> "RetryPolicy":
        """Precedence: environment > scenario values (arguments) > defaults."""
        env = os.environ if env is None else env

        def pick(env_key, scenario_value, default):
            if env.get(env_key):
                return int(env[env_key])
            return default if scenario_value is None else int(scenario_value)

        policy = cls(
            max_retries=pick("SANTA_MAX_RETRIES", max_retries, DEFAULT_MAX_RETRIES),
            delay_ms=pick("SANTA_RETRY_DELAY_MS", delay_ms, DEFAULT_DELAY_MS),
        )
        if policy.max_retries < 0 or policy.delay_ms < 0:
            raise ValueError("retry settings must be >= 0")
        return policy
