#!/usr/bin/env bash
set -euo pipefail

# Only the child test process targets guest Docker; AWF itself must use host Docker.
export DOCKER_HOST=tcp://host.docker.internal:12375
export NO_PROXY=host.docker.internal,localhost,127.0.0.1
export no_proxy="$NO_PROXY"
export GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0
cd "${1:-agent-loop}"
go test -mod=readonly -count=1 -timeout=180s -v ./...
