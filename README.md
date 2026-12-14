# AWF Testcontainers Lab

Experimental Testcontainers execution through an isolated guest Docker daemon with AWF on GitHub-hosted runners. **Not a supported production configuration or a security certification.**

## Result: synthetic experiment passed

[PostgreSQL run 49297092721](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49297092721) also passed on **2026-12-14 UTC**, using commit `6e5a07553f992b603d226374e0fc67219990d2ba`. It included both database cycles, the original HTTP service test, all network/marker assertions, and cleanup. See the PostgreSQL scenario below.

[Passing run 49197777284](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49197777284) completed on **2026-12-14 UTC** using commit `b3571974458947f35ac2338b7ab1bb4df2939a43`. The fixture tests, runtime assertions, and guest cleanup all passed. Approximate run wall time was 3 minutes 34 seconds; this is not an application performance benchmark.

| Check | Observed result |
| --- | --- |
| Guest Docker reachable from AWF | Docker 29.10.2 responded |
| Go/Testcontainers lifecycle | HTTP service test passed in 0.88 seconds, using a dynamically published port |
| Ryuk cleanup | Test container removed |
| Agent through explicit proxy | example.com returned 200; example.org returned 403 |
| Child direct egress | Three sampled destinations returned no response |
| Child through explicit proxy | example.com returned 200; example.org returned 403 |
| Allowed registry pull | `docker.io/library/busybox:1.37` pulled successfully |
| Unlisted registry pull | quay.io failed, with a matching Squid `TCP_DENIED` event |
| Agent host-marker probe | Synthetic host-only file was not readable at the probed path |
| Privileged child daemon-root bind | Guest-only control marker was present; host-only marker was absent |
| Guest direct egress | Sampled direct-IP HTTP request failed |
| Guest shutdown | Stop-and-verify step passed |

For the denied HTTPS registry, the client saw a certificate-validation failure while Squid recorded `CONNECT 200 TCP_DENIED:HIER_NONE`. **A certificate error alone is not accepted as denial proof.** The assertion also requires the matching destination/method/outcome in the proxy log. TLS verification remains enabled.

## Architecture and pinned inputs

The agent-side synthetic commands run inside AWF. Docker and the test containers run in a separate QEMU/KVM guest on the same disposable GitHub-hosted Ubuntu runner. The agent connects to the **guest daemon**, not the runner host's Docker socket.

- GitHub-hosted runner: `ubuntu-24.04`.
- AWF: `v0.29.25`, using the legacy host-access path for this experiment.
- Guest: Ubuntu Noble, 2 vCPUs, 3072 MiB RAM, 12 GiB virtual disk.
- Guest Docker: `29.10.2`.
- Go: `1.25.x`; Testcontainers Go: `v0.40.0`.
- Upstream synthetic Go/cloud-init sources: `austenstone/actions-playground` at `36d8ac4b079b881c2e074428a3a88e85dda7f505`.
- Actions are pinned by commit; guest image and Docker archive are checksum-verified; initial container fixtures are pinned by digest.

The guest uses restricted QEMU user networking. Its daemon and child containers use an explicit proxy path for permitted internet access. Twenty forwarded ports, 40000-40019, support this small synthetic dynamic-port test; this is not an arbitrary-scale networking solution. The reachable guest Docker API is privileged access to the guest, not a narrow test-only permission.

The allowlist covers example.com and the required Docker registry/CDN destinations. It includes the specific observed blob host `docker-images-prod.s3.dualstack.us-east-1.amazonaws.com`, not all of AWS. Child workloads needing network access must use the guest-accessible proxy.

## What changed during validation

| Run | Outcome | Finding |
| --- | --- | --- |
| [49195517129](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49195517129) | Failed | Core Testcontainers test passed, but agent proxy requests, status parsing, registry blob allowlisting, and assumed Squid log format needed correction. |
| [49196914771](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49196914771) | Failed | Functional network checks passed. The strengthened block-device probe reported zero successfully mounted filesystems, so the workflow correctly refused to pass. |
| [49197777284](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49197777284) | Passed | Replaced the unusable block-device scan with a positive-control daemon-root bind inspection; all current assertions and cleanup passed. |
| [49297092721](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49297092721) | Passed | Added two fresh PostgreSQL databases, migrations, fixture checks, a required SQL failure, and scripted recovery while retaining the HTTP and network/marker checks. |

The initial upstream disk probe counted detected filesystems, not successful inspections. The final test does **not** claim that raw block-device scanning was validated. Instead, it explicitly bind-mounts the daemon's root read-only into a privileged guest child and requires a marker created only in that guest. Missing inspection/control evidence fails the test.

Other corrections include portable BusyBox HTTP status parsing, explicit agent proxy selection, current and legacy Squid log parsing, and redaction of signed registry URL query strings.

## Reproduce

1. Keep this dedicated repository free of valuable secrets and customer code. It is public.
2. Open **Actions > Synthetic AWF guest Docker experiment > Run workflow** on `main`.
   Select `http` for the original baseline or `postgres` for the database scenario.
3. Launch one run and inspect the `Validate lab harness fixtures`, `Assert reported outcomes`, and `Stop and verify guest process` steps.
4. Review the `RESULT` output and guest/proxy diagnostics. Missing or incorrect required evidence fails the job.

The workflow is manual-only, has read-only repository permissions, a 30-minute job timeout, fixed concurrency, and no automatic reruns. GitHub-hosted runner charges may apply.

The repository also includes **15 regression tests**, run in the workflow before VM setup. They cover parsing, embedded script syntax, required/malformed/duplicate results, bad outcomes, observed Squid formats, denial evidence, positive-control failures, transport failures, URL redaction, and scenario-specific PostgreSQL evidence. Locally, run from the repository root with Python 3, Bash, Ruby/Psych, and a writable `TMPDIR`:

```bash
python3 test_experiment.py -v
```

## PostgreSQL scenario

**Live validation passed:** [run 49297092721](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49297092721). The `postgres` option keeps the HTTP baseline and all network/marker assertions and additionally runs a Go integration test against two independently created PostgreSQL containers.

| Measurement | Observed result |
| --- | --- |
| Database cycle 1 | Passed via `host.docker.internal:40001` |
| Database cycle 2 | Passed via `host.docker.internal:40002` |
| Combined database test | Passed in 4.70 seconds |
| Original HTTP test in the same run | Passed in 0.41 seconds |
| Deliberate failure | SQLSTATE `42703` required in each cycle |
| Corrective migration and same-query retry | Passed in each cycle |
| Ryuk | Removed all `route-probe-` test containers after the binary exited |
| Network and guest-marker assertions | Passed |
| Guest shutdown | Passed |
| Whole workflow | Approximately 4 minutes 1 second, including setup; not an application performance benchmark |

Each cycle creates a fresh database through Testcontainers, connects through its dynamically published port, applies a migration, loads two JSON fixture records, and verifies their values. A query deliberately references a missing column and must fail with PostgreSQL SQLSTATE `42703`, not a connection error. A second migration adds that column; the same query must then succeed with the expected value. Both containers remain for Ryuk to clean up after the test binary exits.

SQL migrations and JSON fixtures are embedded in the Go binary. They are sent over the database connection rather than bind-mounted from an agent path that would not exist on the remote Docker guest. The PostgreSQL image is pinned to Linux/amd64 digest `sha256:5d522d0586817f1c679d9ae2c1952fc2989fefe65d48738982b48501c558f6ee`; pgx is pinned to `v5.7.6`.

The database uses only a synthetic password and plaintext PostgreSQL on the disposable guest connection. This does not change registry TLS verification, and it is not a production database-security recommendation. Recovery is scripted test code, not an autonomous agent repair.

## Limits and next validation gates

This establishes a working synthetic mechanism, not a complete customer solution:

- No full gh-aw compilation or Copilot CLI edit-test-fix loop was exercised.
- No real GitHub App credentials or credentialed package proxies were configured. Credential separation is not established by this run.
- The HTTP and PostgreSQL workloads are synthetic. Kafka and customer integration suites remain untested.
- Remote Docker bind mounts resolve on the guest daemon's filesystem, not the agent's filesystem. This scenario uses embedded migrations/fixtures; arbitrary customer fixture/source-file mounts still need design and validation.
- The marker and network tests are sampled probes, not proof against arbitrary filesystem access, alternative protocols, kernel/VM escapes, or every egress bypass.
- Raw block-device inspection, cancellation cleanup, parallel workloads, port exhaustion, registry redirect variation, and repeated-run reliability remain unvalidated.
- The legacy host-access mode, unauthenticated guest Docker API exposure, version differences, and network policy need engineering review before any production recommendation.

The next validation gate is the real gh-aw/Copilot CLI feedback loop: the agent must receive an integration-test failure, edit the application or migration, and rerun successfully before opening a PR. The scripted SQL recovery above is not evidence that an agent can do this. That experiment also needs a separately reviewed authentication setup and the actual credential/package-proxy requirements.
