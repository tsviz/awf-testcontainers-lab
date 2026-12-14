package agentloop

import "strings"

func NormalizePayload(value string) string {
	return strings.ToUpper(strings.TrimSpace(value))
}
