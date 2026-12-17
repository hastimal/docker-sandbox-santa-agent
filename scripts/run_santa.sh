#!/usr/bin/env bash
# Run the Santa mission inside the Docker Sandbox (starting it if needed).
# Telemetry goes to the host-side collector if ./scripts/run_observability.sh is up.
source "$(dirname "$0")/_common.sh"

"${REPO_ROOT}/scripts/sandbox_start.sh" >/dev/null

sbx exec --env-file "${ENV_FILE}" -e SANTA_RUNTIME=docker-sandbox "${SANDBOX_NAME}" \
  sh -c "cd '${REPO_ROOT}' && '${SANDBOX_VENV}/bin/python' -B -m santa_agent"
