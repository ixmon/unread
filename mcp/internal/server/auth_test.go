package server

import (
	"context"
	"errors"
	"net/http"
	"testing"
)

type orderX402 struct {
	calls int
}

func (o *orderX402) Check(context.Context, string, string) error {
	o.calls++
	return errors.New("x402 not configured")
}

func TestAllowlistBeforeX402(t *testing.T) {
	x := &orderX402{}
	g := Gate{Keys: ParseAPIKeys("secret"), X402: x}
	ctx := context.Background()

	err := g.Check(ctx, "tools/call", http.Header{"X-Api-Key": {"nope"}})
	if err == nil {
		t.Fatal("expected rejection")
	}
	if x.calls != 0 {
		t.Fatal("x402 ran before the allowlist accepted the caller")
	}

	err = g.Check(ctx, "tools/call", http.Header{"Authorization": {"Bearer secret"}})
	if err == nil || err.Error() != "x402 not configured" {
		t.Fatalf("x402 should run after a good key, got %v", err)
	}
	if x.calls != 1 {
		t.Fatalf("x402 calls %d", x.calls)
	}

	// stdio has no header; the local process is allowed and x402 still runs.
	if err := g.Check(ctx, "tools/call", nil); err == nil {
		t.Fatal("expected the x402 hook to run for stdio")
	}

	open := Gate{}
	if err := open.Check(ctx, "tools/list", nil); err != nil {
		t.Fatal(err)
	}
}

func TestListenAddr(t *testing.T) {
	got, err := NormalizeListenAddr(":8765")
	if err != nil || got != "127.0.0.1:8765" {
		t.Fatalf("%s %v", got, err)
	}
	got, err = NormalizeListenAddr("8765")
	if err != nil || got != "127.0.0.1:8765" {
		t.Fatalf("%s %v", got, err)
	}
	got, err = NormalizeListenAddr("localhost:9")
	if err != nil || got != "127.0.0.1:9" {
		t.Fatalf("%s %v", got, err)
	}
	if _, err := NormalizeListenAddr("0.0.0.0:8765"); err == nil {
		t.Fatal("non-localhost bind should fail")
	}
}
