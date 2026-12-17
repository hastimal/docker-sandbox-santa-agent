#!/usr/bin/env bash
# Run the unit tests inside the Docker Sandbox (starting it if needed).
source "$(dirname "$0")/_common.sh"

"${REPO_ROOT}/scripts/sandbox_start.sh" >/dev/null

sbx exec "${SANDBOX_NAME}" \
  sh -c "cd '${REPO_ROOT}' && '${SANDBOX_VENV}/bin/python' -B -m unittest discover -s tests -t . -v"

# Frontend logic tests run on the host (Node.js), if available.
if command -v node >/dev/null 2>&1; then
  echo "==> Frontend tests (host, Node $(node --version))"
  node --test "${REPO_ROOT}"/web/tests/*.test.js
else
  echo "(Node.js not found on the host; skipping frontend tests in web/tests/)"
fi
