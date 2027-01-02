package importer

import (
	"strings"

	"github.com/ixmon/unread/mcp/internal/policy"
)

// editionExpr is "ifnull(tr.edition,'')" when the source table has that column, else "''".
// These statements never select atf_segment or can_train.

// englishCopy is the shape of the translations table for one snapshot.
type englishCopy struct {
	EditionExpr string
	Pair        pairSQL
}

// pairSQL is which pair_tags columns this snapshot has.
type pairSQL struct {
	enabled   bool
	status    bool
	blocklist bool
	etcsl     bool
	effective bool
	html      bool
}

func lineInsertSQL() string {
	return `
INSERT INTO line (rid, seq, line_no, surface, lang, atf, atf_ascii)
SELECT t.rid, l.seq, l.line_no, l.surface, l.lang, l.atf, l.atf_ascii
FROM src.lines AS l
JOIN tablet AS t ON t.src = l.source_id AND t.id = l.text_id
WHERE t.atf_allowed = 1
  AND t.is_ebl = 0
  AND t.etcsl_composite = 0
  AND t.eval_only = 0
  AND l.source_id <> 'ebl'`
}

func humanInsertSQL(c englishCopy) string {
	return englishInsertSQL(c, false)
}

func machineInsertSQL(c englishCopy) string {
	return englishInsertSQL(c, true)
}

func englishInsertSQL(c englishCopy, machine bool) string {
	if c.EditionExpr == "" {
		c.EditionExpr = "''"
	}
	kind := "human"
	authorType := "human"
	model := "''"
	version := "''"
	label := "''"
	author := "tr.author"
	license := "tr.license"
	okCol := "ed.human_ok"
	ok := "ed.human_ok = 1"
	if machine {
		kind = "machine"
		authorType = "model"
		model = "ifnull(tr.author,'')"
		version = "ifnull(tr.version,'')"
		label = "?"
		author = "ifnull(tr.author,'')"
		license = "ifnull(tr.license,'')"
		okCol = "ed.machine_ok"
		ok = "ed.machine_ok = 1"
	}
	cte := `
WITH src_tr AS (
  SELECT tr.id, tr.text_id, tr.source_id, tr.line_ref, tr.lang, tr.content,
         tr.author_type, tr.author, tr.license, tr.can_republish, tr.version, tr.damage_class, ` +
		editionSelect(c.EditionExpr) + `,
         ` + rowProjectSQL(c.Pair) + ` AS rp
  FROM src.translations AS tr
),
scored AS (
  SELECT tr.id AS tr_id, ed.project AS project,
    CASE
      WHEN tr.rp <> '' AND ed.project = tr.rp THEN 0
      WHEN tr.rp <> '' AND ed.project LIKE tr.rp || '/%' THEN 1
      WHEN tr.rp <> '' AND tr.rp LIKE ed.project || '/%' THEN 2
      WHEN tr.rp = '' AND ed.catalogue = 1 THEN 3
      ELSE 4
    END AS rnk,
    length(ed.project) AS plen
  FROM src_tr AS tr
  JOIN edition AS ed ON ed.src = tr.source_id AND ed.id = tr.text_id
   AND ` + okCol + ` = 1
   AND (
     (tr.rp = '' AND ed.author_only = 0)
     OR ed.project = tr.rp
     OR ed.project LIKE tr.rp || '/%'
     OR tr.rp LIKE ed.project || '/%'
   )
),
picked AS (
  SELECT s.tr_id, s.project
  FROM scored AS s
  WHERE s.rnk = (SELECT min(s2.rnk) FROM scored AS s2 WHERE s2.tr_id = s.tr_id)
    AND s.plen = (
      SELECT min(s3.plen) FROM scored AS s3
      WHERE s3.tr_id = s.tr_id AND s3.rnk = s.rnk
    )
    AND s.project = (
      SELECT min(s4.project) FROM scored AS s4
      WHERE s4.tr_id = s.tr_id AND s4.rnk = s.rnk AND s4.plen = s.plen
    )
)`
	where := `
WHERE ` + ok + `
  AND tr.author_type = '` + authorType + `'
  AND tr.source_id NOT IN ('ebl', 'hayden_pairs')
  AND t.is_ebl = 0
  AND t.etcsl_composite = 0
  AND t.src NOT IN ('ebl', 'hayden_pairs')`
	if !machine {
		where += `
  AND ifnull(tr.can_republish, 0) = 1
  AND ifnull(s.can_republish_translation, 0) = 1
  AND unread_hide_human_core(ifnull(tr.author,''), ifnull(tr.license,''), ifnull(tr.version,''), ` + c.EditionExpr + `, ifnull(ed.project,'')) = 0
  AND NOT EXISTS (
    SELECT 1 FROM author_rule AS r
    WHERE r.mode = 'substr' AND instr(lower(` + authorBlob(c.EditionExpr) + `), lower(r.pattern)) > 0
  )
  AND NOT EXISTS (
    SELECT 1 FROM author_rule AS r
    WHERE r.mode = 'word' AND unread_has_word(` + authorBlob(c.EditionExpr) + `, r.pattern) = 1
  )`
	} else {
		where += `
  AND unread_hide_machine(tr.source_id, ifnull(tr.version,''), ifnull(tr.author,''), ifnull(tr.license,'')) = 0`
	}
	where += `
  AND (
    tr.lang IS NULL OR trim(tr.lang) = ''
    OR lower(tr.lang) IN ('en', 'eng', 'english')
    OR lower(tr.lang) LIKE 'en-%'
  )` + pairDenySQL(c.Pair, !machine)
	from := `
FROM picked
JOIN src_tr AS tr ON tr.id = picked.tr_id
JOIN tablet AS t ON t.src = tr.source_id AND t.id = tr.text_id
JOIN edition AS ed ON ed.src = t.src AND ed.id = t.id AND ed.project = picked.project
`
	if !machine {
		from += `JOIN source AS s ON s.id = tr.source_id
`
	}
	return cte + `
INSERT INTO english (rid, lid, line_ref, content, kind, model, model_version, label, author, license, project, eval_only, damage_class)
SELECT t.rid, NULL, tr.line_ref, tr.content, '` + kind + `', ` + model + `, ` + version + `, ` + label + `, ` + author + `, ` + license + `, ed.project, 0, tr.damage_class
` + from + where
}

func editionSelect(editionExpr string) string {
	if strings.Contains(editionExpr, "tr.edition") {
		return "tr.edition"
	}
	return "'' AS edition"
}

func authorBlob(editionExpr string) string {
	return "ifnull(tr.author,'') || ' ' || ifnull(tr.license,'') || ' ' || ifnull(tr.version,'') || ' ' || " + editionExpr
}

// pairOwnSQL matches a pair_tags row that belongs to this translation.
// A pair for another text, or a pair with no text id, is not this row's pair.
func pairOwnSQL() string {
	return `p.translation_id = tr.id AND trim(coalesce(p.text_id,'')) <> '' AND trim(p.text_id) = trim(tr.text_id) AND trim(coalesce(p.source_id,'')) = trim(coalesce(tr.source_id,''))`
}

// rowProjectSQL is the translation's own ORACC project.
// edition_project wins, then an author credit "ORACC project etcsri", then
// html_project. pair_tags.licence_project is the text's licence key (often
// text_tags.licence_project) and is not the row's project. With no pair row
// for this text, the author credit is the project. Empty means an edition of
// this id that still allows the row, catalogue first. A named project is not
// stored under the catalogue.
func rowProjectSQL(p pairSQL) string {
	real := func(col string) string {
		return `NULLIF(trim((SELECT p.` + col + ` FROM src.pair_tags AS p WHERE ` + pairOwnSQL() + ` AND trim(coalesce(p.` + col + `,'')) <> '' AND instr(p.` + col + `, ':') = 0 AND instr(p.` + col + `, ' ') = 0 LIMIT 1)), '')`
	}
	parts := []string{}
	if p.enabled {
		parts = append(parts, real("edition_project"))
	}
	parts = append(parts, `CASE WHEN lower(tr.author) LIKE 'oracc project %' AND instr(trim(substr(tr.author, 15)), ':') = 0 AND instr(trim(substr(tr.author, 15)), ' ') = 0 THEN NULLIF(trim(substr(tr.author, 15)), '') END`)
	if p.html {
		parts = append(parts, real("html_project"))
	}
	return "COALESCE(" + strings.Join(parts, ", ") + ", '')"
}

// pairDenySQL drops a row whose own pair_tags record fails a row rule.
// The pair must name this text. A pair for a different text_id does not.
// licence_status belongs to licence_project (else edition_project). A status
// recorded against the text's licence project does not deny a different
// edition. An empty project does not make that status global. Blocklist and
// ETCSL follow the pair's edition, or the row itself when it names no project.
// effective_licence is the row's own licence. Blocklist is human-only.
func pairDenySQL(p pairSQL, human bool) string {
	if !p.enabled {
		return ""
	}
	named := `CASE WHEN trim(coalesce(p.licence_project,'')) <> '' THEN trim(p.licence_project) ELSE trim(coalesce(p.edition_project,'')) END`
	statusMatch := `(` + named + ` <> '' AND (` + named + ` = ed.project OR ed.project LIKE ` + named + ` || '/%' OR ` + named + ` LIKE ed.project || '/%'))`
	rowOrEdition := `(
        (trim(coalesce(p.edition_project,'')) = '' AND trim(coalesce(p.licence_project,'')) = '')
        OR trim(p.edition_project) = ed.project
        OR ed.project LIKE trim(p.edition_project) || '/%'
        OR trim(p.edition_project) LIKE ed.project || '/%'
      )`
	var conds []string
	if p.status {
		conds = append(conds, `(lower(replace(replace(trim(coalesce(p.licence_status,'')), '_', '-'), ' ', '-')) IN ('review','under-review','in-review','unverified','copyright-only','excluded','reserved') AND `+statusMatch+`)`)
	}
	if human && p.blocklist {
		conds = append(conds, `(ifnull(p.blocklist,0) = 1 AND `+rowOrEdition+`)`)
	}
	if p.etcsl {
		conds = append(conds, `(ifnull(p.etcsl_composite,0) = 1 AND `+rowOrEdition+`)`)
	}
	if p.effective {
		conds = append(conds, `unread_license_nc(coalesce(p.effective_licence,'')) = 1`)
	}
	if len(conds) == 0 {
		return ""
	}
	return `
  AND NOT EXISTS (
    SELECT 1 FROM src.pair_tags AS p
    WHERE ` + pairOwnSQL() + `
      AND (` + strings.Join(conds, " OR ") + `)
  )`
}

func machineLabelArg() string { return policy.MachineLabel }
