#!/usr/bin/env bash
# Run the unit tests inside the Docker Sandbox (starting it if needed).
source "$(dirname "$0")/_common.sh"

"${REPO_ROOT}/scripts/sandbox_start.sh" >/dev/null

sbx exec "${SANDBOX_NAME}" \
  sh -c "cd '${REPO_ROOT}' && '${SANDBOX_VENV}/bin/python' -B -m unittest discover -s tests -t . -v"
