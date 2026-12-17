#!/usr/bin/env bash
# Preflight checks for the Santa demo. Read-only: reports problems, changes nothing.
#
#   ./scripts/preflight.sh
#
# Exits non-zero with actionable messages if something is missing.
set -uo pipefail
cd "$(dirname "$0")/.."

PORTS=(3000 3200 4317 4318 8889 9090 13133)
COMPOSE_PROJECT=santa-observability
fail=0
ok()   { echo "  ✓ $*"; }
bad()  { echo "  ✗ $*"; fail=1; }
hint() { echo "      → $*"; }

echo "Preflight checks"

# Docker daemon + Compose (observability stack runs on the host).
if ! command -v docker >/dev/null 2>&1; then
  bad "docker CLI not found"
  hint "Install Docker Desktop: https://www.docker.com/products/docker-desktop/"
elif ! docker info >/dev/null 2>&1; then
  bad "Docker daemon is not reachable"
  hint "Start Docker Desktop (or your Docker Engine) and retry."
else
  ok "Docker daemon ($(docker version --format '{{.Server.Version}}' 2>/dev/null))"
fi

if docker compose version >/dev/null 2>&1; then
  ok "Docker Compose ($(docker compose version --short 2>/dev/null))"
else
  bad "Docker Compose v2 not available"
  hint "Docker Desktop includes it; otherwise install the compose plugin."
fi

# Docker Sandboxes CLI + login (the Santa agent runs in a sandbox).
if ! command -v sbx >/dev/null 2>&1; then
  bad "sbx (Docker Sandboxes CLI) not found"
  hint "brew trust docker/tap && brew install docker/tap/sbx"
else
  ok "sbx $(sbx version 2>/dev/null | awk '/sbx version/ {print $3; exit}')"
  sbx_out="$(sbx ls 2>&1)"; sbx_rc=$?
  if grep -qi "not signed in" <<<"${sbx_out}"; then
    bad "Not signed in to Docker Sandboxes"
    hint "Run: sbx login   (opens a browser)"
  elif [[ ${sbx_rc} -ne 0 ]]; then
    bad "sbx is not working: $(grep -m1 . <<<"${sbx_out}")"
  else
    ok "Docker Sandboxes login"
  fi
fi

# Host Python for the verification scripts (standard library only).
if command -v python3 >/dev/null 2>&1; then
  ok "python3 $(python3 -c 'import platform; print(platform.python_version())')"
else
  bad "python3 not found on the host (needed for verification scripts)"
  hint "brew install python"
fi

# Ports: fine if free, or if already held by this project's own stack.
stack_running=0
if docker ps --filter "label=com.docker.compose.project=${COMPOSE_PROJECT}" -q 2>/dev/null | grep -q .; then
  stack_running=1
fi
busy=()
for p in "${PORTS[@]}"; do
  if command -v lsof >/dev/null 2>&1 && lsof -nP -iTCP:"${p}" -sTCP:LISTEN >/dev/null 2>&1; then
    busy+=("${p}")
  fi
done
if [[ ${#busy[@]} -eq 0 ]]; then
  ok "Ports free: ${PORTS[*]}"
elif [[ ${stack_running} -eq 1 ]]; then
  ok "Ports ${busy[*]} in use by the running Santa observability stack (will be reused)"
else
  bad "Ports already in use by another program: ${busy[*]}"
  for p in "${busy[@]}"; do
    hint "port ${p}: $(lsof -nP -iTCP:"${p}" -sTCP:LISTEN 2>/dev/null | awk 'NR==2 {print $1" (pid "$2")"}')"
  done
  hint "Stop those programs, or change the host ports in compose.yaml."
fi

if [[ ! -f .env ]]; then
  echo "  • .env not found; it will be created from .env.example"
fi

if [[ ${fail} -ne 0 ]]; then
  echo "Preflight failed. Fix the items above and run again."
  exit 1
fi
echo "Preflight OK"
