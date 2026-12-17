#!/usr/bin/env bash
# Create (if needed) and start the Santa agent Docker Sandbox.
source "$(dirname "$0")/_common.sh"

if sandbox_exists; then
  echo "Sandbox '${SANDBOX_NAME}' already exists."
else
  echo "Creating sandbox '${SANDBOX_NAME}' with workspace ${REPO_ROOT}"
  sbx create --name "${SANDBOX_NAME}" --env-file "${ENV_FILE}" shell "${REPO_ROOT}"
fi

# exec starts a stopped sandbox; this also confirms it is reachable.
sbx exec "${SANDBOX_NAME}" true

# Ensure python3 is present (the default shell kit ships it; install if not).
if ! sbx exec "${SANDBOX_NAME}" sh -c 'command -v python3' >/dev/null 2>&1; then
  echo "python3 not found in sandbox; installing..."
  sbx exec -u root "${SANDBOX_NAME}" sh -c 'apt-get update && apt-get install -y --no-install-recommends python3'
fi
echo "Sandbox '${SANDBOX_NAME}' is running."
sbx ls
