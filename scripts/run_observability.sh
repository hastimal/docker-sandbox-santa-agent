#!/usr/bin/env bash
# Start the host-side observability stack (OTel Collector, Prometheus, Tempo, Grafana).
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose up -d

wait_for() {
  local name="$1" url="$2"
  for _ in $(seq 1 60); do
    if curl -fs -o /dev/null "${url}"; then echo "  ✓ ${name} ready"; return 0; fi
    sleep 2
  done
  echo "  ✗ ${name} not ready at ${url} (see: docker compose logs)" >&2
  return 1
}

echo "Waiting for services..."
wait_for "OTel Collector" http://localhost:13133/
wait_for "Prometheus"     http://localhost:9090/-/ready
wait_for "Tempo"          http://localhost:3200/ready
wait_for "Grafana"        http://localhost:3000/api/health
wait_for "Santa Command Center dashboard" http://localhost:3000/api/dashboards/uid/santa-command-center

cat <<'EOF'

Observability stack is up.

🎅 Santa Command Center:
   http://localhost:3000

Prometheus:
   http://localhost:9090

Tempo:
   http://localhost:3200

OTLP (collector): localhost:4317 (gRPC) / localhost:4318 (HTTP)

Next: ./scripts/run_santa.sh --scenario christmas-chaos
EOF
