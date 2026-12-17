#!/usr/bin/env bash
# Shared helpers for the sandbox scripts.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${REPO_ROOT}/.env"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "No .env found; creating one from .env.example"
  cp "${REPO_ROOT}/.env.example" "${ENV_FILE}"
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

SANDBOX_NAME="${SANDBOX_NAME:-santa-agent}"
# Virtualenv inside the sandbox (outside the shared workspace).
SANDBOX_VENV="/home/agent/.venvs/santa-agent"
OTLP_HTTP_PORT=4318
# Interactive game server (runs inside the sandbox; port published to the host).
GAME_PORT=8080
GAME_LOG="${REPO_ROOT}/.santa-game.log"
GAME_PIDFILE="${REPO_ROOT}/.santa-game.pid"

if ! command -v sbx >/dev/null 2>&1; then
  echo "error: 'sbx' (Docker Sandboxes CLI) not found." >&2
  echo "Install it with: brew trust docker/tap && brew install docker/tap/sbx" >&2
  exit 1
fi

sandbox_exists() {
  sbx ls 2>/dev/null | awk 'NR>1 {print $1}' | grep -qx "${SANDBOX_NAME}"
}
