# 🎅 Docker Sandbox Santa Agent

**Agent Claus: Can Santa Survive Production?**

An AI-agent demo where Santa plans Christmas deliveries inside a
[Docker Sandbox](https://www.docker.com/products/docker-sandboxes) microVM.
The agent workload runs isolated in the sandbox, and the observability stack
(OpenTelemetry Collector, Prometheus, Tempo, Grafana) runs on the host.

The Santa mission is written in plain Python. It calls simulated inventory,
weather and delivery services and exports traces and metrics over
OpenTelemetry. Business behavior is deterministic: results depend only on the
data files and the selected chaos scenario, which can inject failures,
retries and latency on demand.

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
| `SANTA_CHAOS_MODE` | `off` | Chaos mode: `off`, `weather`, `inventory`, `delivery`, `latency`, `rate-limit`, `mixed` |
| `SANTA_CHAOS_SCENARIO` | | Chaos scenario name (overrides the mode) |
| `SANTA_CHAOS_FILE` | `data/chaos_scenarios.json` | Scenario definitions (optional) |
| `SANTA_MAX_RETRIES` | scenario, else `2` | Retries for retryable delivery failures |
| `SANTA_RETRY_DELAY_MS` | scenario, else `100` | Delay between retries |

Data file paths are relative to the repository root and must live inside it
(only the repository is mounted into the sandbox). If `.env` is missing, the
scripts create it from `.env.example`.

## Quick start

```bash
./scripts/run_observability.sh                    # collector, Prometheus, Tempo, Grafana
./scripts/run_santa.sh --scenario christmas-chaos # run a chaos mission inside Docker Sandbox
```

Then open **http://localhost:3000**. The **🎅 Santa Command Center**
dashboard is Grafana's home page; no login is needed. It refreshes every 10
seconds, so the mission appears a few seconds after it finishes.

## Santa Command Center (Grafana)

The dashboard is provisioned from
[`observability/grafana/dashboards/santa-command-center.json`](observability/grafana/dashboards/santa-command-center.json),
with the Prometheus and Tempo data sources from
[`observability/grafana/provisioning/`](observability/grafana/provisioning/).
Nothing needs to be set up by hand.

| Section | Panels | What it shows |
| ------- | ------ | ------------- |
| 🎁 Mission | Scenario, Gifts Planned / Delivered / Failed, Success Rate, Retries, Mission Duration | The headline numbers for the mission |
| 📦 Deliveries & failures | Delivery Outcomes, Failed Gifts by Reason, Failed Service Calls by Reason, Delivery Attempts & Retries | **Failed Gifts by Reason** counts each undelivered gift once (its final reason). **Failed Service Calls by Reason** counts every failed call, including delivery attempts that later succeeded on retry, so it is not a gift count. |
| ⏱ Latency | Service Latency p50 / p95, Slowest Service Calls (avg by city), Gift Processing Latency | Per-call latency from the histograms. The slowest calls by service and city show injected delays first (e.g. `weather · Dallas`). |
| 🌪 Chaos & cities | Chaos Injections, City Performance | What the scenario injected, by service and effect; delivered, failed and average gift latency per city |
| 🔎 Traces & health | Recent Santa Missions, Failed & Retried Gifts (Tempo), Finding traces, 4 health stats | Clickable traces from Tempo, TraceQL examples, and whether the Santa metrics target, collector, Prometheus and Tempo are up |

**Missions selector** (top left):

- **Latest mission** (default) shows only the most recent run. Every run of
  the agent is a separate OpenTelemetry service instance (the Prometheus
  `instance` label), and the dashboard picks the one with the newest
  `santa_mission_last_run_timestamp_seconds`. Earlier runs never mix into
  the numbers.
- **All missions (last hour)** adds up every run the collector still holds.
  Mission Duration becomes the average per mission.

Expected values after `./scripts/run_santa.sh --scenario christmas-chaos`:

| Panel | Value |
| ----- | ----- |
| Scenario | `christmas-chaos` |
| Planned / Delivered / Failed | 12 / 9 / 3 |
| Success Rate | 75% |
| Retries / Delivery attempts | 5 / 17 |
| Mission Duration | about 1.6 s |
| Failed Gifts by Reason | `inventory_unavailable` 1, `unsafe_weather` 1, `service_unavailable` 1 |
| Chaos Injections | 11 in total: weather latency 3, service_unavailable 3, rate_limited 2, inventory_unavailable 1, timeout 1, unsafe_weather 1 |
| Slowest Service Calls | `weather · Dallas` about 250 ms, `delivery · Austin` about 75 ms (the 300 ms timeout averaged over 4 attempts) |

After `./scripts/run_santa.sh` (normal mode), the latest mission shows
`happy-path`, 12 / 12 / 0, 100%, and no failures or chaos.

### Find a failed gift in Tempo

1. In **Failed & Retried Gifts (Tempo)**, find the gift (for example
   `GIFT-009`, `service_unavailable`, 2 retries) and click its trace link.
   Or click the Trace ID in **Recent Santa Missions**.
2. The trace view opens with the mission's span tree. Failed spans have a
   red error marker. Each delivery attempt is its own `delivery.execute` span
   with `delivery.attempt`, `failure.reason` and `chaos.effects` attributes.
3. From a span, the **Related metrics** links (Tempo → Prometheus) open the
   delivered/failed counts and service latency for that span's city.

You can also search in **Explore → Tempo → TraceQL**, for example
`{ name = "gift.process" && status = error }` or
`{ span.delivery.attempt > 1 }`.

> [!NOTE]
> The metrics do not carry exemplars, so there are no
> click-through-from-a-graph-point links. Use the Tempo tables on the
> dashboard, or the span → metrics links in the trace view.

### Check the dashboard from the command line

```bash
python3 scripts/verify_dashboard.py         # latest mission
python3 scripts/verify_dashboard.py --all   # all missions
```

This runs every dashboard panel's query through Grafana's API (and the Tempo
panels' TraceQL through Tempo's API) and prints what each panel shows. It
exits non-zero if any panel query fails.

### Reset for a clean demo

```bash
./scripts/stop_observability.sh --volumes   # removes containers, stored traces and all metrics
./scripts/run_observability.sh
./scripts/run_santa.sh --scenario christmas-chaos
```

Prometheus and Grafana keep no state between restarts. Tempo's traces live
in a volume, which `--volumes` deletes.

## Start the observability stack

```bash
./scripts/run_observability.sh
```

This runs `docker compose up -d` with [`compose.yaml`](compose.yaml) and waits
until every service, and the Santa Command Center dashboard, is ready.
Grafana is set up for a local demo: anonymous access, with Explore allowed
for the anonymous user. Don't expose it beyond your machine.

| Service | URL / port | Purpose |
| ------- | ---------- | ------- |
| OpenTelemetry Collector | `4317` (OTLP gRPC), `4318` (OTLP HTTP) | Receives telemetry from the agent |
| Collector metrics endpoint | http://localhost:8889/metrics | Santa metrics in Prometheus format |
| Prometheus | http://localhost:9090 | Scrapes the collector; query Santa metrics |
| Tempo | http://localhost:3200 | Stores traces; HTTP API |
| Grafana | http://localhost:3000 | **🎅 Santa Command Center** dashboard (home page), Explore for Prometheus and Tempo |
| Collector self-metrics | `8888` (internal) | Scraped by Prometheus for the health panel |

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
  🌤 Weather: Clear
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
Retries:           0
Mission Duration:  3.4 ms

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

## Chaos scenarios

Chaos is **off by default**. A scenario adds deterministic failures, retries
and latency, with no randomness, so every run of a scenario produces the same
result.

```bash
./scripts/run_santa.sh                             # normal mode: 12 delivered, 0 failed
./scripts/run_santa.sh --list-scenarios            # list scenarios
./scripts/run_santa.sh --scenario christmas-chaos  # run a scenario
```

You can also set `SANTA_CHAOS_SCENARIO=<name>` or a `SANTA_CHAOS_MODE` in
`.env`. `--scenario` takes precedence.

| Scenario | `SANTA_CHAOS_MODE` | What happens | Result |
| -------- | ------------------ | ------------ | ------ |
| `happy-path` | `off` | No chaos | 12 delivered, 0 failed |
| `snowstorm` | `weather` | Chicago weather is a Snowstorm (unsafe) all night | 9 / 3 failed `unsafe_weather` |
| `toy-shortage` | `inventory` | Drones and Guitars out of stock | 10 / 2 failed `inventory_unavailable` |
| `delivery-outage` | `delivery` | Dallas delivery returns `service_unavailable` on every attempt | 9 / 3 failed, 6 retries |
| `rate-limit` | `rate-limit` | Houston delivery is `rate_limited` on the first 2 attempts | 12 / 0 failed, 6 retries |
| `slow-services` | `latency` | Inventory +100 ms, Chicago weather +500 ms, GIFT-001 delivery +1000 ms | 12 / 0 failed, slower |
| `christmas-chaos` | `mixed` | Showcase; see below | **9 / 3 failed, 5 retries** |

`christmas-chaos` has fixed, reproducible results:

| Gift | Injected fault | Outcome |
| ---- | -------------- | ------- |
| GIFT-002 Houston | `rate_limited` on attempts 1 and 2 | delivered after 2 retries |
| GIFT-006 Austin | `timeout` (300 ms) on attempt 1 | delivered after 1 retry |
| GIFT-009 Houston | `service_unavailable` on every attempt | failed after 2 retries |
| GIFT-010 Chicago | Snowstorm arrives on Chicago's 3rd weather check | failed `unsafe_weather` |
| GIFT-011 Austin | Drone stock set to 0 | failed `inventory_unavailable` (not retried) |
| Dallas gifts | Weather service +250 ms | delivered (latency spike) |

Totals: 12 planned, 9 delivered, 3 failed (75%), 17 delivery attempts,
5 retries, 11 chaos injections. The mission takes about 1.6 s. A mission
with failures exits with code `1`.

Example output (abridged):

```text
🎅 Santa Mission Started — Scenario: christmas-chaos

🎁 GIFT-002 → Houston → Bicycle (for Liam, high)
  📦 Inventory: available
  🌧 Weather: Rain
  🚚 Attempt 1: rate_limited
  🔄 Retry 1
  🚚 Attempt 2: rate_limited
  🔄 Retry 2
  🚚 Attempt 3: delivered
✅ GIFT-002 delivered after 2 retries

🎁 GIFT-010 → Chicago → Sled (for Ethan, low)
  📦 Inventory: available
  ❄️ Weather: Snowstorm / unsafe — unsafe_weather
  🚚 Delivery: skipped
❌ GIFT-010 failed: unsafe_weather

...

🎅 Mission Complete

Planned:           12
Delivered:         9
Failed:            3
Success Rate:      75%

Inventory Checks:  12
Weather Checks:    12
Delivery Attempts: 17
Retries:           5
Chaos Injections:  11
Mission Duration:  1601.9 ms

Failures:
  inventory_unavailable  1
  service_unavailable    1
  unsafe_weather         1
```

`🐢` marks a service call slowed by injected latency.

### Failure reasons and retries

| Reason | Source | Retried? |
| ------ | ------ | -------- |
| `inventory_unavailable` | Inventory: item missing or out of stock | no |
| `unsafe_weather` | Weather: city unsafe or unknown | no |
| `delivery_error` | Delivery: permanent error | no |
| `rate_limited` | Delivery: rate limit | yes |
| `timeout` | Delivery: timed out | yes |
| `service_unavailable` | Delivery: service down | yes |

Retryable delivery failures are retried up to `max_retries` times (default 2)
with a fixed delay (default 100 ms). Set `SANTA_MAX_RETRIES` and
`SANTA_RETRY_DELAY_MS` to override. Reasons appear in the console summary,
in span attributes (`failure.reason`, `gift.failure_reason`) and as the
`reason` label on metrics.

### Writing your own scenarios

Scenarios live in [`data/chaos_scenarios.json`](data/chaos_scenarios.json),
or in another file set with `SANTA_CHAOS_FILE`:

```json
"my-scenario": {
  "description": "What it does",
  "retry":     {"max_retries": 3, "delay_ms": 50},
  "weather":   [{"city": "Austin", "condition": "Ice", "delivery_safe": false, "from_check": 2}],
  "inventory": [{"item": "Sled", "stock": 0}],
  "delivery":  [{"city": "Dallas", "reason": "rate_limited", "fail_attempts": 1},
                {"gift_id": "GIFT-005", "reason": "timeout", "latency_ms": 200}],
  "latency":   [{"service": "weather", "city": "Houston", "ms": 300}]
}
```

For `delivery` rules, omit `fail_attempts` to fail every attempt. `latency`
rules accept an optional `city` or `gift_id`. `from_check` delays a weather
change until the Nth check for that city.

## Telemetry

### Traces (Tempo)

Each mission produces one trace:

```text
santa.mission                     mission.gifts_planned, chaos.scenario, mission.retries, sandbox.runtime=docker-sandbox
  ├── gift.process                gift.id, gift.recipient, gift.city, gift.item, gift.priority, gift.status,
  │    │                          gift.attempts, gift.retries, gift.failure_reason
  │    ├── inventory.check        inventory.available, inventory.stock_remaining
  │    ├── weather.check          weather.condition, weather.temperature, weather.delivery_safe
  │    ├── delivery.execute       delivery.attempt=1, delivery.success, delivery.status, delivery.retryable
  │    └── delivery.execute       delivery.attempt=2 ... (one span per retry attempt)
  ├── gift.process
  └── ...
```

Every span also has `service.name` and a measured `duration.seconds`. Failed
spans have status `ERROR` with the failure reason as the status message and a
`failure.reason` attribute. Spans affected by chaos have `chaos.injected=true`,
`chaos.effects`, and a `chaos.injected` span event. Each retry adds a
`delivery.retry` event to the gift span. Only these explicit fields are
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
| `santa_missions_total` | counter | `status`, `scenario` |
| `santa_gifts_planned_total` | counter | |
| `santa_gifts_delivered_total` | counter | `city` |
| `santa_gifts_failed_total` | counter | `city`, `reason` |
| `santa_inventory_checks_total` | counter | `city`, `status` |
| `santa_weather_checks_total` | counter | `city`, `status` |
| `santa_delivery_attempts_total` | counter | `city`, `status` |
| `santa_service_failures_total` | counter | `service`, `city`, `reason` |
| `santa_delivery_retries_total` | counter | `city`, `reason` |
| `santa_gifts_retried_total` | counter | `city`, `outcome` |
| `santa_chaos_injections_total` | counter | `service`, `city`, `reason` (`latency` or a failure reason) |
| `santa_mission_duration_seconds` | histogram | `status`, `scenario` |
| `santa_gift_duration_seconds` | histogram | `city`, `status` |
| `santa_service_duration_seconds` | histogram | `service`, `status`, `city` |
| `santa_mission_last_run_timestamp_seconds` | gauge | `scenario`, `status` (one series per mission instance) |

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

Inspecting failures:

```promql
sum by (reason) (santa_gifts_failed_total)                 # failed gifts by reason
sum by (service, reason) (santa_service_failures_total)    # negative service results
sum by (reason) (santa_delivery_retries_total)             # retries by cause
sum by (outcome) (santa_gifts_retried_total)               # did retries recover?
sum by (service, reason) (santa_chaos_injections_total)    # what chaos injected
max by (service) (santa_service_duration_seconds_sum / santa_service_duration_seconds_count)
```

In Tempo, open the latest `santa.mission` trace (Grafana → Explore → Tempo),
or search with TraceQL:

```text
{ resource.service.name = "santa-agent" && status = error }
{ name = "delivery.execute" && span.delivery.attempt > 1 }
{ span.failure.reason = "rate_limited" }
```

Each mission is its own service instance, so every run has its own series
(`instance` label). Summing without a filter adds up all runs; to see one
run, filter with
`and on(instance) (santa_mission_last_run_timestamp_seconds == scalar(max(santa_mission_last_run_timestamp_seconds)))`,
as the dashboard does. The collector keeps series available for 60
minutes after the last run.

### Verify telemetry from the command line

```bash
python3 scripts/verify_telemetry.py
```

This prints the main Santa metrics from Prometheus and the latest mission trace
hierarchy from Tempo. Failed and retried gifts are listed with their
per-attempt spans, reasons and chaos effects. It exits non-zero if the trace
is incomplete.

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

The tests cover the services, mission totals, telemetry (span hierarchy and
attributes, metric values and labels, graceful handling of export failures)
and chaos: every scenario's frozen results, retry success, retries running
out, non-retryable failures, latency configuration, reason propagation,
metrics, trace status and repeatability. Telemetry tests use in-memory
exporters, and latency tests use a fake clock. No running collector,
Prometheus or Tempo is needed. Locally, the telemetry tests are skipped
unless `requirements.txt` is installed.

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
