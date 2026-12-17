#!/usr/bin/env bash
# Create (if needed) and start the Santa agent Docker Sandbox, then make sure
# the Python runtime, dependencies and OTLP network access are in place.
source "$(dirname "$0")/_common.sh"

if sandbox_exists; then
  echo "Sandbox '${SANDBOX_NAME}' already exists."
else
  echo "Creating sandbox '${SANDBOX_NAME}' with workspace ${REPO_ROOT}"
  # .env is passed per command (sbx exec --env-file), not sandbox-wide: OTEL_* variables
  # in the whole sandbox would make other processes in it export telemetry too.
  sbx create --name "${SANDBOX_NAME}" shell "${REPO_ROOT}"
fi

# exec starts a stopped sandbox; this also confirms it is reachable.
sbx exec "${SANDBOX_NAME}" true

# Ensure python3 is present (the default shell kit ships it; install if not).
if ! sbx exec "${SANDBOX_NAME}" sh -c 'command -v python3' >/dev/null 2>&1; then
  echo "python3 not found in sandbox; installing..."
  sbx exec -u root "${SANDBOX_NAME}" sh -c 'apt-get update && apt-get install -y --no-install-recommends python3 python3-venv'
fi

# Python dependencies go into a virtualenv in the sandbox's home directory
# (not the shared workspace). Reinstalled only when requirements.txt changes.
sbx exec "${SANDBOX_NAME}" sh -c "
  set -e
  venv=\"${SANDBOX_VENV}\"
  stamp=\"\$venv/.requirements.sha256\"
  want=\$(sha256sum '${REPO_ROOT}/requirements.txt' | cut -d' ' -f1)
  if [ ! -x \"\$venv/bin/python\" ] || [ \"\$(cat \"\$stamp\" 2>/dev/null)\" != \"\$want\" ]; then
    echo 'Installing Python dependencies in sandbox...'
    python3 -m venv \"\$venv\"
    \"\$venv/bin/pip\" install --quiet --disable-pip-version-check -r '${REPO_ROOT}/requirements.txt'
    echo \"\$want\" > \"\$stamp\"
  fi
"

# Allow this sandbox to reach the host-side OpenTelemetry Collector (OTLP/HTTP).
# Sandboxes deny outbound traffic by default. Code uses host.docker.internal;
# the sandbox proxy evaluates that as localhost on the host, so allow both.
if ! sbx policy ls --wide 2>/dev/null | grep "sandbox:${SANDBOX_NAME}" | grep -q "localhost:${OTLP_HTTP_PORT}"; then
  sbx policy allow network --sandbox "${SANDBOX_NAME}" \
    "host.docker.internal:${OTLP_HTTP_PORT},localhost:${OTLP_HTTP_PORT}" >/dev/null 2>&1 || true
fi

echo "Sandbox '${SANDBOX_NAME}' is running."
sbx ls
