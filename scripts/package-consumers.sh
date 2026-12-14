#!/usr/bin/env bash
set -euo pipefail

command -v go >/dev/null
command -v npm >/dev/null
command -v node >/dev/null
consumer_root="$(mktemp -d)"
trap 'chmod -R u+w "$consumer_root"; rm -rf "$consumer_root"' EXIT
export GOPATH="$consumer_root/gopath" GOMODCACHE="$consumer_root/modules"
export GOCACHE="$consumer_root/go-build" GOTOOLCHAIN=local GOSUMDB=off
export GOPRIVATE= GONOPROXY= GONOSUMDB= GOFLAGS= GOENV=off GOWORK=off
export npm_config_cache="$consumer_root/npm-cache"
touch "$consumer_root/npm-userconfig" "$consumer_root/npm-globalconfig"
export npm_config_userconfig="$consumer_root/npm-userconfig"
export npm_config_globalconfig="$consumer_root/npm-globalconfig"
export NO_PROXY=host.docker.internal,localhost,127.0.0.1
export no_proxy="$NO_PROXY"
mkdir "$consumer_root/go" "$consumer_root/npm"
cd "$consumer_root/go"
cat >go.mod <<'EOF'
module lab.invalid/consumer

go 1.25

require lab.invalid/private/message v1.0.0
EOF
cat >main.go <<'EOF'
package main
import (
    "fmt"
    "lab.invalid/private/message"
)
func main() { fmt.Println(message.Value()) }
EOF
if GOPROXY=off go mod download >/dev/null 2>&1; then
  echo 'Unexpected cached Go fixture' >&2
  exit 1
fi
export GOPROXY="${GO_FIXTURE_PROXY:-http://host.docker.internal:3000}"
go mod download lab.invalid/private/message
[[ "$(go run -mod=readonly .)" == proxy-fixture ]]
printf 'RESULT package_go=fresh-download-pass\n'

cd "$consumer_root/npm"
printf '{"name":"lab-consumer","version":"1.0.0","private":true}\n' >package.json
if npm install --offline --ignore-scripts --no-audit --no-fund --save-exact \
  awf-private-message@1.0.0 >/dev/null 2>&1; then
  echo 'Unexpected cached npm fixture' >&2
  exit 1
fi
npm install --registry="${NPM_FIXTURE_PROXY:-http://host.docker.internal:3001}" \
  --ignore-scripts --no-audit --no-fund --save-exact awf-private-message@1.0.0
[[ "$(node -p 'require("awf-private-message")')" == proxy-fixture ]]
printf 'RESULT package_npm=fresh-download-pass\n'