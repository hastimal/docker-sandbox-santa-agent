# 🎅 Docker Sandbox Santa Agent

**Agent Claus: Can Santa Survive Production?**

An AI-agent demo where Santa plans Christmas deliveries inside a
[Docker Sandbox](https://www.docker.com/products/docker-sandboxes) microVM.
The agent workload runs isolated in the sandbox, and the observability stack
(OpenTelemetry Collector, Prometheus, Tempo, Grafana) runs on the host.

The Santa mission is written in plain Python. It calls simulated inventory,
weather and delivery services and exports traces and metrics over
OpenTelemetry. Business behavior is deterministic: results depend only on the
data files.

```text
Docker Sandbox (microVM)                Host (Docker Compose)
┌──────────────────────┐   OTLP/HTTP   ┌───────────────────────────┐
│ Santa agent (Python) │ ────────────▶ │ OpenTelemetry Collector   │
│  + OpenTelemetry SDK │  host.docker  │   ├─▶ Prometheus  :9090   │
└──────────────────────┘  .internal:   │   └─▶ Tempo       :3200   │
                          4318         │ Grafana :3000 (explore)   │
                                       └───────────────────────────┘
```

## Prerequisites

- macOS 14+ on Apple Silicon (required by Docker Sandboxes for local sandboxes)
- [Homebrew](https://brew.sh)
- Git
- A Docker account (for `sbx login`)
- Docker Desktop (or another Docker Engine with Compose v2), running, for the
  observability stack

## Setup

```bash
# 1. Install the Docker Sandboxes CLI
brew trust docker/tap
brew install docker/tap/sbx
sbx version

# 2. Sign in (opens a browser)
sbx login

# 3. Clone the repository
git clone https://github.com/hastimal/docker-sandbox-santa-agent.git
cd docker-sandbox-santa-agent

# 4. Create your environment file
cp .env.example .env
```

### Configuration (`.env`)

| Variable | Default | Purpose |
| -------- | ------- | ------- |
| `SANDBOX_NAME` | `santa-agent` | Name of the Docker Sandbox |
| `SANTA_AGENT_NAME` | `santa` | Agent name, passed into the sandbox |
| `SANTA_ENV` | `local` | Environment label (also `deployment.environment` in telemetry) |
| `SANTA_LOG_LEVEL` | `INFO` | Log level, passed into the sandbox |
| `SANTA_GIFTS_FILE` | `data/gifts.json` | Gift requests file (optional) |
| `SANTA_INVENTORY_FILE` | `data/inventory.json` | Inventory stock file (optional) |
| `SANTA_WEATHER_FILE` | `data/weather.json` | City weather file (optional) |
| `SANTA_TELEMETRY_ENABLED` | `true` | Export traces and metrics (`false` turns telemetry off) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://host.docker.internal:4318` | OTLP/HTTP collector endpoint, as seen from the sandbox |
| `OTEL_SERVICE_NAME` | `santa-agent` | `service.name` of the exported telemetry |
| `SANTA_OTLP_TIMEOUT_SECONDS` | `5` | Export timeout (optional) |

Data file paths are relative to the repository root and must live inside it
(only the repository is mounted into the sandbox). If `.env` is missing, the
scripts create it from `.env.example`.

## Quick start

```bash
./scripts/run_observability.sh   # start the collector, Prometheus, Tempo, Grafana
./scripts/run_santa.sh           # run the Santa mission inside Docker Sandbox
```

Then open Prometheus at http://localhost:9090 or Grafana at
http://localhost:3000 (Explore → Tempo) to see the mission's metrics and trace.

## Start the observability stack

```bash
./scripts/run_observability.sh
```

This runs `docker compose up -d` with [`compose.yaml`](compose.yaml) and waits
until every service is ready.

| Service | URL / port | Purpose |
| ------- | ---------- | ------- |
| OpenTelemetry Collector | `4317` (OTLP gRPC), `4318` (OTLP HTTP) | Receives telemetry from the agent |
| Collector metrics endpoint | http://localhost:8889/metrics | Santa metrics in Prometheus format |
| Prometheus | http://localhost:9090 | Scrapes the collector; query Santa metrics |
| Tempo | http://localhost:3200 | Stores traces; HTTP API |
| Grafana | http://localhost:3000 | Explore Prometheus and Tempo (anonymous viewer access) |

Configuration files:
[`telemetry/otel-collector-config.yaml`](telemetry/otel-collector-config.yaml),
[`observability/prometheus.yml`](observability/prometheus.yml),
[`observability/tempo.yaml`](observability/tempo.yaml),
[`observability/grafana/provisioning/`](observability/grafana/provisioning/).

## Start the sandbox

```bash
./scripts/sandbox_start.sh
```

This script:

- creates a `shell` sandbox named `$SANDBOX_NAME` with the repository mounted
  as its workspace, and starts it
- makes sure `python3` is available
- installs [`requirements.txt`](requirements.txt) into a virtualenv inside the
  sandbox at `/home/agent/.venvs/santa-agent`, outside the shared workspace
- adds a sandbox-scoped network rule so the agent can reach the collector on
  the host (see [Sandbox-to-host networking](#sandbox-to-host-networking))

`run_santa.sh` and `run_tests.sh` call it automatically. The first time you
create a sandbox, `sbx` may ask you to choose a network policy; **Balanced** is
fine.

## Validate the runtime

```bash
./scripts/sandbox_test.sh
```

This checks that Python runs inside the sandbox, prints
`Santa agent runtime is running inside Docker Sandbox.`, and confirms that
`.env` values and an extra `-e` variable reach the sandbox. It exits non-zero
if any check fails.

## Run the Santa mission

```bash
./scripts/run_santa.sh
```

This starts the sandbox if needed and runs `python -m santa_agent` inside it.
The command exits `0` when every gift is delivered and `1` if any delivery
fails.

### How a mission runs

```text
Santa Coordinator
  → load gift requests and plan deliveries (priority: high, normal, low)
  → for each gift:
      Inventory Service  check stock and reserve one unit
      Weather Service    check conditions in the destination city
      Delivery Service   deliver, or skip if out of stock or unsafe weather
  → mission summary
```

| Service | Code | Data | Result fields |
| ------- | ---- | ---- | ------------- |
| Inventory | [`services/inventory_service.py`](services/inventory_service.py) | [`data/inventory.json`](data/inventory.json) | `available`, `requested_item`, `stock_remaining`, `reason` |
| Weather | [`services/weather_service.py`](services/weather_service.py) | [`data/weather.json`](data/weather.json) | `city`, `condition`, `temperature`, `delivery_safe`, `reason` |
| Delivery | [`services/delivery_service.py`](services/delivery_service.py) | inventory + weather results | `success`, `gift_id`, `city`, `recipient`, `delivery_status`, `reason` |

A gift fails when its item is missing or out of stock, or when its city is
missing from the weather data or marked `"delivery_safe": false`.

Sample output (abridged):

```text
🎅 Santa Mission Started

Gifts planned: 12

🎁 GIFT-001 → Austin → LEGO Set (for Emma, high)

  📦 Inventory: available
  🌤  Weather: Clear
  🚚 Delivery: delivered

✅ GIFT-001 delivered

...

🎅 Mission Complete

Planned:           12
Delivered:         12
Failed:            0
Success Rate:      100%

Inventory Checks:  12
Weather Checks:    12
Delivery Attempts: 12
Mission Duration:  3.2 ms

Observability:
  Traces:  enabled → http://host.docker.internal:4318
  Metrics: enabled → http://host.docker.internal:4318
```

If the collector can't be reached, the mission still completes normally and
the footer shows `export failed (...)` instead of `enabled`.

### Data files

`data/inventory.json` maps item name to units in stock:

```json
{"LEGO Set": 5, "Bicycle": 3, "Coal": 0}
```

`data/weather.json` maps city to its conditions:

```json
{"Chicago": {"condition": "Snow", "temperature_f": 24, "delivery_safe": true}}
```

Set `"delivery_safe": false` (optionally with a `"reason"`) to block
deliveries to a city.

### Gift requests

Sample requests live in [`data/gifts.json`](data/gifts.json). Each entry has:

```json
{"gift_id": "GIFT-001", "recipient": "Emma", "city": "Austin", "gift": "LEGO Set", "priority": "high"}
```

`priority` is `high`, `normal` (default) or `low`. To use your own list, point
`SANTA_GIFTS_FILE` in `.env` at a file inside the repository.

## Telemetry

### Traces (Tempo)

Each mission produces one trace:

```text
santa.mission                     mission.gifts_planned, sandbox.runtime=docker-sandbox
  ├── gift.process                gift.id, gift.recipient, gift.city, gift.item, gift.priority, gift.status
  │    ├── inventory.check        inventory.available, inventory.stock_remaining
  │    ├── weather.check          weather.condition, weather.temperature, weather.delivery_safe
  │    └── delivery.execute       delivery.success, delivery.status
  ├── gift.process
  └── ...
```

Every span also has `service.name` and a measured `duration.seconds`. Failed
gifts and services get an error status. Only these explicit fields are
exported; environment variables and secrets are never added to telemetry.

Find traces in Grafana (Explore → Tempo → Search, service `santa-agent`), or
use the Tempo API directly:

```bash
curl -s "http://localhost:3200/api/search?tags=service.name%3Dsanta-agent&limit=5"
curl -s "http://localhost:3200/api/traces/<traceID>"
```

### Metrics (Prometheus)

| Metric | Type | Labels |
| ------ | ---- | ------ |
| `santa_missions_total` | counter | `status` |
| `santa_gifts_planned_total` | counter | |
| `santa_gifts_delivered_total` | counter | `city` |
| `santa_gifts_failed_total` | counter | `city`, `reason` |
| `santa_inventory_checks_total` | counter | `city`, `status` |
| `santa_weather_checks_total` | counter | `city`, `status` |
| `santa_delivery_attempts_total` | counter | `city`, `status` |
| `santa_service_failures_total` | counter | `service`, `city`, `reason` |
| `santa_mission_duration_seconds` | histogram | `status` |
| `santa_gift_duration_seconds` | histogram | `city`, `status` |
| `santa_service_duration_seconds` | histogram | `service`, `status` |

Durations are real elapsed time. Gift IDs and recipients only appear in
traces, never as metric labels.

Example queries (http://localhost:9090):

```promql
sum(santa_gifts_delivered_total)
sum by (city) (santa_gifts_delivered_total)
sum(santa_delivery_attempts_total)
sum by (service) (santa_service_duration_seconds_sum) / sum by (service) (santa_service_duration_seconds_count)
histogram_quantile(0.95, sum by (le) (rate(santa_gift_duration_seconds_bucket[5m])))
```

Counters add up across runs. The collector keeps series available for 60
minutes after the last run.

### Verify telemetry from the command line

```bash
python3 scripts/verify_telemetry.py
```

This prints the main Santa metrics from Prometheus and the latest mission trace
hierarchy from Tempo. It exits non-zero if the trace is incomplete.

### Sandbox-to-host networking

Inside the sandbox, `localhost` is the sandbox itself, not your Mac. The agent
reaches the host-side collector at **`host.docker.internal:4318`** (OTLP/HTTP).
Sandboxes deny outbound traffic by default, so `sandbox_start.sh` adds
sandbox-scoped allow rules equivalent to:

```bash
sbx policy allow network --sandbox santa-agent "host.docker.internal:4318,localhost:4318"
```

Both names are needed: the sandbox's network proxy checks the connection as
`localhost:4318` on the host. The rules are removed with the sandbox.

### Troubleshooting OTLP connectivity

| Symptom | Check / fix |
| ------- | ----------- |
| Footer shows `export failed` | Is the stack up? Run `./scripts/run_observability.sh`, then `curl -s localhost:13133` on the host. |
| Still `export failed` with the stack up | Run `sbx policy ls --wide \| grep 4318`. Both rules should be listed for your sandbox; rerun `./scripts/sandbox_start.sh` to add them. |
| Requests blocked | Run `sbx policy log santa-agent` and look for blocked `localhost:4318` entries. |
| Test from inside the sandbox | `sbx exec santa-agent curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{}' http://host.docker.internal:4318/v1/traces` should print `200`. |
| No Santa metrics in Prometheus | Check http://localhost:9090/targets: `santa-agent` should be `UP`. Run a mission, then wait about 5 seconds for the scrape. |
| No trace in Tempo | Tempo needs about 15 seconds after startup to accept traces. Rerun the mission and check `docker compose logs tempo otel-collector`. |
| Port already in use | Stop whatever is using 3000, 3200, 4317, 4318, 8889 or 9090, or change the host ports in `compose.yaml`. |

To run without telemetry, set `SANTA_TELEMETRY_ENABLED=false` in `.env`.

## Run the tests

```bash
./scripts/run_tests.sh                               # inside the sandbox (all tests)
python3 -m unittest discover -s tests -t . -v        # or locally (Python 3.10+)
```

The tests cover the services, mission totals, and telemetry: span hierarchy
and attributes, metric values and labels, and graceful handling of export
failures. Telemetry tests use in-memory exporters; no running collector,
Prometheus or Tempo is needed. Locally they are skipped unless
`requirements.txt` is installed.

## Stop and clean up

```bash
./scripts/sandbox_stop.sh                 # stop the sandbox (can be restarted)
./scripts/sandbox_stop.sh --rm            # stop and delete the sandbox
./scripts/stop_observability.sh           # stop and remove the observability containers
./scripts/stop_observability.sh --volumes # ...and delete stored traces
sbx ls                                    # list sandboxes
```

## License

See [LICENSE](LICENSE).
