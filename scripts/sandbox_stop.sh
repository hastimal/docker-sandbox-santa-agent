#!/usr/bin/env bash
# Stop the Santa agent Docker Sandbox. Pass --rm to delete it as well.
source "$(dirname "$0")/_common.sh"

if ! sandbox_exists; then
  echo "Sandbox '${SANDBOX_NAME}' does not exist; nothing to do."
  exit 0
fi

sbx stop "${SANDBOX_NAME}"
echo "Sandbox '${SANDBOX_NAME}' stopped."

if [[ "${1:-}" == "--rm" ]]; then
  sbx rm --force "${SANDBOX_NAME}"
  echo "Sandbox '${SANDBOX_NAME}' removed."
fi
