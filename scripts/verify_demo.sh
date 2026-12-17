#!/usr/bin/env bash
# Verify a running Santa demo (after ./scripts/run_all.sh).
#
#   ./scripts/verify_demo.sh                    check the latest mission, whatever its scenario
#   ./scripts/verify_demo.sh christmas-chaos    also require the frozen christmas-chaos results
#
# Checks: Docker Sandbox runtime, observability targets, Santa metrics,
# Tempo trace, Grafana dashboard. Reuses check_mission.py, verify_telemetry.py
# and verify_dashboard.py.
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/_common.sh
set +e  # keep going after a failed check; _common.sh enables -e

expect="${1:-}"
fail=0
pass() { echo "  ✓ $*"; }
nope() { echo "  ✗ $*"; fail=1; }

echo "==> Docker Sandbox runtime"
if sandbox_exists && sbx exec "${SANDBOX_NAME}" sh -c "'${SANDBOX_VENV}/bin/python' -c 'import opentelemetry.sdk'" >/dev/null 2>&1; then
  pass "sandbox '${SANDBOX_NAME}' runs Python with the OpenTelemetry SDK"
else
  nope "sandbox '${SANDBOX_NAME}' missing or not runnable (run ./scripts/run_all.sh)"
fi

echo "==> Observability targets"
targets="$(curl -fs http://localhost:9090/api/v1/targets 2>/dev/null \
  | python3 -c 'import sys,json; [print(t["labels"]["job"], t["health"]) for t in json.load(sys.stdin)["data"]["activeTargets"]]' 2>/dev/null)"
if [[ -z "${targets}" ]]; then
  nope "Prometheus not reachable at http://localhost:9090"
else
  while read -r job health; do
    [[ "${health}" == "up" ]] && pass "${job} up" || nope "${job} ${health}"
  done <<<"${targets}"
fi
curl -fs http://localhost:13133/ >/dev/null && pass "collector health check" || nope "collector health check (http://localhost:13133)"

echo "==> Santa metrics (latest mission)"
if [[ -n "${expect}" ]]; then
  python3 scripts/check_mission.py --expect "${expect}" | sed 's/^/  /' || fail=1
else
  python3 scripts/check_mission.py | sed 's/^/  /' || fail=1
fi

echo "==> Tempo trace"
if out="$(python3 scripts/verify_telemetry.py 2>&1)"; then
  pass "$(grep -m1 'latest trace' <<<"${out}")"
  pass "$(grep -m1 'span counts' <<<"${out}")"
else
  nope "trace check failed:"; tail -5 <<<"${out}" | sed 's/^/      /'
fi

echo "==> Grafana Santa Command Center"
if out="$(python3 scripts/verify_dashboard.py 2>&1)"; then
  pass "$(head -1 <<<"${out}")"
  pass "$(grep -m1 'panel query errors' <<<"${out}")"
else
  nope "dashboard check failed:"; grep -E 'ERROR|errors' <<<"${out}" | head -5 | sed 's/^/      /'
fi

echo
if [[ ${fail} -eq 0 ]]; then
  echo "✓ Demo verified"
else
  echo "✗ Some checks failed (see above)"
fi
exit "${fail}"
