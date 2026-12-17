#!/usr/bin/env bash
# Run the Santa mission inside the Docker Sandbox (starting it if needed).
source "$(dirname "$0")/_common.sh"

"${REPO_ROOT}/scripts/sandbox_start.sh" >/dev/null

sbx exec --env-file "${ENV_FILE}" "${SANDBOX_NAME}" \
  sh -c "cd '${REPO_ROOT}' && python3 -m santa_agent"
