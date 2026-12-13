package store

import (
	"strings"
	"testing"
)

func TestProjectionOmitsHeldOut(t *testing.T) {
	if strings.Contains(tabletCols, "held_out") || strings.Contains(tabletCols, "heldout_sets") {
		t.Fatalf("tool projection selects an internal column: %s", tabletCols)
	}
}

func TestBuildFTSQuery(t *testing.T) {
	q, err := BuildFTSQuery(`  alpha "beta"  `, "AND")
	if err != nil || q != `"alpha" AND "beta"` {
		t.Fatalf("%q %v", q, err)
	}
	q, err = BuildFTSQuery("one two", "OR")
	if err != nil || q != `"one" OR "two"` {
		t.Fatalf("%q %v", q, err)
	}
	if q, err = BuildFTSQuery("   ", "AND"); err != nil || q != "" {
		t.Fatalf("%q %v", q, err)
	}
	long := strings.Repeat("a", 501)
	if _, err = BuildFTSQuery(long, "AND"); err == nil {
		t.Fatal("expected a length error")
	}
}
