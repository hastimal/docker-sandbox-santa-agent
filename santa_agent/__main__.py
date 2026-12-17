"""Run the Santa mission:  python3 -m santa_agent"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .coordinator import SantaCoordinator

DEFAULT_GIFTS_FILE = Path(__file__).resolve().parent.parent / "data" / "gifts.json"


def main() -> int:
    gifts_file = os.environ.get("SANTA_GIFTS_FILE") or DEFAULT_GIFTS_FILE
    summary = SantaCoordinator().run(gifts_file)
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
