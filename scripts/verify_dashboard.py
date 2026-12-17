#!/usr/bin/env python3
"""Check the Santa Command Center dashboard through Grafana's HTTP API.

Loads the provisioned dashboard, runs every panel query through Grafana
(/api/ds/query) with the dashboard's default `$mission` variable, and prints
what each panel would show. Exits non-zero if any panel query errors.

  python3 scripts/verify_dashboard.py            # latest mission
  python3 scripts/verify_dashboard.py --all      # all missions (last hour)
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

GRAFANA = "http://localhost:3000"
TEMPO = "http://localhost:3200"
UID = "santa-command-center"


def call(path, body=None):
    req = urllib.request.Request(GRAFANA + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def fmt(v, unit):
    if v is None:
        return "-"
    if unit == "percentunit":
        return f"{v * 100:.0f}%"
    if unit == "s":
        return f"{v:.3f}s"
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


def main():
    home = call("/api/dashboards/home")
    dash = call(f"/api/dashboards/uid/{UID}")["dashboard"]
    print(f"Dashboard: {dash['title']}  (home dashboard: {home.get('dashboard', {}).get('uid') == UID})")
    var = dash["templating"]["list"][0]
    options = [o.strip() for o in var["query"].split(",")]
    choice = options[1] if "--all" in sys.argv else options[0]
    label, mission = [x.strip() for x in choice.split(" : ", 1)]
    print(f"Missions: {label}\n")

    errors = 0
    for panel in dash["panels"]:
        if panel["type"] in ("row", "text"):
            continue
        ds = panel["datasource"]
        unit = panel.get("fieldConfig", {}).get("defaults", {}).get("unit")
        queries = []
        for t in panel["targets"]:
            q = dict(t, datasource=ds)
            if "expr" in q:
                q["expr"] = q["expr"].replace("$mission", mission)
            queries.append(q)
        if ds["type"] == "tempo":
            # Grafana runs TraceQL search in the browser, so query Tempo's API directly.
            lines = []
            for t in panel["targets"]:
                params = urllib.parse.urlencode({"q": t["query"], "limit": t.get("limit", 20),
                                                 "spss": t.get("spss", 3), "start": int(time.time()) - 3600,
                                                 "end": int(time.time())})
                try:
                    with urllib.request.urlopen(f"{TEMPO}/api/search?{params}", timeout=20) as r:
                        traces = json.load(r).get("traces", [])
                except urllib.error.HTTPError as exc:
                    errors += 1
                    lines.append(f"ERROR Tempo HTTP {exc.code}: {exc.read().decode()[:200]}")
                    continue
                lines.append(f"{len(traces)} trace(s) via Tempo API")
                for tr in traces[:5]:
                    spans = [s for ss in tr.get("spanSets", [tr.get("spanSet", {})]) for s in ss.get("spans", [])]
                    for s in spans[:8]:
                        a = {x["key"]: next(iter(x["value"].values())) for x in s.get("attributes", [])}
                        lines.append(f"  {tr['traceID'][:16]}  " + ", ".join(f"{k}={v}" for k, v in a.items()))
                    if not spans:
                        lines.append(f"  {tr['traceID'][:16]}  {tr.get('rootTraceName')}  {tr.get('durationMs')}ms")
            print(f"[{panel['title']}]")
            for line in lines:
                print(f"  {line}")
            continue
        try:
            res = call("/api/ds/query", {"queries": queries, "from": "now-1h", "to": "now"})
        except urllib.error.HTTPError as exc:
            errors += 1
            print(f"[{panel['title']}]\n  ERROR HTTP {exc.code}: {exc.read().decode()[:300]}")
            continue
        lines = []
        for ref, r in res["results"].items():
            if r.get("error"):
                errors += 1
                lines.append(f"ERROR {ref}: {r['error']}")
                continue
            for frame in r.get("frames", []):
                fields = frame["schema"]["fields"]
                values = frame["data"]["values"]
                if ds["type"] == "tempo":
                    names = [f["name"] for f in fields]
                    rows = list(zip(*values)) if values else []
                    lines.append(f"{len(rows)} rows  columns={names}")
                    for row in rows[:6]:
                        lines.append("  " + " | ".join(str(c)[:40] for c in row))
                    continue
                if not values:
                    continue
                if len(fields) > 2:  # table frame
                    for row in zip(*values):
                        lines.append("  " + " | ".join(f"{f['name']}={fmt(c, None)}" for f, c in zip(fields, row)
                                                       if f["name"] != "Time"))
                    continue
                vf = fields[-1]
                name = (vf.get("config", {}).get("displayNameFromDS") or vf.get("labels") or ref)
                t = next((x for x in panel["targets"] if x["refId"] == ref), {})
                legend = t.get("legendFormat", "")
                for k, v in (vf.get("labels") or {}).items():
                    legend = legend.replace("{{" + k + "}}", v)
                lines.append(f"{legend or (vf.get('labels') or panel['title'])}: {fmt(values[-1][-1], unit)}")
        print(f"[{panel['title']}]")
        for line in lines or ["(no data)"]:
            print(f"  {line}")
    print(f"\npanel query errors: {errors}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
