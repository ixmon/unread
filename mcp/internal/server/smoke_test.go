package server

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"github.com/ixmon/unread/mcp/internal/policy"
)

func TestStdioSmoke(t *testing.T) {
	db := buildCorpus(t)
	bin := filepath.Join(t.TempDir(), "unread-mcp")
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("caller")
	}
	root := filepath.Join(filepath.Dir(file), "..", "..")
	cmd := exec.Command("go", "build", "-o", bin, "./cmd/unread-mcp")
	cmd.Dir = root
	cmd.Env = append(os.Environ(), "CGO_ENABLED=0")
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("build: %v\n%s", err, out)
	}

	ctx := context.Background()
	proc := exec.Command(bin, "-db", db)
	proc.Stderr = os.Stderr
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "smoke", Version: "0"}, nil).Connect(ctx, &mcp.CommandTransport{Command: proc}, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer cs.Close()

	listed, err := cs.ListTools(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	want := []string{"search_tablets", "get_tablet", "find_names", "find_parallels", "get_article", "search_articles", "corpus_stats", "translate"}
	got := map[string]bool{}
	for _, tool := range listed.Tools {
		got[tool.Name] = true
	}
	for _, name := range want {
		if !got[name] {
			t.Errorf("missing tool %s", name)
		}
	}

	stats, err := cs.CallTool(ctx, &mcp.CallToolParams{Name: "corpus_stats"})
	if err != nil || stats.IsError {
		t.Fatalf("stats %v %v", err, stats)
	}
	text := toolText(stats)
	if !strings.Contains(text, policy.MachineLabel) {
		t.Fatalf("stdio stats: %s", text)
	}
	found, err := cs.CallTool(ctx, &mcp.CallToolParams{
		Name:      "search_tablets",
		Arguments: map[string]any{"query": "zzz-keep-human-english"},
	})
	if err != nil || found.IsError {
		t.Fatalf("search %v %v", err, found)
	}
	if !strings.Contains(toolText(found), "ZZ-KEEP-1") {
		t.Fatalf("stdio search: %s", toolText(found))
	}
	ebl, err := cs.CallTool(ctx, &mcp.CallToolParams{
		Name:      "get_tablet",
		Arguments: map[string]any{"id": "ZZ-EBL-1"},
	})
	if err != nil || ebl.IsError {
		t.Fatalf("get %v %v", err, ebl)
	}
	if strings.Contains(toolText(ebl), "zzz-secret-ebl") {
		t.Fatalf("stdio leaked eBL text: %s", toolText(ebl))
	}
	tr, err := cs.CallTool(ctx, &mcp.CallToolParams{
		Name:      "translate",
		Arguments: map[string]any{"atf": "1. zzz-fake-atf"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if !tr.IsError || !strings.Contains(toolText(tr), "disabled") {
		t.Fatalf("translate over stdio: error=%v %s", tr.IsError, toolText(tr))
	}
}

func toolText(res *mcp.CallToolResult) string {
	var b strings.Builder
	for _, c := range res.Content {
		if t, ok := c.(*mcp.TextContent); ok {
			b.WriteString(t.Text)
		}
	}
	return b.String()
}
