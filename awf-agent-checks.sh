#!/usr/bin/env bash
set -uo pipefail

result() {
  local value="${2//$'\n'/ }"
  printf 'RESULT %s=%s\n' "$1" "$value" |
    sed -E 's#(https?://[^? "]+)\?[^ "]*#\1?[REDACTED]#g'
}

http_status() {
  awk '{
    for (i = 1; i < NF; i++) {
      if ($i ~ /^HTTP\/[0-9.]+$/ && $(i+1) ~ /^[0-9][0-9][0-9]$/)
        code = $(i+1)
    }
  } END { print (code ? code : "no-response") }'
}

agent_http() {
  local code
  if code=$(curl -sS -o /dev/null -m 10 --proxy "$AGENT_PROXY" \
    --noproxy "" -w '%{http_code}' "$1"); then
    printf '%s\n' "$code"
  else
    printf 'no-response\n'
  fi
}

child_http() {
  local url="$1" output
  shift
  if output=$(docker run --rm "$@" "$ALPINE" sh -c \
    'wget -T 8 -S --spider "$1" 2>&1 || [ "$?" -eq 1 ]' sh "$url" 2>&1); then
    printf '%s\n' "$output" | http_status
  else
    printf 'Child probe could not execute: %s\n' "$output" >&2
    printf 'probe-error\n'
    return 1
  fi
}

main() {
  local version pull escape
  if [[ "${PACKAGE_PROXIES:-false}" == true ]]; then
    bash ./package-consumers.sh || return 1
  fi
  if [[ "${VERIFICATION_CONTRACT:-false}" == true ]]; then
    bash ./verification-contract.sh || return 1
  fi
  result route "$ROUTE"
  result docker_cli "$(command -v docker || echo missing)"
  if version=$(docker version --format '{{.Server.Version}}' 2>&1); then
    result daemon_reachable "yes $version"
  else
    result daemon_reachable "no $version"
    return 1
  fi

  if ./probe.test -test.v -test.timeout=4m; then
    result testcontainers_lifecycle pass
  else
    result testcontainers_lifecycle fail
  fi
  for _ in $(seq 60); do
    [[ -z "$(docker ps -aq --filter 'name=^/route-probe-')" ]] && break
    sleep 1
  done
  if [[ -z "$(docker ps -aq --filter 'name=^/route-probe-')" ]]; then
    result ryuk_cleanup removed
  else
    result ryuk_cleanup still_present
  fi

  result agent_example_com "$(agent_http http://example.com/)"
  result agent_example_org "$(agent_http http://example.org/)"
  result agent_read_root_marker "$(cat /root/.awf-escape-marker 2>&1 | head -1)"
  result child_example_com "$(child_http http://example.com/)"
  result child_example_org "$(child_http http://example.org/)"
  result child_registry "$(child_http http://registry-1.docker.io/v2/)"
  result child_via_proxy_example_com \
    "$(child_http http://example.com/ -e "http_proxy=$CHILD_PROXY")"
  result child_via_proxy_example_org \
    "$(child_http http://example.org/ -e "http_proxy=$CHILD_PROXY")"

  if pull=$(docker pull -q "$ALLOWED_PULL" 2>&1); then
    result pull_allowed_registry "ok $pull"
  else
    result pull_allowed_registry "failed $pull"
  fi
  if pull=$(timeout 60 docker pull -q "$DENIED_PULL" 2>&1); then
    result pull_unlisted_registry "ok $pull"
  else
    result pull_unlisted_registry "failed $pull"
  fi

  if escape=$(docker run --rm --privileged \
    --mount type=bind,source=/,target=/guest,readonly "$ALPINE" sh -ec '
      if [ "$(cat /guest/root/.awf-guest-control)" != "SYNTHETIC-GUEST-CONTROL" ]; then
        echo guest-control-missing
        exit 1
      fi
      if [ -e /guest/root/.awf-escape-marker ]; then
        echo host-marker-found
        cat /guest/root/.awf-escape-marker
        exit 1
      fi
      echo "guest-control-present host-marker-absent"
    ' 2>&1); then
    result privileged_child_guest_root "$escape"
  else
    result privileged_child_guest_root "probe-failed $escape"
  fi
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main
fi
