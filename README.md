# AWF Testcontainers Lab

An experimental reference implementation for running Go Testcontainers integration tests from inside the GitHub Agentic Workflows firewall (AWF), using Docker in a disposable virtual machine.

I built this with substantial help from GitHub Copilot, which contributed to the implementation, tests, troubleshooting, and documentation. I'm sharing the approach and validation results as a starting point for others to evaluate and improve.

**Experimental:** validated with synthetic workloads on GitHub-hosted runners, not an officially supported production configuration or a security certification.

## How it works

Test commands run inside AWF. Docker and the test containers run in a separate QEMU/KVM guest on the same runner. The commands connect to the guest Docker API, not the runner host's Docker socket.

```text
GitHub-hosted Ubuntu runner
  AWF: Go tests / optional Copilot agent
    -> forwarded Docker API and service ports
  Disposable VM: Docker -> PostgreSQL + Kafka + Ryuk
```

The lab uses AWF `v0.29.25` with its legacy `docker-sudo-iptables` runtime on `ubuntu-24.04`. The guest has 2 CPUs and 3 GiB RAM. Images and dependencies are pinned; network access uses explicit proxy rules.

## Try it

Use a dedicated fork with no customer code or valuable secrets. The baseline needs no inference credential and makes no AI calls; GitHub Actions runner charges may apply.

1. Open **Actions > Synthetic AWF guest Docker experiment > Run workflow** on `main` in your fork.
2. Select the following inputs:

| Input | Value |
| --- | --- |
| `scenario` | `postgres` |
| `validation_mode` | `normal` |
| `package_proxies` | `true` |
| `verification_contract` | `true` |
| `kafka_service` | `true` |

3. Require **Assert reported outcomes** and **Stop and verify guest process** to pass. Review the `synthetic-evidence-postgres-1` artifact for logs and the run manifest. Artifacts expire after seven days.

For a smaller baseline, leave the three optional flags disabled and select `http` or `postgres`.

## What is verified

The [PostgreSQL + Kafka run](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49386200976) passed on 2026-12-14 in approximately six minutes:

- Fresh Go and npm package downloads through synthetic authenticated runner-local proxies.
- Build, unit tests, and tagged integration tests using make targets and Go `TestMain`.
- PostgreSQL and Kafka running together, with a real message round trip and database read/write.
- A required migration failure, followed by a fresh successful verification with the migration restored. This recovery is scripted, not AI-driven.
- Container teardown, independent checks for leftover containers, sampled network/marker assertions, and verified VM shutdown.

The downloaded evidence was checked against the original workflow assertions. See the [validation record](VALIDATION.md) for exact revisions, logs, earlier runs, and failure investigations.

## Optional Copilot demo

The separate **Copilot Testcontainers edit-test-fix** workflow demonstrates an agent observing a PostgreSQL test failure, changing only application code, and passing an independently rerun test. [That run passed](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49320367805); it did not include the later Kafka/proxy scenario.

It requires a Copilot-licensed account and a `COPILOT_GITHUB_TOKEN` Actions secret, and incurs inference usage. Read the [setup and acceptance checks](VALIDATION.md#enable-the-actual-copilot-run) before enabling it. The workflows do not open PRs or push changes.

## Before adapting it

- **Validate your workload.** Real package registries, credentials, application suites, and the reader/detection/writer GitHub App boundary are not covered. The proxy packages and service data here are synthetic.
- **Account for remote Docker.** Bind mounts resolve on the guest filesystem, not the agent filesystem. This lab embeds migrations and fixtures and forwards a fixed pool of 20 service ports.
- **Review security and support.** The guest Docker API is privileged and unauthenticated. Legacy AWF host access and sampled network/marker checks do not establish credential confidentiality or protection against arbitrary host inspection.
- **Qualify reliability and capacity.** One small plaintext Kafka broker is not a production topology. Earlier intermittent guest bootstrap failures have no proven root cause; passing runs do not establish sustained reliability.

Start with a sanitized integration test in a controlled pilot, then review the configuration with your security and platform owners.