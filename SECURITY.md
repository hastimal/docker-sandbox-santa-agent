# Security

This project is a **local demo**. Its defaults favor convenience on your own
machine, not safety on a shared network:

- **Grafana** (port 3000) allows anonymous access, and the anonymous user can
  use Explore.
- **Prometheus, Tempo and the OpenTelemetry Collector** (ports 9090, 3200,
  4317, 4318, 8889) have no authentication.
- Docker publishes these ports on all host interfaces by default. Don't run
  the stack on a machine reachable from untrusted networks. If you need to,
  bind the ports to `127.0.0.1` in `compose.yaml`.

The Santa agent runs inside a Docker Sandbox. Its only allowed outbound
destinations beyond the default sandbox policy are sandbox-scoped rules for
the host collector (`host.docker.internal:4318`, `localhost:4318`), which
`./scripts/stop_all.sh --reset` removes.

Never put real credentials in `.env`; it is passed into the sandbox. The
telemetry exports only explicit, non-sensitive attributes, never environment
variables.

## Reporting a vulnerability

Please report security issues privately through
[GitHub Security Advisories](https://github.com/hastimal/docker-sandbox-santa-agent/security/advisories/new)
rather than opening a public issue.
