package server

import (
	"context"
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"github.com/ixmon/unread/mcp/internal/fixture"
	"github.com/ixmon/unread/mcp/internal/importer"
	"github.com/ixmon/unread/mcp/internal/policy"
	"github.com/ixmon/unread/mcp/internal/store"
)

func TestToolsHideLicensedText(t *testing.T) {
	ctx := context.Background()
	path := buildCorpus(t)
	injectHiddenRows(t, path)

	st, err := store.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	app := New(st, Gate{}, Translator{})
	cs := connect(t, app.MCP)
	defer cs.Close()

	var blobs []string
	call := func(name string, args any) string {
		t.Helper()
		res, err := cs.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: args})
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		if res.IsError {
			t.Fatalf("%s tool error: %v", name, res.Content)
		}
		raw, err := json.Marshal(res)
		if err != nil {
			t.Fatal(err)
		}
		blobs = append(blobs, string(raw))
		return string(raw)
	}

	stats := call("corpus_stats", map[string]any{})
	if !strings.Contains(stats, policy.MachineLabel) || !strings.Contains(stats, policy.PolicyVersion) {
		t.Fatalf("stats missing label or policy version: %s", stats)
	}

	keep := call("search_tablets", map[string]any{"query": "zzz-keep-atf-token", "period": "Fake Period", "limit": 5})
	if !strings.Contains(keep, "ZZ-KEEP-1") {
		t.Fatalf("search missed the kept tablet: %s", keep)
	}
	akk := call("search_tablets", map[string]any{"language": "Akkadian", "genre": "Other Genre"})
	if !strings.Contains(akk, "ZZ-PARA-1") || strings.Contains(akk, "ZZ-KEEP-1") {
		t.Fatalf("language filter: %s", akk)
	}
	call("search_tablets", map[string]any{"source": "ebl", "provenience": ""})

	ids := []string{
		"ZZ-KEEP-1", "ZZ-MUSEUM-KEEP", "ZZ-EBL-1", "ZZ-CLOSED-1", "ZZ-ETCSL-COMP", "ZZ-ETCSL-LIST",
		"ZZ-ETCSL-ROW", "ZZ-BLOCK-1", "ZZ-WASS-1", "ZZ-SEAL-1", "ZZ-AKK-1", "ZZ-HAYDEN-1",
		"ZZ-NC-1", "ZZ-UNVER-1", "ZZ-COPY-1", "ZZ-REVIEW-1", "ZZ-EXCL-1", "ZZ-RES-1", "ZZ-NCSRC-1",
		"ZZ-FINAL-1", "ZZ-TAGFINAL-1", "ZZ-GATE-1", "ZZ-VALSITE-1", "ZZ-VALMIX-1", "ZZ-SEALED-1",
		"ZZ-B2C-1", "ZZ-AUTO-1", "ZZ-CUSTOM-1", "ZZ-DISP-1", "ZZ-TRAIN-1",
	}
	var gate string
	for _, id := range ids {
		got := call("get_tablet", map[string]any{"id": id})
		if id == "ZZ-GATE-1" {
			gate = got
		}
		if id == "ZZ-FINAL-1" || id == "ZZ-TAGFINAL-1" {
			if !strings.Contains(got, `"found":false`) {
				t.Fatalf("%s should be absent: %s", id, got)
			}
		}
	}
	if !strings.Contains(gate, "zzz-keep-gate-text") {
		t.Fatalf("gate tablet text missing: %s", gate)
	}
	if strings.Contains(gate, `"held_out"`) || strings.Contains(gate, "heldout_sets") {
		t.Fatalf("held-out flag leaked: %s", gate)
	}

	keepTablet := call("get_tablet", map[string]any{"id": "ZZ-KEEP-1"})
	if !strings.Contains(keepTablet, policy.MachineLabel) || !strings.Contains(keepTablet, "zzz-keep-human-english") {
		t.Fatalf("kept tablet missing displayable text: %s", keepTablet)
	}
	if !strings.Contains(keepTablet, "https://unreadatlas.com/t/ZZ-KEEP-1") {
		t.Fatalf("site link missing: %s", keepTablet)
	}
	q377 := call("get_tablet", map[string]any{"id": "ZZ-Q377"})
	if !strings.Contains(q377, "zzz-keep-etcsri-q377") || !strings.Contains(q377, "etcsri/proj") || !strings.Contains(q377, "ORACC project etcsri") {
		t.Fatalf("second-project English missing from get_tablet: %s", q377)
	}
	if !strings.Contains(q377, "zzz-q377-atf") || !strings.Contains(q377, "epsd2/royal") {
		t.Fatalf("catalogue tablet missing from get_tablet: %s", q377)
	}
	realq := call("get_tablet", map[string]any{"id": "ZZ-REALQ"})
	if !strings.Contains(realq, "zzz-keep-realq") || !strings.Contains(realq, `"project":"etcsri"`) || !strings.Contains(realq, "A i [0:8] 1–8") {
		t.Fatalf("etcsri range English missing from get_tablet: %s", realq)
	}
	if strings.Contains(realq, "eval_v2_heldout") || strings.Contains(realq, "eval_v3_heldout") {
		t.Fatalf("heldout hash leaked into get_tablet: %s", realq)
	}
	nopair := call("get_tablet", map[string]any{"id": "ZZ-NOPAIR"})
	if !strings.Contains(nopair, "zzz-keep-nopair") || !strings.Contains(nopair, `"project":"etcsri"`) || !strings.Contains(nopair, "A i [0:8] 1–8") {
		t.Fatalf("etcsri English with no pair tag missing from get_tablet: %s", nopair)
	}
	if strings.Contains(nopair, "zzz-secret-nopair-cat") || strings.Contains(nopair, "eval_v2_heldout") {
		t.Fatalf("nopair tablet leaked catalogue English or heldout hash: %s", nopair)
	}
	q377search := call("search_tablets", map[string]any{"query": "zzz-keep-etcsri-q377", "limit": 5})
	if !strings.Contains(q377search, "ZZ-Q377") || !strings.Contains(q377search, "etcsri/proj") {
		t.Fatalf("search did not show the English project: %s", q377search)
	}
	ebl := call("get_tablet", map[string]any{"id": "ZZ-EBL-1"})
	if !strings.Contains(ebl, "zzz-ebl-designation-public") || !strings.Contains(ebl, "https://www.ebl.lmu.de/") {
		t.Fatalf("eBL metadata missing: %s", ebl)
	}
	if !strings.Contains(ebl, `"lines":[]`) && !strings.Contains(ebl, `"lines": []`) {
		t.Fatalf("eBL returned lines: %s", ebl)
	}

	call("find_names", map[string]any{"query": "zzfakedeity", "kind": "god"})
	call("find_parallels", map[string]any{"atf": "zzz-keep-atf-token zzfakedeity", "limit": 5})
	article := call("get_article", map[string]any{"slug": "zzfake"})
	if !strings.Contains(article, "zzz-fake-article-body") || !strings.Contains(article, "ZZ-KEEP-1") {
		t.Fatalf("article: %s", article)
	}
	call("search_articles", map[string]any{"query": "zzz-fake-article-blurb"})

	off, err := cs.CallTool(ctx, &mcp.CallToolParams{Name: "translate", Arguments: map[string]any{"atf": "1. zzz-fake-atf"}})
	if err != nil {
		t.Fatal(err)
	}
	if !off.IsError {
		t.Fatal("translate should be disabled by default")
	}

	all := strings.Join(blobs, "\n")
	for _, secret := range append(fixtureSecrets(t),
		"zzz-secret-injected-ebl",
		"zzz-secret-injected-wasserman",
		"zzz-secret-injected-b2c",
		"zzz-secret-injected-etcsl",
		"do not show this label",
	) {
		if strings.Contains(all, secret) {
			t.Errorf("tool output contains excluded text %q", secret)
		}
	}
	if strings.Contains(all, `"held_out"`) || strings.Contains(all, "heldout_sets") {
		t.Fatal("held-out membership leaked from a tool")
	}
}

func TestTranslateEnabled(t *testing.T) {
	fake := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method", http.StatusMethodNotAllowed)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"ok":true,"translations":["zzz-fake-mt"],"count":1}`))
	}))
	defer fake.Close()

	st, err := store.Open(buildCorpus(t))
	if err != nil {
		t.Fatal(err)
	}
	defer st.Close()
	app := New(st, Gate{}, Translator{Enabled: true, URL: fake.URL, Client: fake.Client()})
	cs := connect(t, app.MCP)
	defer cs.Close()

	res, err := cs.CallTool(context.Background(), &mcp.CallToolParams{
		Name:      "translate",
		Arguments: map[string]any{"atf": "1. zzz-fake-atf"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if res.IsError {
		t.Fatalf("translate error: %v", res.Content)
	}
	raw, _ := json.Marshal(res)
	got := string(raw)
	if !strings.Contains(got, "zzz-fake-mt") || !strings.Contains(got, policy.MachineLabel) {
		t.Fatalf("translate payload: %s", got)
	}
}

func buildCorpus(t *testing.T) string {
	t.Helper()
	c := fixture.Build(t)
	out := filepath.Join(t.TempDir(), "unread.sqlite")
	cfg := importer.Config{
		Snapshot: c.Snapshot, Atlas: c.Atlas, ArticlesDir: c.Articles, GodLinks: c.GodLinks,
		NameZips: []string{c.NamesZip}, Gate: c.Gate, ValSite: c.ValSite, ValMix: c.ValMix,
		BlockedTablets: c.Blocked, EtcslIDs: c.EtcslIDs, AffectedIDs: c.Affected,
		AuthorBlock: c.AuthorBlock, BlocklistSQL: c.BlocklistSQL, Out: out,
	}
	if err := importer.Run(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	return out
}

func fixtureSecrets(t *testing.T) []string {
	t.Helper()
	return fixture.Build(t).Secrets
}

func injectHiddenRows(t *testing.T, path string) {
	t.Helper()
	db, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	stmts := []string{
		`INSERT INTO line (rid, seq, line_no, surface, lang, atf, atf_ascii)
		 SELECT rid, 50, '9', 'obverse', 'akk', 'zzz-secret-injected-ebl', 'zzz-secret-injected-ebl'
		 FROM tablet WHERE id = 'ZZ-EBL-1'`,
		`INSERT INTO english (rid, line_ref, content, kind, author, license, model_version, label)
		 SELECT rid, 'obverse 1', 'zzz-secret-injected-wasserman', 'human', 'Wasserman, Injected', 'CC0', 'cdli', ''
		 FROM tablet WHERE id = 'ZZ-KEEP-1'`,
		`INSERT INTO english (rid, line_ref, content, kind, author, license, model_version, label)
		 SELECT rid, 'obverse 1', 'zzz-secret-injected-etcsl', 'human', 'etcsl composite note', 'CC0', 'cdli', ''
		 FROM tablet WHERE id = 'ZZ-KEEP-1'`,
		`INSERT INTO english (rid, line_ref, content, kind, author, license, model_version, label)
		 SELECT rid, 'obverse 1', 'zzz-secret-injected-b2c', 'machine', 'montycrypto/t5large-B2c', 'MIT', 'ckpt-b2c', 'do not show this label'
		 FROM tablet WHERE id = 'ZZ-KEEP-1'`,
	}
	for _, s := range stmts {
		if _, err := db.Exec(s); err != nil {
			t.Fatal(err)
		}
	}
}

func connect(t *testing.T, s *mcp.Server) *mcp.ClientSession {
	t.Helper()
	st, ct := mcp.NewInMemoryTransports()
	if _, err := s.Connect(context.Background(), st, nil); err != nil {
		t.Fatal(err)
	}
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "test", Version: "0"}, nil).Connect(context.Background(), ct, nil)
	if err != nil {
		t.Fatal(err)
	}
	return cs
}
