---
name: Copilot Testcontainers edit-test-fix
description: Experimental Copilot CLI repair against guest PostgreSQL through AWF
on:
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: synthetic-awf-guest-docker
  cancel-in-progress: false
runs-on: ubuntu-24.04
timeout-minutes: 30
engine:
  id: copilot
  bare: true
max-turns: 20
max-ai-credits: 10
tools:
  bash: ["*"]
  edit:
network:
  allowed:
    - defaults
    - example.com
    - docker.io
    - docker.com
    - cloudflarestorage.com
    - docker-images-prod.s3.dualstack.us-east-1.amazonaws.com
sandbox:
  agent:
    id: awf
    version: v0.29.25
    checksums-sha256: e8b5d99f400951a9e033b093481084d1492fbe53f2292f3c60618ed1fb492bfe
    runtime: docker-sudo-iptables
    allow-host-ports: [12375, 40000, 40001, 40002, 40003, 40004, 40005, 40006, 40007, 40008, 40009, 40010, 40011, 40012, 40013, 40014, 40015, 40016, 40017, 40018, 40019]
safe-outputs:
  create-issue: false
  noop:
    report-as-issue: false
  report-missing-tool: false
  report-missing-data: false
  report-incomplete: false
  report-failure-as-issue: false
  report-failed-jobs: false
  activation-comments: false
  threat-detection:
    report-as-issue: false
features:
  gh-aw-detection: false
env:
  SCENARIO: postgres
  GUEST_PROFILE: agent
  GOPATH: ${{ github.workspace }}/.agent-go
  GOCACHE: ${{ github.workspace }}/.agent-go-build
pre-steps:
  - name: Require personal-repository Copilot credential before VM setup
    shell: bash
    env:
      COPILOT_GITHUB_TOKEN: ${{ secrets.COPILOT_GITHUB_TOKEN }}
    run: |
      set -euo pipefail
      if [[ -z "$COPILOT_GITHUB_TOKEN" ]]; then
        echo "::error::Add COPILOT_GITHUB_TOKEN as a repository Actions secret. Use a licensed personal fine-grained PAT with Copilot Requests read permission; never paste it into chat."
        exit 1
      fi
pre-agent-steps:
  - name: Fetch pinned guest source
    uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
    with:
      repository: austenstone/actions-playground
      ref: 36d8ac4b079b881c2e074428a3a88e85dda7f505
      path: upstream
      persist-credentials: false
  - name: Install Go
    uses: actions/setup-go@d8cbb8045d7f43706b9177cceb36c1f91a6644d5
    with:
      go-version: '1.27.5'
      cache: false
  - name: Validate fixtures and populate offline Go dependencies
    shell: bash
    env:
      TMPDIR: ${{ runner.temp }}
    run: |
      set -euo pipefail
      python3 -m unittest -v test_experiment test_agent_loop
      cd agent-loop
      go mod download
      test -z "$(gofmt -l ./*.go)"
  - name: Prepare and boot guest
    shell: bash
    run: |
      set -euo pipefail
      bash scripts/guest-vm.sh prepare
      bash scripts/guest-vm.sh start
  - name: Install pinned AWF for fixture checks
    id: fixture_awf
    uses: github/gh-aw-firewall@3381f70dbeb470e488e07b02e2672bafbbef0dd0
    with:
      version: v0.29.25
  - name: Require actual database failure and snapshot immutable files
    shell: bash
    env:
      AWF_IMAGE_TAG: ${{ steps.fixture_awf.outputs.image-tag }}
    run: |
      set -euo pipefail
      bash scripts/agent-negative-control.sh
      sudo python3 scripts/agent-evidence.py snapshot \
        "$GITHUB_WORKSPACE" "/root/awf-agent-loop-$GITHUB_RUN_ID"
post-steps:
  - name: Verify unchanged tests and re-run staged source inside AWF
    shell: bash
    env:
      AWF_IMAGE_TAG: ${{ steps.fixture_awf.outputs.image-tag }}
    run: |
      set -euo pipefail
      sudo python3 "/root/awf-agent-loop-$GITHUB_RUN_ID/verify.py" verify \
        "$GITHUB_WORKSPACE" "/root/awf-agent-loop-$GITHUB_RUN_ID" \
        "$RUNNER_TEMP/agent-loop-results"
      bash scripts/run-agent-test-awf.sh .agent-verified |
        tee "$RUNNER_TEMP/agent-loop-results/after.log"
      grep -Fxq AGENT_LOOP_DB_PASS "$RUNNER_TEMP/agent-loop-results/after.log"
  - name: Stop and verify guest process
    if: always()
    shell: bash
    run: |
      set -euo pipefail
      state="/root/awf-agent-loop-$GITHUB_RUN_ID"
      if sudo test -f "$state/guest-vm.sh"; then
        sudo -E bash "$state/guest-vm.sh" stop
      elif [[ -f "$RUNNER_TEMP/awf-experiment/guest.pid" ]]; then
        bash scripts/guest-vm.sh stop
      fi
  - name: Save synthetic application evidence
    if: always()
    uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02
    with:
      name: copilot-agent-loop-evidence
      path: |
        ${{ runner.temp }}/agent-loop-results/agent.patch
        ${{ runner.temp }}/agent-loop-results/verification.json
        ${{ runner.temp }}/agent-loop-results/after.log
      if-no-files-found: warn
      retention-days: 7
---

# Repair the application using real integration feedback

This is a public synthetic lab, not a customer repository. Do not open a PR,
create issues, push commits, or use GitHub write operations.

The application must trim surrounding whitespace while preserving letter case.
A real PostgreSQL integration test currently fails because the application
changes case. PostgreSQL runs in an isolated guest Docker daemon, not on the
GitHub runner host.

1. Before editing, run `bash scripts/agent-test.sh` from the repository root.
   Observe `EXPECTED_PAYLOAD_MISMATCH` from the real database test.
2. Edit **only `agent-loop/payload.go`** to fix the behavior. Do not edit tests,
   modules, scripts, workflow files, caches, Git configuration, or dependencies.
3. Run **the same command again**. If it fails, investigate and repeat until the
   integration test passes and prints `AGENT_LOOP_DB_PASS`.
4. Briefly report the observed failure, application change, and successful test.

The wrapper sets `DOCKER_HOST` for the test process and uses preloaded offline Go
dependencies. Do not install Docker, mount the host Docker socket, disable Ryuk,
change firewall settings, or substitute mocks. Do not run Go code outside AWF.
Host-side verification checks every tracked file and repeats the test inside a
fresh AWF invocation using the original tests and modules with your changed app.
