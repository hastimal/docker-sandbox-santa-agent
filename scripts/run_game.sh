#!/usr/bin/env bash
# Start the interactive Santa game.
#
#   ./scripts/run_game.sh                              christmas-chaos preselected
#   ./scripts/run_game.sh --scenario happy-path        preselect another scenario
#
# Ensures the observability stack and the Docker Sandbox are up, starts the
# game server INSIDE the sandbox, publishes its port to the host, and prints
# the URL. Nothing is processed until you press SPACE in the browser.
set -euo pipefail
source "$(dirname "$0")/_common.sh"

scenario="christmas-chaos"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --scenario) scenario="${2:?--scenario needs a name}"; shift 2 ;;
    --scenario=*) scenario="${1#*=}"; shift ;;
    -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown argument: $1 (see --help)" >&2; exit 2 ;;
  esac
done
if ! grep -q "\"${scenario}\"" "${REPO_ROOT}/data/chaos_scenarios.json"; then
  echo "error: unknown scenario '${scenario}' (see ./scripts/run_santa.sh --list-scenarios)" >&2
  exit 2
fi

# Port check: free, or already published by this sandbox.
if lsof -nP -iTCP:"${GAME_PORT}" -sTCP:LISTEN >/dev/null 2>&1 \
   && ! { sandbox_exists && sbx port ls "${SANDBOX_NAME}" 2>/dev/null | grep -qw "${GAME_PORT}"; }; then
  echo "error: port ${GAME_PORT} is used by another program:" >&2
  lsof -nP -iTCP:"${GAME_PORT}" -sTCP:LISTEN | awk 'NR==2 {print "  "$1" (pid "$2")"}' >&2
  exit 1
fi

echo "==> Observability stack"
"${REPO_ROOT}/scripts/run_observability.sh" 2>&1 | grep -E '✓|✗'

echo "==> Docker Sandbox"
"${REPO_ROOT}/scripts/sandbox_start.sh" | grep -E "running|exists|Creating|Installing" || true

echo "==> Game server (inside the sandbox)"
"${REPO_ROOT}/scripts/stop_game.sh" --quiet
# The server runs in the foreground of an `sbx exec` session. The session keeps
# the sandbox awake (sandboxes stop when no session is attached); the host only
# holds the sbx client process, tracked in ${GAME_PIDFILE}. Metrics are pushed
# every 5 s so Grafana updates while you play.
nohup sbx exec --env-file "${ENV_FILE}" -e SANTA_RUNTIME=docker-sandbox -e SANTA_METRICS_EXPORT_INTERVAL_MS=5000 \
  "${SANDBOX_NAME}" sh -c "cd '${REPO_ROOT}' && exec '${SANDBOX_VENV}/bin/python' -B -u -m santa_agent.game_server \
    --host 0.0.0.0 --port ${GAME_PORT}" > "${GAME_LOG}" 2>&1 < /dev/null &
echo $! > "${GAME_PIDFILE}"
sbx port publish "${SANDBOX_NAME}" "${GAME_PORT}:${GAME_PORT}" >/dev/null

for _ in $(seq 1 30); do
  if curl -fs -o /dev/null "http://localhost:${GAME_PORT}/api/health"; then break; fi
  sleep 1
done
if ! curl -fs -o /dev/null "http://localhost:${GAME_PORT}/api/health"; then
  echo "✗ Game server did not answer. Log: ${GAME_LOG}" >&2
  exit 1
fi
echo "  ✓ game server running in sandbox '${SANDBOX_NAME}', published on localhost:${GAME_PORT}"

cat <<EOF

🎮 Santa Game:
   http://localhost:${GAME_PORT}/?scenario=${scenario}

🎅 Santa Command Center:
   http://localhost:3000

Press SPACE in the game to deliver each gift. Every gift is processed by the
real Santa workflow inside Docker Sandbox, with traces and metrics.

Stop the game:  ./scripts/stop_game.sh      Stop everything: ./scripts/stop_all.sh
EOF
