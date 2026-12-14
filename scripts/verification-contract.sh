#!/usr/bin/env bash
set -euo pipefail

export GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0
export GOFLAGS=-mod=readonly

require_teardown() {
  grep -Fxq CONTRACT_TEARDOWN_PASS "$1"
  if [[ "${KAFKA_SERVICE:-false}" == true ]]; then
    grep -Fxq CONTRACT_KAFKA_ROUNDTRIP_PASS "$1"
  fi
  local remaining
  remaining="$(docker ps -aq --filter label=awf.contract=true)"
  if [[ -n "$remaining" ]]; then
    echo '::error::Contract service containers remain after TestMain teardown'
    return 1
  fi
}

make -C contract agent-build agent-test
printf 'RESULT contract_build_unit=pass\n'

if CONTRACT_PLANT_FAILURE=1 make -C contract agent-integration-test >contract-before.log 2>&1; then
  cat contract-before.log
  echo '::error::Planted migration failure unexpectedly passed'
  exit 1
fi
cat contract-before.log
grep -Fxq CONTRACT_EXPECTED_SQLSTATE_42703 contract-before.log
if grep -Fxq CONTRACT_INTEGRATION_PASS contract-before.log; then
  echo '::error::Planted migration failure reported integration success'
  exit 1
fi
require_teardown contract-before.log
printf 'RESULT contract_negative_control=sqlstate-42703\n'
printf 'RESULT contract_negative_cleanup=removed\n'

CONTRACT_PLANT_FAILURE=0 make -C contract agent-verify >contract-after.log 2>&1 || {
  cat contract-after.log
  exit 1
}
cat contract-after.log
grep -Fxq CONTRACT_INTEGRATION_PASS contract-after.log
require_teardown contract-after.log
printf 'RESULT contract_verify=pass\n'
printf 'RESULT contract_positive_cleanup=removed\n'
if [[ "${KAFKA_SERVICE:-false}" == true ]]; then
  printf 'RESULT contract_kafka=roundtrip-pass\n'
fi