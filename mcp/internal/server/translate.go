package server

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"

	"github.com/ixmon/unread/mcp/internal/policy"
)

// Translator calls the local ATF translate HTTP API (api/translate_server.py).
// Enabled is false unless the process was started with -enable-translate.
type Translator struct {
	Enabled bool
	URL     string
	Client  *http.Client
}

// TranslateOut is the translate tool payload.
type TranslateOut struct {
	Enabled      bool     `json:"enabled"`
	Label        string   `json:"label,omitempty"`
	Translations []string `json:"translations,omitempty"`
}

func (t Translator) Translate(ctx context.Context, atf string, lines []string) (TranslateOut, error) {
	if !t.Enabled {
		return TranslateOut{}, fmt.Errorf("translate is disabled. Start unread-mcp with -enable-translate to call the local translate server (api/translate_server.py). This tool does not read the corpus")
	}
	url := t.URL
	if url == "" {
		url = "http://127.0.0.1:42226/api/translate"
	}
	var payload any
	if len(lines) > 0 {
		if len(lines) > 64 {
			return TranslateOut{}, fmt.Errorf("at most 64 lines per translate call")
		}
		payload = map[string]any{"lines": lines}
	} else if strings.TrimSpace(atf) != "" {
		payload = map[string]any{"atf": atf}
	} else {
		return TranslateOut{}, fmt.Errorf("provide atf or lines")
	}
	body, err := json.Marshal(payload)
	if err != nil {
		return TranslateOut{}, err
	}
	ctx, cancel := context.WithTimeout(ctx, 60*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return TranslateOut{}, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "unread-mcp/0.1.0")
	client := t.Client
	if client == nil {
		client = http.DefaultClient
	}
	resp, err := client.Do(req)
	if err != nil {
		return TranslateOut{}, fmt.Errorf("translate server: %w", err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return TranslateOut{}, err
	}
	var parsed struct {
		OK           bool     `json:"ok"`
		Translations []string `json:"translations"`
		Error        string   `json:"error"`
	}
	if err := json.Unmarshal(raw, &parsed); err != nil {
		return TranslateOut{}, fmt.Errorf("translate server returned %s", resp.Status)
	}
	if resp.StatusCode >= 300 || !parsed.OK {
		msg := parsed.Error
		if msg == "" {
			msg = resp.Status
		}
		return TranslateOut{}, fmt.Errorf("translate server: %s", msg)
	}
	return TranslateOut{
		Enabled:      true,
		Label:        policy.MachineLabel,
		Translations: parsed.Translations,
	}, nil
}
