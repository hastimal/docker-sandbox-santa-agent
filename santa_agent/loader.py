"""Load gift requests from a JSON file."""

from __future__ import annotations

import json
from pathlib import Path

from .models import GiftRequest


def load_gifts(path: str | Path) -> list[GiftRequest]:
    with Path(path).open(encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, list):
        raise ValueError(f"{path}: expected a JSON list of gift requests")
    gifts = [GiftRequest.from_dict(item) for item in raw]
    ids = [g.gift_id for g in gifts]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate gift_id values")
    return gifts
