package importer

import (
	"archive/zip"
	"context"
	"database/sql"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"html"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/ixmon/unread/mcp/internal/heldout"
)

const nameLicense = "CC0 (ORACC glossary header; epsd2/admin/names and geonames are unverified in licence_registry and are stored as name metadata only)"

func importSide(ctx context.Context, db *sql.DB, cfg Config) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	if cfg.Atlas != "" || cfg.ArticlesDir != "" {
		if err := importArticles(db, cfg.Atlas, cfg.ArticlesDir); err != nil {
			return err
		}
	}
	if cfg.GodLinks != "" {
		if err := importGodLinks(db, cfg.GodLinks); err != nil {
			return err
		}
	}
	for _, z := range cfg.NameZips {
		if err := heldout.RefuseContentPath(z); err != nil {
			return err
		}
		if err := importNameZip(db, z); err != nil {
			return err
		}
	}
	if _, err := db.Exec(`
INSERT INTO fts_article(rowid, slug, label, blurb, body_text)
SELECT rowid, coalesce(slug,''), coalesce(label,''), coalesce(blurb,''), coalesce(body_text,'')
FROM article`); err != nil {
		return fmt.Errorf("fts_article: %w", err)
	}
	if _, err := db.Exec(`
INSERT INTO fts_name(rowid, headword, citation_form, spellings)
SELECT rowid, coalesce(headword,''), coalesce(citation_form,''), coalesce(spellings,'')
FROM name`); err != nil {
		return fmt.Errorf("fts_name: %w", err)
	}
	return nil
}

func importArticles(db *sql.DB, atlasPath, dir string) error {
	bodies := map[string]string{}
	links := map[string][]string{}
	if dir != "" {
		entries, err := os.ReadDir(dir)
		if err != nil {
			return err
		}
		for _, e := range entries {
			if e.IsDir() || !strings.HasSuffix(strings.ToLower(e.Name()), ".html") {
				continue
			}
			path := filepath.Join(dir, e.Name())
			if strings.Contains(filepath.ToSlash(path), "/love-texts/") {
				continue
			}
			b, err := os.ReadFile(path)
			if err != nil {
				return err
			}
			slug := strings.TrimSuffix(e.Name(), filepath.Ext(e.Name()))
			bodies[slug] = htmlToText(string(b))
			links[slug] = tabletIDs(string(b))
		}
	}
	type art struct {
		Slug, Label, Kind, Blurb, Tradition, Type string
		Eras                                      []string
	}
	var articles []art
	if atlasPath != "" {
		b, err := os.ReadFile(atlasPath)
		if err != nil {
			return err
		}
		var root struct {
			Articles []struct {
				Slug      string   `json:"slug"`
				Label     string   `json:"label"`
				KindLabel string   `json:"kind_label"`
				Blurb     string   `json:"blurb"`
				Tradition string   `json:"tradition"`
				Eras      []string `json:"eras"`
				Type      string   `json:"type"`
			} `json:"articles"`
		}
		if err := json.Unmarshal(b, &root); err != nil {
			return fmt.Errorf("atlas.json: %w", err)
		}
		for _, a := range root.Articles {
			articles = append(articles, art{
				Slug: a.Slug, Label: a.Label, Kind: a.KindLabel, Blurb: a.Blurb,
				Tradition: a.Tradition, Type: a.Type, Eras: a.Eras,
			})
		}
	}
	seen := map[string]bool{}
	for _, a := range articles {
		if a.Slug == "" {
			continue
		}
		seen[a.Slug] = true
		eras, _ := json.Marshal(a.Eras)
		if err := insertArticle(db, a.Slug, a.Label, a.Kind, a.Blurb, a.Tradition, string(eras), a.Type, bodies[a.Slug], links[a.Slug]); err != nil {
			return err
		}
	}
	for slug, body := range bodies {
		if seen[slug] {
			continue
		}
		if err := insertArticle(db, slug, slug, "", "", "", "[]", "", body, links[slug]); err != nil {
			return err
		}
	}
	return nil
}

func insertArticle(db *sql.DB, slug, label, kind, blurb, tradition, eras, typ, body string, tablets []string) error {
	url := "https://unreadatlas.com/atlas/" + slug + "/"
	if _, err := db.Exec(`INSERT INTO article(slug, label, kind_label, blurb, tradition, eras, type, body_text, url) VALUES (?,?,?,?,?,?,?,?,?)`,
		slug, label, kind, blurb, tradition, eras, typ, body, url); err != nil {
		return err
	}
	for _, id := range tablets {
		if _, err := db.Exec(`INSERT OR IGNORE INTO article_tablet(slug, tablet_id) VALUES (?, ?)`, slug, id); err != nil {
			return err
		}
	}
	return nil
}

var (
	reScript = regexp.MustCompile(`(?is)<script[^>]*>.*?</script>`)
	reStyle  = regexp.MustCompile(`(?is)<style[^>]*>.*?</style>`)
	reTag    = regexp.MustCompile(`(?s)<[^>]+>`)
	reWS     = regexp.MustCompile(`\s+`)
	reTablet = regexp.MustCompile(`/t/([A-Za-z0-9][A-Za-z0-9:._-]*)`)
)

func htmlToText(s string) string {
	s = reScript.ReplaceAllString(s, " ")
	s = reStyle.ReplaceAllString(s, " ")
	s = reTag.ReplaceAllString(s, " ")
	s = html.UnescapeString(s)
	s = reWS.ReplaceAllString(s, " ")
	return strings.TrimSpace(s)
}

func tabletIDs(s string) []string {
	seen := map[string]struct{}{}
	var out []string
	for _, m := range reTablet.FindAllStringSubmatch(s, -1) {
		id := m[1]
		if _, ok := seen[id]; ok {
			continue
		}
		seen[id] = struct{}{}
		out = append(out, id)
	}
	return out
}

func importGodLinks(db *sql.DB, path string) error {
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	header, err := r.Read()
	if err != nil {
		return fmt.Errorf("god links: %w", err)
	}
	col := map[string]int{}
	for i, h := range header {
		col[strings.ToLower(strings.TrimSpace(h))] = i
	}
	get := func(rec []string, name string) string {
		i, ok := col[name]
		if !ok || i >= len(rec) {
			return ""
		}
		return strings.TrimSpace(rec[i])
	}
	n := 0
	for {
		rec, err := r.Read()
		if err == io.EOF {
			break
		}
		if err != nil {
			return err
		}
		n++
		id := get(rec, "link_id")
		if id == "" {
			id = fmt.Sprintf("row-%d", n)
		}
		if _, err := db.Exec(`INSERT INTO god_link(
link_id, mesopotamian, other_tradition, other_name, link_type, equation_made_by, date_of_equation,
where_, source_kind, confidence, in_staged_corpus, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)`,
			id, get(rec, "mesopotamian"), get(rec, "other_tradition"), get(rec, "other_name"),
			get(rec, "link_type"), get(rec, "equation_made_by"), get(rec, "date_of_equation"),
			get(rec, "where"), get(rec, "source_kind"), get(rec, "confidence"),
			get(rec, "in_staged_corpus"), get(rec, "note"),
		); err != nil {
			return fmt.Errorf("god link %s: %w", id, err)
		}
	}
	return nil
}

func importNameZip(db *sql.DB, path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return fmt.Errorf("names zip %s: %w", path, err)
	}
	defer zr.Close()
	var found int
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		if !strings.HasSuffix(strings.ToLower(f.Name), "gloss-qpn.json") {
			continue
		}
		rc, err := f.Open()
		if err != nil {
			return err
		}
		b, err := io.ReadAll(rc)
		rc.Close()
		if err != nil {
			return err
		}
		project := strings.TrimSuffix(filepath.ToSlash(f.Name), "/gloss-qpn.json")
		if err := importGlossary(db, project, b); err != nil {
			return fmt.Errorf("%s: %w", f.Name, err)
		}
		found++
	}
	if found == 0 {
		return fmt.Errorf("names zip %s: no gloss-qpn.json", path)
	}
	return nil
}

func importGlossary(db *sql.DB, project string, data []byte) error {
	var root any
	if err := json.Unmarshal(data, &root); err != nil {
		return err
	}
	license := nameLicense
	var entries []any
	switch t := root.(type) {
	case []any:
		entries = t
	case map[string]any:
		if s, ok := t["license"].(string); ok && s != "" {
			license = s + "; " + nameLicense
		}
		if e, ok := t["entries"].([]any); ok {
			entries = e
		} else {
			for _, v := range t {
				if _, ok := v.(map[string]any); ok {
					entries = append(entries, v)
				}
			}
		}
	default:
		return fmt.Errorf("glossary root %T", root)
	}
	for i, raw := range entries {
		m, ok := raw.(map[string]any)
		if !ok {
			continue
		}
		head := str(m["headword"])
		if head == "" {
			head = str(m["cf"])
		}
		if head == "" {
			continue
		}
		cf := str(m["cf"])
		if cf == "" {
			cf = head
		}
		pos := str(m["pos"])
		var spells []string
		seen := map[string]struct{}{}
		add := func(s string) {
			s = strings.TrimSpace(s)
			if s == "" {
				return
			}
			if _, ok := seen[s]; ok {
				return
			}
			seen[s] = struct{}{}
			spells = append(spells, s)
		}
		if forms, ok := m["forms"].([]any); ok {
			for _, f := range forms {
				fm, _ := f.(map[string]any)
				add(str(fm["n"]))
			}
		}
		addNorms(m["norms"], add)
		buf, _ := json.Marshal(spells)
		id := fmt.Sprintf("%s:%s:%s:%d", project, pos, head, i)
		if _, err := db.Exec(`INSERT OR REPLACE INTO name(name_id, headword, citation_form, pos, project, spellings, license) VALUES (?,?,?,?,?,?,?)`,
			id, head, cf, pos, project, string(buf), license); err != nil {
			return err
		}
	}
	return nil
}

func addNorms(v any, add func(string)) {
	switch t := v.(type) {
	case []any:
		for _, item := range t {
			switch x := item.(type) {
			case string:
				add(x)
			case map[string]any:
				add(str(x["n"]))
				add(str(x["cf"]))
			}
		}
	case string:
		add(t)
	}
}

func str(v any) string {
	s, _ := v.(string)
	return s
}
