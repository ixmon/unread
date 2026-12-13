package server

import (
	"context"
	"net/http"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/jsonrpc"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// API-key failure is an application error. The allowlist runs before x402.
const codeUnauthorized int64 = -32001

// X402Checker is the payment hook. This version has no payment layer.
// A future checker can require an x402 receipt. It is only called after the
// API-key allowlist has accepted the caller.
type X402Checker interface {
	Check(ctx context.Context, method, principal string) error
}

// NoopX402 allows every caller. Replace it when payments are added.
type NoopX402 struct{}

func (NoopX402) Check(context.Context, string, string) error { return nil }

// Gate is the access middleware: API-key allowlist, then x402.
// An empty allowlist leaves local use open. On stdio there is no HTTP header,
// so a non-empty allowlist applies to the HTTP listener and still allows the
// local stdio process.
type Gate struct {
	Keys map[string]struct{}
	X402 X402Checker
}

// Check runs the allowlist and then the x402 hook.
func (g Gate) Check(ctx context.Context, method string, header http.Header) error {
	principal, err := g.allow(header)
	if err != nil {
		return err
	}
	x := g.X402
	if x == nil {
		x = NoopX402{}
	}
	return x.Check(ctx, method, principal)
}

func (g Gate) allow(header http.Header) (string, error) {
	if len(g.Keys) == 0 {
		return "anonymous", nil
	}
	if header == nil {
		return "local", nil
	}
	key := strings.TrimSpace(header.Get("X-API-Key"))
	if key == "" {
		auth := header.Get("Authorization")
		const prefix = "bearer "
		if len(auth) > len(prefix) && strings.EqualFold(auth[:len(prefix)], prefix) {
			key = strings.TrimSpace(auth[len(prefix):])
		}
	}
	if _, ok := g.Keys[key]; !ok {
		return "", &jsonrpc.Error{Code: codeUnauthorized, Message: "unauthorized: API key required"}
	}
	return "api-key", nil
}

// Middleware is an MCP receiving middleware. The allowlist runs first.
func (g Gate) Middleware(next mcp.MethodHandler) mcp.MethodHandler {
	return func(ctx context.Context, method string, req mcp.Request) (mcp.Result, error) {
		if err := g.Check(ctx, method, headerOf(req)); err != nil {
			return nil, err
		}
		return next(ctx, method, req)
	}
}

func headerOf(req mcp.Request) http.Header {
	if req == nil || req.GetExtra() == nil {
		return nil
	}
	return req.GetExtra().Header
}

// ParseAPIKeys splits a comma-separated allowlist. Empty input is an open gate.
func ParseAPIKeys(s string) map[string]struct{} {
	out := map[string]struct{}{}
	for _, p := range strings.Split(s, ",") {
		p = strings.TrimSpace(p)
		if p == "" {
			continue
		}
		out[p] = struct{}{}
	}
	return out
}
