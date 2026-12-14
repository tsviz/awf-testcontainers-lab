#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$RUNNER_TEMP/agent-loop-results"
set +e
bash scripts/run-agent-test-awf.sh 2>&1 | tee "$RUNNER_TEMP/agent-loop-results/before.log"
status="${PIPESTATUS[0]}"
set -e
if [[ "$status" == 0 ]] ||
   ! grep -Fq 'EXPECTED_PAYLOAD_MISMATCH: got "MIXED CASE"; want "Mixed Case"' \
      "$RUNNER_TEMP/agent-loop-results/before.log"; then
  echo "::error::Baseline did not fail for the intended database-payload mismatch"
  exit 1
fi
echo "Expected real PostgreSQL assertion failure observed."
