package contract

import "testing"

func TestNormalizePayload(t *testing.T) {
	if actual := NormalizePayload("  Mixed Case  "); actual != "Mixed Case" {
		t.Fatalf("got %q; want Mixed Case", actual)
	}
}
