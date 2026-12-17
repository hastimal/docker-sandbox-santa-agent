#!/usr/bin/env bash
# Stop the Santa demo.
#
#   ./scripts/stop_all.sh            stop the sandbox (kept for a fast restart) and remove the
#                                    observability containers (metrics and dashboards reset;
#                                    stored traces kept)
#   ./scripts/stop_all.sh --volumes  also delete stored traces (Tempo volume)
#   ./scripts/stop_all.sh --reset    full reset: delete the sandbox (its Python virtualenv and
#                                    network rules) and all observability data. .env and Docker
#                                    images are kept.
set -euo pipefail
cd "$(dirname "$0")/.."

mode="stop"
case "${1:-}" in
  "") ;;
  --volumes) mode="volumes" ;;
  --reset) mode="reset" ;;
  -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "unknown argument: $1 (use --volumes or --reset)" >&2; exit 2 ;;
esac

echo "==> Santa game"
if command -v sbx >/dev/null 2>&1; then
  ./scripts/stop_game.sh
fi

echo "==> Docker Sandbox"
if command -v sbx >/dev/null 2>&1; then
  if [[ "${mode}" == "reset" ]]; then
    ./scripts/sandbox_stop.sh --rm
  else
    ./scripts/sandbox_stop.sh
  fi
else
  echo "sbx not installed; skipping."
fi

echo "==> Observability stack"
if docker info >/dev/null 2>&1; then
  if [[ "${mode}" == "stop" ]]; then
    ./scripts/stop_observability.sh
  else
    ./scripts/stop_observability.sh --volumes
  fi
else
  echo "Docker daemon not reachable; skipping."
fi

case "${mode}" in
  stop)    echo "Stopped. Start again with ./scripts/run_all.sh" ;;
  volumes) echo "Stopped and deleted stored traces." ;;
  reset)   echo "Full reset done: no sandbox, no sandbox network rules, no observability containers or volumes." ;;
esac
