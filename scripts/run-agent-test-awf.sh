#!/usr/bin/env bash
set -euo pipefail

host_ports="12375,$(seq -s, 40000 40019)"
sudo -E env "PATH=$PATH" awf --legacy-security --enable-host-access \
  --allow-host-ports "$host_ports" \
  --allow-domains example.com,docker.io,docker.com,cloudflarestorage.com,docker-images-prod.s3.dualstack.us-east-1.amazonaws.com \
  --image-tag "${AWF_IMAGE_TAG:?}" \
  --container-workdir "$GITHUB_WORKSPACE" \
  --env GOPATH="${GOPATH:?}" \
  --env GOCACHE="${GOCACHE:?}" \
  -- bash scripts/agent-test.sh "${1:-agent-loop}"
