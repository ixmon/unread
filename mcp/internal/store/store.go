// Package store is the read-only query layer over unread.sqlite.
//
// Queries never select held_out or heldout_sets. Rows the importer should have
// dropped are checked again with package policy before they are returned.
package store

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"net/url"
	"regexp"
	"sort"
	"strings"
	"unicode"

	"github.com/ixmon/unread/mcp/internal/policy"
	"github.com/ixmon/unread/mcp/internal/sqlutil"
)

// tabletCols is the only tablet projection tools use. It intentionally omits
// held_out and heldout_sets.
const tabletCols = `t.rid, t.src, t.id, t.canonical_id, t.designation, t.language, t.period, t.genre,
t.provenience, t.museum_no, t.collection, t.object_type, t.lat, t.lon, t.project, t.licence_status,
t.blocklist, t.etcsl_composite, t.eval_only, t.restricted, t.atf_allowed, t.human_ok, t.machine_ok,
t.is_ebl, t.text_withheld, t.n_lines, s.license, s.citation, s.name`

// Store reads one unread.sqlite database.
type Store struct {
	db    *sql.DB
	rules []policy.AuthorRule
}

// Open opens path read-only.
func Open(path string) (*Store, error) {
	db, err := sqlutil.OpenRO(path)
	if err != nil {
		return nil, err
	}
	s := &Store{db: db, rules: policy.DefaultAuthorRules()}
	rules, err := loadRules(db)
	if err != nil {
		db.Close()
		return nil, err
	}
	if len(rules) > 0 {
		s.rules = rules
	}
	return s, nil
}

func (s *Store) Close() error { return s.db.Close() }

func loadRules(db *sql.DB) ([]policy.AuthorRule, error) {
	rows, err := db.Query(`SELECT mode, pattern FROM author_rule`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var extra []policy.AuthorRule
	for rows.Next() {
		var r policy.AuthorRule
		if err := rows.Scan(&r.Mode, &r.Pattern); err != nil {
			return nil, err
		}
		extra = append(extra, r)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return policy.MergeAuthorRules(extra), nil
}

// Links are the canonical URLs returned with a tablet.
type Links struct {
	CDLI  string `json:"cdli,omitempty"`
	ORACC string `json:"oracc,omitempty"`
	EBL   string `json:"ebl,omitempty"`
	Site  string `json:"site,omitempty"`
}

// Summary is a tablet without its lines.
type Summary struct {
	Source          string   `json:"source"`
	ID              string   `json:"id"`
	CanonicalID     string   `json:"canonical_id,omitempty"`
	Designation     string   `json:"designation,omitempty"`
	MuseumNo        string   `json:"museum_no,omitempty"`
	Language        string   `json:"language,omitempty"`
	Period          string   `json:"period,omitempty"`
	Genre           string   `json:"genre,omitempty"`
	Provenience     string   `json:"provenience,omitempty"`
	Project         string   `json:"project,omitempty"`
	LicenceStatus   string   `json:"licence_status,omitempty"`
	License         string   `json:"license,omitempty"`
	Attribution     string   `json:"attribution,omitempty"`
	Blocklist       bool     `json:"blocklist"`
	EvalOnly        bool     `json:"eval_only"`
	Restricted      bool     `json:"restricted"`
	IsEBL           bool     `json:"is_ebl"`
	TextWithheld    string   `json:"text_withheld,omitempty"`
	NLines          int      `json:"n_lines"`
	Lat             float64  `json:"lat,omitempty"`
	Lon             float64  `json:"lon,omitempty"`
	EnglishProjects []string `json:"english_projects,omitempty"`
}

// HumanLine is a displayable human English row.
type HumanLine struct {
	Content string `json:"content"`
	Author  string `json:"author,omitempty"`
	License string `json:"license,omitempty"`
	Project string `json:"project,omitempty"`
	LineRef string `json:"line_ref,omitempty"`
}

// MachineLine is a d871547 draft.
type MachineLine struct {
	Content      string `json:"content"`
	Label        string `json:"label"`
	ModelVersion string `json:"model_version,omitempty"`
	Project      string `json:"project,omitempty"`
	LineRef      string `json:"line_ref,omitempty"`
}

// LineOut is one ATF line plus any English aligned to it.
type LineOut struct {
	Seq      int           `json:"seq"`
	LineNo   string        `json:"line_no,omitempty"`
	Surface  string        `json:"surface,omitempty"`
	Lang     string        `json:"lang,omitempty"`
	ATF      string        `json:"atf,omitempty"`
	ATFASCII string        `json:"atf_ascii,omitempty"`
	Human    []HumanLine   `json:"human_english,omitempty"`
	Machine  []MachineLine `json:"machine_english,omitempty"`
}

// Edition is one source's copy of a tablet while it is being loaded.
// Tool output uses TabletView so the JSON is a flat object.
type Edition struct {
	Summary
	Collection       string
	ObjectType       string
	Links            Links
	Lines            []LineOut
	UnalignedHuman   []HumanLine
	UnalignedMachine []MachineLine
	LinesTruncated   bool
	atfAllowed       bool
	humanOK          bool
	machineOK        bool
	etcsl            bool
	rid              int64
}

// TabletView is the get_tablet edition object. It has no held-out fields.
type TabletView struct {
	Source           string        `json:"source"`
	ID               string        `json:"id"`
	CanonicalID      string        `json:"canonical_id,omitempty"`
	Designation      string        `json:"designation,omitempty"`
	MuseumNo         string        `json:"museum_no,omitempty"`
	Language         string        `json:"language,omitempty"`
	Period           string        `json:"period,omitempty"`
	Genre            string        `json:"genre,omitempty"`
	Provenience      string        `json:"provenience,omitempty"`
	Project          string        `json:"project,omitempty"`
	LicenceStatus    string        `json:"licence_status,omitempty"`
	License          string        `json:"license,omitempty"`
	Attribution      string        `json:"attribution,omitempty"`
	Blocklist        bool          `json:"blocklist"`
	EvalOnly         bool          `json:"eval_only"`
	Restricted       bool          `json:"restricted"`
	IsEBL            bool          `json:"is_ebl"`
	TextWithheld     string        `json:"text_withheld,omitempty"`
	NLines           int           `json:"n_lines"`
	Lat              float64       `json:"lat,omitempty"`
	Lon              float64       `json:"lon,omitempty"`
	EnglishProjects  []string      `json:"english_projects,omitempty"`
	Collection       string        `json:"collection,omitempty"`
	ObjectType       string        `json:"object_type,omitempty"`
	Links            Links         `json:"links"`
	Lines            []LineOut     `json:"lines"`
	UnalignedHuman   []HumanLine   `json:"unaligned_human_english,omitempty"`
	UnalignedMachine []MachineLine `json:"unaligned_machine_english,omitempty"`
	LinesTruncated   bool          `json:"lines_truncated,omitempty"`
}

func (e Edition) view() TabletView {
	if e.Lines == nil {
		e.Lines = []LineOut{}
	}
	return TabletView{
		Source: e.Source, ID: e.ID, CanonicalID: e.CanonicalID, Designation: e.Designation,
		MuseumNo: e.MuseumNo, Language: e.Language, Period: e.Period, Genre: e.Genre,
		Provenience: e.Provenience, Project: e.Project, LicenceStatus: e.LicenceStatus,
		License: e.License, Attribution: e.Attribution, Blocklist: e.Blocklist,
		EvalOnly: e.EvalOnly, Restricted: e.Restricted, IsEBL: e.IsEBL, TextWithheld: e.TextWithheld,
		NLines: e.NLines, Lat: e.Lat, Lon: e.Lon, Collection: e.Collection, ObjectType: e.ObjectType,
		EnglishProjects: englishProjectsOf(e),
		Links:           e.Links, Lines: e.Lines, UnalignedHuman: e.UnalignedHuman, UnalignedMachine: e.UnalignedMachine,
		LinesTruncated: e.LinesTruncated,
	}
}

func englishProjectsOf(e Edition) []string {
	seen := map[string]struct{}{}
	var out []string
	add := func(p string) {
		p = strings.TrimSpace(p)
		if p == "" {
			return
		}
		if _, ok := seen[p]; ok {
			return
		}
		seen[p] = struct{}{}
		out = append(out, p)
	}
	for _, ln := range e.Lines {
		for _, h := range ln.Human {
			add(h.Project)
		}
		for _, m := range ln.Machine {
			add(m.Project)
		}
	}
	for _, h := range e.UnalignedHuman {
		add(h.Project)
	}
	for _, m := range e.UnalignedMachine {
		add(m.Project)
	}
	sort.Strings(out)
	return out
}

// SearchQuery is a paginated corpus search.
type SearchQuery struct {
	Query, Period, Genre, Provenience, Source, Language string
	Limit, Offset                                       int
}

// SearchResult is one page of tablets.
type SearchResult struct {
	Query   string    `json:"query"`
	Total   int       `json:"total"`
	Offset  int       `json:"offset"`
	Limit   int       `json:"limit"`
	Tablets []Summary `json:"tablets"`
}

// GetResult is every edition matching an id, museum number, or canonical id.
type GetResult struct {
	Found    bool         `json:"found"`
	ID       string       `json:"id"`
	Editions []TabletView `json:"editions"`
}

func (s *Store) SearchTablets(ctx context.Context, q SearchQuery) (SearchResult, error) {
	limit, offset := page(q.Limit, q.Offset, 20, 50)
	out := SearchResult{Query: q.Query, Limit: limit, Offset: offset, Tablets: []Summary{}}
	fts, err := BuildFTSQuery(q.Query, "AND")
	if err != nil {
		return out, err
	}
	where, args := tabletFilters(q, fts)
	countQ := `SELECT COUNT(*) FROM tablet AS t JOIN source AS s ON s.id = t.src`
	if where != "" {
		countQ += " WHERE " + where
	}
	if err := s.db.QueryRowContext(ctx, countQ, args...).Scan(&out.Total); err != nil {
		return out, err
	}
	listQ := `SELECT ` + tabletCols + ` FROM tablet AS t JOIN source AS s ON s.id = t.src`
	if where != "" {
		listQ += " WHERE " + where
	}
	listQ += ` ORDER BY t.rid LIMIT ? OFFSET ?`
	args = append(append([]any{}, args...), limit, offset)
	rows, err := s.db.QueryContext(ctx, listQ, args...)
	if err != nil {
		return out, err
	}
	var rids []int64
	for rows.Next() {
		ed, err := scanEdition(rows)
		if err != nil {
			rows.Close()
			return out, err
		}
		out.Tablets = append(out.Tablets, ed.Summary)
		rids = append(rids, ed.rid)
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return out, err
	}
	if err := s.attachEnglishProjects(ctx, out.Tablets, rids); err != nil {
		return out, err
	}
	return out, nil
}

func (s *Store) attachEnglishProjects(ctx context.Context, tablets []Summary, rids []int64) error {
	if len(rids) == 0 {
		return nil
	}
	ph := make([]string, len(rids))
	args := make([]any, len(rids))
	for i, id := range rids {
		ph[i] = "?"
		args[i] = id
	}
	rows, err := s.db.QueryContext(ctx, `
SELECT rid, project FROM english
WHERE rid IN (`+strings.Join(ph, ",")+`) AND trim(coalesce(project,'')) <> ''
GROUP BY rid, project ORDER BY project`, args...)
	if err != nil {
		return err
	}
	defer rows.Close()
	by := map[int64][]string{}
	for rows.Next() {
		var rid int64
		var project string
		if err := rows.Scan(&rid, &project); err != nil {
			return err
		}
		by[rid] = append(by[rid], project)
	}
	if err := rows.Err(); err != nil {
		return err
	}
	for i := range tablets {
		if ps := by[rids[i]]; len(ps) > 0 {
			tablets[i].EnglishProjects = ps
		}
	}
	return nil
}

func tabletFilters(q SearchQuery, fts string) (string, []any) {
	var where []string
	var args []any
	if fts != "" {
		where = append(where, `t.rid IN (
SELECT rowid FROM fts_meta WHERE fts_meta MATCH ?
UNION
SELECT l.rid FROM fts_atf JOIN line AS l ON l.lid = fts_atf.rowid WHERE fts_atf MATCH ?
UNION
SELECT e.rid FROM fts_en JOIN english AS e ON e.eid = fts_en.rowid WHERE fts_en MATCH ?
)`)
		args = append(args, fts, fts, fts)
	}
	add := func(col, val string) {
		val = strings.TrimSpace(val)
		if val == "" {
			return
		}
		where = append(where, "lower("+col+") = lower(?)")
		args = append(args, val)
	}
	add("t.period", q.Period)
	add("t.genre", q.Genre)
	add("t.provenience", q.Provenience)
	add("t.src", q.Source)
	add("t.language", q.Language)
	return strings.Join(where, " AND "), args
}

func (s *Store) GetTablet(ctx context.Context, id, source string) (GetResult, error) {
	id = strings.TrimSpace(id)
	out := GetResult{ID: id, Editions: []TabletView{}}
	if id == "" {
		return out, fmt.Errorf("id is required")
	}
	q := `SELECT ` + tabletCols + ` FROM tablet AS t JOIN source AS s ON s.id = t.src
WHERE (t.id = ? OR t.canonical_id = ? OR t.museum_no = ?)`
	args := []any{id, id, id}
	if source = strings.TrimSpace(source); source != "" {
		q += ` AND lower(t.src) = lower(?)`
		args = append(args, source)
	}
	q += ` ORDER BY t.src, t.rid`
	rows, err := s.db.QueryContext(ctx, q, args...)
	if err != nil {
		return out, err
	}
	defer rows.Close()
	var eds []Edition
	for rows.Next() {
		ed, err := scanEdition(rows)
		if err != nil {
			return out, err
		}
		eds = append(eds, ed)
	}
	if err := rows.Err(); err != nil {
		return out, err
	}
	out.Editions = make([]TabletView, 0, len(eds))
	for i := range eds {
		if err := s.fillEdition(ctx, &eds[i]); err != nil {
			return out, err
		}
		out.Editions = append(out.Editions, eds[i].view())
	}
	out.Found = len(eds) > 0
	return out, nil
}

func (s *Store) fillEdition(ctx context.Context, ed *Edition) error {
	ed.Links = CanonicalLinks(ed.Source, ed.ID, ed.CanonicalID, ed.Project, ed.IsEBL)
	ed.Lines = []LineOut{}
	// eBL, ETCSL, and a closed ATF source have no servable text. A catalogue
	// project that is eval_only still hides its own ATF, but English from a
	// different licensed project on the same id can be shown.
	textClosed := ed.IsEBL || ed.etcsl || ed.Source == "ebl" || ed.TextWithheld == "etcsl" || ed.TextWithheld == "ebl" || ed.TextWithheld == "atf_closed"
	if textClosed {
		return nil
	}
	byLid := map[int64]int{}
	if ed.atfAllowed && !ed.EvalOnly {
		rows, err := s.db.QueryContext(ctx, `
SELECT lid, seq, line_no, surface, lang, atf, atf_ascii
FROM line WHERE rid = ? ORDER BY seq, lid LIMIT 4001`, ed.rid)
		if err != nil {
			return err
		}
		for rows.Next() {
			var lid int64
			var seq sql.NullInt64
			var lineNo, surface, lang, atf, ascii sql.NullString
			if err := rows.Scan(&lid, &seq, &lineNo, &surface, &lang, &atf, &ascii); err != nil {
				rows.Close()
				return err
			}
			if len(ed.Lines) >= 4000 {
				ed.LinesTruncated = true
				continue
			}
			ed.Lines = append(ed.Lines, LineOut{
				Seq: int(seq.Int64), LineNo: lineNo.String, Surface: surface.String,
				Lang: lang.String, ATF: atf.String, ATFASCII: ascii.String,
			})
			byLid[lid] = len(ed.Lines) - 1
		}
		err = rows.Err()
		rows.Close()
		if err != nil {
			return err
		}
	}
	erows, err := s.db.QueryContext(ctx, `
SELECT lid, line_ref, content, kind, model_version, author, license, project
FROM english WHERE rid = ?`, ed.rid)
	if err != nil {
		return err
	}
	defer erows.Close()
	for erows.Next() {
		var lid sql.NullInt64
		var ref, content, kind, version, author, license, project sql.NullString
		if err := erows.Scan(&lid, &ref, &content, &kind, &version, &author, &license, &project); err != nil {
			return err
		}
		rowProject := strings.TrimSpace(project.String)
		switch kind.String {
		case "human":
			if !showHuman(ed, author.String, license.String, version.String, rowProject, s.rules) {
				continue
			}
			h := HumanLine{Content: content.String, Author: author.String, License: license.String, Project: rowProject, LineRef: ref.String}
			if lid.Valid {
				if i, ok := byLid[lid.Int64]; ok {
					ed.Lines[i].Human = append(ed.Lines[i].Human, h)
					continue
				}
			}
			ed.UnalignedHuman = append(ed.UnalignedHuman, h)
		case "machine":
			if !showMachine(ed, ed.Source, version.String, author.String, license.String, rowProject) {
				continue
			}
			m := MachineLine{Content: content.String, Label: policy.MachineLabel, ModelVersion: version.String, Project: rowProject, LineRef: ref.String}
			if lid.Valid {
				if i, ok := byLid[lid.Int64]; ok {
					ed.Lines[i].Machine = append(ed.Lines[i].Machine, m)
					continue
				}
			}
			ed.UnalignedMachine = append(ed.UnalignedMachine, m)
		}
	}
	return erows.Err()
}

func showHuman(ed *Edition, author, license, version, rowProject string, rules []policy.AuthorRule) bool {
	project := rowProject
	if project == "" {
		project = ed.Project
	}
	if project == ed.Project && (!ed.humanOK || ed.Blocklist || ed.EvalOnly) {
		return false
	}
	return !policy.HideHuman(author, license, version, "", project, rules)
}

func showMachine(ed *Edition, source, version, author, license, rowProject string) bool {
	project := rowProject
	if project == "" {
		project = ed.Project
	}
	if project == ed.Project && (!ed.machineOK || ed.EvalOnly) {
		return false
	}
	return !policy.HideMachine(source, version, author, license)
}

// CanonicalLinks builds CDLI, ORACC, eBL, and site URLs. It does not invent
// an eBL fragment path; eBL links go to the project home.
//
// An ORACC link is emitted only for a real ORACC project path (saao/saa01).
// Internal licence slugs such as src:cdli:human_en are not ORACC projects.
// A CDLI P-number is linked at cdli.earth whether or not an ORACC project exists.
func CanonicalLinks(src, id, canonical, project string, isEBL bool) Links {
	var l Links
	key := canonical
	if key == "" {
		key = id
	}
	if key != "" {
		l.Site = "https://unreadatlas.com/t/" + url.PathEscape(key)
	}
	if pNum.MatchString(canonical) || pNum.MatchString(id) {
		p := canonical
		if !pNum.MatchString(p) {
			p = id
		}
		l.CDLI = "https://cdli.earth/" + p
	}
	if path, ok := oraccProjectPath(project); ok && id != "" {
		l.ORACC = "http://oracc.museum.upenn.edu/" + path + "/" + url.PathEscape(id)
	}
	if isEBL || src == "ebl" {
		l.EBL = "https://www.ebl.lmu.de/"
	}
	return l
}

// oraccProjectPath reports a project string that is safe to put in an ORACC URL.
// Licence-registry slugs (src:cdli:human_en) and bare source names are not.
func oraccProjectPath(project string) (string, bool) {
	p := strings.Trim(strings.TrimSpace(project), "/")
	if p == "" || strings.ContainsAny(p, ": \t") || strings.Contains(p, "..") {
		return "", false
	}
	if !oraccProjectRE.MatchString(p) {
		return "", false
	}
	return p, true
}

var (
	pNum           = regexp.MustCompile(`^P[0-9]+$`)
	oraccProjectRE = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_./-]*$`)
)

type scannable interface {
	Scan(dest ...any) error
}

func scanEdition(rows scannable) (Edition, error) {
	var ed Edition
	var canon, des, lang, period, genre, prov, museum, coll, obj, project, licStatus, withheld sql.NullString
	var license, citation, name sql.NullString
	var lat, lon sql.NullFloat64
	var nLines sql.NullInt64
	var block, evalOnly, restricted, atf, humanOK, machineOK, isEBL, etcsl int
	if err := rows.Scan(
		&ed.rid, &ed.Source, &ed.ID, &canon, &des, &lang, &period, &genre, &prov, &museum, &coll, &obj,
		&lat, &lon, &project, &licStatus, &block, &etcsl, &evalOnly, &restricted, &atf, &humanOK, &machineOK,
		&isEBL, &withheld, &nLines, &license, &citation, &name,
	); err != nil {
		return ed, err
	}
	ed.CanonicalID = canon.String
	ed.Designation = des.String
	ed.Language = lang.String
	ed.Period = period.String
	ed.Genre = genre.String
	ed.Provenience = prov.String
	ed.MuseumNo = museum.String
	ed.Collection = coll.String
	ed.ObjectType = obj.String
	ed.Project = project.String
	ed.LicenceStatus = licStatus.String
	ed.License = license.String
	ed.Attribution = citation.String
	if ed.Attribution == "" {
		ed.Attribution = name.String
	}
	ed.Blocklist = block == 1
	ed.EvalOnly = evalOnly == 1
	ed.Restricted = restricted == 1
	ed.IsEBL = isEBL == 1
	ed.TextWithheld = withheld.String
	ed.NLines = int(nLines.Int64)
	ed.Lat = lat.Float64
	ed.Lon = lon.Float64
	ed.atfAllowed = atf == 1
	ed.humanOK = humanOK == 1
	ed.machineOK = machineOK == 1
	ed.etcsl = etcsl == 1
	ed.Links = CanonicalLinks(ed.Source, ed.ID, ed.CanonicalID, ed.Project, ed.IsEBL)
	return ed, nil
}

// Parallel is one similar ATF line.
type Parallel struct {
	Score       float64 `json:"score"`
	Source      string  `json:"source"`
	ID          string  `json:"id"`
	CanonicalID string  `json:"canonical_id,omitempty"`
	LineNo      string  `json:"line_no,omitempty"`
	Surface     string  `json:"surface,omitempty"`
	ATF         string  `json:"atf"`
}

// ParallelsResult is the find_parallels payload.
type ParallelsResult struct {
	Query   string     `json:"query"`
	Matches []Parallel `json:"matches"`
}

// parallelPool is how many FTS hits are trigram-scored. The SQL query ranks
// them first (phrase, then every token, then bm25), so a common line is not
// hidden behind the first rows in storage order.
const parallelPool = 2000

func (s *Store) FindParallels(ctx context.Context, atf string, limit int) (ParallelsResult, error) {
	limit, _ = page(limit, 0, 10, 50)
	out := ParallelsResult{Query: atf, Matches: []Parallel{}}
	tokens, err := ftsTokens(atf)
	if err != nil || len(tokens) == 0 {
		return out, err
	}
	seen := map[int64]struct{}{}
	var cands []Parallel
	for _, q := range parallelQueries(tokens) {
		if len(cands) >= parallelPool {
			break
		}
		rows, err := s.db.QueryContext(ctx, `
SELECT l.lid, l.atf, l.line_no, l.surface, t.src, t.id, t.canonical_id
FROM fts_atf
JOIN line AS l ON l.lid = fts_atf.rowid
JOIN tablet AS t ON t.rid = l.rid
WHERE fts_atf MATCH ?
  AND t.atf_allowed = 1 AND t.is_ebl = 0 AND t.eval_only = 0 AND t.etcsl_composite = 0 AND t.src <> 'ebl'
ORDER BY bm25(fts_atf)
LIMIT ?`, q, parallelPool)
		if err != nil {
			return out, err
		}
		for rows.Next() {
			var p Parallel
			var lid int64
			var lineNo, surface, canon sql.NullString
			if err := rows.Scan(&lid, &p.ATF, &lineNo, &surface, &p.Source, &p.ID, &canon); err != nil {
				rows.Close()
				return out, err
			}
			if _, ok := seen[lid]; ok {
				continue
			}
			seen[lid] = struct{}{}
			p.LineNo = lineNo.String
			p.Surface = surface.String
			p.CanonicalID = canon.String
			cands = append(cands, p)
			if len(cands) >= parallelPool {
				break
			}
		}
		err = rows.Err()
		rows.Close()
		if err != nil {
			return out, err
		}
	}
	qTri := trigrams(atf)
	for _, p := range cands {
		p.Score = jaccard(qTri, trigrams(p.ATF))
		if p.Score < 0.15 {
			continue
		}
		out.Matches = append(out.Matches, p)
	}
	sort.Slice(out.Matches, func(i, j int) bool {
		if out.Matches[i].Score == out.Matches[j].Score {
			return out.Matches[i].ID < out.Matches[j].ID
		}
		return out.Matches[i].Score > out.Matches[j].Score
	})
	if len(out.Matches) > limit {
		out.Matches = out.Matches[:limit]
	}
	return out, nil
}

// parallelQueries returns FTS queries from strictest to loosest: a phrase,
// then every token, then any token. Duplicate queries are omitted.
func parallelQueries(tokens []string) []string {
	var out []string
	add := func(q string) {
		if q == "" {
			return
		}
		for _, prev := range out {
			if prev == q {
				return
			}
		}
		out = append(out, q)
	}
	if len(tokens) >= 2 {
		add(`"` + strings.Join(tokens, " ") + `"`)
	}
	quoted := make([]string, len(tokens))
	for i, tok := range tokens {
		quoted[i] = quoteFTSToken(tok)
	}
	add(strings.Join(quoted, " AND "))
	add(strings.Join(quoted, " OR "))
	return out
}

func trigrams(s string) map[string]struct{} {
	r := []rune(strings.ToLower(s))
	m := map[string]struct{}{}
	if len(r) < 3 {
		if len(r) > 0 {
			m[string(r)] = struct{}{}
		}
		return m
	}
	for i := 0; i+3 <= len(r); i++ {
		m[string(r[i:i+3])] = struct{}{}
	}
	return m
}

func jaccard(a, b map[string]struct{}) float64 {
	if len(a) == 0 || len(b) == 0 {
		return 0
	}
	inter := 0
	for k := range a {
		if _, ok := b[k]; ok {
			inter++
		}
	}
	union := len(a) + len(b) - inter
	if union == 0 {
		return 0
	}
	return float64(inter) / float64(union)
}

// NameHit is a glossary entry.
type NameHit struct {
	Headword     string        `json:"headword"`
	CitationForm string        `json:"citation_form,omitempty"`
	POS          string        `json:"pos,omitempty"`
	Kind         string        `json:"kind"`
	Project      string        `json:"project,omitempty"`
	Spellings    []string      `json:"spellings,omitempty"`
	License      string        `json:"license,omitempty"`
	Attestations []Attestation `json:"attestations,omitempty"`
}

// Attestation is a tablet whose ATF mentions a name.
type Attestation struct {
	Source      string `json:"source"`
	ID          string `json:"id"`
	CanonicalID string `json:"canonical_id,omitempty"`
}

// GodLink is one row of god_links_seed.
type GodLink struct {
	LinkID         string `json:"link_id"`
	Mesopotamian   string `json:"mesopotamian,omitempty"`
	OtherTradition string `json:"other_tradition,omitempty"`
	OtherName      string `json:"other_name,omitempty"`
	LinkType       string `json:"link_type,omitempty"`
	EquationBy     string `json:"equation_made_by,omitempty"`
	Date           string `json:"date_of_equation,omitempty"`
	Where          string `json:"where,omitempty"`
	SourceKind     string `json:"source_kind,omitempty"`
	Confidence     string `json:"confidence,omitempty"`
	Note           string `json:"note,omitempty"`
}

// NamesResult is the find_names payload.
type NamesResult struct {
	Query    string    `json:"query"`
	Kind     string    `json:"kind"`
	Names    []NameHit `json:"names"`
	GodLinks []GodLink `json:"god_links"`
}

func (s *Store) FindNames(ctx context.Context, query, kind string, limit, offset int) (NamesResult, error) {
	limit, offset = page(limit, offset, 20, 50)
	kind = strings.ToLower(strings.TrimSpace(kind))
	if kind == "" {
		kind = "any"
	}
	out := NamesResult{Query: query, Kind: kind, Names: []NameHit{}, GodLinks: []GodLink{}}
	fts, err := BuildFTSQuery(query, "AND")
	if err != nil {
		return out, err
	}
	if fts != "" {
		rows, err := s.db.QueryContext(ctx, `
SELECT n.headword, n.citation_form, n.pos, n.project, n.spellings, n.license
FROM fts_name
JOIN name AS n ON n.rowid = fts_name.rowid
WHERE fts_name MATCH ?
LIMIT ? OFFSET ?`, fts, limit*4, offset)
		if err != nil {
			return out, err
		}
		var hits []NameHit
		for rows.Next() {
			var h NameHit
			var cf, pos, project, spells, license sql.NullString
			if err := rows.Scan(&h.Headword, &cf, &pos, &project, &spells, &license); err != nil {
				rows.Close()
				return out, err
			}
			h.CitationForm = cf.String
			h.POS = pos.String
			h.Kind = nameKind(pos.String)
			h.Project = project.String
			h.License = license.String
			if spells.Valid && spells.String != "" {
				_ = json.Unmarshal([]byte(spells.String), &h.Spellings)
			}
			if kind != "any" && h.Kind != kind {
				continue
			}
			hits = append(hits, h)
			if len(hits) >= limit {
				break
			}
		}
		err = rows.Err()
		rows.Close()
		if err != nil {
			return out, err
		}
		for _, h := range hits {
			atts, err := s.attest(ctx, h.Headword)
			if err != nil {
				return out, err
			}
			h.Attestations = atts
			out.Names = append(out.Names, h)
		}
	}
	if kind == "any" || kind == "god" {
		links, err := s.godLinks(ctx, query, limit)
		if err != nil {
			return out, err
		}
		out.GodLinks = links
	}
	return out, nil
}

func (s *Store) attest(ctx context.Context, head string) ([]Attestation, error) {
	if len([]rune(strings.TrimSpace(head))) < 3 {
		return nil, nil
	}
	fts, err := BuildFTSQuery(head, "AND")
	if err != nil || fts == "" {
		return nil, err
	}
	rows, err := s.db.QueryContext(ctx, `
SELECT DISTINCT t.src, t.id, t.canonical_id
FROM fts_atf
JOIN line AS l ON l.lid = fts_atf.rowid
JOIN tablet AS t ON t.rid = l.rid
WHERE fts_atf MATCH ?
  AND t.atf_allowed = 1 AND t.is_ebl = 0 AND t.eval_only = 0
LIMIT 5`, fts)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []Attestation
	for rows.Next() {
		var a Attestation
		var canon sql.NullString
		if err := rows.Scan(&a.Source, &a.ID, &canon); err != nil {
			return nil, err
		}
		a.CanonicalID = canon.String
		out = append(out, a)
	}
	return out, rows.Err()
}

func (s *Store) godLinks(ctx context.Context, query string, limit int) ([]GodLink, error) {
	q := "%" + escapeLike(strings.ToLower(strings.TrimSpace(query))) + "%"
	rows, err := s.db.QueryContext(ctx, `
SELECT link_id, mesopotamian, other_tradition, other_name, link_type, equation_made_by,
       date_of_equation, where_, source_kind, confidence, note
FROM god_link
WHERE lower(mesopotamian) LIKE ? ESCAPE '\'
   OR lower(other_name) LIKE ? ESCAPE '\'
   OR lower(coalesce(note,'')) LIKE ? ESCAPE '\'
LIMIT ?`, q, q, q, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []GodLink
	for rows.Next() {
		var g GodLink
		var meso, trad, other, typ, by, date, where, sk, conf, note sql.NullString
		if err := rows.Scan(&g.LinkID, &meso, &trad, &other, &typ, &by, &date, &where, &sk, &conf, &note); err != nil {
			return nil, err
		}
		g.Mesopotamian = meso.String
		g.OtherTradition = trad.String
		g.OtherName = other.String
		g.LinkType = typ.String
		g.EquationBy = by.String
		g.Date = date.String
		g.Where = where.String
		g.SourceKind = sk.String
		g.Confidence = conf.String
		g.Note = note.String
		out = append(out, g)
	}
	if out == nil {
		out = []GodLink{}
	}
	return out, rows.Err()
}

func nameKind(pos string) string {
	switch strings.ToUpper(strings.TrimSpace(pos)) {
	case "PN", "RN":
		return "person"
	case "DN":
		return "god"
	case "GN", "SN", "TN", "WN":
		return "place"
	default:
		return "other"
	}
}

// Article is one Atlas article.
// Body is the full text and is set by get_article.
// Snippet is a short extract set by search_articles.
type Article struct {
	Slug      string   `json:"slug"`
	Label     string   `json:"label,omitempty"`
	KindLabel string   `json:"kind_label,omitempty"`
	Blurb     string   `json:"blurb,omitempty"`
	Tradition string   `json:"tradition,omitempty"`
	Eras      string   `json:"eras,omitempty"`
	Type      string   `json:"type,omitempty"`
	Body      string   `json:"body_text,omitempty"`
	Snippet   string   `json:"snippet,omitempty"`
	URL       string   `json:"url,omitempty"`
	Tablets   []string `json:"tablets,omitempty"`
}

// ArticleResult is get_article.
type ArticleResult struct {
	Found   bool    `json:"found"`
	Article Article `json:"article"`
}

// ArticleSearch is search_articles.
type ArticleSearch struct {
	Query    string    `json:"query"`
	Articles []Article `json:"articles"`
}

func (s *Store) GetArticle(ctx context.Context, slug string) (ArticleResult, error) {
	slug = strings.TrimSpace(slug)
	out := ArticleResult{}
	if slug == "" {
		return out, fmt.Errorf("slug is required")
	}
	a, err := s.scanArticle(s.db.QueryRowContext(ctx, articleSelect+` WHERE slug = ?`, slug))
	if err == sql.ErrNoRows {
		return out, nil
	}
	if err != nil {
		return out, err
	}
	tabs, err := s.articleTablets(ctx, slug)
	if err != nil {
		return out, err
	}
	a.Tablets = tabs
	out.Found = true
	out.Article = a
	return out, nil
}

func (s *Store) SearchArticles(ctx context.Context, query string, limit, offset int) (ArticleSearch, error) {
	limit, offset = page(limit, offset, 20, 50)
	out := ArticleSearch{Query: query, Articles: []Article{}}
	tokens, err := ftsTokens(query)
	if err != nil {
		return out, err
	}
	fts, err := BuildFTSQuery(query, "AND")
	if err != nil {
		return out, err
	}
	var rows *sql.Rows
	if fts == "" {
		rows, err = s.db.QueryContext(ctx, `
SELECT slug, label, kind_label, blurb, tradition, eras, type, substr(coalesce(body_text, ''), 1, 300), url
FROM article ORDER BY slug LIMIT ? OFFSET ?`, limit, offset)
	} else {
		// slug and label outweigh the body, and a title or slug hit sorts
		// ahead of a body-only hit. bm25 is the tiebreak (smaller is better).
		rank, rankArgs := titleFirstOrder(tokens)
		q := `
SELECT a.slug, a.label, a.kind_label, a.blurb, a.tradition, a.eras, a.type,
       snippet(fts_article, 3, '', '', '…', 48),
       substr(coalesce(a.body_text, ''), 1, 300),
       a.url
FROM fts_article
JOIN article AS a ON a.rowid = fts_article.rowid
WHERE fts_article MATCH ?
ORDER BY ` + rank + `, bm25(fts_article, 12.0, 16.0, 2.0, 0.2)
LIMIT ? OFFSET ?`
		args := append([]any{fts}, rankArgs...)
		args = append(args, limit, offset)
		rows, err = s.db.QueryContext(ctx, q, args...)
	}
	if err != nil {
		return out, err
	}
	var arts []Article
	for rows.Next() {
		a, err := scanArticleHit(rows, fts != "")
		if err != nil {
			rows.Close()
			return out, err
		}
		arts = append(arts, a)
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return out, err
	}
	for _, a := range arts {
		tabs, err := s.articleTablets(ctx, a.Slug)
		if err != nil {
			return out, err
		}
		a.Tablets = tabs
		out.Articles = append(out.Articles, a)
	}
	return out, nil
}

// titleFirstOrder is 0 when every token of length >= 3 occurs in the label or slug.
func titleFirstOrder(tokens []string) (string, []any) {
	var parts []string
	var args []any
	for _, tok := range tokens {
		if len([]rune(tok)) < 3 {
			continue
		}
		pat := "%" + escapeLike(strings.ToLower(tok)) + "%"
		parts = append(parts, "(lower(a.label) LIKE ? ESCAPE '\\' OR lower(a.slug) LIKE ? ESCAPE '\\')")
		args = append(args, pat, pat)
	}
	if len(parts) == 0 {
		return "1", nil
	}
	return "CASE WHEN " + strings.Join(parts, " AND ") + " THEN 0 ELSE 1 END", args
}

// scanArticleHit reads a search row. The full body is not selected.
// withSnippet is true when the row is snippet, prefix, url; false when it is prefix, url.
func scanArticleHit(row scannable, withSnippet bool) (Article, error) {
	var a Article
	var label, kind, blurb, trad, eras, typ, u sql.NullString
	var snippet, prefix sql.NullString
	var err error
	if withSnippet {
		err = row.Scan(&a.Slug, &label, &kind, &blurb, &trad, &eras, &typ, &snippet, &prefix, &u)
	} else {
		err = row.Scan(&a.Slug, &label, &kind, &blurb, &trad, &eras, &typ, &prefix, &u)
	}
	if err != nil {
		return a, err
	}
	a.Label = label.String
	a.KindLabel = kind.String
	a.Blurb = blurb.String
	a.Tradition = trad.String
	a.Eras = eras.String
	a.Type = typ.String
	a.URL = u.String
	text := strings.TrimSpace(snippet.String)
	if text == "" {
		text = prefix.String
	}
	a.Snippet = clipRunes(text, 300)
	return a, nil
}

func clipRunes(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n])
}

const articleSelect = `SELECT slug, label, kind_label, blurb, tradition, eras, type, body_text, url FROM article`

func (s *Store) scanArticle(row scannable) (Article, error) {
	return scanArticle(row)
}

func scanArticle(row scannable) (Article, error) {
	var a Article
	var label, kind, blurb, trad, eras, typ, body, u sql.NullString
	if err := row.Scan(&a.Slug, &label, &kind, &blurb, &trad, &eras, &typ, &body, &u); err != nil {
		return a, err
	}
	a.Label = label.String
	a.KindLabel = kind.String
	a.Blurb = blurb.String
	a.Tradition = trad.String
	a.Eras = eras.String
	a.Type = typ.String
	a.Body = body.String
	a.URL = u.String
	return a, nil
}

func (s *Store) articleTablets(ctx context.Context, slug string) ([]string, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT tablet_id FROM article_tablet WHERE slug = ? ORDER BY tablet_id`, slug)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []string
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		out = append(out, id)
	}
	return out, rows.Err()
}

// SourceStat is one collection in corpus_stats.
type SourceStat struct {
	Source         string `json:"source"`
	Tablets        int    `json:"tablets"`
	Lines          int    `json:"lines"`
	HumanEnglish   int    `json:"human_english"`
	MachineEnglish int    `json:"machine_english"`
	MetadataOnly   int    `json:"metadata_only"`
}

// Stats is corpus_stats. It does not include held-out membership.
type Stats struct {
	PolicyVersion       string       `json:"policy_version"`
	MachineLabel        string       `json:"machine_label"`
	BuiltAt             string       `json:"built_at,omitempty"`
	Tablets             int          `json:"tablets"`
	Lines               int          `json:"lines"`
	HumanEnglish        int          `json:"human_english"`
	MachineEnglish      int          `json:"machine_english"`
	Articles            int          `json:"articles"`
	Names               int          `json:"names"`
	GodLinks            int          `json:"god_links"`
	EvalOnlyTablets     int          `json:"eval_only_tablets"`
	RestrictedTablets   int          `json:"restricted_tablets"`
	MetadataOnlyTablets int          `json:"metadata_only_tablets"`
	BySource            []SourceStat `json:"by_source"`
}

func (s *Store) Stats(ctx context.Context) (Stats, error) {
	var st Stats
	st.MachineLabel = policy.MachineLabel
	st.BySource = []SourceStat{}
	err := s.db.QueryRowContext(ctx, `
SELECT
 (SELECT COUNT(*) FROM tablet),
 (SELECT COUNT(*) FROM line),
 (SELECT COUNT(*) FROM english WHERE kind='human'),
 (SELECT COUNT(*) FROM english WHERE kind='machine'),
 (SELECT COUNT(*) FROM article),
 (SELECT COUNT(*) FROM name),
 (SELECT COUNT(*) FROM god_link),
 (SELECT COUNT(*) FROM tablet WHERE eval_only=1),
 (SELECT COUNT(*) FROM tablet WHERE restricted=1),
 (SELECT COUNT(*) FROM tablet WHERE atf_allowed=0)
`).Scan(&st.Tablets, &st.Lines, &st.HumanEnglish, &st.MachineEnglish, &st.Articles, &st.Names, &st.GodLinks,
		&st.EvalOnlyTablets, &st.RestrictedTablets, &st.MetadataOnlyTablets)
	if err != nil {
		return st, err
	}
	_ = s.db.QueryRowContext(ctx, `SELECT value FROM meta WHERE key='policy_version'`).Scan(&st.PolicyVersion)
	_ = s.db.QueryRowContext(ctx, `SELECT value FROM meta WHERE key='built_at'`).Scan(&st.BuiltAt)
	if st.PolicyVersion == "" {
		st.PolicyVersion = policy.PolicyVersion
	}
	rows, err := s.db.QueryContext(ctx, `
SELECT src,
       COUNT(*),
       (SELECT COUNT(*) FROM line AS l JOIN tablet AS x ON x.rid = l.rid WHERE x.src = tablet.src),
       (SELECT COUNT(*) FROM english AS e JOIN tablet AS x ON x.rid = e.rid WHERE e.kind = 'human' AND x.src = tablet.src),
       (SELECT COUNT(*) FROM english AS e JOIN tablet AS x ON x.rid = e.rid WHERE e.kind = 'machine' AND x.src = tablet.src),
       SUM(CASE WHEN atf_allowed = 0 THEN 1 ELSE 0 END)
FROM tablet
GROUP BY src
ORDER BY src`)
	if err != nil {
		return st, err
	}
	defer rows.Close()
	for rows.Next() {
		var ss SourceStat
		var metaOnly float64
		if err := rows.Scan(&ss.Source, &ss.Tablets, &ss.Lines, &ss.HumanEnglish, &ss.MachineEnglish, &metaOnly); err != nil {
			return st, err
		}
		ss.MetadataOnly = int(metaOnly)
		st.BySource = append(st.BySource, ss)
	}
	return st, rows.Err()
}

// ftsTokens splits user text into FTS tokens. At most 32 tokens.
func ftsTokens(q string) ([]string, error) {
	q = strings.TrimSpace(q)
	if len(q) > 500 {
		return nil, fmt.Errorf("query is longer than 500 characters")
	}
	var parts []string
	for _, f := range strings.FieldsFunc(q, func(r rune) bool {
		return unicode.IsSpace(r)
	}) {
		f = strings.Trim(f, `"'*()`)
		if f == "" {
			continue
		}
		parts = append(parts, f)
		if len(parts) == 32 {
			break
		}
	}
	return parts, nil
}

func quoteFTSToken(tok string) string {
	return `"` + strings.ReplaceAll(tok, `"`, `""`) + `"`
}

// BuildFTSQuery turns user text into a quoted FTS5 query.
// op is "AND" or "OR". An empty query returns an empty string.
func BuildFTSQuery(q, op string) (string, error) {
	parts, err := ftsTokens(q)
	if err != nil || len(parts) == 0 {
		return "", err
	}
	quoted := make([]string, len(parts))
	for i, p := range parts {
		quoted[i] = quoteFTSToken(p)
	}
	if op != "OR" {
		op = "AND"
	}
	return strings.Join(quoted, " "+op+" "), nil
}

func page(limit, offset, def, max int) (int, int) {
	if limit <= 0 {
		limit = def
	}
	if limit > max {
		limit = max
	}
	if offset < 0 {
		offset = 0
	}
	return limit, offset
}

func escapeLike(s string) string {
	s = strings.ReplaceAll(s, `\`, `\\`)
	s = strings.ReplaceAll(s, `%`, `\%`)
	s = strings.ReplaceAll(s, `_`, `\_`)
	return s
}
