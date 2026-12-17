#!/usr/bin/env bash
# Stop the host-side observability stack. Pass --volumes to also delete stored traces.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "${1:-}" == "--volumes" ]]; then
  docker compose down --volumes
else
  docker compose down
fi
