// Package heldout reads tablet-id lists. It never retains ATF or English from
// eval files: those keys are discarded while scanning, and only id strings are
// returned.
package heldout

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"github.com/ixmon/unread/mcp/internal/policy"
)

// ErrRefusedContent is returned when a path points at test_site_final content
// rather than the ids-only blocked_tablets.json list.
var ErrRefusedContent = errors.New("refusing to open test_site_final content; use blocked_tablets.json (ids only)")

// RefuseContentPath reports an error if path (or the file it points at) is a
// test_site_final content file. The importer must not read that file.
func RefuseContentPath(path string) error {
	if path == "" {
		return nil
	}
	if isContentName(path) {
		return fmt.Errorf("%w: %s", ErrRefusedContent, path)
	}
	if real, err := filepath.EvalSymlinks(path); err == nil && isContentName(real) {
		return fmt.Errorf("%w: %s -> %s", ErrRefusedContent, path, real)
	}
	return nil
}

func isContentName(path string) bool {
	base := strings.ToLower(filepath.Base(path))
	return base == "test_site_final.json" || strings.HasPrefix(base, "test_site_final")
}

// LoadGateTablets returns tablet ids from splits.60_40.gate_tablets.
// Pair ids (fair:NNNN) are ignored.
func LoadGateTablets(path string) ([]string, error) {
	if err := RefuseContentPath(path); err != nil {
		return nil, err
	}
	ids, found, err := collect(path, map[string]bool{"gate_tablets": true})
	if err != nil {
		return nil, err
	}
	if !found || len(ids) == 0 {
		return nil, fmt.Errorf("gate file %s: no gate_tablets ids", path)
	}
	return ids, nil
}

// LoadPairTablets returns pairs[].tablet from a val_site or val_mix JSON file.
// atf, english, and prov fields are not returned.
func LoadPairTablets(path string) ([]string, error) {
	if err := RefuseContentPath(path); err != nil {
		return nil, err
	}
	ids, found, err := collect(path, map[string]bool{"tablet": true})
	if err != nil {
		return nil, err
	}
	if !found || len(ids) == 0 {
		return nil, fmt.Errorf("pair file %s: no tablet ids", path)
	}
	return ids, nil
}

// LoadTestSiteFinal returns tablet ids from blocked_tablets.json key test_site_final.
func LoadTestSiteFinal(path string) ([]string, error) {
	if err := RefuseContentPath(path); err != nil {
		return nil, err
	}
	ids, found, err := collect(path, map[string]bool{"test_site_final": true})
	if err != nil {
		return nil, err
	}
	if !found || len(ids) == 0 {
		return nil, fmt.Errorf("blocked tablets file %s: no test_site_final ids", path)
	}
	return ids, nil
}

// LoadIDFile reads one id per line. Blank lines and # comments are skipped.
func LoadIDFile(path string) ([]string, error) {
	if err := RefuseContentPath(path); err != nil {
		return nil, err
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var out []string
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 0, 64*1024), 1024*1024)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		out = append(out, line)
	}
	if err := sc.Err(); err != nil {
		return nil, err
	}
	return unique(out), nil
}

// LoadAuthorRules reads "substr PATTERN" / "word PATTERN" lines.
// The built-in Wasserman, AkkLove, and seal rules are not in this file; the
// importer adds them itself.
func LoadAuthorRules(path string) ([]policy.AuthorRule, error) {
	if err := RefuseContentPath(path); err != nil {
		return nil, err
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var out []policy.AuthorRule
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		mode, pat, ok := strings.Cut(line, " ")
		if !ok {
			return nil, fmt.Errorf("author rule %q: want %q", line, "substr pattern")
		}
		mode = strings.ToLower(strings.TrimSpace(mode))
		pat = strings.TrimSpace(pat)
		if mode != "substr" && mode != "word" {
			return nil, fmt.Errorf("author rule mode %q: want substr or word", mode)
		}
		if pat == "" {
			return nil, fmt.Errorf("author rule %q: empty pattern", line)
		}
		out = append(out, policy.AuthorRule{Mode: mode, Pattern: pat})
	}
	if err := sc.Err(); err != nil {
		return nil, err
	}
	return out, nil
}

// skipKeys are eval payload fields. Their values are discarded and never returned.
var skipKeys = map[string]bool{
	"english": true,
	"atf":     true,
	"v2_row":  true,
	"meta":    true,
	"note":    true,
}

func collect(path string, want map[string]bool) ([]string, bool, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, false, err
	}
	defer f.Close()
	dec := json.NewDecoder(f)
	dec.UseNumber()
	var out []string
	found := false
	if err := consume(dec, "", want, &out, &found); err != nil {
		if errors.Is(err, io.EOF) {
			return unique(out), found, nil
		}
		return nil, false, fmt.Errorf("%s: %w", path, err)
	}
	return unique(out), found, nil
}

func consume(dec *json.Decoder, key string, want map[string]bool, out *[]string, found *bool) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	switch t := tok.(type) {
	case json.Delim:
		switch t {
		case '{':
			// A wanted key whose value is an object (for example
			// {"test_site_final": {"ids": ["P1"]}}) contributes every
			// string in that object except skipped payload keys.
			return walkObject(dec, want, want[key], out, found)
		case '[':
			return walkArray(dec, key, want, out, found)
		default:
			return fmt.Errorf("unexpected delimiter %q", t)
		}
	case string:
		if want[key] {
			*found = true
			appendID(out, t)
		}
	}
	return nil
}

func walkObject(dec *json.Decoder, want map[string]bool, collectAll bool, out *[]string, found *bool) error {
	for dec.More() {
		kt, err := dec.Token()
		if err != nil {
			return err
		}
		key, ok := kt.(string)
		if !ok {
			return fmt.Errorf("object key %T", kt)
		}
		if want[key] {
			*found = true
		}
		if skipKeys[key] && !want[key] {
			if err := skipValue(dec); err != nil {
				return err
			}
			continue
		}
		if collectAll && !want[key] {
			if err := collectStrings(dec, out); err != nil {
				return err
			}
			continue
		}
		if err := consume(dec, key, want, out, found); err != nil {
			return err
		}
	}
	_, err := dec.Token() // closing }
	return err
}

func walkArray(dec *json.Decoder, key string, want map[string]bool, out *[]string, found *bool) error {
	for dec.More() {
		if err := consume(dec, key, want, out, found); err != nil {
			return err
		}
	}
	_, err := dec.Token()
	return err
}

// collectStrings keeps every string in the next value and drops everything else.
func collectStrings(dec *json.Decoder, out *[]string) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	switch t := tok.(type) {
	case string:
		appendID(out, t)
	case json.Delim:
		switch t {
		case '{':
			for dec.More() {
				if _, err := dec.Token(); err != nil {
					return err
				}
				if err := collectStrings(dec, out); err != nil {
					return err
				}
			}
			_, err = dec.Token()
			return err
		case '[':
			for dec.More() {
				if err := collectStrings(dec, out); err != nil {
					return err
				}
			}
			_, err = dec.Token()
			return err
		default:
			return fmt.Errorf("unexpected delimiter %q", t)
		}
	}
	return nil
}

func appendID(out *[]string, s string) {
	s = strings.TrimSpace(s)
	if s != "" {
		*out = append(*out, s)
	}
}

func skipValue(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	d, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch d {
	case '{':
		for dec.More() {
			if _, err := dec.Token(); err != nil {
				return err
			}
			if err := skipValue(dec); err != nil {
				return err
			}
		}
		_, err = dec.Token()
		return err
	case '[':
		for dec.More() {
			if err := skipValue(dec); err != nil {
				return err
			}
		}
		_, err = dec.Token()
		return err
	default:
		return fmt.Errorf("unexpected delimiter %q", d)
	}
}

func unique(in []string) []string {
	seen := map[string]struct{}{}
	var out []string
	for _, s := range in {
		if _, ok := seen[s]; ok {
			continue
		}
		seen[s] = struct{}{}
		out = append(out, s)
	}
	return out
}
