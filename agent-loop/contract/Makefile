.PHONY: agent-build agent-test agent-integration-test agent-verify

agent-build:
	go build .

agent-test:
	go test -count=1 -timeout=30s .

agent-integration-test:
	go test -tags=integration -count=1 -timeout=180s -v .

agent-verify: agent-build agent-test agent-integration-test