# AWF Testcontainers Lab

Experimental Testcontainers execution through an isolated guest Docker daemon with AWF on GitHub-hosted runners. **Not a supported production configuration or a security certification.**

## First experiment

The manually triggered workflow uses a GitHub-hosted `ubuntu-24.04` runner, AWF `v0.29.25`, and a separate QEMU/KVM guest containing Docker. It checks out immutable synthetic test sources from `austenstone/actions-playground` at commit `36d8ac4b079b881c2e074428a3a88e85dda7f505`.

It checks:

- A Go/Testcontainers HTTP service responds on its dynamically assigned port.
- Ryuk removes the test container.
- Allowed requests succeed while unlisted requests are denied.
- Child containers cannot connect directly and can use the permitted proxy path.
- Registry-pull results have matching Squid allow/deny evidence.
- A synthetic host-only marker is not reported as exposed.
- The guest process is stopped after the experiment.

These are sampled checks, not proof against every isolation or network bypass. Cancellation cleanup and real application workloads need separate validation. The workflow runs synthetic tests inside AWF; it does not yet test a complete gh-aw/Copilot CLI edit-test-fix loop.

## Run

1. Keep this dedicated repository free of valuable secrets and customer code.
2. Open **Actions > Synthetic AWF guest Docker experiment > Run workflow** on `main`.
3. Launch one run and inspect every step and the final conclusion.
4. Review the `RESULT` output and guest/proxy diagnostics. A missing result or failed assertion fails the workflow.

The job has a 30-minute timeout, read-only repository permissions, and no automatic reruns. GitHub-hosted runner charges may apply. This repository is public; use only synthetic data.

## Status and follow-up

Initial local checks validated workflow parsing, embedded Bash/Python syntax, and assertion success/failure fixtures. A live run is required to validate the actual VM networking and log-format assumptions.

After the synthetic reproduction passes, evaluate a small Go/PostgreSQL workload, then a real agent feedback loop. Do not copy the legacy host-access and explicit port-forwarding setup into a production environment without owner review.
