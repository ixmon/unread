// Package server is the read-only Unread Atlas MCP server.
package server

import (
	"context"
	"fmt"
	"net"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"github.com/ixmon/unread/mcp/internal/store"
)

const instructions = `Read-only Unread Atlas corpus (cuneiform ATF, English, articles, names).
License rules are applied when unread.sqlite is built: eBL, ETCSL, blocklisted, NC, unverified, copyright-only, and in-review text is metadata only. Machine English is only the d871547 draft and is labeled as unreviewed.
The translate tool is disabled unless the server was started with -enable-translate. Do not invent translations when a field is empty.`

// App is the MCP server bound to a corpus store.
type App struct {
	MCP       *mcp.Server
	Store     *store.Store
	Translate Translator
}

// New registers the read-only tools and the access middleware.
func New(st *store.Store, gate Gate, tr Translator) *App {
	s := mcp.NewServer(&mcp.Implementation{Name: "unread-atlas", Version: "0.1.0"}, &mcp.ServerOptions{
		Instructions: instructions,
	})
	if gate.X402 == nil {
		gate.X402 = NoopX402{}
	}
	s.AddReceivingMiddleware(gate.Middleware)
	app := &App{MCP: s, Store: st, Translate: tr}
	closed := false
	open := true
	ro := &mcp.ToolAnnotations{ReadOnlyHint: true, OpenWorldHint: &closed}
	netHint := &mcp.ToolAnnotations{ReadOnlyHint: true, OpenWorldHint: &open}

	mcp.AddTool(s, &mcp.Tool{Name: "search_tablets", Description: "Full-text search over ATF, English, and tablet metadata. Filters: period, genre, provenience, source, language. Paginated. Withheld text is not in the index. Each hit lists english_projects, the ORACC project of each kept English row.", Annotations: ro}, app.searchTablets)
	mcp.AddTool(s, &mcp.Tool{Name: "get_tablet", Description: "One tablet by id, canonical id, or museum number: metadata, ATF lines, human English when it can be displayed, d871547 machine English, license, attribution, and CDLI/ORACC/eBL/site links. Each English row includes the ORACC project it came from. An ORACC link is included only for a real ORACC project. Internal slugs such as src:cdli:human_en are not used; a P-number is linked on CDLI.", Annotations: ro}, app.getTablet)
	mcp.AddTool(s, &mcp.Tool{Name: "find_names", Description: "Look up a person, god, or place in the ORACC name lists and the god-link seed, plus tablet attestations. kind is person, god, place, or any.", Annotations: ro}, app.findNames)
	mcp.AddTool(s, &mcp.Tool{Name: "find_parallels", Description: "Lines similar to an ATF line. The index ranks a phrase match, then lines containing every query token, by bm25. Those candidates are reranked by character trigram overlap.", Annotations: ro}, app.findParallels)
	mcp.AddTool(s, &mcp.Tool{Name: "get_article", Description: "One Atlas article by slug, including its plain-text body and linked tablet ids.", Annotations: ro}, app.getArticle)
	mcp.AddTool(s, &mcp.Tool{Name: "search_articles", Description: "Full-text search over Atlas articles. Title and slug matches rank above body matches. Each hit includes a short snippet; use get_article for the full body.", Annotations: ro}, app.searchArticles)
	mcp.AddTool(s, &mcp.Tool{Name: "corpus_stats", Description: "Counts of tablets, lines, human English, machine English, articles, and names. Machine English is the d871547 draft.", Annotations: ro}, app.stats)
	mcp.AddTool(s, &mcp.Tool{Name: "translate", Description: "Disabled unless unread-mcp was started with -enable-translate. When enabled, POSTs ATF to the local translate server (api/translate_server.py, default http://127.0.0.1:42226/api/translate) and returns an unreviewed d871547 draft. It does not read or write the corpus.", Annotations: netHint}, app.translate)
	return app
}

type searchIn struct {
	Query       string `json:"query,omitempty" jsonschema:"words matched in ATF, English, designation, museum number, period, genre, or provenience"`
	Period      string `json:"period,omitempty" jsonschema:"exact period filter"`
	Genre       string `json:"genre,omitempty" jsonschema:"exact genre filter"`
	Provenience string `json:"provenience,omitempty" jsonschema:"exact provenience filter"`
	Source      string `json:"source,omitempty" jsonschema:"exact source id filter, for example cdli or oracc"`
	Language    string `json:"language,omitempty" jsonschema:"exact language filter"`
	Limit       int    `json:"limit,omitempty" jsonschema:"page size, default 20, maximum 50"`
	Offset      int    `json:"offset,omitempty" jsonschema:"number of matches to skip"`
}

func (a *App) searchTablets(ctx context.Context, _ *mcp.CallToolRequest, in searchIn) (*mcp.CallToolResult, store.SearchResult, error) {
	res, err := a.Store.SearchTablets(ctx, store.SearchQuery{
		Query: in.Query, Period: in.Period, Genre: in.Genre, Provenience: in.Provenience,
		Source: in.Source, Language: in.Language, Limit: in.Limit, Offset: in.Offset,
	})
	return nil, res, err
}

type getIn struct {
	ID     string `json:"id" jsonschema:"tablet id, canonical id, or museum number"`
	Source string `json:"source,omitempty" jsonschema:"optional source id when more than one edition exists"`
}

func (a *App) getTablet(ctx context.Context, _ *mcp.CallToolRequest, in getIn) (*mcp.CallToolResult, store.GetResult, error) {
	res, err := a.Store.GetTablet(ctx, in.ID, in.Source)
	return nil, res, err
}

type namesIn struct {
	Query  string `json:"query" jsonschema:"name, spelling, or god-link term"`
	Kind   string `json:"kind,omitempty" jsonschema:"person, god, place, or any"`
	Limit  int    `json:"limit,omitempty" jsonschema:"page size, default 20, maximum 50"`
	Offset int    `json:"offset,omitempty" jsonschema:"number of matches to skip"`
}

func (a *App) findNames(ctx context.Context, _ *mcp.CallToolRequest, in namesIn) (*mcp.CallToolResult, store.NamesResult, error) {
	res, err := a.Store.FindNames(ctx, in.Query, in.Kind, in.Limit, in.Offset)
	return nil, res, err
}

type parallelIn struct {
	ATF   string `json:"atf" jsonschema:"ATF line to compare"`
	Limit int    `json:"limit,omitempty" jsonschema:"maximum matches, default 10, maximum 50"`
}

func (a *App) findParallels(ctx context.Context, _ *mcp.CallToolRequest, in parallelIn) (*mcp.CallToolResult, store.ParallelsResult, error) {
	res, err := a.Store.FindParallels(ctx, in.ATF, in.Limit)
	return nil, res, err
}

type articleIn struct {
	Slug string `json:"slug" jsonschema:"article slug, for example enki"`
}

func (a *App) getArticle(ctx context.Context, _ *mcp.CallToolRequest, in articleIn) (*mcp.CallToolResult, store.ArticleResult, error) {
	res, err := a.Store.GetArticle(ctx, in.Slug)
	return nil, res, err
}

type articleSearchIn struct {
	Query  string `json:"query" jsonschema:"words matched in the article slug, label, blurb, or body"`
	Limit  int    `json:"limit,omitempty" jsonschema:"page size, default 20, maximum 50"`
	Offset int    `json:"offset,omitempty" jsonschema:"number of matches to skip"`
}

func (a *App) searchArticles(ctx context.Context, _ *mcp.CallToolRequest, in articleSearchIn) (*mcp.CallToolResult, store.ArticleSearch, error) {
	res, err := a.Store.SearchArticles(ctx, in.Query, in.Limit, in.Offset)
	return nil, res, err
}

func (a *App) stats(ctx context.Context, _ *mcp.CallToolRequest, _ struct{}) (*mcp.CallToolResult, store.Stats, error) {
	res, err := a.Store.Stats(ctx)
	return nil, res, err
}

type translateIn struct {
	ATF   string   `json:"atf,omitempty" jsonschema:"one ATF line"`
	Lines []string `json:"lines,omitempty" jsonschema:"ATF lines, at most 64"`
}

func (a *App) translate(ctx context.Context, _ *mcp.CallToolRequest, in translateIn) (*mcp.CallToolResult, TranslateOut, error) {
	res, err := a.Translate.Translate(ctx, in.ATF, in.Lines)
	return nil, res, err
}

// NormalizeListenAddr returns the address streamable HTTP should bind.
// "8765" and ":8765" become "127.0.0.1:8765".
// With allowLAN false, any other host is rejected.
// With allowLAN true, any host is accepted, including 0.0.0.0.
func NormalizeListenAddr(addr string, allowLAN bool) (string, error) {
	addr = strings.TrimSpace(addr)
	if addr == "" {
		return "", fmt.Errorf("empty HTTP address")
	}
	if !strings.Contains(addr, ":") {
		addr = "127.0.0.1:" + addr
	}
	host, port, err := net.SplitHostPort(addr)
	if err != nil {
		return "", fmt.Errorf("HTTP address: %w", err)
	}
	switch strings.ToLower(host) {
	case "", "localhost", "127.0.0.1":
		host = "127.0.0.1"
	case "::1":
		host = "::1"
	default:
		if !allowLAN {
			return "", fmt.Errorf("HTTP listens on localhost only, not %s; pass -allow-lan to bind other addresses", host)
		}
	}
	if port == "" {
		return "", fmt.Errorf("HTTP address needs a port")
	}
	return net.JoinHostPort(host, port), nil
}

// LANBindWarning is the startup warning for a listener that is not loopback.
// An empty string means the address stays on localhost.
func LANBindWarning(addr string) string {
	host, _, err := net.SplitHostPort(addr)
	if err != nil {
		return ""
	}
	switch strings.ToLower(host) {
	case "", "localhost", "127.0.0.1", "::1":
		return ""
	}
	if ip := net.ParseIP(host); ip != nil && ip.IsLoopback() {
		return ""
	}
	return "warning: -allow-lan is set; unread-atlas MCP on http://" + addr + "/ is reachable beyond localhost"
}
