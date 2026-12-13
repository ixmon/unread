package importer

import "github.com/ixmon/unread/mcp/internal/policy"

// editionExpr is "tr.edition" when the source table has that column, else "''".
// These statements never select atf_segment or can_train.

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

func humanInsertSQL(editionExpr string) string {
	blob := "ifnull(tr.author,'') || ' ' || ifnull(tr.license,'') || ' ' || ifnull(tr.version,'') || ' ' || " + editionExpr
	return `
INSERT INTO english (rid, lid, line_ref, content, kind, model, model_version, label, author, license, eval_only, damage_class)
SELECT t.rid, NULL, tr.line_ref, tr.content, 'human', '', '', '', tr.author, tr.license, 0, tr.damage_class
FROM src.translations AS tr
JOIN tablet AS t ON t.src = tr.source_id AND t.id = tr.text_id
JOIN source AS s ON s.id = tr.source_id
WHERE t.human_ok = 1
  AND tr.author_type = 'human'
  AND ifnull(tr.can_republish, 0) = 1
  AND tr.source_id NOT IN ('ebl', 'hayden_pairs')
  AND ifnull(s.can_republish_translation, 0) = 1
  AND unread_hide_human_core(ifnull(tr.author,''), ifnull(tr.license,''), ifnull(tr.version,''), ` + editionExpr + `, ifnull(t.project,'')) = 0
  AND NOT EXISTS (
    SELECT 1 FROM author_rule AS r
    WHERE r.mode = 'substr' AND instr(lower(` + blob + `), lower(r.pattern)) > 0
  )
  AND NOT EXISTS (
    SELECT 1 FROM author_rule AS r
    WHERE r.mode = 'word' AND unread_has_word(` + blob + `, r.pattern) = 1
  )
  AND (
    tr.lang IS NULL OR trim(tr.lang) = ''
    OR lower(tr.lang) IN ('en', 'eng', 'english')
    OR lower(tr.lang) LIKE 'en-%'
  )`
}

func machineInsertSQL() string {
	return `
INSERT INTO english (rid, lid, line_ref, content, kind, model, model_version, label, author, license, eval_only, damage_class)
SELECT t.rid, NULL, tr.line_ref, tr.content, 'machine', ifnull(tr.author,''), ifnull(tr.version,''), ?, ifnull(tr.author,''), ifnull(tr.license,''), 0, tr.damage_class
FROM src.translations AS tr
JOIN tablet AS t ON t.src = tr.source_id AND t.id = tr.text_id
WHERE t.machine_ok = 1
  AND tr.author_type = 'model'
  AND unread_hide_machine(tr.source_id, ifnull(tr.version,''), ifnull(tr.author,''), ifnull(tr.license,'')) = 0
  AND (
    tr.lang IS NULL OR trim(tr.lang) = ''
    OR lower(tr.lang) IN ('en', 'eng', 'english')
    OR lower(tr.lang) LIKE 'en-%'
  )`
}

func machineLabelArg() string { return policy.MachineLabel }
