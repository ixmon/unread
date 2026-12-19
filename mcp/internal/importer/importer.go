// Package importer builds unread.sqlite from a corpus snapshot and the side files
// named in the data spec. Excluded text is filtered in SQL before it is copied,
// using the decisions in package policy.
package importer

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/ixmon/unread/mcp/internal/heldout"
	"github.com/ixmon/unread/mcp/internal/policy"
	"github.com/ixmon/unread/mcp/internal/schema"
	"github.com/ixmon/unread/mcp/internal/sqlutil"
)

// Config is an importer run. Empty optional paths are skipped. A set path
// that does not exist is an error. The snapshot is opened read-only.
type Config struct {
	Snapshot       string
	Atlas          string
	ArticlesDir    string
	GodLinks       string
	NameZips       []string
	Gate           string
	ValSite        string
	ValMix         string
	BlockedTablets string
	EtcslIDs       string
	AffectedIDs    string
	AuthorBlock    string
	BlocklistSQL   string
	Out            string
}

// Run writes cfg.Out atomically (via a sibling .building file).
func Run(ctx context.Context, cfg Config) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	if cfg.Snapshot == "" || cfg.Out == "" {
		return errors.New("snapshot and output path are required")
	}
	for _, p := range []string{cfg.Snapshot, cfg.Gate, cfg.ValSite, cfg.ValMix, cfg.BlockedTablets} {
		if p == "" {
			return errors.New("snapshot, gate, val_site, val_mix, and blocked-tablets paths are required")
		}
	}
	if err := heldout.RefuseContentPath(cfg.BlockedTablets); err != nil {
		return err
	}
	for _, p := range cfg.NameZips {
		if err := heldout.RefuseContentPath(p); err != nil {
			return err
		}
	}
	if err := requireFiles(cfg); err != nil {
		return err
	}
	if cfg.BlocklistSQL != "" {
		if err := checkBlocklistFile(cfg.BlocklistSQL); err != nil {
			return err
		}
	}

	building := cfg.Out + ".building"
	_ = os.Remove(building)
	db, err := sqlutil.OpenRW(building)
	if err != nil {
		return err
	}
	defer db.Close()
	fail := func(err error) error {
		db.Close()
		_ = os.Remove(building)
		return err
	}

	if _, err := db.Exec(schema.DDL); err != nil {
		return fail(fmt.Errorf("schema: %w", err))
	}

	rules := policy.DefaultAuthorRules()
	if cfg.AuthorBlock != "" {
		extra, err := heldout.LoadAuthorRules(cfg.AuthorBlock)
		if err != nil {
			return fail(err)
		}
		rules = policy.MergeAuthorRules(extra)
	}
	for _, r := range rules {
		if _, err := db.Exec(`INSERT INTO author_rule(mode, pattern) VALUES (?, ?)`, r.Mode, r.Pattern); err != nil {
			return fail(err)
		}
	}

	sets, err := loadHeldout(cfg)
	if err != nil {
		return fail(err)
	}
	for name, ids := range sets {
		for id := range ids {
			if _, err := db.Exec(`INSERT OR IGNORE INTO heldout_ids(tablet_id, set_name) VALUES (?, ?)`, id, name); err != nil {
				return fail(err)
			}
		}
	}
	etcsl, err := loadOptionalIDs(cfg.EtcslIDs)
	if err != nil {
		return fail(err)
	}
	affected, err := loadOptionalIDs(cfg.AffectedIDs)
	if err != nil {
		return fail(err)
	}

	src, err := sqlutil.OpenRO(cfg.Snapshot)
	if err != nil {
		return fail(err)
	}
	editionExpr, err := editionExpr(src)
	if err != nil {
		src.Close()
		return fail(err)
	}
	if err := importCorpus(ctx, db, src, sets, etcsl, affected); err != nil {
		src.Close()
		return fail(err)
	}
	src.Close()

	if err := attachCopy(ctx, db, cfg.Snapshot, editionExpr); err != nil {
		return fail(err)
	}
	if err := finishText(ctx, db); err != nil {
		return fail(err)
	}
	if err := importSide(ctx, db, cfg); err != nil {
		return fail(err)
	}
	if err := verify(db, rules); err != nil {
		return fail(err)
	}
	if err := writeMeta(db, cfg, rules); err != nil {
		return fail(err)
	}
	if _, err := db.Exec(`PRAGMA synchronous = FULL`); err != nil {
		return fail(err)
	}
	if _, err := db.Exec(`PRAGMA journal_mode = DELETE`); err != nil {
		return fail(err)
	}
	if err := db.Close(); err != nil {
		_ = os.Remove(building)
		return err
	}
	if err := os.Rename(building, cfg.Out); err != nil {
		return err
	}
	log.Printf("wrote %s", cfg.Out)
	return nil
}

func requireFiles(cfg Config) error {
	paths := []string{cfg.Snapshot, cfg.Gate, cfg.ValSite, cfg.ValMix, cfg.BlockedTablets}
	paths = append(paths, cfg.NameZips...)
	for _, p := range []string{cfg.Atlas, cfg.ArticlesDir, cfg.GodLinks, cfg.EtcslIDs, cfg.AffectedIDs, cfg.AuthorBlock, cfg.BlocklistSQL} {
		if p != "" {
			paths = append(paths, p)
		}
	}
	for _, p := range paths {
		if p == "" {
			continue
		}
		if _, err := os.Stat(p); err != nil {
			return fmt.Errorf("input %s: %w", p, err)
		}
	}
	return nil
}

func checkBlocklistFile(path string) error {
	b, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	s := string(b)
	for _, needle := range []string{"saao/%", "rinap/%", "etcsl", "Tadmor, Hayim & Yamada", "Novotny, Jamie & Jeffers", "Weiersh"} {
		if !strings.Contains(s, needle) {
			return fmt.Errorf("blocklist.sql %s is missing %q; refusing to build because the compiled predicate would not match this file", path, needle)
		}
	}
	return nil
}

func loadHeldout(cfg Config) (map[string]map[string]struct{}, error) {
	gate, err := heldout.LoadGateTablets(cfg.Gate)
	if err != nil {
		return nil, err
	}
	valSite, err := heldout.LoadPairTablets(cfg.ValSite)
	if err != nil {
		return nil, err
	}
	valMix, err := heldout.LoadPairTablets(cfg.ValMix)
	if err != nil {
		return nil, err
	}
	final, err := heldout.LoadTestSiteFinal(cfg.BlockedTablets)
	if err != nil {
		return nil, err
	}
	return map[string]map[string]struct{}{
		policy.SetGate:          idSet(gate),
		policy.SetValSite:       idSet(valSite),
		policy.SetValMix:        idSet(valMix),
		policy.SetTestSiteFinal: idSet(final),
	}, nil
}

func idSet(ids []string) map[string]struct{} {
	m := make(map[string]struct{}, len(ids))
	for _, id := range ids {
		m[id] = struct{}{}
	}
	return m
}

func loadOptionalIDs(path string) (map[string]struct{}, error) {
	if path == "" {
		return map[string]struct{}{}, nil
	}
	ids, err := heldout.LoadIDFile(path)
	if err != nil {
		return nil, err
	}
	return idSet(ids), nil
}

func editionExpr(src *sql.DB) (string, error) {
	ok, err := hasColumn(src, "translations", "edition")
	if err != nil {
		return "", err
	}
	if ok {
		return "ifnull(tr.edition,'')", nil
	}
	return "''", nil
}

func hasColumn(db *sql.DB, table, col string) (bool, error) {
	rows, err := db.Query(`PRAGMA table_info(` + table + `)`)
	if err != nil {
		return false, err
	}
	defer rows.Close()
	for rows.Next() {
		var cid int
		var name, ctype string
		var notnull, pk int
		var dflt sql.NullString
		if err := rows.Scan(&cid, &name, &ctype, &notnull, &dflt, &pk); err != nil {
			return false, err
		}
		if strings.EqualFold(name, col) {
			return true, nil
		}
	}
	return false, rows.Err()
}

type tagRow struct {
	project, licenceProject, licenceStatus, heldout string
	blocklist, etcsl                                int
	authorOnly                                      bool
}

func importCorpus(ctx context.Context, dst, src *sql.DB, sets map[string]map[string]struct{}, etcsl, affected map[string]struct{}) error {
	if err := copySources(dst, src); err != nil {
		return err
	}
	regs, err := loadRegistry(src)
	if err != nil {
		return err
	}
	if err := copyRegistry(dst, regs); err != nil {
		return err
	}
	tags, err := loadTags(src)
	if err != nil {
		return err
	}
	var pairs map[string][]tagRow
	if feat, err := pairFeatures(src, "main"); err != nil {
		return err
	} else if feat.enabled {
		pairs, err = loadPairEditions(src)
		if err != nil {
			return err
		}
	}
	authors, err := loadAuthorProjects(src)
	if err != nil {
		return err
	}
	sources, err := loadSources(src)
	if err != nil {
		return err
	}

	rows, err := src.Query(`
SELECT source_id, id, canonical_id, designation, language, period, genre, provenience,
       museum_no, collection, object_type, lat, lon, line_count, extra_json
FROM texts`)
	if err != nil {
		return fmt.Errorf("scan texts: %w", err)
	}
	defer rows.Close()

	tx, err := dst.Begin()
	if err != nil {
		return err
	}
	stmt, err := tx.Prepare(`
INSERT INTO tablet(
  src, id, canonical_id, designation, language, period, genre, provenience, museum_no, collection,
  object_type, lat, lon, project, licence_status, blocklist, etcsl_composite, eval_only, restricted,
  atf_allowed, human_ok, machine_ok, is_ebl, held_out, heldout_sets, text_withheld, n_lines
) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`)
	if err != nil {
		tx.Rollback()
		return err
	}
	defer stmt.Close()
	holdStmt, err := tx.Prepare(`INSERT OR IGNORE INTO heldout_ids(tablet_id, set_name) VALUES (?, ?)`)
	if err != nil {
		tx.Rollback()
		return err
	}
	defer holdStmt.Close()
	edStmt, err := tx.Prepare(`
INSERT INTO edition(
  src, id, project, catalogue, human_ok, machine_ok, blocklist, eval_only, etcsl, licence_status, author_only
) VALUES (?,?,?,?,?,?,?,?,?,?,?)`)
	if err != nil {
		tx.Rollback()
		return err
	}
	defer edStmt.Close()

	n := 0
	for rows.Next() {
		if err := ctx.Err(); err != nil {
			tx.Rollback()
			return err
		}
		var (
			srcID, id                                         string
			canon, designation, language, period, genre, prov sql.NullString
			museum, collection, objectType, extra             sql.NullString
			lat, lon                                          sql.NullFloat64
			lineCount                                         sql.NullInt64
		)
		if err := rows.Scan(&srcID, &id, &canon, &designation, &language, &period, &genre, &prov,
			&museum, &collection, &objectType, &lat, &lon, &lineCount, &extra); err != nil {
			tx.Rollback()
			return err
		}
		key := srcID + "\x00" + id
		canonS := canon.String
		plans, setNames, exclude, err := planEditions(
			srcID, id, canonS, extra.String, tags[key], pairs[key], authors[key],
			sources[srcID], regs[srcID], sets, etcsl, affected,
		)
		if err != nil {
			tx.Rollback()
			return err
		}
		for _, name := range setNames {
			if id != "" {
				if _, err := holdStmt.Exec(id, name); err != nil {
					tx.Rollback()
					return err
				}
			}
			if canonS != "" && canonS != id {
				if _, err := holdStmt.Exec(canonS, name); err != nil {
					tx.Rollback()
					return err
				}
			}
		}
		if exclude {
			continue
		}
		var cat *editionPlan
		for i := range plans {
			if plans[i].catalogue {
				cat = &plans[i]
				break
			}
		}
		if cat == nil || cat.dec.Exclude {
			continue
		}
		dec := cat.dec
		if _, err := stmt.Exec(
			srcID, id, canon, designation, language, period, genre, prov,
			museum, collection, objectType, lat, lon, cat.project, cat.tag.licenceStatus,
			boolInt(dec.Blocklist), boolInt(dec.Etcsl), boolInt(dec.EvalOnly), boolInt(dec.Restricted),
			boolInt(dec.AllowATF), boolInt(dec.AllowHuman), boolInt(dec.AllowMachine), boolInt(dec.IsEBL),
			boolInt(dec.HeldOut), dec.HeldoutSets, dec.TextWithheld, lineCount,
		); err != nil {
			tx.Rollback()
			return fmt.Errorf("insert tablet %s/%s: %w", srcID, id, err)
		}
		for _, pl := range plans {
			if pl.dec.Exclude {
				continue
			}
			if _, err := edStmt.Exec(
				srcID, id, pl.project, boolInt(pl.catalogue),
				boolInt(pl.dec.AllowHuman), boolInt(pl.dec.AllowMachine),
				boolInt(pl.dec.Blocklist), boolInt(pl.dec.EvalOnly), boolInt(pl.dec.Etcsl),
				pl.tag.licenceStatus, boolInt(pl.tag.authorOnly),
			); err != nil {
				tx.Rollback()
				return fmt.Errorf("insert edition %s/%s/%s: %w", srcID, id, pl.project, err)
			}
		}
		n++
		if n%100000 == 0 {
			log.Printf("tablets %d", n)
		}
	}
	if err := rows.Err(); err != nil {
		tx.Rollback()
		return err
	}
	if err := tx.Commit(); err != nil {
		return err
	}
	log.Printf("tablets kept %d", n)
	return nil
}

func inSet(m map[string]struct{}, id string) bool {
	if id == "" || m == nil {
		return false
	}
	_, ok := m[id]
	return ok
}

func firstNonEmpty(ss ...string) string {
	for _, s := range ss {
		if strings.TrimSpace(s) != "" {
			return strings.TrimSpace(s)
		}
	}
	return ""
}

func projectFromExtra(s string) string {
	if strings.TrimSpace(s) == "" {
		return ""
	}
	var m map[string]any
	if json.Unmarshal([]byte(s), &m) != nil {
		return ""
	}
	p, _ := m["project"].(string)
	return p
}

func parseStringList(s string) ([]string, error) {
	s = strings.TrimSpace(s)
	if s == "" || s == "[]" {
		return nil, nil
	}
	var out []string
	if err := json.Unmarshal([]byte(s), &out); err != nil {
		return nil, err
	}
	return out, nil
}

type srcInfo struct {
	license string
	atf, tr int
}

func loadSources(src *sql.DB) (map[string]srcInfo, error) {
	rows, err := src.Query(`SELECT id, license, can_republish_atf, can_republish_translation FROM sources`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]srcInfo{}
	for rows.Next() {
		var id string
		var license sql.NullString
		var atf, tr sql.NullInt64
		if err := rows.Scan(&id, &license, &atf, &tr); err != nil {
			return nil, err
		}
		out[id] = srcInfo{license: license.String, atf: int(atf.Int64), tr: int(tr.Int64)}
	}
	return out, rows.Err()
}

func copySources(dst, src *sql.DB) error {
	rows, err := src.Query(`SELECT id, name, url, license, citation, can_republish_atf, can_republish_translation FROM sources`)
	if err != nil {
		return fmt.Errorf("sources: %w", err)
	}
	defer rows.Close()
	for rows.Next() {
		var id string
		var name, url, license, citation sql.NullString
		var atf, tr sql.NullInt64
		if err := rows.Scan(&id, &name, &url, &license, &citation, &atf, &tr); err != nil {
			return err
		}
		if _, err := dst.Exec(`INSERT INTO source(id, name, url, license, citation, can_republish_atf, can_republish_translation) VALUES (?,?,?,?,?,?,?)`,
			id, name, url, license, citation, atf, tr); err != nil {
			return err
		}
	}
	return rows.Err()
}

func loadRegistry(src *sql.DB) (map[string][]policy.Registry, error) {
	rows, err := src.Query(`SELECT project, source_id, status, can_republish, flags FROM licence_registry`)
	if err != nil {
		return nil, fmt.Errorf("licence_registry: %w", err)
	}
	defer rows.Close()
	out := map[string][]policy.Registry{}
	for rows.Next() {
		var r policy.Registry
		var can sql.NullInt64
		if err := rows.Scan(&r.Project, &r.SourceID, &r.Status, &can, &r.Flags); err != nil {
			return nil, err
		}
		if can.Valid {
			r.CanRepublish = int(can.Int64)
		} else {
			r.CanRepublish = -1
		}
		out[r.SourceID] = append(out[r.SourceID], r)
	}
	return out, rows.Err()
}

func copyRegistry(dst *sql.DB, regs map[string][]policy.Registry) error {
	for _, list := range regs {
		for _, r := range list {
			if _, err := dst.Exec(`INSERT OR REPLACE INTO licence_registry(project, source_id, status, can_republish, flags) VALUES (?,?,?,?,?)`,
				r.Project, r.SourceID, r.Status, r.CanRepublish, r.Flags); err != nil {
				return err
			}
		}
	}
	return nil
}

func maxInt(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func stricterStatus(a, b string) string {
	if statusRank(b) > statusRank(a) {
		return b
	}
	return a
}

func statusRank(s string) int {
	switch strings.ToLower(strings.TrimSpace(s)) {
	case "excluded", "copyright-only", "copyright only":
		return 5
	case "reserved", "unverified":
		return 4
	case "review", "under review", "under-review":
		return 3
	case "train_approval_needed":
		return 2
	case "display-only":
		return 1
	default:
		return 0
	}
}

func mergeHeldoutJSON(a, b string) string {
	seen := map[string]struct{}{}
	var out []string
	as, _ := parseStringList(a)
	bs, _ := parseStringList(b)
	for _, s := range append(as, bs...) {
		if _, ok := seen[s]; ok {
			continue
		}
		seen[s] = struct{}{}
		out = append(out, s)
	}
	if len(out) == 0 {
		return "[]"
	}
	buf, _ := json.Marshal(out)
	return string(buf)
}

func attachCopy(ctx context.Context, dst *sql.DB, snapshot, editionExpr string) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	uri, err := sqlutil.FileURI(snapshot, url.Values{"mode": {"ro"}})
	if err != nil {
		return err
	}
	if _, err := dst.Exec(`ATTACH DATABASE ` + sqlQuote(uri) + ` AS src`); err != nil {
		return fmt.Errorf("attach snapshot read-only: %w", err)
	}
	defer dst.Exec(`DETACH DATABASE src`)

	log.Printf("copying allowed ATF lines")
	if _, err := dst.Exec(lineInsertSQL()); err != nil {
		return fmt.Errorf("copy lines: %w", err)
	}
	feat, err := pairFeatures(dst, "src")
	if err != nil {
		return err
	}
	copy := englishCopy{EditionExpr: editionExpr, Pair: feat}
	log.Printf("copying allowed human English")
	if _, err := dst.Exec(humanInsertSQL(copy)); err != nil {
		return fmt.Errorf("copy human English: %w", err)
	}
	log.Printf("copying d871547 machine English")
	if _, err := dst.Exec(machineInsertSQL(copy), machineLabelArg()); err != nil {
		return fmt.Errorf("copy machine English: %w", err)
	}
	return nil
}

func sqlQuote(s string) string {
	return "'" + strings.ReplaceAll(s, "'", "''") + "'"
}

func finishText(ctx context.Context, db *sql.DB) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	if _, err := db.Exec(schema.Indexes); err != nil {
		return fmt.Errorf("indexes: %w", err)
	}
	log.Printf("aligning English to ATF lines")
	if _, err := db.Exec(`
UPDATE english SET lid = (
  SELECT l.lid FROM line AS l
  WHERE l.rid = english.rid
    AND trim(coalesce(l.surface, '') || ' ' || coalesce(l.line_no, '')) = trim(coalesce(english.line_ref, ''))
  LIMIT 1
)
WHERE line_ref IS NOT NULL AND trim(line_ref) <> ''`); err != nil {
		return fmt.Errorf("align lines: %w", err)
	}
	log.Printf("building full-text indexes")
	if _, err := db.Exec(`
INSERT INTO fts_meta(rowid, ids, place, period, genre, coll)
SELECT rid,
  trim(coalesce(id,'') || ' ' || coalesce(canonical_id,'') || ' ' || coalesce(designation,'') || ' ' || coalesce(museum_no,'')),
  coalesce(provenience,''), coalesce(period,''), coalesce(genre,''), coalesce(collection,'')
FROM tablet`); err != nil {
		return fmt.Errorf("fts_meta: %w", err)
	}
	if _, err := db.Exec(`INSERT INTO fts_atf(rowid, atf) SELECT lid, coalesce(atf_ascii, atf, '') FROM line`); err != nil {
		return fmt.Errorf("fts_atf: %w", err)
	}
	if _, err := db.Exec(`INSERT INTO fts_en(rowid, en) SELECT eid, coalesce(content,'') FROM english`); err != nil {
		return fmt.Errorf("fts_en: %w", err)
	}
	return nil
}

func verify(db *sql.DB, rules []policy.AuthorRule) error {
	var n int
	if err := db.QueryRow(`
SELECT COUNT(*) FROM line AS l
JOIN tablet AS t ON t.rid = l.rid
WHERE t.atf_allowed = 0 OR t.is_ebl = 1 OR t.etcsl_composite = 1 OR t.eval_only = 1 OR t.src = 'ebl'`).Scan(&n); err != nil {
		return err
	}
	if n != 0 {
		return fmt.Errorf("verifier: %d ATF lines on withheld tablets", n)
	}
	if err := db.QueryRow(`
SELECT COUNT(*) FROM tablet AS t
WHERE EXISTS (
  SELECT 1 FROM heldout_ids AS h
  WHERE h.set_name = 'test_site_final' AND (h.tablet_id = t.id OR h.tablet_id = t.canonical_id)
)`).Scan(&n); err != nil {
		return err
	}
	if n != 0 {
		return fmt.Errorf("verifier: %d test_site_final tablets were imported", n)
	}

	rows, err := db.Query(`
SELECT e.kind, e.author, e.license, e.model_version, e.label, e.project,
       t.src, t.project, t.human_ok, t.machine_ok, t.is_ebl, t.etcsl_composite, t.eval_only,
       ed.human_ok, ed.machine_ok, ed.eval_only, ed.catalogue
FROM english AS e
JOIN tablet AS t ON t.rid = e.rid
LEFT JOIN edition AS ed ON ed.src = t.src AND ed.id = t.id AND ed.project = coalesce(e.project, '')`)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var kind, author, license, version, label, srcID, tabletProject string
		var rowProject sql.NullString
		var humanOK, machineOK, isEBL, etcsl, evalOnly int
		var edHuman, edMachine, edEval, edCat sql.NullInt64
		if err := rows.Scan(&kind, &author, &license, &version, &label, &rowProject, &srcID, &tabletProject, &humanOK, &machineOK, &isEBL, &etcsl, &evalOnly, &edHuman, &edMachine, &edEval, &edCat); err != nil {
			return err
		}
		if isEBL == 1 || etcsl == 1 || srcID == "ebl" {
			return fmt.Errorf("verifier: English on withheld tablet %s", srcID)
		}
		if !edHuman.Valid {
			return fmt.Errorf("verifier: English row has no edition (src %s)", srcID)
		}
		project := rowProject.String
		if project == "" {
			project = tabletProject
		}
		onCatalogue := rowProject.String == "" || rowProject.String == tabletProject || edCat.Int64 == 1
		if evalOnly == 1 && onCatalogue {
			return fmt.Errorf("verifier: English on withheld tablet %s", srcID)
		}
		if edEval.Int64 == 1 {
			return fmt.Errorf("verifier: English on a withheld edition (src %s)", srcID)
		}
		switch kind {
		case "human":
			if edHuman.Int64 != 1 || (onCatalogue && humanOK != 1) || policy.HideHuman(author, license, version, "", project, rules) {
				return fmt.Errorf("verifier: human row failed policy (src %s author %q)", srcID, author)
			}
		case "machine":
			if edMachine.Int64 != 1 || (onCatalogue && machineOK != 1) || policy.HideMachine(srcID, version, author, license) || label != policy.MachineLabel {
				return fmt.Errorf("verifier: machine row failed policy (src %s version %q)", srcID, version)
			}
		default:
			return fmt.Errorf("verifier: bad english kind %q", kind)
		}
	}
	return rows.Err()
}

func writeMeta(db *sql.DB, cfg Config, rules []policy.AuthorRule) error {
	now := time.Now().UTC().Format(time.RFC3339)
	pairs := [][2]string{
		{"policy_version", policy.PolicyVersion},
		{"machine_label", policy.MachineLabel},
		{"built_at", now},
		{"snapshot_path", cfg.Snapshot},
	}
	files := []struct{ key, path string }{
		{"snapshot_sha256", cfg.Snapshot},
		{"atlas_sha256", cfg.Atlas},
		{"god_links_sha256", cfg.GodLinks},
		{"gate_sha256", cfg.Gate},
		{"val_site_sha256", cfg.ValSite},
		{"val_mix_sha256", cfg.ValMix},
		{"blocked_tablets_sha256", cfg.BlockedTablets},
		{"etcsl_ids_sha256", cfg.EtcslIDs},
		{"affected_ids_sha256", cfg.AffectedIDs},
		{"author_block_sha256", cfg.AuthorBlock},
		{"blocklist_sql_sha256", cfg.BlocklistSQL},
	}
	buf, _ := json.Marshal(rules)
	pairs = append(pairs, [2]string{"author_rules", string(buf)})
	for _, f := range files {
		if f.path == "" {
			continue
		}
		sum, err := hashFile(f.path)
		if err != nil {
			return err
		}
		pairs = append(pairs, [2]string{f.key, sum})
	}
	if len(cfg.NameZips) > 0 {
		var sums []string
		for _, p := range cfg.NameZips {
			sum, err := hashFile(p)
			if err != nil {
				return err
			}
			sums = append(sums, p+" "+sum)
		}
		pairs = append(pairs, [2]string{"names_sha256", strings.Join(sums, "\n")})
	}
	for _, kv := range []struct{ key, q string }{
		{"n_tablet", `SELECT COUNT(*) FROM tablet`},
		{"n_line", `SELECT COUNT(*) FROM line`},
		{"n_human", `SELECT COUNT(*) FROM english WHERE kind='human'`},
		{"n_machine", `SELECT COUNT(*) FROM english WHERE kind='machine'`},
		{"n_tablets_gained_english", `SELECT COUNT(DISTINCT t.rid) FROM tablet AS t JOIN english AS e ON e.rid = t.rid WHERE trim(coalesce(e.project,'')) <> '' AND e.project <> coalesce(t.project,'')`},
		{"n_article", `SELECT COUNT(*) FROM article`},
		{"n_name", `SELECT COUNT(*) FROM name`},
	} {
		var n int
		if err := db.QueryRow(kv.q).Scan(&n); err != nil {
			return err
		}
		pairs = append(pairs, [2]string{kv.key, fmt.Sprintf("%d", n)})
		log.Printf("%s %d", kv.key, n)
	}
	for _, p := range pairs {
		if _, err := db.Exec(`INSERT INTO meta(key, value) VALUES (?, ?)`, p[0], p[1]); err != nil {
			return err
		}
	}
	return nil
}

func hashFile(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}
