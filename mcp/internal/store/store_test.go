package store

import (
	"context"
	"database/sql"
	"fmt"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ixmon/unread/mcp/internal/schema"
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

func TestCanonicalLinksSkipInternalSlug(t *testing.T) {
	got := CanonicalLinks("cdli", "P020140", "P020140", "src:cdli:human_en", false)
	if got.ORACC != "" {
		t.Fatalf("internal slug became an ORACC url: %s", got.ORACC)
	}
	if got.CDLI != "https://cdli.earth/P020140" {
		t.Fatalf("cdli link %q", got.CDLI)
	}

	got = CanonicalLinks("oracc", "P020140", "P020140", "saao/saa01", false)
	if got.ORACC != "http://oracc.museum.upenn.edu/saao/saa01/P020140" {
		t.Fatalf("oracc link %q", got.ORACC)
	}
	if got.CDLI != "https://cdli.earth/P020140" {
		t.Fatalf("cdli link %q", got.CDLI)
	}

	got = CanonicalLinks("oracc", "Q000001", "", "", false)
	if got.ORACC != "" {
		t.Fatalf("empty project became %s", got.ORACC)
	}
	got = CanonicalLinks("cdli", "ZZ-KEEP-1", "", "good/proj", false)
	if got.ORACC != "" && strings.Contains(got.ORACC, "src:") {
		t.Fatal(got.ORACC)
	}
}

func TestFindParallelsRanksPastStorageOrder(t *testing.T) {
	path := filepath.Join(t.TempDir(), "unread.sqlite")
	db := openWriter(t, path)
	for i := 1; i <= 400; i++ {
		// Each decoy shares one query token and then a long unique tail, so its
		// trigram overlap stays under the 0.15 cutoff. They are stored first.
		var b strings.Builder
		b.WriteString("zzqtoken")
		for n := 0; n < 40; n++ {
			fmt.Fprintf(&b, " u%03d%03d", i, n)
		}
		insertLine(t, db, i, fmt.Sprintf("ZZ-NOISE-%d", i), b.String())
	}
	// A weaker line that contains both tokens, also stored before the close line.
	insertLine(t, db, 401, "ZZ-WEAK", "zzqtoken noiseword zzqphrase "+strings.Repeat("yyyy ", 30))
	// The close line sits past the old 300-row storage-order window.
	insertLine(t, db, 450, "ZZ-HIT", "zzqtoken zzqphrase")
	db.Close()

	st := openStore(t, path)
	defer st.Close()
	res, err := st.FindParallels(context.Background(), "zzqtoken zzqphrase", 5)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Matches) == 0 || res.Matches[0].ID != "ZZ-HIT" {
		t.Fatalf("best parallel = %+v", res.Matches)
	}
	for _, m := range res.Matches {
		if strings.HasPrefix(m.ID, "ZZ-NOISE-") {
			t.Fatalf("noise line returned: %+v", m)
		}
	}
}

func TestSearchArticlesRanksTitleAndSnipsBody(t *testing.T) {
	path := filepath.Join(t.TempDir(), "unread.sqlite")
	db := openWriter(t, path)
	body := "zzflood " + strings.Repeat("x", 500) + " zzz-tail-marker"
	for i := 1; i <= 16; i++ {
		insertArticle(t, db, fmt.Sprintf("zz-other-%02d", i), fmt.Sprintf("ZZ Other Topic %d", i), body)
	}
	insertArticle(t, db, "the-zzflood", "The ZZflood", "a short note that does not repeat the search word")
	if _, err := db.Exec(`
INSERT INTO fts_article(rowid, slug, label, blurb, body_text)
SELECT rowid, coalesce(slug,''), coalesce(label,''), coalesce(blurb,''), coalesce(body_text,'')
FROM article`); err != nil {
		t.Fatal(err)
	}
	db.Close()

	st := openStore(t, path)
	defer st.Close()
	ctx := context.Background()
	res, err := st.SearchArticles(ctx, "zzflood", 20, 0)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Articles) != 17 {
		t.Fatalf("got %d articles", len(res.Articles))
	}
	if res.Articles[0].Slug != "the-zzflood" {
		t.Fatalf("first hit %s (%s)", res.Articles[0].Slug, res.Articles[0].Label)
	}
	for _, a := range res.Articles {
		if a.Body != "" {
			t.Fatalf("search returned a full body for %s (%d chars)", a.Slug, len(a.Body))
		}
		if strings.Contains(a.Snippet, "zzz-tail-marker") {
			t.Fatalf("snippet includes the tail of %s: %s", a.Slug, a.Snippet)
		}
		if len([]rune(a.Snippet)) > 300 {
			t.Fatalf("snippet length %d", len([]rune(a.Snippet)))
		}
	}
	full, err := st.GetArticle(ctx, "zz-other-01")
	if err != nil {
		t.Fatal(err)
	}
	if !full.Found || !strings.Contains(full.Article.Body, "zzz-tail-marker") {
		t.Fatalf("get_article body: found=%v %q", full.Found, full.Article.Body)
	}
	if full.Article.Snippet != "" {
		t.Fatalf("get_article set a snippet: %s", full.Article.Snippet)
	}
}

func openWriter(t *testing.T, path string) *sql.DB {
	t.Helper()
	db, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(schema.DDL); err != nil {
		t.Fatal(err)
	}
	return db
}

func openStore(t *testing.T, path string) *Store {
	t.Helper()
	st, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	return st
}

func insertLine(t *testing.T, db *sql.DB, lid int, id, atf string) {
	t.Helper()
	if _, err := db.Exec(`INSERT INTO tablet(rid, src, id, atf_allowed) VALUES (?, 'cdli', ?, 1)`, lid, id); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`INSERT INTO line(lid, rid, seq, atf, atf_ascii) VALUES (?, ?, 1, ?, ?)`, lid, lid, atf, atf); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`INSERT INTO fts_atf(rowid, atf) VALUES (?, ?)`, lid, atf); err != nil {
		t.Fatal(err)
	}
}

func insertArticle(t *testing.T, db *sql.DB, slug, label, body string) {
	t.Helper()
	if _, err := db.Exec(`INSERT INTO article(slug, label, body_text, url) VALUES (?, ?, ?, ?)`,
		slug, label, body, "https://unreadatlas.com/atlas/"+slug+"/"); err != nil {
		t.Fatal(err)
	}
}
