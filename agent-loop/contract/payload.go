package contract

import "strings"

func NormalizePayload(value string) string {
	return strings.TrimSpace(value)
}
