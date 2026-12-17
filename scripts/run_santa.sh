#!/usr/bin/env bash
# Run the Santa mission inside the Docker Sandbox (starting it if needed).
# Telemetry goes to the host-side collector if ./scripts/run_observability.sh is up.
#
#   ./scripts/run_santa.sh                            normal mode
#   ./scripts/run_santa.sh --scenario christmas-chaos chaos scenario
#   ./scripts/run_santa.sh --list-scenarios           list scenarios
source "$(dirname "$0")/_common.sh"

"${REPO_ROOT}/scripts/sandbox_start.sh" >/dev/null

# Quote each argument for the sandbox shell.
args=""
for a in "$@"; do args+=" $(printf '%q' "${a}")"; done

sbx exec --env-file "${ENV_FILE}" -e SANTA_RUNTIME=docker-sandbox "${SANDBOX_NAME}" \
  sh -c "cd '${REPO_ROOT}' && '${SANDBOX_VENV}/bin/python' -B -m santa_agent${args}"
