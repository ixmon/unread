// Package fixture builds a tiny synthetic corpus. Every translation is obviously
// fake. Nothing here is a real tablet or a real translation.
package fixture

import (
	"archive/zip"
	"database/sql"
	"os"
	"path/filepath"
	"testing"

	"github.com/ixmon/unread/mcp/internal/sqlutil"
)

const ModelVersion = "d871547f92875415dbbc7f4a37fd65e35f8ac97d"

// Corpus is a synthetic snapshot plus the side files the importer reads.
type Corpus struct {
	Dir          string
	Snapshot     string
	Atlas        string
	Articles     string
	GodLinks     string
	NamesZip     string
	Gate         string
	ValSite      string
	ValMix       string
	Blocked      string
	EtcslIDs     string
	Affected     string
	AuthorBlock  string
	BlocklistSQL string
	ContentFile  string // test_site_final.json — the importer must not open this
	Secrets      []string
	Visible      []string
}

// Build writes the fixture under t.TempDir().
func Build(t testing.TB) *Corpus {
	t.Helper()
	dir := t.TempDir()
	c := &Corpus{Dir: dir}
	c.Snapshot = filepath.Join(dir, "corpus.sqlite")
	c.Atlas = filepath.Join(dir, "atlas.json")
	c.Articles = filepath.Join(dir, "articles")
	c.GodLinks = filepath.Join(dir, "god_links_seed.csv")
	c.NamesZip = filepath.Join(dir, "epsd2-names.zip")
	c.Gate = filepath.Join(dir, "fair_split.json")
	c.ValSite = filepath.Join(dir, "val_site.json")
	c.ValMix = filepath.Join(dir, "val_mix.json")
	c.Blocked = filepath.Join(dir, "blocked_tablets.json")
	c.EtcslIDs = filepath.Join(dir, "etcsl-ids.txt")
	c.Affected = filepath.Join(dir, "affected-ids.txt")
	c.AuthorBlock = filepath.Join(dir, "author-block.txt")
	c.BlocklistSQL = filepath.Join(dir, "blocklist.sql")
	c.ContentFile = filepath.Join(dir, "test_site_final.json")

	mustWrite(t, c.ContentFile, `{"pairs":[{"english":"zzz-secret-content-file","atf":"zzz-secret-content-file-atf","tablet":"ZZ-FINAL-1"}]}`)
	mustWrite(t, c.EtcslIDs, "ZZ-ETCSL-LIST\n")
	mustWrite(t, c.Affected, "# ids only\nZZ-AFFECTED-1\nZZ-NOPAIR\n")
	mustWrite(t, c.AuthorBlock, "# extra denials; built-ins still apply\nsubstr zzbannedcredit\n")
	mustWrite(t, c.BlocklistSQL, `
tr.human=1 AND ( t.project LIKE 'saao/%' OR t.project LIKE 'rinap/%'
  OR lower(coalesce(ts.author,'')||' '||coalesce(ts.license,'')||' '||coalesce(ts.edition,'')||' '||coalesce(ts.version,'')) LIKE '%etcsl%'
  OR ts.author LIKE 'Tadmor, Hayim & Yamada%' OR ts.author LIKE 'Novotny, Jamie & Jeffers%' OR ts.author LIKE 'Weiersh%Novotny%' )
`)
	mustWrite(t, c.Gate, `{
  "splits": {"60_40": {
    "gate_ids": ["fair:0001", "zzz-secret-gate-pair"],
    "gate_tablets": ["ZZ-GATE-1"],
    "confirm_tablets": ["ZZ-CONFIRM-NOT-HELD"],
    "english": "zzz-secret-eval-english",
    "atf": "zzz-secret-eval-atf"
  }}
}`)
	mustWrite(t, c.ValSite, `{
  "pairs": [{
    "atf": "zzz-secret-eval-atf",
    "english": "zzz-secret-eval-english",
    "tablet": "ZZ-VALSITE-1",
    "source": "cdli",
    "project": "good/proj",
    "line": "1"
  }]
}`)
	mustWrite(t, c.ValMix, `{
  "pairs": [{
    "atf": "zzz-secret-eval-atf",
    "english": "zzz-secret-eval-english",
    "tablet": "ZZ-VALMIX-1",
    "prov": {"source":"cdli","text_id":"zzz-secret-prov-id","canonical_id":"zzz-secret-prov-id","translation_id":1,"line_ref":"1"},
    "v2_row": 0,
    "meta": {"english":"zzz-secret-eval-english"}
  }]
}`)
	mustWrite(t, c.Blocked, `{
  "note": "ids only",
  "gate": ["ZZ-NOT-FROM-THIS-KEY"],
  "test_site_final": ["ZZ-FINAL-1"]
}`)
	mustWrite(t, c.Atlas, `{
  "articles": [{
    "slug": "zzfake",
    "label": "ZZ Fake Deity",
    "kind_label": "god",
    "blurb": "zzz-fake-article-blurb",
    "tradition": "fake",
    "eras": ["none"],
    "type": "things/fake"
  }]
}`)
	if err := os.MkdirAll(c.Articles, 0o755); err != nil {
		t.Fatal(err)
	}
	mustWrite(t, filepath.Join(c.Articles, "zzfake.html"), `<html><body><p>zzz-fake-article-body</p><a href="/t/ZZ-KEEP-1">tablet</a></body></html>`)
	mustWrite(t, filepath.Join(dir, "love-texts", "skip.html"), `<p>zzz-secret-love-texts</p>`)
	mustWrite(t, c.GodLinks, "link_id,mesopotamian,other_tradition,other_name,link_type,equation_made_by,date_of_equation,where,source_kind,confidence,in_staged_corpus,note\n"+
		"zz-link,zzfakedeity,Greek,zzfake-greek,equation,nobody,never,nowhere,fake,long shot,no,not a real equation\n")
	writeNamesZip(t, c.NamesZip)

	c.Secrets = []string{
		"zzz-secret-ebl-atf", "zzz-secret-ebl-human", "zzz-secret-ebl-machine", "zzz-secret-ebl-segment",
		"zzz-secret-closed-atf", "zzz-secret-closed-human",
		"zzz-secret-etcsl-comp-atf", "zzz-secret-etcsl-comp-human", "zzz-secret-etcsl-comp-machine",
		"zzz-secret-etcsl-list-atf", "zzz-secret-etcsl-list-human",
		"zzz-secret-etcsl-row-human", "zzz-secret-republish0",
		"zzz-secret-block-human", "zzz-secret-affected-human", "zzz-secret-saao-human", "zzz-secret-rinap-human",
		"zzz-secret-tadmor", "zzz-secret-novotny", "zzz-secret-weiersh", "zzz-secret-edition-etcsl",
		"zzz-secret-wasserman", "zzz-secret-seal", "zzz-secret-akklove", "zzz-secret-hayden", "zzz-secret-hayden-machine",
		"zzz-secret-auto", "zzz-secret-b2c", "zzz-secret-b4", "zzz-secret-cantrain",
		"zzz-secret-nc-atf", "zzz-secret-nc-human",
		"zzz-secret-unverified-atf", "zzz-secret-unverified-human",
		"zzz-secret-copyright-atf", "zzz-secret-copyright-human",
		"zzz-secret-review-atf", "zzz-secret-review-human",
		"zzz-secret-excluded-atf", "zzz-secret-excluded-human",
		"zzz-secret-reserved-atf", "zzz-secret-reserved-human",
		"zzz-secret-ncsrc-atf", "zzz-secret-ncsrc-human", "zzz-secret-row-nc",
		"zzz-secret-testfinal-atf", "zzz-secret-testfinal-human", "zzz-secret-tagfinal", "zzz-secret-tagfinal-human",
		"zzz-secret-eval-english", "zzz-secret-eval-atf", "zzz-secret-gate-pair", "zzz-secret-prov-id",
		"zzz-secret-detached", "zzz-secret-history", "zzz-secret-de-human", "zzz-secret-custom-author",
		"zzz-secret-content-file", "zzz-secret-content-file-atf", "zzz-secret-love-texts",
		"zzz-secret-q377-literary", "zzz-secret-q377-saao", "zzz-secret-q377-etcsl",
		"zzz-secret-nopair-cat", "zzz-secret-badreg",
	}
	c.Visible = []string{
		"zzz-keep-atf-token", "zzz-keep-human-english", "zzz-keep-machine-english", "zzz-keep-unaligned",
		"zzz-keep-disp", "zzz-disp-atf", "zzz-keep-train-approval", "zzz-train-atf", "zzz-keep-cantrain-atf",
		"zzz-keep-etcsl-row-atf", "zzz-keep-republish0-atf",
		"zzz-keep-block-atf", "zzz-keep-block-machine", "zzz-keep-affected-atf",
		"zzz-keep-saao-atf", "zzz-keep-rinap-atf", "zzz-keep-tadmor-atf",
		"zzz-novotny-atf", "zzz-weiers-atf", "zzz-edition-atf", "zzz-wass-atf", "zzz-seal-atf", "zzz-akk-atf",
		"zzz-sealed-atf", "zzz-hayden-atf", "zzz-keep-auto-atf", "zzz-keep-b2c-atf", "zzz-b4-atf", "zzz-custom-atf",
		"zzz-keep-sealed-clerk", "zzz-keep-beside-nc", "zzz-keep-rownc-atf",
		"zzz-keep-etcsri", "zzz-etcsri-atf", "zzz-keep-de-atf", "zzz-keep-empty-lang", "zzz-empty-lang-atf",
		"zzz-keep-gate-text", "zzz-keep-valsite-text", "zzz-keep-valmix-text", "zzz-keep-taghold",
		"zzz-para-extra", "zzz-ebl-designation-public", "zzz-fake-article-body", "zzfakedeity",
		"zzz-q377-atf", "zzz-keep-etcsri-q377",
		"zzz-keep-realq", "zzz-realq-atf", "zzz-keep-p396", "zzz-keep-x001", "zzz-keep-child", "zzz-keep-extra",
		"zzz-keep-nopair", "zzz-nopair-atf", "zzz-keep-collide", "zzz-badreg-atf",
	}

	db := openSrc(t, c.Snapshot)
	defer db.Close()
	exec(t, db, sourceDDL)
	insertSources(t, db)
	insertRegistry(t, db)
	insertTexts(t, db)
	insertSparkCases(t, db)
	exec(t, db, `INSERT INTO translations_detached_edition_mismatch(content) VALUES ('zzz-secret-detached')`)
	exec(t, db, `INSERT INTO lines_history(atf) VALUES ('zzz-secret-history')`)
	return c
}

func mustWrite(t testing.TB, path, body string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func writeNamesZip(t testing.TB, path string) {
	t.Helper()
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	w, err := zw.Create("epsd2/names/gloss-qpn.json")
	if err != nil {
		t.Fatal(err)
	}
	body := `{
  "license": "CC0",
  "entries": [{
    "headword": "zzfakedeity",
    "cf": "zzfakedeity",
    "pos": "DN",
    "forms": [{"n": "zz-fake-deity"}],
    "norms": ["zzfakedeity"]
  }, {
    "headword": "zzfakeperson",
    "cf": "zzfakeperson",
    "pos": "PN",
    "forms": [{"n": "zz-fake-person"}]
  }, {
    "headword": "zzfakeplace",
    "cf": "zzfakeplace",
    "pos": "GN",
    "forms": [{"n": "zz-fake-place"}]
  }]
}`
	if _, err := w.Write([]byte(body)); err != nil {
		t.Fatal(err)
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
}

func openSrc(t testing.TB, path string) *sql.DB {
	t.Helper()
	db, err := sqlutil.OpenRW(path)
	if err != nil {
		t.Fatal(err)
	}
	return db
}

func exec(t testing.TB, db *sql.DB, q string, args ...any) {
	t.Helper()
	if _, err := db.Exec(q, args...); err != nil {
		t.Fatalf("%s: %v", q, err)
	}
}

const sourceDDL = `
CREATE TABLE sources (
  id TEXT PRIMARY KEY,
  name TEXT,
  url TEXT,
  license TEXT,
  can_republish_atf INT,
  can_republish_translation INT,
  citation TEXT,
  fetched_at TEXT,
  version TEXT,
  notes TEXT,
  can_train INT
);
CREATE TABLE texts (
  id TEXT,
  source_id TEXT,
  canonical_id TEXT,
  designation TEXT,
  language TEXT,
  lang_codes TEXT,
  period TEXT,
  genre TEXT,
  provenience TEXT,
  museum_no TEXT,
  collection TEXT,
  object_type TEXT,
  lat REAL,
  lon REAL,
  latlon_method TEXT,
  has_atf INT,
  line_count INT,
  extra_json TEXT,
  PRIMARY KEY (source_id, id)
);
CREATE TABLE lines (
  id INTEGER PRIMARY KEY,
  text_id TEXT,
  source_id TEXT,
  seq INT,
  line_no TEXT,
  surface TEXT,
  lang TEXT,
  atf TEXT,
  atf_ascii TEXT
);
CREATE TABLE translations (
  id INTEGER PRIMARY KEY,
  text_id TEXT,
  canonical_id TEXT,
  source_id TEXT,
  line_ref TEXT,
  lang TEXT,
  content TEXT,
  author_type TEXT,
  author TEXT,
  license TEXT,
  can_republish INT,
  created_at TEXT,
  version TEXT,
  atf_segment TEXT,
  run_id TEXT,
  can_train INT,
  damage_class TEXT,
  edition TEXT
);
CREATE TABLE text_tags (
  source_id TEXT,
  text_id TEXT,
  canonical_id TEXT,
  project TEXT,
  licence_status TEXT,
  licence_project TEXT,
  heldout_id TEXT,
  heldout_hash TEXT,
  blocklist INT,
  etcsl_composite INT
);
CREATE TABLE licence_registry (
  project TEXT,
  source_id TEXT,
  status TEXT,
  can_republish INT,
  flags TEXT,
  PRIMARY KEY (source_id, project)
);
CREATE TABLE pair_tags (
  translation_id INT,
  source_id TEXT,
  text_id TEXT,
  edition_project TEXT,
  html_project TEXT,
  licence_project TEXT,
  licence_status TEXT,
  effective_licence TEXT,
  blocklist INT,
  etcsl_composite INT
);
CREATE TABLE translations_detached_edition_mismatch (id INTEGER PRIMARY KEY, content TEXT);
CREATE TABLE lines_history (id INTEGER PRIMARY KEY, atf TEXT);
`

func insertSources(t testing.TB, db *sql.DB) {
	t.Helper()
	rows := []struct {
		id, name, url, license, citation string
		atf, tr, train                   int
	}{
		{"cdli", "CDLI", "https://cdli.earth/", "CDLI (reuse with citation)", "CDLI", 1, 1, 0},
		{"oracc", "ORACC", "http://oracc.museum.upenn.edu/", "CC0", "ORACC", 1, 1, 0},
		{"ebl", "eBL", "https://www.ebl.lmu.de/", "CC BY-NC", "eBL", 0, 0, 0},
		{"closed", "Closed", "", "closed-terms", "closed", 0, 0, 0},
		{"hayden_pairs", "hayden", "", "internal", "hayden", 1, 1, 0},
		{"ncsrc", "NC Source", "", "CC BY-NC-SA 4.0", "ncsrc", 1, 1, 0},
	}
	for _, r := range rows {
		exec(t, db, `INSERT INTO sources(id, name, url, license, can_republish_atf, can_republish_translation, citation, can_train) VALUES (?,?,?,?,?,?,?,?)`,
			r.id, r.name, r.url, r.license, r.atf, r.tr, r.citation, r.train)
	}
}

func insertRegistry(t testing.TB, db *sql.DB) {
	t.Helper()
	rows := []struct {
		project, src, status, flags string
		can                         int
	}{
		{"good/proj", "cdli", "approved", "", 1},
		{"disp/proj", "cdli", "display-only", "", 0},
		{"train/proj", "cdli", "train_approval_needed", "", 1},
		{"nc/proj", "cdli", "review", "NC-wording", 0},
		{"unver/proj", "cdli", "unverified", "", 0},
		{"copy/proj", "cdli", "copyright-only", "", 0},
		{"rev/proj", "cdli", "review", "", 0},
		{"excl/proj", "cdli", "excluded", "", 0},
		{"res/proj", "cdli", "reserved", "", 0},
		{"saao/rp", "oracc", "approved", "", 1},
		{"rinap/x", "oracc", "approved", "", 1},
		{"etcsri/proj", "oracc", "approved", "", 1},
		{"etcsri", "oracc", "approved", "CC BY-SA 3.0", 1},
		{"badreg", "oracc", "excluded", "", 0},
		{"onlybad/child", "oracc", "excluded", "NC-wording", 0},
		{"epsd2/royal", "oracc", "approved", "", 1},
		{"cams/gkab", "oracc", "approved", "", 1},
		{"epsd2/literary", "oracc", "excluded", "NC-wording", 0},
		{"ncsrc/proj", "ncsrc", "approved", "", 1},
		{"ebl", "ebl", "excluded", "NC-wording", 0},
		{"good/proj", "oracc", "approved", "", 1},
		{"good/proj", "hayden_pairs", "approved", "", 1},
		{"good/proj", "closed", "approved", "", 1},
	}
	for _, r := range rows {
		exec(t, db, `INSERT INTO licence_registry(project, source_id, status, can_republish, flags) VALUES (?,?,?,?,?)`,
			r.project, r.src, r.status, r.can, r.flags)
	}
}

type tr struct {
	kind, content, author, license, version, edition, lang, ref, segment string
	project, pairStatus                                                  string
	republish, train                                                     int
}

type extraTag struct {
	project, status string
	block, etcsl    int
}

func insertTexts(t testing.TB, db *sql.DB) {
	t.Helper()
	type text struct {
		src, id, project, status, heldout, designation, period, genre, prov, museum, language string
		block, etcsl                                                                          int
		lat, lon                                                                              float64
		atf                                                                                   string
		trs                                                                                   []tr
		extras                                                                                []extraTag
	}
	human := func(content, author, license string, rep, train int) tr {
		return tr{kind: "human", content: content, author: author, license: license, version: "cdli", lang: "en", ref: "obverse 1", republish: rep, train: train}
	}
	machine := func(content, version, author string) tr {
		return tr{kind: "model", content: content, author: author, license: "MIT", version: version, lang: "en", ref: "obverse 1", republish: 1, train: 0}
	}
	keepMachine := machine("zzz-keep-machine-english", ModelVersion, "montycrypto/atf-to-english")
	openHuman := func(content string) tr {
		return human(content, "Fake Scholar", "CC0", 1, 0)
	}
	texts := []text{
		{src: "cdli", id: "ZZ-KEEP-1", project: "good/proj", status: "approved", designation: "zzz keep control", period: "Fake Period", genre: "Fake Genre", prov: "Fake Place", museum: "ZZ-MUSEUM-KEEP", language: "Sumerian", lat: 32.5, lon: 44.5,
			atf: "zzz-keep-atf-token zzfakedeity",
			trs: []tr{openHuman("zzz-keep-human-english"), keepMachine, {kind: "human", content: "zzz-keep-unaligned", author: "Fake Scholar", license: "CC0", version: "cdli", lang: "en", ref: "nowhere", republish: 1}}},
		{src: "cdli", id: "ZZ-DISP-1", project: "disp/proj", status: "display-only", atf: "zzz-disp-atf", trs: []tr{openHuman("zzz-keep-disp")}},
		{src: "cdli", id: "ZZ-TRAIN-1", project: "train/proj", status: "train_approval_needed", atf: "zzz-train-atf", trs: []tr{human("zzz-keep-train-approval", "Fake Scholar", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-CANTRAIN-1", project: "good/proj", status: "approved", atf: "zzz-keep-cantrain-atf", trs: []tr{human("zzz-secret-cantrain", "Fake Scholar", "CC0", 0, 1)}},
		{src: "ebl", id: "ZZ-EBL-1", project: "ebl", status: "excluded", designation: "zzz-ebl-designation-public", museum: "ZZ-MUSEUM-EBL", atf: "zzz-secret-ebl-atf",
			trs: []tr{human("zzz-secret-ebl-human", "eBL editor", "CC BY-NC", 0, 0), {kind: "model", content: "zzz-secret-ebl-machine", author: "montycrypto/atf-to-english", license: "MIT", version: ModelVersion, lang: "en", ref: "obverse 1", segment: "zzz-secret-ebl-segment", republish: 1}}},
		{src: "closed", id: "ZZ-CLOSED-1", project: "good/proj", status: "approved", atf: "zzz-secret-closed-atf", trs: []tr{openHuman("zzz-secret-closed-human")}},
		{src: "oracc", id: "ZZ-ETCSL-COMP", project: "epsd2/literary", status: "excluded", etcsl: 1, atf: "zzz-secret-etcsl-comp-atf",
			trs: []tr{openHuman("zzz-secret-etcsl-comp-human"), machine("zzz-secret-etcsl-comp-machine", ModelVersion, "montycrypto/atf-to-english")}},
		{src: "cdli", id: "ZZ-ETCSL-LIST", project: "good/proj", status: "approved", atf: "zzz-secret-etcsl-list-atf", trs: []tr{openHuman("zzz-secret-etcsl-list-human")}},
		{src: "cdli", id: "ZZ-ETCSL-ROW", project: "good/proj", status: "approved", atf: "zzz-keep-etcsl-row-atf", trs: []tr{human("zzz-secret-etcsl-row-human", "etcsl (CDLI translation_source)", "CDLI (reuse with citation)", 1, 0)}},
		{src: "cdli", id: "ZZ-REP0", project: "good/proj", status: "approved", atf: "zzz-keep-republish0-atf", trs: []tr{human("zzz-secret-republish0", "Fake Scholar", "CC0", 0, 1)}},
		{src: "cdli", id: "ZZ-BLOCK-1", project: "good/proj", status: "approved", block: 1, atf: "zzz-keep-block-atf", trs: []tr{openHuman("zzz-secret-block-human"), machine("zzz-keep-block-machine", ModelVersion, "montycrypto/atf-to-english")}},
		{src: "cdli", id: "ZZ-AFFECTED-1", project: "good/proj", status: "approved", atf: "zzz-keep-affected-atf", trs: []tr{openHuman("zzz-secret-affected-human")}},
		{src: "oracc", id: "ZZ-SAAO-1", project: "saao/rp", status: "approved", atf: "zzz-keep-saao-atf", trs: []tr{openHuman("zzz-secret-saao-human")}},
		{src: "oracc", id: "ZZ-RINAP-1", project: "rinap/x", status: "approved", atf: "zzz-keep-rinap-atf", trs: []tr{openHuman("zzz-secret-rinap-human")}},
		{src: "cdli", id: "ZZ-TADMOR-1", project: "good/proj", status: "approved", atf: "zzz-keep-tadmor-atf", trs: []tr{human("zzz-secret-tadmor", "Tadmor, Hayim & Yamada, Shigeo", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-NOVOTNY-1", project: "good/proj", status: "approved", atf: "zzz-novotny-atf", trs: []tr{human("zzz-secret-novotny", "Novotny, Jamie & Jeffers, Joshua", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-WEIERS-1", project: "good/proj", status: "approved", atf: "zzz-weiers-atf", trs: []tr{human("zzz-secret-weiersh", "Weiershäuser, Greta & Novotny, Jamie", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-EDITION-1", project: "good/proj", status: "approved", atf: "zzz-edition-atf", trs: []tr{{kind: "human", content: "zzz-secret-edition-etcsl", author: "Fake Scholar", license: "CC0", version: "cdli", edition: "ETCSL composite", lang: "en", ref: "obverse 1", republish: 1}}},
		{src: "cdli", id: "ZZ-WASS-1", project: "good/proj", status: "approved", atf: "zzz-wass-atf", trs: []tr{human("zzz-secret-wasserman", "Wasserman, Nathan (CDLI translation_source)", "CDLI (reuse with citation)", 1, 0)}},
		{src: "cdli", id: "ZZ-SEAL-1", project: "good/proj", status: "approved", atf: "zzz-seal-atf", trs: []tr{human("zzz-secret-seal", "Edition SEAL team", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-SEALED-1", project: "good/proj", status: "approved", atf: "zzz-sealed-atf", trs: []tr{human("zzz-keep-sealed-clerk", "sealed tablet clerk", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-AKK-1", project: "good/proj", status: "approved", atf: "zzz-akk-atf", trs: []tr{human("zzz-secret-akklove", "Oracc (AkkLove)", "CC BY", 1, 0)}},
		{src: "hayden_pairs", id: "ZZ-HAYDEN-1", project: "good/proj", status: "approved", atf: "zzz-hayden-atf", trs: []tr{human("zzz-secret-hayden", "Fake Scholar", "CC0", 1, 0), machine("zzz-secret-hayden-machine", ModelVersion, "montycrypto/atf-to-english")}},
		{src: "cdli", id: "ZZ-AUTO-1", project: "good/proj", status: "approved", atf: "zzz-keep-auto-atf", trs: []tr{machine("zzz-secret-auto", "cdli-api automated-translation", "cdli")}},
		{src: "cdli", id: "ZZ-B2C-1", project: "good/proj", status: "approved", atf: "zzz-keep-b2c-atf", trs: []tr{machine("zzz-secret-b2c", "ckpt-22000-hybrid", "montycrypto/t5large-B2c")}},
		{src: "cdli", id: "ZZ-B4-1", project: "good/proj", status: "approved", atf: "zzz-b4-atf", trs: []tr{machine("zzz-secret-b4", "B4-splice-v3", "montycrypto/atf-to-english")}},
		{src: "cdli", id: "ZZ-NC-1", project: "nc/proj", status: "review", atf: "zzz-secret-nc-atf", trs: []tr{openHuman("zzz-secret-nc-human")}},
		{src: "cdli", id: "ZZ-UNVER-1", project: "unver/proj", status: "unverified", atf: "zzz-secret-unverified-atf", trs: []tr{openHuman("zzz-secret-unverified-human")}},
		{src: "cdli", id: "ZZ-COPY-1", project: "copy/proj", status: "copyright-only", atf: "zzz-secret-copyright-atf", trs: []tr{openHuman("zzz-secret-copyright-human")}},
		{src: "cdli", id: "ZZ-REVIEW-1", project: "rev/proj", status: "review", atf: "zzz-secret-review-atf", trs: []tr{openHuman("zzz-secret-review-human")}},
		{src: "cdli", id: "ZZ-EXCL-1", project: "excl/proj", status: "excluded", atf: "zzz-secret-excluded-atf", trs: []tr{openHuman("zzz-secret-excluded-human")}},
		{src: "cdli", id: "ZZ-RES-1", project: "res/proj", status: "reserved", atf: "zzz-secret-reserved-atf", trs: []tr{openHuman("zzz-secret-reserved-human")}},
		{src: "ncsrc", id: "ZZ-NCSRC-1", project: "ncsrc/proj", status: "approved", atf: "zzz-secret-ncsrc-atf", trs: []tr{openHuman("zzz-secret-ncsrc-human")}},
		{src: "cdli", id: "ZZ-ROWNC-1", project: "good/proj", status: "approved", atf: "zzz-keep-rownc-atf", trs: []tr{human("zzz-secret-row-nc", "Fake Scholar", "CC BY-NC", 1, 0), openHuman("zzz-keep-beside-nc")}},
		{src: "cdli", id: "ZZ-FINAL-1", project: "good/proj", status: "approved", atf: "zzz-secret-testfinal-atf", trs: []tr{openHuman("zzz-secret-testfinal-human")}},
		{src: "cdli", id: "ZZ-TAGFINAL-1", project: "good/proj", status: "approved", heldout: `["test_site_final"]`, atf: "zzz-secret-tagfinal", trs: []tr{openHuman("zzz-secret-tagfinal-human")}},
		{src: "cdli", id: "ZZ-GATE-1", project: "good/proj", status: "approved", atf: "zzz-keep-gate-text", trs: []tr{openHuman("zzz-keep-gate-text")}},
		{src: "cdli", id: "ZZ-VALSITE-1", project: "good/proj", status: "approved", atf: "zzz-keep-valsite-text", trs: []tr{openHuman("zzz-keep-valsite-text")}},
		{src: "cdli", id: "ZZ-VALMIX-1", project: "good/proj", status: "approved", atf: "zzz-keep-valmix-text", trs: []tr{openHuman("zzz-keep-valmix-text")}},
		{src: "cdli", id: "ZZ-TAGHOLD-1", project: "good/proj", status: "approved", heldout: `["val_site"]`, atf: "zzz-keep-taghold", trs: []tr{openHuman("zzz-keep-taghold")}},
		{src: "oracc", id: "ZZ-ETCSRI-1", project: "etcsri/proj", status: "approved", atf: "zzz-etcsri-atf", trs: []tr{human("zzz-keep-etcsri", "ETCSRI", "CC BY-SA 3.0", 1, 0)}},
		{src: "cdli", id: "ZZ-DE-1", project: "good/proj", status: "approved", atf: "zzz-keep-de-atf", trs: []tr{{kind: "human", content: "zzz-secret-de-human", author: "Fake Scholar", license: "CC0", version: "cdli", lang: "de", ref: "obverse 1", republish: 1}}},
		{src: "cdli", id: "ZZ-EMPTYLANG-1", project: "good/proj", status: "approved", atf: "zzz-empty-lang-atf", trs: []tr{{kind: "human", content: "zzz-keep-empty-lang", author: "Fake Scholar", license: "CC0", version: "cdli", lang: "", ref: "obverse 1", republish: 1}}},
		{src: "cdli", id: "ZZ-CUSTOM-1", project: "good/proj", status: "approved", atf: "zzz-custom-atf", trs: []tr{human("zzz-secret-custom-author", "notes by zzbannedcredit", "CC0", 1, 0)}},
		{src: "cdli", id: "ZZ-PARA-1", project: "good/proj", status: "approved", period: "Other Period", genre: "Other Genre", prov: "Other Place", language: "Akkadian", atf: "zzz-keep-atf-token zzz-para-extra"},
		// One id, two ORACC projects. The catalogue is epsd2/royal and has no English.
		// A sibling epsd2/literary tag is excluded, and saao/rp is blocklisted by project.
		// Only etcsri/proj has human English that may be kept.
		func() text {
			keep := human("zzz-keep-etcsri-q377", "ORACC project etcsri", "CC BY-SA 3.0", 1, 0)
			keep.project = "etcsri/proj"
			keep.pairStatus = "approved"
			blocked := human("zzz-secret-q377-saao", "Fake Scholar", "CC0", 1, 0)
			blocked.project = "saao/rp"
			blocked.pairStatus = "approved"
			literary := human("zzz-secret-q377-literary", "Fake Scholar", "CC0", 1, 0)
			literary.project = "epsd2/literary"
			literary.pairStatus = "excluded"
			etcslRow := human("zzz-secret-q377-etcsl", "etcsl note", "CC0", 1, 0)
			etcslRow.project = "etcsri/proj"
			etcslRow.pairStatus = "approved"
			return text{
				src: "oracc", id: "ZZ-Q377", project: "epsd2/royal", status: "approved", atf: "zzz-q377-atf",
				extras: []extraTag{
					{project: "saao/rp", status: "approved"},
					{project: "epsd2/literary", status: "excluded"},
					{project: "etcsri/proj", status: "approved"},
				},
				trs: []tr{blocked, literary, etcslRow, keep},
			}
		}(),
	}
	for _, tx := range texts {
		if tx.language == "" {
			tx.language = "Sumerian"
		}
		if tx.period == "" {
			tx.period = "Fake Period"
		}
		if tx.heldout == "" {
			tx.heldout = "[]"
		}
		exec(t, db, `INSERT INTO texts(id, source_id, canonical_id, designation, language, period, genre, provenience, museum_no, collection, object_type, lat, lon, has_atf, line_count, extra_json)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`,
			tx.id, tx.src, tx.id, tx.designation, tx.language, tx.period, tx.genre, tx.prov, tx.museum, "", "tablet", tx.lat, tx.lon, 1, 1,
			`{"project":"`+tx.project+`"}`)
		exec(t, db, `INSERT INTO text_tags(source_id, text_id, canonical_id, project, licence_status, licence_project, heldout_id, blocklist, etcsl_composite) VALUES (?,?,?,?,?,?,?,?,?)`,
			tx.src, tx.id, tx.id, tx.project, tx.status, tx.project, tx.heldout, tx.block, tx.etcsl)
		for _, ex := range tx.extras {
			exec(t, db, `INSERT INTO text_tags(source_id, text_id, canonical_id, project, licence_status, licence_project, heldout_id, blocklist, etcsl_composite) VALUES (?,?,?,?,?,?,?,?,?)`,
				tx.src, tx.id, tx.id, ex.project, ex.status, ex.project, "[]", ex.block, ex.etcsl)
		}
		if tx.atf != "" {
			exec(t, db, `INSERT INTO lines(text_id, source_id, seq, line_no, surface, lang, atf, atf_ascii) VALUES (?,?,?,?,?,?,?,?)`,
				tx.id, tx.src, 1, "1", "obverse", "en", tx.atf, tx.atf)
		}
		for _, row := range tx.trs {
			res, err := db.Exec(`INSERT INTO translations(text_id, canonical_id, source_id, line_ref, lang, content, author_type, author, license, can_republish, version, atf_segment, can_train, edition) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)`,
				tx.id, tx.id, tx.src, row.ref, row.lang, row.content, row.kind, row.author, row.license, row.republish, row.version, row.segment, row.train, row.edition)
			if err != nil {
				t.Fatal(err)
			}
			if row.project == "" {
				continue
			}
			tid, err := res.LastInsertId()
			if err != nil {
				t.Fatal(err)
			}
			status := row.pairStatus
			if status == "" {
				status = "approved"
			}
			exec(t, db, `INSERT INTO pair_tags(translation_id, source_id, text_id, edition_project, licence_project, licence_status, blocklist, etcsl_composite) VALUES (?,?,?,?,?,?,?,?)`,
				tid, tx.src, tx.id, row.project, row.project, status, 0, 0)
		}
	}
}

// insertSparkCases reproduces the Dec 9 reimport shapes.
// ZZ-REALQ is one approved epsd2/royal tag, etcsri English, a range line_ref,
// and a heldout_hash. The pair's licence_project is the text's, and its
// licence_status is restrictive; that status must not eat the etcsri row.
// ZZ-P396 and ZZ-X001 are human rows the previous build kept. Their pair
// licence_project is a blocked project (saao, rinap) while the text tag is not.
// ZZ-CHILD's author token has a single excluded registry child, which must
// not become the row's project. ZZ-EXTRA's catalogue project is blocked and
// its tag is not; rows with no project of their own stay on the tag.
func insertSparkCases(t testing.TB, db *sql.DB) {
	t.Helper()
	type row struct {
		content, author, license, ref string
		ed, html, lic, status, eff    string
		collide                       bool
	}
	type spec struct {
		id, tag, extra, hash, atf string
		lines                     [][2]string
		rows                      []row
		machines                  int
	}
	realLic := "CC BY-SA 3.0 (ORACC project etcsri)"
	cases := []spec{
		{
			id: "ZZ-REALQ", tag: "epsd2/royal", extra: "epsd2/royal",
			hash:  `["eval_v2_heldout.json","eval_v3_heldout.json"]`,
			atf:   "zzz-realq-atf",
			lines: [][2]string{{"A", "1"}, {"A", "2"}, {"A", "8"}},
			rows: []row{{
				content: "zzz-keep-realq", author: "ORACC project etcsri", license: realLic,
				ref: "A i [0:8] 1–8", lic: "epsd2/royal", status: "excluded", html: "etcsri", eff: realLic,
			}},
			machines: 1,
		},
		{
			id: "ZZ-P396", tag: "cams/gkab", extra: "cams/gkab", atf: "zzz-keep-p396",
			rows:     copies(5, row{content: "zzz-keep-p396", author: "Fake Scholar", license: "CC BY-SA 3.0", ref: "obverse 1", lic: "saao/rp", status: "approved"}),
			machines: 1,
		},
		{
			id: "ZZ-X001", tag: "cams/gkab", extra: "cams/gkab", atf: "zzz-keep-x001",
			rows:     copies(4, row{content: "zzz-keep-x001", author: "Fake Scholar", license: "CC0", ref: "obverse 1", lic: "rinap/x", status: "approved"}),
			machines: 1,
		},
		{
			id: "ZZ-CHILD", tag: "cams/gkab", extra: "cams/gkab", atf: "zzz-keep-child",
			rows: []row{{content: "zzz-keep-child", author: "ORACC project onlybad", license: "CC BY-SA 3.0", ref: "obverse 1"}},
		},
		{
			id: "ZZ-EXTRA", tag: "cams/gkab", extra: "saao/rp", atf: "zzz-keep-extra",
			rows:     []row{{content: "zzz-keep-extra", author: "Fake Scholar", license: "CC0", ref: "obverse 1", lic: "cams/gkab", status: "approved"}},
			machines: 1,
		},
		// No pair_tags row. The author credit is etcsri and the text tag is a
		// different approved project. The id is on affected-ids. A range
		// line_ref and heldout_hash are present. The catalogue human row is not.
		{
			id: "ZZ-NOPAIR", tag: "epsd2/royal", extra: "epsd2/royal",
			hash:  `["eval_v2_heldout.json","eval_v3_heldout.json"]`,
			atf:   "zzz-nopair-atf",
			lines: [][2]string{{"A", "1"}, {"A", "2"}, {"A", "8"}},
			rows: []row{
				{content: "zzz-keep-nopair", author: "ORACC project etcsri", license: realLic, ref: "A i [0:8] 1–8"},
				{content: "zzz-secret-nopair-cat", author: "Fake Scholar", license: "CC0", ref: "A 1"},
			},
			machines: 1,
		},
		// Same translation id on a pair row for a different text. That pair
		// must not deny this author credit.
		{
			id: "ZZ-COLLIDE", tag: "cams/gkab", extra: "cams/gkab", atf: "zzz-keep-collide",
			rows:     []row{{content: "zzz-keep-collide", author: "ORACC project etcsri", license: realLic, ref: "obverse 1", collide: true}},
			machines: 1,
		},
		{
			id: "ZZ-BADREG", tag: "cams/gkab", extra: "cams/gkab", atf: "zzz-badreg-atf",
			rows: []row{{content: "zzz-secret-badreg", author: "ORACC project badreg", license: "CC BY-SA 3.0", ref: "obverse 1"}},
		},
	}
	for _, s := range cases {
		if s.lines == nil {
			s.lines = [][2]string{{"obverse", "1"}}
		}
		exec(t, db, `INSERT INTO texts(id, source_id, canonical_id, designation, language, period, genre, provenience, museum_no, collection, object_type, lat, lon, has_atf, line_count, extra_json)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`,
			s.id, "oracc", s.id, s.id, "Sumerian", "Fake Period", "Fake Genre", "Fake Place", "", "", "tablet", 0, 0, 1, len(s.lines),
			`{"project":"`+s.extra+`"}`)
		exec(t, db, `INSERT INTO text_tags(source_id, text_id, canonical_id, project, licence_status, licence_project, heldout_id, heldout_hash, blocklist, etcsl_composite)
VALUES (?,?,?,?,?,?,?,?,?,?)`,
			"oracc", s.id, s.id, s.tag, "approved", s.tag, "[]", s.hash, 0, 0)
		for i, ln := range s.lines {
			exec(t, db, `INSERT INTO lines(text_id, source_id, seq, line_no, surface, lang, atf, atf_ascii) VALUES (?,?,?,?,?,?,?,?)`,
				s.id, "oracc", i+1, ln[1], ln[0], "sux", s.atf, s.atf)
		}
		for _, r := range s.rows {
			res, err := db.Exec(`INSERT INTO translations(text_id, canonical_id, source_id, line_ref, lang, content, author_type, author, license, can_republish, version) VALUES (?,?,?,?,?,?,?,?,?,?,?)`,
				s.id, s.id, "oracc", r.ref, "en", r.content, "human", r.author, r.license, 1, "oracc")
			if err != nil {
				t.Fatal(err)
			}
			tid, err := res.LastInsertId()
			if err != nil {
				t.Fatal(err)
			}
			if r.collide {
				exec(t, db, `INSERT INTO pair_tags(translation_id, source_id, text_id, edition_project, html_project, licence_project, licence_status, effective_licence, blocklist, etcsl_composite) VALUES (?,?,?,?,?,?,?,?,?,?)`,
					tid, "oracc", "ZZ-NOT-THIS", "", "", "etcsri", "excluded", "", 0, 0)
			}
			if r.ed == "" && r.html == "" && r.lic == "" && r.status == "" {
				continue
			}
			exec(t, db, `INSERT INTO pair_tags(translation_id, source_id, text_id, edition_project, html_project, licence_project, licence_status, effective_licence, blocklist, etcsl_composite) VALUES (?,?,?,?,?,?,?,?,?,?)`,
				tid, "oracc", s.id, r.ed, r.html, r.lic, r.status, r.eff, 0, 0)
		}
		for i := 0; i < s.machines; i++ {
			exec(t, db, `INSERT INTO translations(text_id, canonical_id, source_id, line_ref, lang, content, author_type, author, license, can_republish, version) VALUES (?,?,?,?,?,?,?,?,?,?,?)`,
				s.id, s.id, "oracc", "A 1", "en", "zzz-machine-"+s.id, "model", "montycrypto/atf-to-english", "MIT", 1, ModelVersion)
		}
	}
}

func copies[T any](n int, r T) []T {
	out := make([]T, n)
	for i := range out {
		out[i] = r
	}
	return out
}
