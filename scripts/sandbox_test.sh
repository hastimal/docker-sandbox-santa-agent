#!/usr/bin/env bash
# Validate the Santa agent runtime inside the Docker Sandbox.
source "$(dirname "$0")/_common.sh"

if ! sandbox_exists; then
  echo "error: sandbox '${SANDBOX_NAME}' not found. Run ./scripts/sandbox_start.sh first." >&2
  exit 1
fi

echo "==> Python version inside sandbox"
sbx exec "${SANDBOX_NAME}" python3 --version

echo "==> Santa agent runtime (env from ${ENV_FILE}, plus SANTA_TEST_VAR)"
output="$(sbx exec --env-file "${ENV_FILE}" -e SANTA_TEST_VAR=ho-ho-ho "${SANDBOX_NAME}" \
  sh -c "cd '${REPO_ROOT}' && python3 -m santa_agent.runtime && echo SANTA_TEST_VAR=\$SANTA_TEST_VAR")"
echo "${output}"

fail=0
check() {
  if grep -qF -- "$1" <<<"${output}"; then echo "PASS: $1"; else echo "FAIL: $1"; fail=1; fi
}
check "Santa agent runtime is running inside Docker Sandbox."
check "SANTA_AGENT_NAME=${SANTA_AGENT_NAME}"
check "SANTA_ENV=${SANTA_ENV}"
check "SANTA_TEST_VAR=ho-ho-ho"

exit "${fail}"
