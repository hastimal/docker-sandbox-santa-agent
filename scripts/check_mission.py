#!/usr/bin/env python3
"""Read the latest Santa mission from Prometheus and print a summary.

  python3 scripts/check_mission.py                         # summary of the latest mission
  python3 scripts/check_mission.py --expect christmas-chaos # also compare to frozen results
  python3 scripts/check_mission.py --since 1797480000 --wait 60
                                   # wait until a mission newer than that Unix time is scraped

Exit codes: 0 ok, 1 values differ from the frozen expectation, 2 no data / unreachable.
Uses only the Python standard library.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PROM = "http://localhost:9090/api/v1/query"
LAST = "santa_mission_last_run_timestamp_seconds"
LATEST = f"and on(instance) ({LAST} == scalar(max({LAST})))"

# Frozen, deterministic results for scenarios with known outcomes.
EXPECTED = {
    "christmas-chaos": {"planned": 12, "delivered": 9, "failed": 3, "success_rate": 75,
                        "attempts": 17, "retries": 5, "chaos": 11},
    "happy-path": {"planned": 12, "delivered": 12, "failed": 0, "success_rate": 100,
                   "attempts": 12, "retries": 0, "chaos": 0},
}

QUERIES = {
    "planned": f"sum(santa_gifts_planned_total {LATEST})",
    "delivered": f"sum(santa_gifts_delivered_total {LATEST}) or vector(0)",
    "failed": f"sum(santa_gifts_failed_total {LATEST}) or vector(0)",
    "attempts": f"sum(santa_delivery_attempts_total {LATEST})",
    "retries": f"sum(santa_delivery_retries_total {LATEST}) or vector(0)",
    "chaos": f"sum(santa_chaos_injections_total {LATEST}) or vector(0)",
    "duration": f"sum(santa_mission_duration_seconds_sum {LATEST})",
}

LABELS = [("planned", "Planned"), ("delivered", "Delivered"), ("failed", "Failed"),
          ("success_rate", "Success Rate"), ("attempts", "Delivery Attempts"),
          ("retries", "Retries"), ("chaos", "Chaos Injections")]


def query(expr: str) -> list:
    url = PROM + "?" + urllib.parse.urlencode({"query": expr})
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)["data"]["result"]


def latest_mission() -> tuple[str, float] | None:
    res = query(f"topk(1, {LAST})")
    if not res:
        return None
    return res[0]["metric"].get("scenario", "?"), float(res[0]["value"][1])


def collect() -> dict:
    values = {}
    for key, expr in QUERIES.items():
        res = query(expr)
        values[key] = float(res[0]["value"][1]) if res else None
    planned, delivered = values["planned"], values["delivered"]
    values["success_rate"] = round(100 * delivered / planned) if planned else None
    return values


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect", help="scenario whose frozen results must match")
    ap.add_argument("--since", type=float, default=0, help="only accept a mission that finished after this Unix time")
    ap.add_argument("--wait", type=float, default=0, help="seconds to wait for the mission to be scraped")
    ap.add_argument("--title", default="🎅 Santa Mission Summary")
    args = ap.parse_args()

    deadline = time.time() + args.wait
    while True:
        try:
            latest = latest_mission()
        except (urllib.error.URLError, OSError) as exc:
            latest, err = None, exc
        else:
            err = None
        if latest and latest[1] >= args.since:
            break
        if time.time() >= deadline:
            reason = f"Prometheus unreachable ({err})" if err else "no Santa mission metrics found in Prometheus yet"
            print(f"✗ {reason}", file=sys.stderr)
            return 2
        time.sleep(2)

    scenario, _ = latest
    values = collect()
    print(f"\n{args.title}\n")
    print(f"Scenario:           {scenario}\n")
    for key, label in LABELS:
        v = values[key]
        shown = "-" if v is None else (f"{v:.0f}%" if key == "success_rate" else f"{v:.0f}")
        print(f"{label + ':':<20}{shown:>5}")
    if values["duration"] is not None:
        d = values["duration"]
        shown = f"{d:.2f}s" if d >= 1 else f"{d * 1000:.0f}ms"
        print(f"{'Mission Duration:':<20}{shown:>6}")

    if not args.expect:
        return 0
    expected = EXPECTED.get(args.expect)
    if expected is None:
        print(f"\n(no frozen expectation for '{args.expect}'; values not compared)")
        return 0
    problems = []
    if scenario != args.expect:
        problems.append(f"scenario is '{scenario}', expected '{args.expect}'")
    for key, want in expected.items():
        got = values[key]
        if got is None or round(got) != want:
            problems.append(f"{key}: got {got}, expected {want}")
    if problems:
        print("\n✗ Results differ from the frozen expectation:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"\n✓ Matches the frozen '{args.expect}' results")
    return 0


if __name__ == "__main__":
    sys.exit(main())
