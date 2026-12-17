"""Minimal Santa agent runtime check.

Run with:  python3 -m santa_agent.runtime
"""

from __future__ import annotations

import os
import platform
import sys

RUNTIME_MESSAGE = "Santa agent runtime is running inside Docker Sandbox."

ENV_KEYS = ("SANTA_AGENT_NAME", "SANTA_ENV", "SANTA_LOG_LEVEL")


def main() -> int:
    print(RUNTIME_MESSAGE)
    print(f"python: {platform.python_version()} ({sys.executable})")
    print(f"platform: {platform.system()} {platform.machine()}")
    for key in ENV_KEYS:
        print(f"{key}={os.environ.get(key, '<unset>')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
