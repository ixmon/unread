// Command unread-mcp serves the read-only Unread Atlas corpus over MCP.
// Default transport is stdio. -http turns on streamable HTTP, bound to
// localhost unless -allow-lan is set.
package main

import (
	"context"
	"flag"
	"log"
	"net/http"
	"os"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"github.com/ixmon/unread/mcp/internal/server"
	"github.com/ixmon/unread/mcp/internal/store"
)

func main() {
	log.SetOutput(os.Stderr)
	dbPath := flag.String("db", "", "path to unread.sqlite (opened read-only)")
	httpAddr := flag.String("http", "", "serve streamable HTTP on this address instead of stdio (for example 127.0.0.1:8765). Other hosts require -allow-lan")
	allowLAN := flag.Bool("allow-lan", false, "allow -http to bind addresses other than localhost, including 0.0.0.0. Logs a warning when the listener is reachable beyond localhost")
	apiKeys := flag.String("api-keys", "", "comma-separated API key allowlist. Empty means open. Checked before the x402 hook. On HTTP send X-API-Key or Authorization: Bearer")
	enableTranslate := flag.Bool("enable-translate", false, "enable the translate tool, which calls the local translate server")
	translateURL := flag.String("translate-url", "http://127.0.0.1:42226/api/translate", "translate server URL used when -enable-translate is set")
	flag.Parse()
	if *dbPath == "" {
		log.Fatal("missing -db")
	}

	st, err := store.Open(*dbPath)
	if err != nil {
		log.Fatal(err)
	}
	defer st.Close()

	app := server.New(st, server.Gate{Keys: server.ParseAPIKeys(*apiKeys)}, server.Translator{
		Enabled: *enableTranslate,
		URL:     *translateURL,
	})
	ctx := context.Background()
	if *httpAddr != "" {
		addr, err := server.NormalizeListenAddr(*httpAddr, *allowLAN)
		if err != nil {
			log.Fatal(err)
		}
		handler := mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return app.MCP }, nil)
		if msg := server.LANBindWarning(addr); msg != "" {
			log.Print(msg)
		}
		log.Printf("unread-atlas MCP listening on http://%s/", addr)
		log.Fatal(http.ListenAndServe(addr, handler))
	}
	log.Printf("unread-atlas MCP on stdio")
	if err := app.MCP.Run(ctx, &mcp.StdioTransport{}); err != nil {
		log.Fatal(err)
	}
}
