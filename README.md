# 🎅 Docker Sandbox Santa Agent

**Agent Claus: Can Santa Survive Production?**

An AI-agent demo where Santa plans Christmas deliveries inside a
[Docker Sandbox](https://www.docker.com/products/docker-sandboxes) microVM.
The agent workload runs isolated in the sandbox; observability tooling runs
outside it.

Currently included: a Santa mission workflow (load gift requests → plan
deliveries → process each gift → mission summary) written in plain Python and
executed inside Docker Sandbox, with configuration passed in from `.env`.

## Prerequisites

- macOS 14+ on Apple Silicon (required by Docker Sandboxes for local sandboxes)
- [Homebrew](https://brew.sh)
- Git
- A Docker account (for `sbx login`)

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

| Variable           | Default       | Purpose                                   |
| ------------------ | ------------- | ----------------------------------------- |
| `SANDBOX_NAME`     | `santa-agent` | Name of the Docker Sandbox                |
| `SANTA_AGENT_NAME` | `santa`       | Agent name, passed into the sandbox       |
| `SANTA_ENV`        | `local`       | Environment label, passed into the sandbox |
| `SANTA_LOG_LEVEL`  | `INFO`        | Log level, passed into the sandbox        |
| `SANTA_GIFTS_FILE` | `data/gifts.json` | Gift requests file (optional, relative to repo root) |

If `.env` is missing, the scripts create it from `.env.example`.

## Start the sandbox

```bash
./scripts/sandbox_start.sh
```

This creates a `shell` sandbox named `$SANDBOX_NAME` with the repository
mounted as its workspace, starts it, and makes sure `python3` is available.
On the very first sandbox you create, `sbx` may ask you to choose a network
policy; **Balanced** is fine.

## Validate the runtime

```bash
./scripts/sandbox_test.sh
```

Expected output (abridged):

```text
Santa agent runtime is running inside Docker Sandbox.
python: 3.x (/usr/bin/python3)
platform: Linux aarch64
SANTA_AGENT_NAME=santa
SANTA_ENV=local
SANTA_LOG_LEVEL=INFO
SANTA_TEST_VAR=ho-ho-ho
PASS: Santa agent runtime is running inside Docker Sandbox.
PASS: SANTA_AGENT_NAME=santa
PASS: SANTA_ENV=local
PASS: SANTA_TEST_VAR=ho-ho-ho
```

The script exits non-zero if any check fails.

Run the runtime manually or open a shell:

```bash
sbx exec --env-file .env santa-agent sh -c "cd \"$PWD\" && python3 -m santa_agent.runtime"
sbx exec -it santa-agent bash
```

## Run the Santa mission

```bash
./scripts/run_santa.sh
```

This starts the sandbox if needed and runs `python3 -m santa_agent` inside it.
Gifts are delivered in priority order (`high`, `normal`, `low`). The command
exits `0` when every gift is delivered and `1` if any delivery fails.

Sample output (abridged):

```text
🎅 Santa Mission Started

Gifts planned: 12

🎁 GIFT-001 → Austin → LEGO Set (for Emma, high)
✅ Delivered

🎁 GIFT-002 → Houston → Bicycle (for Liam, high)
✅ Delivered

...

🎅 Mission Complete

Planned:   12
Delivered: 12
Failed:    0
Success:   100%
```

### Gift requests

Sample requests live in [`data/gifts.json`](data/gifts.json). Each entry has:

```json
{"gift_id": "GIFT-001", "recipient": "Emma", "city": "Austin", "gift": "LEGO Set", "priority": "high"}
```

`priority` is `high`, `normal` (default) or `low`. To use your own list, point
`SANTA_GIFTS_FILE` in `.env` at a file inside the repository.

## Stop and clean up

```bash
./scripts/sandbox_stop.sh        # stop the sandbox (can be restarted)
./scripts/sandbox_stop.sh --rm   # stop and delete the sandbox
sbx ls                           # list sandboxes
```

## License

See [LICENSE](LICENSE).
