# AWF Testcontainers Lab

Experimental Testcontainers execution through an isolated guest Docker daemon with AWF on GitHub-hosted runners. **Not a supported production configuration or a security certification.**

## First live run: partial success, overall failure

[Run 49195517129](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49195517129), executed on 2026-12-14 UTC, failed its strict assertion step. Do not treat it as a passing configuration.

| Check | Observation |
| --- | --- |
| Guest Docker | Reachable from the AWF container; Docker 29.10.2 |
| Go/Testcontainers lifecycle | Passed; the HTTP service test completed in 0.63 seconds |
| Ryuk cleanup | Test container removed |
| Child direct egress | All three sampled destinations reported no response |
| Child via explicit proxy | Allowed example.com returned 200; Squid denied example.org with 403 |
| Host marker checks | Agent could not read the marker; privileged guest child scanned two filesystems and did not report finding it |
| Agent HTTP checks | Failed: example.com reported `000no-response`; other probes reported 400 |
| Allowed Docker Hub pull | Failed because the blob redirect host was not allowlisted |
| Unlisted registry | Squid logged a policy denial for quay.io; the client saw a TLS certificate failure, not the expected HTTP 403 |
| Guest shutdown | Cleanup step succeeded |

### Issues identified for the next iteration

- Make agent HTTP requests use the intended explicit proxy path and retain curl diagnostics. The current agent results do not prove working allowed egress.
- Fix the BusyBox wget status parser: the error text `server returned error: HTTP/1.1 403 Forbidden` was incorrectly reported as `server`, despite Squid recording the denial.
- Add the specific observed Docker Hub blob host, `docker-images-prod.s3.dualstack.us-east-1.amazonaws.com`, to the intended registry allowlist. Do not disable TLS verification or allow all of AWS.
- Parse the actual Squid log format. This run used separate status and outcome fields, such as `GET 403 TCP_DENIED:HIER_NONE` and `CONNECT 200 TCP_DENIED:HIER_NONE`, rather than the harness's assumed `TCP_DENIED/403` syntax. A TLS error alone must never count as policy-denial proof.

Only one run has been launched. No second run has been authorized or started as part of this result.

## Experiment

The manually triggered workflow uses a GitHub-hosted `ubuntu-24.04` runner, AWF `v0.29.25`, and a separate QEMU/KVM guest containing Docker. It checks out immutable synthetic test sources from `austenstone/actions-playground` at commit `36d8ac4b079b881c2e074428a3a88e85dda7f505`.

The checks cover dynamic service access, Ryuk cleanup, selected allow/deny paths, registry pulls, a synthetic host-only marker, and guest shutdown. They are sampled checks, not proof against every isolation or network bypass. Cancellation cleanup and real application workloads need separate validation. The workflow runs synthetic tests inside AWF; it does not yet test a complete gh-aw/Copilot CLI edit-test-fix loop.

## Run

1. Keep this dedicated repository free of valuable secrets and customer code.
2. Open **Actions > Synthetic AWF guest Docker experiment > Run workflow** on `main`.
3. Launch one run and inspect every step and the final conclusion.
4. Review the `RESULT` output and guest/proxy diagnostics. A missing result or failed assertion fails the workflow.

The job has a 30-minute timeout, read-only repository permissions, and no automatic reruns. GitHub-hosted runner charges may apply. This repository is public; use only synthetic data.

Local checks validated workflow parsing, embedded Bash/Python syntax, and assertion success/failure fixtures. The live run demonstrates why fixture validation alone is insufficient: several runtime and log-format assumptions did not hold.

After a complete synthetic pass, evaluate a small Go/PostgreSQL workload, then a real agent feedback loop. Do not copy the legacy host-access and explicit port-forwarding setup into a production environment without owner review.
