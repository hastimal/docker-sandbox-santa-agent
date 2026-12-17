#!/usr/bin/env bash
# Stop the Santa game server (inside the sandbox) and unpublish its port.
# An unfinished mission is closed and its telemetry flushed (status=aborted).
#   ./scripts/stop_game.sh [--quiet]
set -euo pipefail
source "$(dirname "$0")/_common.sh" >/dev/null

quiet=0; [[ "${1:-}" == "--quiet" ]] && quiet=1
say() { [[ ${quiet} -eq 1 ]] || echo "$@"; }

stop_client() {
  # The host-side `sbx exec` client that keeps the game session attached.
  if [[ -f "${GAME_PIDFILE}" ]]; then
    pid="$(cat "${GAME_PIDFILE}")"
    if kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      for _ in 1 2 3 4 5; do kill -0 "${pid}" 2>/dev/null || break; sleep 1; done
      kill -9 "${pid}" 2>/dev/null || true
    fi
    rm -f "${GAME_PIDFILE}"
  fi
}

if ! sandbox_exists; then
  stop_client
  say "No sandbox '${SANDBOX_NAME}'; no game server running."
  exit 0
fi
if sbx ls 2>/dev/null | awk -v n="${SANDBOX_NAME}" '$1==n' | grep -q running; then
  # SIGTERM lets the server close an open mission cleanly before exiting.
  sbx exec "${SANDBOX_NAME}" sh -c 'pkill -TERM -f "santa_agent[.]game_server" && sleep 1; pkill -KILL -f "santa_agent[.]game_server"; true' >/dev/null 2>&1 || true
fi
stop_client
if sbx port ls "${SANDBOX_NAME}" 2>/dev/null | grep -qw "${GAME_PORT}"; then
  sbx port unpublish "${SANDBOX_NAME}" "${GAME_PORT}:${GAME_PORT}" >/dev/null 2>&1 || true
fi
say "Game server stopped."
