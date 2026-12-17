#!/usr/bin/env python3
"""Play the Santa game without a browser: one API call per SPACE press.

  python3 scripts/play_game.py                       # christmas-chaos, all gifts
  python3 scripts/play_game.py --scenario happy-path
  python3 scripts/play_game.py --presses 3           # stop after 3 gifts

Talks to the game server started by ./scripts/run_game.sh (inside Docker
Sandbox). Uses only the Python standard library.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8080"


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        with e:
            raise SystemExit(f"API error {e.code}: {e.read().decode()}") from None
    except urllib.error.URLError as e:
        raise SystemExit(f"Game server not reachable at {BASE} ({e.reason}). Start it: ./scripts/run_game.sh")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="christmas-chaos")
    ap.add_argument("--presses", type=int, default=0, help="gifts to process (default: all)")
    args = ap.parse_args()

    state = call("POST", "/api/mission/start", {"scenario": args.scenario})
    print(f"🎅 {state['scenario']}: {state['planned']} gifts planned")
    presses = args.presses or state["planned"]
    for n in range(1, presses + 1):
        r = call("POST", "/api/mission/next")
        g, s = r["gift"], r["state"]
        attempts = " → ".join(a["status"] for a in g["attempts"])
        outcome = "✅ delivered" if g["delivered"] else f"❌ {g['reason']}"
        print(f"SPACE {n:>2}: {g['gift']['id']} {g['gift']['city']:<8} {outcome:<26} [{attempts}]"
              f"  | delivered {s['delivered']} failed {s['failed']} attempts {s['attempts']}"
              f" retries {s['retries']} chaos {s['chaos_injections']}")
        if s["done"]:
            break
    s = call("GET", "/api/mission/status")
    print(f"\nPlanned {s['planned']} · Delivered {s['delivered']} · Failed {s['failed']} · "
          f"Success {s['success_rate']}% · Attempts {s['attempts']} · Retries {s['retries']} · "
          f"Chaos {s['chaos_injections']} · done={s['done']} · trace {s['trace_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
