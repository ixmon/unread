package importer

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ixmon/unread/mcp/internal/fixture"
	"github.com/ixmon/unread/mcp/internal/policy"
	"github.com/ixmon/unread/mcp/internal/sqlutil"
)

func TestQueriesDoNotReadForbiddenColumns(t *testing.T) {
	plain := englishCopy{EditionExpr: "''"}
	withEd := englishCopy{EditionExpr: "ifnull(tr.edition,'')", Pair: pairSQL{enabled: true, status: true, blocklist: true, etcsl: true, effective: true}}
	for _, q := range []string{lineInsertSQL(), humanInsertSQL(withEd), humanInsertSQL(plain), machineInsertSQL(plain)} {
		if strings.Contains(q, "atf_segment") || strings.Contains(q, "can_train") {
			t.Fatalf("query reads a forbidden column:\n%s", q)
		}
		if strings.Contains(q, "translations_detached") || strings.Contains(q, "lines_history") {
			t.Fatalf("query reads a table that must not be served:\n%s", q)
		}
	}
	if !strings.Contains(lineInsertSQL(), "atf_allowed = 1") || !strings.Contains(lineInsertSQL(), "source_id <> 'ebl'") {
		t.Fatal("line copy must require atf_allowed and exclude eBL")
	}
	if !strings.Contains(humanInsertSQL(plain), "hayden_pairs") || !strings.Contains(humanInsertSQL(plain), "can_republish") {
		t.Fatal("human copy must apply source and can_republish gates")
	}
	if !strings.Contains(humanInsertSQL(plain), "ed.human_ok = 1") || !strings.Contains(humanInsertSQL(plain), "ed.project") {
		t.Fatal("human copy must follow each edition's project, not only the catalogue tablet")
	}
	if !strings.Contains(machineInsertSQL(plain), "unread_hide_machine") || !strings.Contains(machineInsertSQL(plain), "ed.machine_ok = 1") {
		t.Fatal("machine copy must use HideMachine and the edition flag")
	}
}

func TestImportLicenseRules(t *testing.T) {
	c := fixture.Build(t)
	before, err := os.ReadFile(c.Snapshot)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(before)
	out := filepath.Join(t.TempDir(), "unread.sqlite")
	cfg := Config{
		Snapshot: c.Snapshot, Atlas: c.Atlas, ArticlesDir: c.Articles, GodLinks: c.GodLinks,
		NameZips: []string{c.NamesZip}, Gate: c.Gate, ValSite: c.ValSite, ValMix: c.ValMix,
		BlockedTablets: c.Blocked, EtcslIDs: c.EtcslIDs, AffectedIDs: c.Affected,
		AuthorBlock: c.AuthorBlock, BlocklistSQL: c.BlocklistSQL, Out: out,
	}
	if err := Run(context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
	after, err := os.ReadFile(c.Snapshot)
	if err != nil {
		t.Fatal(err)
	}
	if sha256.Sum256(after) != sum {
		t.Fatal("importer modified the source snapshot")
	}
	raw, err := os.ReadFile(out)
	if err != nil {
		t.Fatal(err)
	}
	text := string(raw)
	for _, secret := range c.Secrets {
		if strings.Contains(text, secret) {
			t.Errorf("unread.sqlite contains excluded text %q", secret)
		}
	}
	for _, keep := range c.Visible {
		if !strings.Contains(text, keep) {
			t.Errorf("unread.sqlite missing allowed text %q", keep)
		}
	}
	if !strings.Contains(text, policy.MachineLabel) {
		t.Fatal("machine label missing")
	}

	db, err := sql.Open("sqlite", out)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	// The server opens read-only. This handle is the check connection.

	assertCount(t, db, 0, `SELECT COUNT(*) FROM tablet WHERE id IN ('ZZ-FINAL-1','ZZ-TAGFINAL-1')`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM line l JOIN tablet t ON t.rid=l.rid WHERE t.src='ebl' OR t.is_ebl=1`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.src='ebl' OR t.is_ebl=1 OR t.eval_only=1 OR t.etcsl_composite=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-EBL-1' AND is_ebl=1 AND eval_only=1 AND restricted=1 AND atf_allowed=0 AND text_withheld='ebl'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-EBL-1' AND designation LIKE '%zzz-ebl-designation-public%'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-GATE-1' AND held_out=1 AND atf_allowed=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-VALSITE-1' AND held_out=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-VALMIX-1' AND held_out=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-TAGHOLD-1' AND held_out=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-KEEP-1' AND held_out=0 AND eval_only=0 AND human_ok=1 AND machine_ok=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-KEEP-1' AND e.kind='machine' AND e.label=?`, policy.MachineLabel)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid JOIN line l ON l.lid=e.lid WHERE t.id='ZZ-KEEP-1' AND e.kind='human' AND e.content='zzz-keep-human-english'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-KEEP-1' AND e.content='zzz-keep-unaligned' AND e.lid IS NULL`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-BLOCK-1' AND blocklist=1 AND atf_allowed=1 AND human_ok=0 AND machine_ok=1 AND eval_only=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-NC-1' AND eval_only=1 AND restricted=1 AND atf_allowed=0 AND text_withheld='restricted'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-REVIEW-1' AND eval_only=1 AND text_withheld='restricted'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-UNVER-1' AND eval_only=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-COPY-1' AND eval_only=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-EXCL-1' AND eval_only=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-RES-1' AND eval_only=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-NCSRC-1' AND eval_only=1 AND text_withheld='restricted'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-ETCSL-COMP' AND etcsl_composite=1 AND atf_allowed=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-ETCSL-LIST' AND etcsl_composite=1 AND atf_allowed=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-CLOSED-1' AND text_withheld='atf_closed' AND atf_allowed=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-DISP-1' AND eval_only=0 AND human_ok=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-TRAIN-1' AND eval_only=0 AND human_ok=1`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english WHERE lower(author) LIKE '%wasserman%' OR lower(author) LIKE '%akklove%' OR lower(coalesce(content,'')) LIKE '%etcsl%'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-sealed-clerk'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-etcsri'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-Q377' AND project='epsd2/royal' AND eval_only=0 AND atf_allowed=1 AND blocklist=0 AND etcsl_composite=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM line l JOIN tablet t ON t.rid=l.rid WHERE t.id='ZZ-Q377' AND l.atf LIKE '%zzz-q377-atf%'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-etcsri-q377' AND project='etcsri/proj' AND author='ORACC project etcsri' AND license='CC BY-SA 3.0'`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-Q377' AND coalesce(e.project,'')='epsd2/royal'`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english WHERE content IN ('zzz-secret-q377-literary','zzz-secret-q377-saao','zzz-secret-q377-etcsl')`)
	// One approved royal tag. etcsri English is kept under its own project.
	// heldout_hash and a range line_ref do not drop it. A restrictive pair
	// status recorded against epsd2/royal does not deny the etcsri row.
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-REALQ' AND project='epsd2/royal' AND human_ok=1 AND machine_ok=1 AND eval_only=0 AND held_out=0`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM heldout_ids WHERE tablet_id='ZZ-REALQ'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-realq' AND project='etcsri' AND author='ORACC project etcsri' AND license='CC BY-SA 3.0 (ORACC project etcsri)' AND lid IS NULL`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-REALQ' AND e.kind='human' AND coalesce(e.project,'')='epsd2/royal'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-REALQ' AND e.kind='machine'`)
	// Pair licence_project pointed at saao/rinap. The text tag is approved, so
	// these rows stay. They are the P396370 (5) and X001001 (4) regression.
	assertCount(t, db, 5, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-P396' AND e.kind='human' AND e.project='cams/gkab'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-P396' AND e.kind='machine'`)
	assertCount(t, db, 4, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-X001' AND e.kind='human' AND e.project='cams/gkab'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-X001' AND e.kind='machine'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-child' AND project='onlybad'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-EXTRA' AND e.kind='human' AND e.project='cams/gkab'`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id IN ('ZZ-P396','ZZ-X001','ZZ-EXTRA','ZZ-CHILD') AND e.kind='human' AND (e.project LIKE 'saao/%' OR e.project LIKE 'rinap/%' OR e.project LIKE 'onlybad/%')`)
	// No pair row. Author credit etcsri, text tag epsd2/royal, affected-ids.
	// heldout_hash and a range line_ref do not drop it. It is not stored as royal.
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-NOPAIR' AND project='epsd2/royal' AND blocklist=1 AND human_ok=0 AND machine_ok=1 AND atf_allowed=1 AND held_out=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM edition WHERE id='ZZ-NOPAIR' AND project='etcsri' AND human_ok=1 AND author_only=1`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM edition WHERE id='ZZ-NOPAIR' AND project='epsd2/royal' AND catalogue=1 AND human_ok=0`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-nopair' AND project='etcsri' AND author='ORACC project etcsri' AND license='CC BY-SA 3.0 (ORACC project etcsri)' AND lid IS NULL`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-NOPAIR' AND e.kind='human' AND coalesce(e.project,'')='epsd2/royal'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-NOPAIR' AND e.kind='machine'`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english WHERE content='zzz-secret-nopair-cat'`)
	// A pair row for a different text, same translation id, must not deny etcsri.
	assertCount(t, db, 1, `SELECT COUNT(*) FROM english WHERE content='zzz-keep-collide' AND project='etcsri' AND author='ORACC project etcsri'`)
	// An excluded registry project is not kept, and is not filed under the catalogue.
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english WHERE content='zzz-secret-badreg'`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM english e JOIN tablet t ON t.rid=e.rid WHERE t.id='ZZ-BADREG' AND e.kind='human'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM tablet WHERE id='ZZ-BADREG' AND atf_allowed=1 AND human_ok=1`)
	assertCount(t, db, 6, `SELECT COUNT(DISTINCT t.rid) FROM tablet t JOIN english e ON e.rid=t.rid WHERE trim(coalesce(e.project,'')) <> '' AND e.project <> coalesce(t.project,'')`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM meta WHERE key='n_tablets_gained_english' AND value='6'`)
	assertCount(t, db, 0, `SELECT COUNT(*) FROM heldout_ids WHERE tablet_id='zzz-secret-gate-pair' OR tablet_id='zzz-secret-prov-id' OR tablet_id='ZZ-NOT-FROM-THIS-KEY'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM heldout_ids WHERE tablet_id='ZZ-FINAL-1' AND set_name='test_site_final'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM name WHERE headword='zzfakedeity' AND pos='DN'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM god_link WHERE mesopotamian='zzfakedeity' AND other_name='zzfake-greek'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM article WHERE slug='zzfake' AND body_text LIKE '%zzz-fake-article-body%'`)
	assertCount(t, db, 1, `SELECT COUNT(*) FROM article_tablet WHERE slug='zzfake' AND tablet_id='ZZ-KEEP-1'`)
	var got string
	if err := db.QueryRow(`SELECT value FROM meta WHERE key='policy_version'`).Scan(&got); err != nil || got != policy.PolicyVersion {
		t.Fatalf("policy meta %q %v", got, err)
	}
	var label string
	if err := db.QueryRow(`SELECT value FROM meta WHERE key='machine_label'`).Scan(&label); err != nil || label != policy.MachineLabel {
		t.Fatalf("label meta %q", label)
	}

	ro, err := sqlutil.OpenRO(out)
	if err != nil {
		t.Fatal(err)
	}
	defer ro.Close()
	if _, err := ro.Exec(`INSERT INTO meta(key, value) VALUES ('nope', 'nope')`); err == nil {
		t.Fatal("read-only open accepted a write")
	}
}

func TestRefuseContentFile(t *testing.T) {
	c := fixture.Build(t)
	out := filepath.Join(t.TempDir(), "unread.sqlite")
	cfg := Config{
		Snapshot: c.Snapshot, Gate: c.Gate, ValSite: c.ValSite, ValMix: c.ValMix,
		BlockedTablets: c.ContentFile, Out: out,
	}
	err := Run(context.Background(), cfg)
	if err == nil {
		t.Fatal("import accepted test_site_final.json")
	}
	if _, statErr := os.Stat(out); !os.IsNotExist(statErr) {
		t.Fatal("output should not exist after refusal")
	}
}

func assertCount(t *testing.T, db *sql.DB, want int, q string, args ...any) {
	t.Helper()
	var n int
	if err := db.QueryRow(q, args...).Scan(&n); err != nil {
		t.Fatalf("%s: %v", q, err)
	}
	if n != want {
		t.Fatalf("%s: got %d want %d", q, n, want)
	}
}
