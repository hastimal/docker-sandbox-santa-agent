#!/usr/bin/env bash
# One command for the whole Santa demo.
#
#   ./scripts/run_all.sh                             happy-path (no chaos)
#   ./scripts/run_all.sh --scenario christmas-chaos  any scenario
#   ./scripts/run_all.sh --demo                      christmas-chaos + presentation summary
#   ./scripts/run_all.sh --skip-verify               skip the telemetry/dashboard checks
#
# Steps: preflight → observability stack → Docker Sandbox → Santa mission
#        (inside the sandbox) → telemetry + dashboard verification → summary.
#
# Exit codes: 0 demo ran (gift failures caused by the scenario are expected),
#             1 infrastructure/runtime problem, 2 bad arguments.
set -euo pipefail
cd "$(dirname "$0")/.."

scenario="happy-path"
demo=0
verify=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --scenario) scenario="${2:?--scenario needs a name}"; shift 2 ;;
    --scenario=*) scenario="${1#*=}"; shift ;;
    --demo) demo=1; scenario="christmas-chaos"; shift ;;
    --skip-verify) verify=0; shift ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown argument: $1 (see --help)" >&2; exit 2 ;;
  esac
done

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die()  { printf '\n✗ %s\n' "$*" >&2; exit 1; }

step "1/6 Preflight"
./scripts/preflight.sh || die "Preflight failed (see above)."

step "2/6 Observability stack (host)"
./scripts/run_observability.sh 2>&1 | grep -E '✓|✗' || die "Observability stack did not start. Check: docker compose logs"

step "3/6 Docker Sandbox"
# Not piped: the first sandbox you create may ask you to pick a network policy.
./scripts/sandbox_start.sh || die "Could not start the Docker Sandbox."

step "4/6 Santa mission inside Docker Sandbox (scenario: ${scenario})"
log="$(mktemp -t santa-mission.XXXXXX)"
trap 'rm -f "${log}"' EXIT
started="$(date +%s)"
set +e
./scripts/run_santa.sh --scenario "${scenario}" | tee "${log}"
rc=${PIPESTATUS[0]}
set -e
# run_santa.sh exits 1 when gifts fail. That is the point of chaos scenarios,
# so only treat it as an error if the mission did not complete.
if grep -q "Mission Complete" "${log}"; then
  if [[ ${rc} -ne 0 ]]; then
    echo "(The mission reported failed gifts. Expected for chaos scenarios, not an infrastructure error.)"
  fi
else
  die "The Santa mission did not complete (exit code ${rc}). See the output above."
fi
if grep -q "export failed" "${log}"; then
  die "The mission ran but telemetry could not reach the collector. See Troubleshooting in README.md."
fi

if [[ ${verify} -eq 1 ]]; then
  step "5/6 Verify telemetry"
  expect=()
  case "${scenario}" in christmas-chaos|happy-path) expect=(--expect "${scenario}") ;; esac
  python3 scripts/check_mission.py --since "${started}" --wait 60 ${expect[@]+"${expect[@]}"} \
    --title "$([[ ${demo} -eq 1 ]] && echo '🎅 Santa Production Demo' || echo '🎅 Santa Mission (from Prometheus)')" \
    || die "Mission metrics did not match (see above)."
  # Tempo makes a trace searchable a few seconds after it arrives.
  traced=0
  for _ in $(seq 1 15); do
    if python3 scripts/verify_telemetry.py --since "${started}" >/dev/null 2>&1; then traced=1; break; fi
    sleep 2
  done
  [[ ${traced} -eq 1 ]] && echo "✓ Tempo has the complete mission trace" \
    || die "Trace verification failed. Run: python3 scripts/verify_telemetry.py"

  step "6/6 Santa Command Center"
  python3 scripts/verify_dashboard.py >/dev/null 2>&1 \
    && echo "✓ Grafana dashboard loads and every panel query succeeds" \
    || die "Dashboard verification failed. Run: python3 scripts/verify_dashboard.py"
else
  step "5/6 + 6/6 Verification skipped (--skip-verify)"
fi

cat <<EOF

🎅 Santa demo is ready (scenario: ${scenario})

Santa Command Center (Grafana):
   http://localhost:3000

Prometheus:
   http://localhost:9090

Tempo:
   http://localhost:3200

Run another scenario:  ./scripts/run_santa.sh --scenario <name>   (list: --list-scenarios)
Verify everything:     ./scripts/verify_demo.sh
Stop:                  ./scripts/stop_all.sh          Full reset: ./scripts/stop_all.sh --reset
EOF
