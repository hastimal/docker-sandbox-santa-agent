# 🎅 Docker Sandbox Santa Agent

**Agent Claus: Can Santa survive production?**

Santa's delivery agent plans Christmas deliveries inside an isolated
[Docker Sandbox](https://www.docker.com/products/docker-sandboxes) microVM.
It calls inventory, weather and delivery services, hits deterministic
production-style failures (snowstorms, toy shortages, rate limits, timeouts,
outages), retries what it can, and exposes every gift, service call, retry
and latency spike through OpenTelemetry, Prometheus, Tempo and a Grafana
**Santa Command Center**.

![Santa Command Center](docs/images/santa-command-center.png)

## What this demo shows

- **Docker Sandbox isolation**: the agent runs in a microVM with
  deny-by-default networking. Its only extra permission is a sandbox-scoped
  rule to reach the telemetry collector.
- **A deterministic agent workflow**: a coordinator plans the deliveries,
  then runs inventory → weather → delivery for each gift.
- **Service failures and retries**: machine-readable failure reasons. Retries
  apply only to retryable delivery failures.
- **Chaos engineering**: named, reproducible scenarios with no randomness.
- **OpenTelemetry**: one trace per mission, low-cardinality metrics, and
  graceful behavior when telemetry is down.
- **Prometheus, Tempo, Grafana**: a provisioned dashboard that opens as
  Grafana's home page, with trace drill-down.
- **An interactive browser game**: press SPACE to deliver each gift. Every
  press is one real gift processed in the sandbox.

## Architecture

```mermaid
flowchart LR
    user([User]) --> runall["scripts/run_all.sh"]

    subgraph sandbox["Docker Sandbox (microVM, sbx)"]
        agent["Santa coordinator<br/>python -m santa_agent"]
        chaos["Chaos injector<br/>data/chaos_scenarios.json"]
        inv["Inventory service"]
        wx["Weather service"]
        dlv["Delivery service<br/>+ retries"]
        agent --> inv & wx & dlv
        chaos -. wraps .-> inv & wx & dlv
    end

    subgraph host["Host: Docker Compose"]
        otel["OpenTelemetry Collector<br/>:4317 gRPC · :4318 HTTP"]
        prom["Prometheus :9090"]
        tempo["Tempo :3200"]
        graf["Grafana :3000<br/>Santa Command Center"]
        otel -- "metrics (:8889 scrape)" --> prom
        otel -- "traces (OTLP)" --> tempo
        prom --> graf
        tempo --> graf
    end

    runall -- "sbx create / exec" --> sandbox
    runall -- "docker compose up" --> host
    agent -- "OTLP/HTTP via host.docker.internal:4318" --> otel
```

The Santa workload runs **inside** Docker Sandbox, and the observability
stack runs **outside** it as normal Docker containers. The sandbox reaches the
host only through the OTLP port, which `scripts/sandbox_start.sh` allows with
a sandbox-scoped network rule.

## Quick start

**Prerequisites:**

- macOS 14+ on Apple Silicon (required by local Docker Sandboxes)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), running
- [Homebrew](https://brew.sh), Git, Python 3 (on the host, for the
  verification scripts; standard library only)
- A Docker account

```bash
# 1. Install the Docker Sandboxes CLI and sign in (opens a browser)
brew trust docker/tap
brew install docker/tap/sbx
sbx login

# 2. Clone and configure
git clone https://github.com/hastimal/docker-sandbox-santa-agent.git
cd docker-sandbox-santa-agent
cp .env.example .env

# 3. Run the whole demo
./scripts/run_all.sh --scenario christmas-chaos
```

Then open **http://localhost:3000**.

`run_all.sh` runs these steps:

1. Preflight checks (Docker, Compose, `sbx` and its login, Python, free ports)
2. Start the observability stack
3. Create and start the Docker Sandbox (Python dependencies, network rule)
4. Run the Santa mission inside the sandbox
5. Verify the metrics in Prometheus and the trace in Tempo
6. Check that every Grafana dashboard panel loads, then print the URLs

The first run takes a few minutes while Docker images and the sandbox image
are pulled. The first time you ever create a sandbox, `sbx` may ask you to
choose a network policy; **Balanced** is fine.

Gift failures in a chaos scenario are expected and don't make `run_all.sh`
fail. It exits non-zero only for infrastructure problems: preflight failures,
a mission that didn't complete, telemetry that couldn't be exported, or
failed verification.

### Run the happy path

```bash
./scripts/run_all.sh                 # default scenario: happy-path, no chaos
```

### Run Christmas Chaos

```bash
./scripts/run_all.sh --scenario christmas-chaos
./scripts/run_demo.sh                # same, with a presentation-style summary
```

Once the stack and sandbox are up, you can run more missions quickly:

```bash
./scripts/run_santa.sh --scenario snowstorm
./scripts/run_santa.sh --list-scenarios
```

## What you should see

`christmas-chaos` is frozen. Every run produces:

| Metric | Value |
| ------ | ----: |
| Planned | 12 |
| Delivered | 9 |
| Failed | 3 |
| Success Rate | 75% |
| Delivery Attempts | 17 |
| Retries | 5 |
| Chaos Injections | 11 |
| Mission Duration | about 1.6 s |

Failures: `inventory_unavailable` 1 (GIFT-011 Drone), `unsafe_weather` 1
(GIFT-010, a Chicago snowstorm on the 3rd check), `service_unavailable` 1
(GIFT-009, gave up after 2 retries). GIFT-002 recovers after 2 `rate_limited`
retries and GIFT-006 after 1 `timeout`.

End of the `run_demo.sh` output:

```text
🎅 Santa Production Demo

Scenario:           christmas-chaos

Planned:               12
Delivered:              9
Failed:                 3
Success Rate:         75%
Delivery Attempts:     17
Retries:                5
Chaos Injections:      11
Mission Duration:    1.60s

✓ Matches the frozen 'christmas-chaos' results
✓ Tempo has the complete mission trace
✓ Grafana dashboard loads and every panel query succeeds

🎅 Santa demo is ready (scenario: christmas-chaos)

Santa Command Center (Grafana):
   http://localhost:3000
Prometheus:
   http://localhost:9090
Tempo:
   http://localhost:3200
```

Mission console output (abridged):

```text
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
```

Check a running demo at any time with:

```bash
./scripts/verify_demo.sh                    # latest mission, targets, trace, dashboard
./scripts/verify_demo.sh christmas-chaos    # also require the frozen values
```

## Interactive Santa Game

Press SPACE to deliver a gift. Every move is a real, instrumented operation
running inside Docker Sandbox.

```bash
./scripts/run_game.sh --scenario christmas-chaos
```

Then open **http://localhost:8080**.

![Santa game: rate-limited delivery](docs/images/game-retry.png)

| Key | Action |
| --- | ------ |
| `SPACE` | Deliver the next gift (the first press starts the mission) |
| `R` | Restart the mission |
| `P` | Pause / resume |

Pick a scenario in the selector (default `christmas-chaos`; `happy-path` and
all other scenarios are available). Each SPACE press moves Santa to the next
stop and asks the backend to process **one** gift. The animation then plays
what really happened: 🎁 → 🏠 ✅, `429 RATE LIMITED` → 🔄 retry, `TIMEOUT`,
❄️ `DELIVERY BLOCKED`, 📦 `EMPTY`, or `SERVICE UNAVAILABLE`.

- **The game is only the visual layer.** Each gift goes through the same
  coordinator, services, chaos injector, retry policy and telemetry as
  `run_santa.sh`, running inside the Docker Sandbox.
- **Operational Metrics** (delivered, failed, attempts, retries, success
  rate, chaos events) come from the mission state returned by the sandbox.
  The browser doesn't calculate them. Success rate is delivered out of the
  gifts processed so far, and at the end it equals delivered / planned.
- **Game Score** is just for fun (+10 delivered, −2 per retry, −10 failed;
  christmas-chaos scores 50). It is not an operational metric.
- After the last gift, the completion screen shows the frozen results
  (12 / 9 / 3 / 75% / 17 attempts / 5 retries / 11 chaos injections), with
  links to Grafana, Prometheus, Tempo and **this mission's trace**. Grafana
  shows the same mission; it even updates while you play, because the game
  pushes metrics every 5 seconds.

```mermaid
flowchart TB
    browser["Browser game<br/>web/ (HTML, CSS, JS)"] -- "HTTP localhost:8080<br/>(sbx port publish)" --> api
    subgraph sandbox["Docker Sandbox"]
        api["Game API<br/>santa_agent.game_server"] --> mission["Santa mission (one gift per call)<br/>MissionSession → coordinator"]
        mission --> svc["Inventory · Weather · Delivery · Chaos · Retries"]
        mission --> otel_sdk["OpenTelemetry SDK"]
    end
    otel_sdk -- "OTLP host.docker.internal:4318" --> collector["OTel Collector"]
    collector --> prom["Prometheus"] & tempo["Tempo"]
    prom & tempo --> grafana["Grafana"]
```

The game server, API and mission all run **inside** the sandbox. The host only
holds the `sbx exec` session that keeps the server attached (sandboxes stop
when no session is attached) and the published port. Each mission is its own
telemetry service instance with one `santa.mission` trace, exactly like a
batch run. Its duration covers the time you spent playing.

| Successful delivery | Snowstorm blocks a gift | Mission complete |
| --- | --- | --- |
| ![Successful delivery](docs/images/game-delivery.png) | ![Snowstorm](docs/images/game-storm.png) | ![Mission complete](docs/images/game-complete.png) |

You can also play without a browser, with one API call per gift:

```bash
python3 scripts/play_game.py --scenario christmas-chaos
```

API (served from the sandbox on port 8080): `GET /api/scenarios`,
`GET /api/mission/status`, `POST /api/mission/start {"scenario": "..."}`,
`POST /api/mission/next`, `POST /api/mission/reset`.

Stop the game with `./scripts/stop_game.sh`; `./scripts/stop_all.sh` stops
it too. An unfinished mission is closed with status `aborted`.

## Santa Command Center

Open **http://localhost:3000**. The **🎅 Santa Command Center** is the home
page, with no login. It refreshes every 10 seconds.

| Row | Panels |
| --- | ------ |
| 🎁 Mission | Scenario, Gifts Planned / Delivered / Failed, Success Rate, Retries, Mission Duration |
| 📦 Deliveries & failures | Delivery Outcomes. **Failed Gifts by Reason** counts each undelivered gift once. **Failed Service Calls by Reason** counts every failed call, including attempts that were retried successfully. Delivery Attempts & Retries. |
| ⏱ Latency | Service latency p50/p95; slowest calls by service and city (e.g. `weather · Dallas` about 250 ms in christmas-chaos); gift processing latency |
| 🌪 Chaos & cities | Chaos Injections by service and effect; City Performance (delivered, failed, average latency) |
| 🔎 Traces & health | Recent missions and failed or retried gifts (from Tempo, clickable); TraceQL cheat sheet; health of the Santa metrics target, collector, Prometheus and Tempo |

The **Missions** selector (top left) defaults to **Latest mission**, so
earlier runs never mix into the numbers. **All missions (last hour)** adds up
every run. The dashboard is provisioned from
[`observability/grafana/dashboards/`](observability/grafana/dashboards/);
nothing needs to be set up by hand.

## Explore traces

![Trace view](docs/images/trace-view.png)

Each mission is one trace:

```text
santa.mission                 chaos.scenario, mission.gifts_planned, mission.retries
  ├── gift.process            gift.id, gift.city, gift.status, gift.retries, gift.failure_reason
  │    ├── inventory.check    inventory.available, inventory.stock_remaining
  │    ├── weather.check      weather.condition, weather.delivery_safe
  │    ├── delivery.execute   delivery.attempt=1, failure.reason=rate_limited   (ERROR)
  │    ├── delivery.execute   delivery.attempt=2, failure.reason=rate_limited   (ERROR)
  │    └── delivery.execute   delivery.attempt=3                                (OK)
  └── ...
```

To find a failed gift:

1. On the dashboard, open **Failed & Retried Gifts (Tempo)**, find the gift
   (e.g. `GIFT-009`, `service_unavailable`, 2 retries) and click its trace.
2. In the trace view, red markers flag error spans. Each delivery attempt is
   its own `delivery.execute` span with `delivery.attempt`, `failure.reason`
   and `chaos.effects`.
3. From a span, **Related metrics** jumps to Prometheus queries for that
   span's city.

Or search in **Explore → Tempo → TraceQL**:

```text
{ name = "santa.mission" }
{ name = "gift.process" && status = error }
{ name = "delivery.execute" && span.delivery.attempt > 1 }
{ span.failure.reason = "rate_limited" }
```

## Chaos scenarios

Chaos is off by default. Every scenario is deterministic.

| Scenario | What happens | Result |
| -------- | ------------ | ------ |
| `happy-path` | No chaos | 12 delivered, 0 failed |
| `snowstorm` | Chicago is unsafe all night | 9 / 3 failed `unsafe_weather` |
| `toy-shortage` | Drones and Guitars out of stock | 10 / 2 failed `inventory_unavailable` |
| `delivery-outage` | Dallas delivery always `service_unavailable` | 9 / 3 failed, 6 retries |
| `rate-limit` | Houston delivery `rate_limited` on the first 2 attempts | 12 / 0 failed, 6 retries |
| `slow-services` | Inventory +100 ms, Chicago weather +500 ms, GIFT-001 delivery +1000 ms | 12 / 0 failed, slower |
| `christmas-chaos` | Late Chicago storm, Drone shortage, Houston outage, rate limits, a timeout, slow Dallas weather | **12 / 9 / 3, 5 retries** |

| Failure reason | Source | Retried? |
| -------------- | ------ | -------- |
| `inventory_unavailable` | Inventory: missing or out of stock | no |
| `unsafe_weather` | Weather: unsafe or unknown city | no |
| `delivery_error` | Delivery: permanent error | no |
| `rate_limited`, `timeout`, `service_unavailable` | Delivery: transient | yes, up to 2 retries with a 100 ms delay by default |

Scenarios are defined in
[`data/chaos_scenarios.json`](data/chaos_scenarios.json). You can add your
own, for example:

```json
"my-scenario": {
  "description": "What it does",
  "retry":     {"max_retries": 3, "delay_ms": 50},
  "weather":   [{"city": "Austin", "condition": "Ice", "delivery_safe": false, "from_check": 2}],
  "inventory": [{"item": "Sled", "stock": 0}],
  "delivery":  [{"city": "Dallas", "reason": "rate_limited", "fail_attempts": 1}],
  "latency":   [{"service": "weather", "city": "Houston", "ms": 300}]
}
```

For `delivery` rules, omit `fail_attempts` to fail every attempt. `latency`
rules accept an optional `city` or `gift_id`.

## Observability

| Service | Address |
| ------- | ------- |
| Grafana (Santa Command Center) | http://localhost:3000 |
| Santa game | http://localhost:8080 (published from the sandbox) |
| Prometheus | http://localhost:9090 |
| Tempo API | http://localhost:3200 |
| OTLP gRPC | `localhost:4317` |
| OTLP HTTP | `localhost:4318` (the agent uses `host.docker.internal:4318`) |
| Collector Prometheus endpoint | http://localhost:8889/metrics |
| Collector health | http://localhost:13133 |

**Metrics** (low-cardinality labels; gift IDs and recipients appear only in
traces):

| Metric | Labels |
| ------ | ------ |
| `santa_missions_total` | `scenario`, `status` |
| `santa_gifts_planned_total` | |
| `santa_gifts_delivered_total` | `city` |
| `santa_gifts_failed_total` | `city`, `reason` |
| `santa_inventory_checks_total`, `santa_weather_checks_total`, `santa_delivery_attempts_total` | `city`, `status` |
| `santa_delivery_retries_total` | `city`, `reason` |
| `santa_gifts_retried_total` | `city`, `outcome` |
| `santa_service_failures_total` | `service`, `city`, `reason` |
| `santa_chaos_injections_total` | `service`, `city`, `reason` |
| `santa_mission_duration_seconds` (histogram) | `scenario`, `status` |
| `santa_gift_duration_seconds` (histogram) | `city`, `status` |
| `santa_service_duration_seconds` (histogram) | `service`, `status`, `city` |
| `santa_mission_last_run_timestamp_seconds` (gauge) | `scenario`, `status` |

Every mission is its own OpenTelemetry service instance (the Prometheus
`instance` label). To query only the latest mission, add the dashboard's
filter:

```promql
sum(santa_gifts_failed_total
    and on(instance) (santa_mission_last_run_timestamp_seconds
                      == scalar(max(santa_mission_last_run_timestamp_seconds))))
```

Command-line checks: `python3 scripts/check_mission.py` (latest mission
summary), `python3 scripts/verify_telemetry.py` (metrics plus the trace tree),
`python3 scripts/verify_dashboard.py` (every dashboard panel).

## Configuration

`.env` (copied from [`.env.example`](.env.example)) is passed to the agent
in the sandbox on every run.

| Variable | Default | Purpose |
| -------- | ------- | ------- |
| `SANDBOX_NAME` | `santa-agent` | Docker Sandbox name |
| `SANTA_AGENT_NAME`, `SANTA_ENV`, `SANTA_LOG_LEVEL` | `santa`, `local`, `INFO` | Runtime labels (`SANTA_ENV` → `deployment.environment`) |
| `SANTA_GIFTS_FILE` | `data/gifts.json` | Gift requests |
| `SANTA_INVENTORY_FILE` | `data/inventory.json` | Stock per item |
| `SANTA_WEATHER_FILE` | `data/weather.json` | Weather per city |
| `SANTA_TELEMETRY_ENABLED` | `true` | Export traces and metrics |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://host.docker.internal:4318` | Collector, as seen from the sandbox |
| `OTEL_SERVICE_NAME` | `santa-agent` | `service.name` |
| `SANTA_OTLP_TIMEOUT_SECONDS` | `5` | Export timeout |
| `SANTA_CHAOS_MODE` | `off` | `off`, `weather`, `inventory`, `delivery`, `latency`, `rate-limit`, `mixed` |
| `SANTA_CHAOS_SCENARIO` | | Scenario name (overrides the mode; `--scenario` overrides both) |
| `SANTA_CHAOS_FILE` | `data/chaos_scenarios.json` | Scenario definitions |
| `SANTA_MAX_RETRIES`, `SANTA_RETRY_DELAY_MS` | scenario, else `2`, `100` | Retry policy |

Data file paths are relative to the repository root and must stay inside it,
because only the repository is mounted into the sandbox. Python dependencies
([`requirements.txt`](requirements.txt), pinned) are installed into a
virtualenv inside the sandbox, not on your Mac.

## Testing

```bash
./scripts/run_tests.sh                           # inside the sandbox: all Python tests, then frontend tests on the host (Node.js)
python3 -m unittest discover -s tests -t . -v    # on the host; telemetry tests are skipped without the OpenTelemetry packages
node --test web/tests/*.test.js                  # frontend game logic only
./scripts/sandbox_test.sh                        # sandbox runtime smoke test
```

The tests cover the services, workflow totals, every chaos scenario's frozen
results, retries, telemetry spans and metrics (with in-memory exporters),
static checks of the Grafana dashboard, incremental missions (every scenario
matches batch mode), the game HTTP API (including input validation), and the
frontend animation and score logic (using real API results). None of them
need a running stack.

## Scripts

| Script | Purpose |
| ------ | ------- |
| `run_all.sh [--scenario NAME] [--demo] [--skip-verify]` | Full demo in one command |
| `run_game.sh [--scenario NAME]` / `stop_game.sh` | Interactive browser game on http://localhost:8080 |
| `play_game.py [--scenario NAME] [--presses N]` | Play the game through its API (no browser) |
| `run_demo.sh` | `run_all.sh --demo` (christmas-chaos plus summary) |
| `verify_demo.sh [SCENARIO]` | Verify a running demo |
| `stop_all.sh [--volumes \| --reset]` | Stop or reset everything |
| `preflight.sh` | Prerequisite checks only (read-only) |
| `run_santa.sh [--scenario NAME \| --list-scenarios]` | One mission in the sandbox (exits `1` if gifts fail) |
| `run_observability.sh` / `stop_observability.sh [--volumes]` | Host observability stack only |
| `sandbox_start.sh` / `sandbox_stop.sh [--rm]` / `sandbox_test.sh` | Sandbox only |
| `run_tests.sh` | Unit tests inside the sandbox |

## Stop

```bash
./scripts/stop_all.sh
```

This stops the sandbox but keeps it, along with its installed dependencies,
for a fast restart. It removes the observability containers, which clears
metrics and Grafana state; stored traces are kept.

```bash
./scripts/stop_all.sh --volumes     # also delete stored traces
```

## Full reset

```bash
./scripts/stop_all.sh --reset
```

This deletes the sandbox (its virtualenv, its network rules, the game server
and its published port) and all observability containers and volumes, which
is the right state for clean screenshots. Your `.env` and the downloaded Docker images are kept. Start
again with `./scripts/run_all.sh`.

## Troubleshooting

| Problem | Fix |
| ------- | --- |
| `not signed in to Docker` / preflight says not signed in | `sbx login` |
| First sandbox asks for a network policy | Choose **Balanced**. Make sure the script isn't piped, so you can see the prompt. |
| `Cannot connect to the Docker daemon` | Start Docker Desktop. |
| Ports already in use | `./scripts/preflight.sh` shows which program holds each port (3000, 3200, 4317, 4318, 8889, 9090, 13133). Stop it, or change the host ports in `compose.yaml`. The game needs 8080; `run_game.sh` names the program if it is taken. |
| Game page says it cannot reach the API | Rerun `./scripts/run_game.sh`. The server log is `.santa-game.log`. |
| Mission footer says `export failed` | Collector unreachable. Run `./scripts/run_observability.sh`, then `curl -s localhost:13133`. |
| Still `export failed` with the stack up | Check the sandbox network rules: `sbx policy ls --wide \| grep 4318` should list **both** `host.docker.internal:4318` and `localhost:4318`, because the sandbox proxy checks host traffic as `localhost`. Rerun `./scripts/sandbox_start.sh` to add them. `sbx policy log santa-agent` shows blocked requests. |
| Test from inside the sandbox | `sbx exec santa-agent curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{}' http://host.docker.internal:4318/v1/traces` should print `200`. |
| Dashboard empty | Run a mission, then wait about 10 seconds (scrape interval plus dashboard refresh). Check http://localhost:9090/targets. |
| No trace in Tempo | Tempo needs about 15 seconds after startup before it accepts traces. `run_all.sh` waits for this. Rerun the mission. |
| Remember: `localhost` in the sandbox | Inside the sandbox, `localhost` is the sandbox itself. Use `host.docker.internal` for host services. |

See [SECURITY.md](SECURITY.md). The stack is for local use only: Grafana is
anonymous, and the other services have no authentication.

## License

[Apache License 2.0](LICENSE).
