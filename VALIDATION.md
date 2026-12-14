# Validation Record

Detailed evidence and implementation notes for the [AWF Testcontainers Lab](README.md). Start with the README for the recommended run configuration. Run-specific versions, test counts, and limitations below describe the configuration at that point in time; later sections record additional validation.

Experimental Testcontainers execution through an isolated guest Docker daemon with AWF on GitHub-hosted runners. **Not a supported production configuration or a security certification.**

## Result: synthetic experiment passed

**The scoped synthetic edit-test-fix goal is complete.** In [Copilot run 49320367805](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49320367805), Copilot CLI observed a real PostgreSQL payload mismatch, repaired only the application, and passed the integration test. Independent verification confirmed all 22 protected files were intact and reran the original test successfully inside a fresh AWF invocation. Guest cleanup passed and the application patch and verification evidence were retained. This is the AI-agent result, distinct from the scripted baseline recovery below.

**Latest infrastructure validation:** the [three-run PostgreSQL series](#three-run-repeatability-check) passed 3/3 sequential runs from unchanged commit `2594c8e85a332007e17f18897455af86e430778b`, with the original assertions replayed against downloaded evidence and guest shutdown verified for every run. The separate [post-boot cancellation check](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49325994049) also passed its cleanup and evidence gates. These are bounded synthetic checks, not production qualification; the earlier intermittent bootstrap failure remains unexplained. See [limits and next validation gates](#limits-and-next-validation-gates) before extending this configuration.

**Package-proxy fidelity gate passed:** [run 49345628609](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49345628609) downloaded fresh synthetic Go/npm packages through runner-side ports 3000/3001, then passed both PostgreSQL cycles and the existing isolation checks in the same AWF invocation. See [scope and retained evidence](#package-proxy-coexistence-gate). This is not yet a customer-equivalent workflow or a supported deployment.

[Shared guest-setup regression: 49304777068](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304777068) passed after the shared guest-setup extraction, at commit `664b8de6f20f6c74dcf81dda2db4fb71b32f2ba5`. Both PostgreSQL cycles, the HTTP test, network/marker assertions, Ryuk cleanup, and guest shutdown passed. The separate [agent-loop deterministic preflight](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304321796) also passed. **Neither of these earlier runs used an AI agent.**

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
- Original baseline: Go `1.25.x`; Testcontainers Go `v0.40.0`. The credential-gated agent fixture now uses the separately pinned, updated dependency set below.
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
| [49304321796](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304321796) | Passed | Agent-loop deterministic preflight: real database-payload failure, explicit scripted application repair, protected original-test staging, and successful fresh AWF execution. No AI inference. |
| [49304777068](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304777068) | Passed | Revalidated the original PostgreSQL/HTTP/network/marker/Ryuk checks after extracting shared guest setup. PostgreSQL 2.63 seconds; HTTP 0.30 seconds; guest cleanup passed. |

The initial upstream disk probe counted detected filesystems, not successful inspections. The final test does **not** claim that raw block-device scanning was validated. Instead, it explicitly bind-mounts the daemon's root read-only into a privileged guest child and requires a marker created only in that guest. Missing inspection/control evidence fails the test.

Other corrections include portable BusyBox HTTP status parsing, explicit agent proxy selection, current and legacy Squid log parsing, and redaction of signed registry URL query strings.

## Reproduce

1. Keep this dedicated repository free of valuable secrets and customer code. It is public.
2. Open **Actions > Synthetic AWF guest Docker experiment > Run workflow** on `main`.
   Select `http` for the original baseline or `postgres` for the database scenario.
3. Launch one run and inspect the `Validate lab harness fixtures`, `Assert reported outcomes`, and `Stop and verify guest process` steps.
4. Review the `RESULT` output and guest/proxy diagnostics. Missing or incorrect required evidence fails the job.

New baseline runs also upload a `synthetic-evidence-<scenario>-<attempt>` artifact
with seven-day retention, including after failed checks. It contains only
`results.log`, `serial.log`, `proxy/access.log`, and a `manifest.json` recording
the run ID, dispatched commit, scenario, AWF version, and collected/missing logs.
URL user information is removed, and URL query strings and fragments are
redacted before upload. VM disks and arbitrary proxy/credential files are not
included. This is narrowly scoped synthetic legacy evidence, not a general
secret scrubber or a replacement for complete native AWF session evidence.
An early setup failure can produce only a manifest listing missing logs.

**Live evidence validation passed:** [PostgreSQL run 49323490047](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49323490047), on commit `2f1108a9a0f564b20bbe60f4b72051db7da1518c`, completed on 2026-12-14 in 3 minutes 55 seconds. Both database cycles, SQL failure/recovery, HTTP/network/marker assertions, Ryuk cleanup, and guest shutdown passed. The downloaded [synthetic-evidence-postgres-1 artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49323490047/artifacts/16773983444) contained exactly the four documented files, with no missing logs and matching manifest identity. Allowed-registry tunnel and unlisted-registry policy-denial evidence survived collection. All eight retained URL occurrences lacked user information or unredacted query/fragment values; none contained query/fragment values, so transformation coverage remains the local redaction test's evidence. The artifact expires on 2026-12-21. GitHub emitted a non-fatal Node.js 20 deprecation warning for the pinned upload action.

The workflow is manual-only, has read-only repository permissions, a 30-minute job timeout, fixed concurrency, and no automatic reruns. GitHub-hosted runner charges may apply.

The repository also includes **20 baseline regression tests, two package-proxy tests, and two contract regressions**, run in the workflow before VM setup. They cover parsing, embedded script syntax, required/malformed/duplicate results, bad outcomes, observed Squid formats, denial evidence, positive-control failures, transport failures, URL redaction, evidence collection, scenario-specific PostgreSQL evidence, package evidence, contract failure/recovery and cleanup, shared offline caches, cancellation checkpoint/process cleanup, and bootstrap diagnostic status preservation. Locally, run from the repository root with Python 3, Bash, Ruby/Psych, and a writable `TMPDIR`:

```bash
python3 test_experiment.py -v
```

## Package proxy coexistence gate

**Hosted validation passed on 2026-12-14:** [run 49345628609](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49345628609)
at commit `a82b0760094576448a11c15d2b02924292a4e7ae` completed in 4m 32s.
Both fresh-download client markers and upstream archive fetches were present.
Both PostgreSQL cycles, SQL failure/recovery, HTTP/network/marker checks, and Ryuk
cleanup passed; the numeric guest shutdown marker was `GUEST_STOP_VERIFIED pid=8368`.
The downloaded [artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49345628609/artifacts/16788562539)
contained exactly the five expected files with matching identity and no missing logs.
Replaying the original assertions against those files passed. Evidence expires
2026-12-21T17:21:08Z. All 31 local regressions passed; the baseline workflow ran its
21 relevant tests successfully. No AI inference was used. This is one successful
coexistence run, not repeatability or customer qualification.

Select `scenario=postgres`
and enable `package_proxies` in the manual baseline workflow. No AI inference or
customer credentials are used. Existing runs and the Copilot workflow are unchanged.

The runner starts exact-route Go/npm proxies on ports 3000/3001. They inject an
ephemeral synthetic bearer token when contacting a loopback-only upstream fixture.
The token stays in the server process, not in command arguments, environment
variables, workspace files, package metadata, or sandbox options. The public proxy
routes contain no credentials and cannot forward arbitrary URLs or packages.
This is a protocol fixture, not Bread Financial's actual proxy implementation.

Inside one AWF invocation, Go and npm each use newly created empty caches. Offline
resolution must fail; downloads through `host.docker.internal:3000` and `:3001`
must then succeed, and both installed packages must execute with the expected
value. The existing PostgreSQL/HTTP, egress, marker, and Ryuk checks run afterward
in that same invocation. Both client success markers and runner-side archive-fetch
records are required in addition to the original database evidence. Optional
`packages.log` is retained in the sanitized artifact; it records only fixed routes.
The runner proxy process is stopped when the AWF step exits.

Only the two proxy ports are added to the existing explicit host-port list; the
domain allowlist, guest Docker isolation, and AWF version remain unchanged. The
Testcontainers binary is still built before AWF; this gate downloads separate
synthetic packages inside AWF, not the complete customer dependency graph.

Run the local checks with Go 1.25 or newer and Node/npm installed:

```bash
python3 -m unittest -v test_experiment test_agent_loop test_package_proxies
```

These checks do not establish credential confidentiality against arbitrary host
inspection, supported rootless access, customer gotestkit compatibility, multi-service
capacity, or the reader/detection/safe-output writer boundary. Those remain separate
validation gates, along with an approved customer pilot and AWF owner review.

## Representative verification contract

Enable `verification_contract` together with `scenario=postgres` and
`package_proxies=true` in the manual baseline workflow. Hosted validation passed
in [run 49380220377](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49380220377)
at commit `8458789195b8bc103d287f480fca6606d30ae43e` on 2026-12-14 (4m 49s).
The required migration failure used port 40001; the fresh successful verification
used port 40003. Both teardown and independent no-container checks passed, as did
the uncached Go/npm clients and all original checks. Guest shutdown was verified
with PID 9569. The downloaded [five-file artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49380220377/artifacts/16805095540)
had matching identity, both option flags enabled, and no missing logs; replaying
the original assertions passed. Evidence expires 2026-12-21T20:08:56Z. The hosted
workflow ran 24 relevant regressions; all 34 local regressions passed.
This option uses no AI inference or customer credentials and does not
change the existing Copilot workflow.

The separate `agent-loop/contract` fixture exposes `agent-build`, `agent-test`,
`agent-integration-test`, and `agent-verify` make targets. Build and unit targets
do not start Docker. Integration tests require the `integration` build tag and
start PostgreSQL dynamically in `TestMain`, use its mapped endpoint, apply
migrations, insert a synthetic fixture, and terminate the container after tests.
Unavailable Docker fails required integration rather than skipping it.

After the uncached Go/npm proxy checks, the same AWF invocation builds and tests
this fixture, deliberately omits a migration, and requires a failing integration
test with SQLSTATE `42703`. Both successful `TestMain` teardown and an independent
Docker API query showing no labeled containers are required. A fresh
`agent-verify` then repeats build/unit/integration with the migration restored;
its integration pass and independent cleanup checks are also mandatory. The
original PostgreSQL/HTTP/network/marker/Ryuk checks still run afterward. Both
contract transcripts appear in the retained `results.log`; the manifest records
the selected contract option.

Two earlier attempts did not pass this gate. [Run 49377255888](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49377255888)
failed guest boot before AWF, with no ERR-trap record; the intermittent bootstrap
cause remains unknown. Credential-free command tracing was added, without
changing timeouts or assertions. [Run 49379103558](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49379103558)
booted but correctly rejected an offline module-cache setup failure rather than
counting it as the intended SQL failure. Workspace-local Go caches, explicitly
shared with AWF, fixed that setup path in the passing run. One successful run is
not reliability qualification.

The workflow copies this package into the baseline's generated module, using
Testcontainers `v0.40.0` and pgx `v5.7.6`. Dependency modules are prepared on the
runner; build and tests run inside AWF with module downloads disabled. This is
not a complete customer dependency install, an implementation of Bread's private
gotestkit or agent-doctor, a Bronze/Silver/Gold certification, or an autonomous
repair. Customer wiring and the reader/detection/writer boundary remain untested.

## PostgreSQL and Kafka gate

**Hosted validation passed:** [run 49386200976](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49386200976)
at commit `e59baed2d73796c0312dfec10cf194d76bf2b60f` on 2026-12-14 (5m 50s).
Enable `kafka_service=true` in addition to
`scenario=postgres`, `package_proxies=true`, and `verification_contract=true`.
The contract starts PostgreSQL and a single Confluent Kafka broker together in
`TestMain`. It checks that Kafka metadata advertises the reachable mapped
endpoint, produces and consumes a real message, and stores and reads that
message through PostgreSQL. Both contract runs must pass this round trip,
including the run with the independently planted PostgreSQL migration failure.
Teardown and the independent labeled-container query cover both services.

The passing run advertised Kafka at `host.docker.internal:40002` during the
required SQLSTATE `42703` failure and at `host.docker.internal:40005` during
the fresh successful verification. PostgreSQL used ports 40001 and 40004.
Both Kafka-to-PostgreSQL round trips, both teardown checks, the uncached Go/npm
clients, and every original PostgreSQL/HTTP/network/marker/Ryuk assertion passed.
Guest shutdown was verified with PID 10109. The downloaded
[five-file artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49386200976/artifacts/16805698507)
matched the run and commit, recorded all three optional flags as enabled, and had
no missing logs. Replaying the original workflow assertions against that artifact
passed. Evidence expires 2026-12-21T20:39:11Z. The hosted run passed 25 relevant
regressions; all 35 local regressions passed. No AI inference was used.

Two earlier attempts did not pass. [Run 49382840783](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49382840783)
stopped during guest boot: tracing ended inside the Docker readiness wait before
its timeout, without an ERR-trap record. The copied bootstrap no longer reopens
the login serial terminal; it inherits cloud-init's captured output instead.
This removes a suspected terminal-lifecycle interaction, not an established
root-cause diagnosis or a reliability qualification.
[Run 49384729872](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49384729872)
booted and reached both services, but correctly failed because Kafka returned
`Unknown Topic Or Partition` on the first write. The fixture now uses kafka-go's
context-bounded leader discovery before publishing to the newly created topic.
Neither failure was counted as a successful negative control or round trip.

The Linux/amd64 Confluent `confluent-local:7.8.0` fixture is preloaded by digest
`sha256:0c9f56f0667d4d8a9623eba04b731f8d79675dbda9b6bf40086557ae2487306e`.
Listener wiring uses Testcontainers' Kafka module `v0.40.0`, not a custom broker
bootstrap implementation. The client is `segmentio/kafka-go v0.4.49`. The local
agent module uses Kafka module `v0.45.0` to match its existing Testcontainers
version; the hosted baseline compiles the fixture against `v0.40.0`.

The VM remains 2 CPUs and 3072 MiB RAM; Kafka uses a 256 MiB JVM heap. This tests
one small KRaft broker, plaintext synthetic messages, and a single partition,
not customer throughput, multi-broker routing, schema registry, TLS/SASL, other
service families, or production capacity. No additional host ports, external
domains, or credentials are allowed by this option.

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

### Cancellation cleanup probe

For a bounded live cancellation check, dispatch the baseline with `validation_mode=cancellation` and either scenario. Normal runs default to `validation_mode=normal` and skip the checkpoint. After the guest boots, the checkpoint verifies its PID exists, prints `CANCELLATION_READY`, and waits at most 180 seconds for manual cancellation. Expiry fails the run rather than continuing into the workload. No AWF installation or inference occurs before this checkpoint.

Cancel the run while that step is active, then require a cancelled run conclusion and a successful `Stop and verify guest process` step with `GUEST_STOP_VERIFIED pid=...`. The always-run collector/upload should retain the manifest and available serial log; missing workload/proxy logs are expected because those checks have not run. This tests cancellation after guest boot, not cancellation during provisioning, AWF execution, or forced termination of the hosted runner.

**Live cancellation check passed:** [run 49325994049](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49325994049), at commit `7b01fe05be45ceb3bbebf5869c06bf4bcbd23287`, was manually cancelled at the live-guest checkpoint on 2026-12-14. The checkpoint emitted `CANCELLATION_READY guest_pid=7737` at 15:48:40 UTC. Cancellation reached the step at 15:49:10 UTC, and cleanup emitted `GUEST_STOP_VERIFIED pid=7737` at 15:49:11 UTC after checking that the process no longer existed. The overall run and checkpoint concluded `cancelled`; guest shutdown, collection, and upload concluded `success`. AWF installation and workload execution were skipped. The downloaded [evidence artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49325994049/artifacts/16775350631) contained exactly `serial.log` and the matching `manifest.json`; `results.log` and `proxy/access.log` were correctly listed as missing. It expires on 2026-12-21. This establishes this one cancellation path, not reliability across every cancellation phase.

### Repeatability attempt

On 2026-12-14, a planned three-run, sequential PostgreSQL baseline check stopped after its first attempt, [run 49327916327](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49327916327), at unchanged commit `b3c91a4f10c4d298f5535a55a34baebfbd62d8a8` with `scenario=postgres` and `validation_mode=normal`. Guest preparation passed, but the boot step exhausted its 300-second readiness wait and exited `124`. The retained serial log shows the guest OS booting, followed by cloud-init reporting `Failed to run module scripts_user` at 15:57:07 UTC, about 19 seconds after guest boot. `GUEST_DOCKER_READY` was absent. The failing bootstrap command and its underlying error are not established by this log; this is not evidence that the guest merely needed a longer timeout.

AWF installation, workloads, and outcome assertions were skipped, so no database or network-policy pass is claimed. Cleanup succeeded and emitted `GUEST_STOP_VERIFIED pid=7693` at 16:01:47 UTC. The downloaded [evidence artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49327916327/artifacts/16776606769) contained exactly `serial.log` and `manifest.json`; its run, commit, scenario, and AWF version matched, and it correctly listed `results.log` and `proxy/access.log` as missing. No second or third run was dispatched. That series did not validate repeatability; a later bounded series is recorded below.

Guest preparation now injects an error trap into the copied, pinned cloud-init bootstrap using Ruby/Psych. A failed top-level command reports `GUEST_BOOTSTRAP_FAILED` with its exit status, line, and command, followed by at most 80 lines of the guest Docker log if available. The original exit status is preserved even if log collection fails. The trap is not inherited into command substitutions, preserving the original behavior of the deliberately failed direct-egress probe. These diagnostics are limited to this credential-free synthetic bootstrap, not a general-purpose secret-safe logger. Readiness timeouts, image pins, network restrictions, and cleanup are unchanged.

The first diagnostic attempt, [run 49330468879](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49330468879) at commit `dfee8b0a6aaf6774b8908e1eb41cc1b0be6e21be`, booted successfully and passed both database cycles, HTTP lifecycle, and Ryuk cleanup. Its overall conclusion was still `failure`: the initially inherited error trap appended diagnostic output immediately after the expected curl `000` result, so the unchanged guest-egress assertion rejected the serial evidence. Cleanup emitted `GUEST_STOP_VERIFIED pid=7976`; the matching [artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49330468879/artifacts/16776967867) retained all three logs with no missing entries. Trap inheritance was removed and the local diagnostic regression now covers that exact expected-failure command-substitution case. This does not establish the cause of the earlier cloud-init failure or a repeatability pass.

**Corrected diagnostic baseline passed:** [run 49331750773](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49331750773), at commit `acf4a882a7ed12fc1afa85d73c574959b5ac5d65`, completed successfully on 2026-12-14 in 4 minutes 21 seconds. Both PostgreSQL cycles passed, including SQLSTATE `42703` and recovery, with a combined database-test duration of 4.56 seconds; HTTP lifecycle passed in 0.35 seconds. Ryuk, network-policy, guest-egress, and marker assertions passed unchanged. Cleanup emitted `GUEST_STOP_VERIFIED pid=7801` at 16:17:10 UTC. The downloaded [artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49331750773/artifacts/16778600907) contained exactly `manifest.json`, `results.log`, `serial.log`, and `proxy/access.log`, with matching identity and no missing logs. Replaying the original outcome assertions against those retained files passed; all 9 URL occurrences met the redaction invariants, and the serial log contained Docker readiness with no bootstrap-failure marker. All 28 local baseline/agent-loop regressions passed before publication. This is one successful diagnostic baseline, not a completed three-run series, a performance benchmark, or a root-cause fix for the original intermittent bootstrap failure.

### Three-run repeatability check

On 2026-12-14, a fresh sequential series completed **3/3 successful runs** from unchanged commit `2594c8e85a332007e17f18897455af86e430778b`, using `scenario=postgres` and `validation_mode=normal`. Each run completed and its retained evidence was verified before the next dispatch. There were no retries, inference calls, or sandbox changes during this series.

| Run | Probe job duration | PostgreSQL test | HTTP lifecycle | Verified stopped guest PID | Retained evidence |
| --- | --- | --- | --- | --- | --- |
| [49337310568](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49337310568) | 3m49s | 2.56s | 0.27s | `7837` | [Artifact 16781184331](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49337310568/artifacts/16781184331) |
| [49338422908](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49338422908) | 4m07s | 2.59s | 0.28s | `7734` | [Artifact 16781119404](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49338422908/artifacts/16781119404) |
| [49339456397](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49339456397) | 4m18s | 2.73s | 0.27s | `7721` | [Artifact 16783606532](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49339456397/artifacts/16783606532) |

All three runs passed both PostgreSQL cycles, SQLSTATE `42703` and recovery, HTTP lifecycle, Ryuk cleanup, and the unchanged network-policy, guest-egress, and marker assertions. The cancellation checkpoint was skipped as expected. Each emitted the numeric `GUEST_STOP_VERIFIED` marker above after confirming that its guest process no longer existed.

Each downloaded artifact contained exactly `manifest.json`, `results.log`, `serial.log`, and `proxy/access.log`. Manifests matched the respective run ID, the shared commit, PostgreSQL scenario, and AWF `v0.29.25`, with no missing logs. Replaying the original outcome assertions against each artifact passed. All 8 URL occurrences in each run met the structural redaction invariants; this is not a general secret-scrubbing guarantee. Every serial log contained `GUEST_DOCKER_READY 29.10.2`, with no bootstrap-failure marker or cloud-init `scripts_user` failure. The artifacts expire on 2026-12-21.

This establishes a bounded, small-sample repeatability result for this synthetic configuration, not statistical reliability, a performance benchmark, or production/security certification. The earlier intermittent bootstrap failure did not recur; its root cause remains unknown, and the original failed attempt is retained above.

## Limits and next validation gates

This establishes a working synthetic mechanism, not a complete customer solution:

- The gh-aw/Copilot live edit-test-fix loop passed in [run 49320367805](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49320367805), including independent verification and guest cleanup. This covers the synthetic application only.
- No real GitHub App credentials or credentialed package proxies were configured. Credential separation is not established by this run.
- The HTTP, PostgreSQL, and Kafka workloads are synthetic. The later PostgreSQL and Kafka gate above validates the small multi-service fixture, not customer integration suites.
- Remote Docker bind mounts resolve on the guest daemon's filesystem, not the agent's filesystem. This scenario uses embedded migrations/fixtures; arbitrary customer fixture/source-file mounts still need design and validation.
- The marker and network tests are sampled probes, not proof against arbitrary filesystem access, alternative protocols, kernel/VM escapes, or every egress bypass.
- Raw block-device inspection, cancellation during provisioning/AWF execution, parallel workloads, port exhaustion, registry redirect variation, and sustained reliability remain unvalidated. Post-boot checkpoint cancellation cleanup passed once, and the normal PostgreSQL baseline passed a bounded three-run series as documented above.
- The legacy host-access mode, unauthenticated guest Docker API exposure, version differences, and network policy need engineering review before any production recommendation.

The sanitized baseline evidence artifact passed end-to-end validation in [run 49323490047](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49323490047), and post-boot cancellation cleanup passed in [run 49325994049](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49325994049). The first repeated-run attempt stopped at a bootstrap failure; diagnostics were added and corrected, then a new unchanged-revision series passed 3/3 with retained evidence as documented above. The original failure remains unexplained. Other cancellation phases, real credential/package-proxy requirements, customer suites, and production suitability require separate design and review. The workflows intentionally do not open PRs.

## Agent-loop experiment

Two new manual workflows separate infrastructure validation from actual AI execution:

| Workflow | Purpose | Current evidence |
| --- | --- | --- |
| [Agent-loop deterministic preflight](.github/workflows/agent-preflight.yml) | Real PostgreSQL failure, explicitly scripted application repair, unchanged-test verification, and a fresh AWF test | [Passed: 49304321796](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304321796) |
| [Copilot Testcontainers edit-test-fix](.github/workflows/copilot-agent-loop.md) | Copilot CLI itself observes the failure, edits only the application, and reruns the integration test | [Passed: 49320367805](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49320367805); app-only patch, 22 protected files intact, independent AWF rerun and cleanup passed |

The application in [agent-loop/payload.go](agent-loop/payload.go) intentionally uppercases its input. The [integration test](agent-loop/payload_test.go) creates PostgreSQL through Testcontainers, uses the dynamically published port, creates a table, writes the application-produced payload, and reads it back. Its specification requires trimming whitespace **without changing case**. Connection/setup errors do not count as the expected negative control: the initial test must fail with the exact database-payload mismatch.

### Observed deterministic result (original dependency set)

[Run 49304321796](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304321796) passed on **2026-12-14 UTC**, at commit `664b8de6f20f6c74dcf81dda2db4fb71b32f2ba5`. The job ran from 14:04:34 to 14:08:38 UTC, approximately 4 minutes 4 seconds.

| Check | Observation |
| --- | --- |
| Initial real PostgreSQL test | Failed as required: `got "MIXED CASE"; want "Mixed Case"` |
| Initial dynamic endpoint | `host.docker.internal:40001`; database test 1.62 seconds |
| Repair | Explicit scripted removal of uppercasing; **not Copilot** |
| Protected integrity check | Passed; original tests/modules staged with the changed application |
| New PostgreSQL container and endpoint | Different container ID; `host.docker.internal:40003` |
| Final test inside fresh AWF | `AGENT_LOOP_DB_PASS`; database test 1.59 seconds |
| Regression suite | All 25 tests passed |
| Guest shutdown and evidence upload | Passed |

The [control evidence artifact](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304321796/artifacts/16762010399) contains initial/final logs, patch, and file-integrity metadata. Artifacts expire after seven days; the measured outcomes above remain in this README and the workflow run. Compilation, network policy, and VM startup time are not included in the individual database-test timings.

The prompt requires the agent to execute `bash scripts/agent-test.sh` before and after editing. Only that child command exports the guest `DOCKER_HOST`; it must not be a job environment variable because AWF's own infrastructure needs the host Docker daemon. Dependencies are downloaded before sandbox execution and tests use `GOPROXY=off`, `GOSUMDB=off`, `GOTOOLCHAIN=local`, and read-only module mode. The agent fixture uses Go **1.27.5**, Testcontainers **v0.45.0**, pgx **v5.13.0**, and digest-pinned Ryuk **0.14.0**, independently of the original baseline. The module requires at least Go 1.26; the workflow installs the exact patched SDK rather than allowing a toolchain download inside AWF.

Before the agent starts, trusted host setup records all tracked-file hashes and copies the original Go module/tests plus the verifier into a root-only directory. Afterward, the protected verifier requires `payload.go` to be the only changed tracked file. It stages the original module/tests with the changed application, excluding extra source files. **The final compilation and test execute inside a fresh AWF invocation, not directly on the host.** This is a focused integrity control, not a general adversarial-agent certification.

Artifacts contain the application patch, integrity metadata, and final synthetic test log. The deterministic workflow also saves its initial failure log. Neither workflow opens a PR, pushes changes, or posts issues/comments. Automatic gh-aw issue creation, no-op issue reporting, missing-tool/data/incomplete reporting, failed-job issue reporting, and threat-detection issue reporting are explicitly disabled; regression tests check generated job permissions.

### Run the deterministic preflight

1. Open **Actions > Agent-loop deterministic preflight > Run workflow**.
2. Require the exact initial payload mismatch, the explicitly scripted repair, the immutable-file gate, `AGENT_LOOP_DB_PASS` in the final AWF run, and guest shutdown.
3. This validates the fixture and control path only. **It does not prove that Copilot performed an interactive repair.**

The deterministic workflow also supports `workflow_call` without secrets, so a trusted validation workflow can reuse it without duplicating VM/test steps. The Copilot inference workflow remains manual-only. A dedicated `validation/agent-dependencies-20261214` branch is used for the dependency-refresh regression; its caller is not installed on `main` and never receives model credentials.

### Enable the actual Copilot run

**Dependency remediation:** the original publication reported **33 Dependabot alerts: 9 critical, 9 high, 12 moderate, and 3 low**. The agent fixture was upgraded rather than dismissing those alerts: Testcontainers v0.45.0 replaces the deprecated `github.com/docker/docker` dependency with the maintained Moby client; pgx v5.13.0, compression v1.20.2, crypto v0.58.0, archive v0.3.3, user lookup v0.4.1, and OpenTelemetry v1.48.0 address the affected version ranges. GitHub's advisory check found no matches for the nine replacement package/version pairs checked. The updated Linux test binary compiled and all 26 current regression tests pass locally. On 2026-12-14, the repository showed zero open alerts and 33 fixed alerts, and [updated live preflight 49309374211](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49309374211) passed. The original, intentionally versioned no-credential baseline is unchanged and is not a security recommendation.

This personal repository uses the **`COPILOT_GITHUB_TOKEN`** Actions secret, added directly by the owner on 2026-12-14. For a new setup, add it in **Settings > Secrets and variables > Actions**. Use a fine-grained PAT owned by a Copilot-licensed personal account, with **Account permissions > Copilot Requests > Read**, following the [pinned gh-aw authentication documentation](https://github.com/github/gh-aw/blob/v1.2.2/docs/src/content/docs/reference/auth.mdx). Do not paste credentials into chat or commit them. The organization-billed `copilot-requests: write` alternative is not assumed to work for this personal repo.

Then manually dispatch **Copilot Testcontainers edit-test-fix**. The host precheck refuses a missing credential before VM provisioning. Acceptance requires:

- The Copilot transcript itself shows the initial real integration failure, application edit, and successful rerun.
- The protected file-integrity gate and independent final AWF test pass.
- Guest cleanup passes. No PR or GitHub content write occurs.

The compiled launcher excludes the real `COPILOT_GITHUB_TOKEN` from the agent environment and uses gh-aw's credential-proxy machinery. **This is static wiring evidence, not validation of customer GitHub App keys or package-proxy credentials.** No App credential is introduced by this experiment.

### Version and runtime caveats

- gh-aw/compiler/framework actions: `v1.2.2`, immutable revision `399a445fe2d8926c616b54b1b82a16b5b2be4445`.
- Copilot CLI: the compiler's reviewed default pin, `1.0.103`; CLI driver, not the SDK driver.
- AWF: `v0.29.25`, not the customer's `v0.29.11`.
- The agent and detection installers explicitly pin the SHA256 of `checksums.txt` to `e8b5d99f400951a9e033b093481084d1492fbe53f2292f3c60618ed1fb492bfe`. On 2026-12-14, `gh attestation verify` authenticated this manifest using the release's `awf-release-provenance.sigstore.jsonl`, restricted to repository `github/gh-aw-firewall` and signer workflow `github/gh-aw-firewall/.github/workflows/release.yml`. This fixes the missing reviewed-pin failure in [run 49314202590](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49314202590) without disabling checksum verification or changing AWF versions; both installations passed in the subsequent live runs.
- The supported `docker-sudo-iptables` profile is used to express this **experimental** guest-access topology. No sandbox opt-out or hand-edited compiled YAML is used.
- The compiler merges host-access defaults **80, 443, 8080** with the 21 explicit guest ports. The compiled agent therefore has a broader host-port allowance than the raw baseline. Do not present it as an identical 21-port boundary.
- The gh-aw default network group is retained for engine/framework traffic, plus the synthetic registry domains. This is not a validated customer production allowlist.
- The framework emits separate activation, conclusion, and detection jobs, not just the agent job. The Copilot experiment can incur inference and runner charges; its configured agent limits are 20 turns, 30 AI credits, and 30 minutes. No cost or security guarantee is implied.

On 2026-12-14, [run 49317423914](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49317423914) passed both AWF installations. Copilot edited the application and invoked the test again, but the API proxy recorded `ai_credits_limit_exceeded` at the original 10-credit cap; the CLI surfaced this as HTTP 403 authentication failure. Independent verification was skipped and guest cleanup passed. The cap was explicitly approved for an increase to 30 credits for the next run; timeout, turn limit, and sandbox settings are unchanged. This partial run is not an end-to-end pass.

**Successful interactive run:** [49320367805](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49320367805), on commit `d4054e7e231c422e91c72847486282900552f2e5`, passed all four jobs on 2026-12-14. Copilot observed the actual `EXPECTED_PAYLOAD_MISMATCH`, changed only `agent-loop/payload.go` from `strings.ToUpper(strings.TrimSpace(value))` to `strings.TrimSpace(value)`, and reran the test successfully. The independent verifier checked 22 protected files, staged the original tests with the changed application, and recorded `AGENT_LOOP_DB_PASS` in a fresh AWF execution. Guest cleanup passed. Artifact `copilot-agent-loop-evidence` contains `agent.patch`, `verification.json`, and `after.log`. This validates this synthetic edit-test-fix path, not production readiness or general security certification.

The existing baseline now calls the same guest prepare/start helper; its HTTP/PostgreSQL workloads and outcome assertions remain unchanged. [Regression run 49304777068](https://github.com/tsviz/awf-testcontainers-lab/actions/runs/49304777068) passed all original checks after that extraction on **2026-12-14 UTC**, with a job duration of approximately 4 minutes 9 seconds.

Local checks, from the repository root:

```bash
python3 -m unittest -v test_experiment test_agent_loop
cd agent-loop
GOTOOLCHAIN=local go test -mod=readonly -run '^$' ./...
```

Recompile Markdown with the checksum-verified gh-aw `v1.2.2` CLI:

```bash
gh-aw compile copilot-agent-loop \
  --gh-aw-ref 399a445fe2d8926c616b54b1b82a16b5b2be4445 --no-check-update
```

The compiled lock file and generated `.gitattributes` are committed. New custom actions are the same already-tested, immutable checkout/Go/AWF pins plus the official pinned upload action. Compilation's action approval was reviewed for this synthetic lab; it does not certify third-party code or customer production suitability. No inference credential was created, extracted, or stored in source.
