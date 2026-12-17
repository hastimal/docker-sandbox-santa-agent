#!/usr/bin/env python3
"""Query Prometheus and Tempo to verify Santa telemetry end to end."""
import json
import sys
import time
import urllib.parse
import urllib.request

PROM = "http://localhost:9090/api/v1/query"
TEMPO = "http://localhost:3200"

QUERIES = [
    "sum(santa_missions_total)",
    "sum(santa_gifts_planned_total)",
    "sum(santa_gifts_delivered_total)",
    "sum(santa_gifts_failed_total)",
    "sum(santa_inventory_checks_total)",
    "sum(santa_weather_checks_total)",
    "sum(santa_delivery_attempts_total)",
    "sum(santa_mission_duration_seconds_count)",
    "sum(santa_mission_duration_seconds_sum)",
    "sum(santa_gift_duration_seconds_count)",
    "sum(santa_gift_duration_seconds_sum)",
    "sum by (service) (santa_service_duration_seconds_count)",
    "sum by (service) (santa_service_duration_seconds_sum)",
    "sum by (city) (santa_gifts_delivered_total)",
    "sum by (reason) (santa_gifts_failed_total)",
    "sum(santa_delivery_retries_total)",
    "sum by (reason) (santa_delivery_retries_total)",
    "sum by (outcome) (santa_gifts_retried_total)",
    "sum by (service, reason) (santa_service_failures_total)",
    "sum by (service, reason) (santa_chaos_injections_total)",
    "sum by (scenario, status) (santa_missions_total)",
    'up{job="santa-agent"}',
]


def get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def prom(q):
    res = get(PROM + "?" + urllib.parse.urlencode({"query": q}))["data"]["result"]
    if not res:
        return "NO DATA"
    out = []
    for x in res:
        labels = ",".join(f"{k}={v}" for k, v in x["metric"].items() if k != "__name__")
        out.append((f"{{{labels}}} " if labels else "") + x["value"][1])
    return ", ".join(out)


print("== Prometheus")
for q in QUERIES:
    print(f"{q:58} {prom(q)}")

print("\n== Tempo")
end = int(time.time())
search = get(f"{TEMPO}/api/search?" + urllib.parse.urlencode(
    {"q": '{ resource.service.name = "santa-agent" && name = "santa.mission" }',
     "start": end - 3600, "end": end, "limit": 20}))
traces = search.get("traces", [])
since_ns = int(float(sys.argv[sys.argv.index("--since") + 1]) * 1e9) if "--since" in sys.argv else 0
traces = [t for t in traces if int(t["startTimeUnixNano"]) >= since_ns]
print(f"traces found for service.name=santa-agent: {len(traces)}" + (" (newer than --since)" if since_ns else ""))
if not traces:
    sys.exit(1)
latest = max(traces, key=lambda t: int(t["startTimeUnixNano"]))
print(f"latest trace: {latest['traceID']} root={latest.get('rootTraceName')} duration={latest.get('durationMs')}ms")

trace = get(f"{TEMPO}/api/traces/{latest['traceID']}")
spans = {}
for batch in trace.get("batches", trace.get("resourceSpans", [])):
    for ss in batch.get("scopeSpans", batch.get("instrumentationLibrarySpans", [])):
        for s in ss["spans"]:
            spans[s["spanId"]] = s

children = {}
for s in spans.values():
    children.setdefault(s.get("parentSpanId", ""), []).append(s)

counts = {}
for s in spans.values():
    counts[s["name"]] = counts.get(s["name"], 0) + 1
print("span counts:", counts)


def attrs(s):
    out = {}
    for a in s.get("attributes", []):
        v = a["value"]
        out[a["key"]] = next(iter(v.values()))
    return out


def dur_ms(s):
    return (int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"])) / 1e6


roots = [s for s in spans.values() if not s.get("parentSpanId") or s["parentSpanId"] not in spans]
print("\nhierarchy (first gift shown):")
for root in roots:
    print(f"{root['name']}  {dur_ms(root):.3f} ms  planned={attrs(root).get('mission.gifts_planned')}  "
          f"scenario={attrs(root).get('chaos.scenario')}")
    gifts = sorted(children.get(root["spanId"], []), key=lambda s: int(s["startTimeUnixNano"]))
    for g in gifts[:1]:
        a = attrs(g)
        print(f"  ├── {g['name']}  {dur_ms(g):.3f} ms  gift.id={a.get('gift.id')} city={a.get('gift.city')} status={a.get('gift.status')}")
        for c in sorted(children.get(g["spanId"], []), key=lambda s: int(s["startTimeUnixNano"])):
            ca = {k: v for k, v in attrs(c).items() if k.split(".")[0] in ("inventory", "weather", "delivery")}
            print(f"  │    ├── {c['name']}  {dur_ms(c):.3f} ms  {ca}")
    print(f"  └── ... {len(gifts)} gift.process spans total")

ok = (
    counts.get("santa.mission") == 1
    and counts.get("gift.process") == 12
    and all(counts.get(n) == 12 for n in ("inventory.check", "weather.check"))
    and counts.get("delivery.execute", 0) >= 12
    and all(
        {c["name"] for c in children.get(g["spanId"], [])} == {"inventory.check", "weather.check", "delivery.execute"}
        for g in children.get(roots[0]["spanId"], [])
    )
)


def is_error(s):
    return s.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR")


failed = [s for s in spans.values() if is_error(s) and s["name"] != "santa.mission"]
if failed:
    print(f"\nerror spans: {len(failed)}")
    gifts = sorted(children.get(roots[0]["spanId"], []), key=lambda s: int(s["startTimeUnixNano"]))
    for g in gifts:
        a = attrs(g)
        kids = sorted(children.get(g["spanId"], []), key=lambda s: int(s["startTimeUnixNano"]))
        if not (is_error(g) or int(a.get("gift.retries", 0))):
            continue
        print(f"  {g['name']} gift.id={a.get('gift.id')} city={a.get('gift.city')} status={a.get('gift.status')} "
              f"retries={a.get('gift.retries')} reason={a.get('gift.failure_reason', '-')} "
              f"{'ERROR' if is_error(g) else 'OK'}")
        for c in kids:
            ca = attrs(c)
            label = f" attempt={ca['delivery.attempt']}" if "delivery.attempt" in ca else ""
            print(f"    ├── {c['name']}{label}  {dur_ms(c):.1f} ms  "
                  f"{'ERROR ' + str(ca.get('failure.reason')) if is_error(c) else 'OK'}"
                  f"{'  chaos=' + str(ca['chaos.effects']) if 'chaos.effects' in ca else ''}")

print("\nhierarchy complete:", ok)
sys.exit(0 if ok else 1)
