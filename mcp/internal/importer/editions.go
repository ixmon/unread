package importer

import (
	"database/sql"
	"fmt"
	"strings"

	"github.com/ixmon/unread/mcp/internal/policy"
)

// editionPlan is one project's license decision for a tablet id.
type editionPlan struct {
	project   string
	tag       tagRow
	catalogue bool
	dec       policy.TextDecision
}

// planEditions keeps a separate license decision for every ORACC project of one id.
// The catalogue project is the tablet row. Other projects do not tighten it,
// and they do not inherit its permission. test_site_final still drops the id.
// etcsl_composite and the etcsl id list stay text-level. Blocklist and registry
// status stay on the project they belong to. affected-ids blocks the catalogue
// and pair editions. An author credit with no tag of its own is not on that list.
func planEditions(
	srcID, id, canon, extra string,
	tagList, pairList []tagRow,
	authorNames []string,
	info srcInfo,
	regs []policy.Registry,
	setMap map[string]map[string]struct{},
	etcsl, affected map[string]struct{},
) ([]editionPlan, []string, bool, error) {
	var setNames []string
	for _, name := range []string{policy.SetGate, policy.SetValSite, policy.SetValMix, policy.SetTestSiteFinal} {
		if inSet(setMap[name], id) || inSet(setMap[name], canon) {
			setNames = append(setNames, name)
		}
	}
	textEtcsl := inSet(etcsl, id) || inSet(etcsl, canon)
	heldJSON := "[]"
	for _, tag := range tagList {
		if tag.etcsl == 1 {
			textEtcsl = true
		}
		heldJSON = mergeHeldoutJSON(heldJSON, tag.heldout)
	}
	tagSets, err := parseStringList(heldJSON)
	if err != nil {
		return nil, nil, false, fmt.Errorf("text_tags.heldout_id for %s/%s: %w", srcID, id, err)
	}
	setNames = append(setNames, tagSets...)
	for _, name := range setNames {
		if name == policy.SetTestSiteFinal {
			return nil, setNames, true, nil
		}
	}

	editions := map[string]tagRow{}
	var order []string
	// One tag keeps today's tablet project, including a licence_project slug.
	if len(tagList) == 1 && len(pairList) == 0 && len(authorNames) == 0 {
		cat := firstNonEmpty(tagList[0].licenceProject, tagList[0].project, projectFromExtra(extra))
		row := tagList[0]
		row.project = cat
		editions[cat] = row
		order = append(order, cat)
		return decideEditions(srcID, id, canon, cat, order, editions, info, regs, setNames, textEtcsl, etcsl, affected), setNames, false, nil
	}

	for _, tag := range tagList {
		row := tag
		row.project = strings.TrimSpace(firstNonEmpty(tag.project, tag.licenceProject))
		addEdition(editions, &order, row)
	}
	for _, tag := range pairList {
		p := strings.TrimSpace(firstNonEmpty(tag.project, tag.licenceProject))
		if p == "" || strings.ContainsAny(p, ": ") || editionMatches(editions, p) {
			continue
		}
		row := tag
		row.project = p
		addEdition(editions, &order, row)
	}
	for _, name := range authorNames {
		name = strings.TrimSpace(name)
		if name == "" || strings.ContainsAny(name, ": ") || editionMatches(editions, name) {
			continue
		}
		// The credit is this project, not a registry child such as etcsri/proj.
		// An exact registry row still applies in decideEditions. A child does not.
		// authorOnly: no text tag and no pair tag named this project, so the
		// affected-ids file does not stand in for a blocklist on the credit.
		addEdition(editions, &order, tagRow{project: name, licenceProject: name, authorOnly: true})
	}

	extraP := strings.TrimSpace(projectFromExtra(extra))
	catalogue := extraP
	if catalogue == "" && len(tagList) > 0 {
		catalogue = strings.TrimSpace(firstNonEmpty(tagList[0].licenceProject, tagList[0].project))
	}
	if catalogue == "" && len(order) > 0 {
		catalogue = order[0]
	}
	if _, ok := editions[catalogue]; !ok && catalogue != "" {
		if alt := fuzzyEdition(editions, catalogue); alt != "" {
			catalogue = alt
		} else {
			addEdition(editions, &order, tagRow{project: catalogue, licenceProject: catalogue})
		}
	}
	if len(order) == 0 {
		editions[""] = tagRow{}
		order = append(order, "")
		catalogue = ""
	}
	return decideEditions(srcID, id, canon, catalogue, order, editions, info, regs, setNames, textEtcsl, etcsl, affected), setNames, false, nil
}

func decideEditions(
	srcID, id, canon, catalogue string,
	order []string,
	editions map[string]tagRow,
	info srcInfo,
	regs []policy.Registry,
	setNames []string,
	textEtcsl bool,
	etcsl, affected map[string]struct{},
) []editionPlan {
	inAffected := inSet(affected, id) || inSet(affected, canon)
	inEtcslList := inSet(etcsl, id) || inSet(etcsl, canon)
	plans := make([]editionPlan, 0, len(order))
	for _, p := range order {
		tag := editions[p]
		// A credit with no pair tag and no text tag of its own is licensed from
		// the registry. affected-ids still blocks the catalogue and pair editions.
		// ETCSL and test_site_final stay on the whole id.
		rowAffected := inAffected && !tag.authorOnly
		dec := policy.DecideText(policy.TextInput{
			SourceID:                srcID,
			TextID:                  id,
			CanonicalID:             canon,
			Project:                 p,
			LicenceProject:          firstNonEmpty(tag.licenceProject, p),
			LicenceStatus:           tag.licenceStatus,
			SourceLicense:           info.license,
			CanRepublishATF:         info.atf,
			CanRepublishTranslation: info.tr,
			Blocklist:               tag.blocklist == 1,
			EtcslComposite:          textEtcsl || tag.etcsl == 1,
			InEtcslList:             inEtcslList,
			InAffected:              rowAffected,
			HeldoutSets:             setNames,
			Registry:                regs,
		})
		plans = append(plans, editionPlan{
			project:   p,
			tag:       tag,
			catalogue: p == catalogue,
			dec:       dec,
		})
	}
	return plans
}

func addEdition(editions map[string]tagRow, order *[]string, row tagRow) {
	p := strings.TrimSpace(row.project)
	if p == "" {
		p = strings.TrimSpace(row.licenceProject)
	}
	row.project = p
	if prev, ok := editions[p]; ok {
		prev.licenceStatus = stricterStatus(prev.licenceStatus, row.licenceStatus)
		prev.blocklist = maxInt(prev.blocklist, row.blocklist)
		prev.etcsl = maxInt(prev.etcsl, row.etcsl)
		prev.heldout = mergeHeldoutJSON(prev.heldout, row.heldout)
		if prev.licenceProject == "" {
			prev.licenceProject = row.licenceProject
		}
		if prev.project == "" {
			prev.project = p
		}
		if !row.authorOnly {
			prev.authorOnly = false
		}
		editions[p] = prev
		return
	}
	editions[p] = row
	*order = append(*order, p)
}

func editionMatches(editions map[string]tagRow, name string) bool {
	if _, ok := editions[name]; ok {
		return true
	}
	return fuzzyEdition(editions, name) != ""
}

func fuzzyEdition(editions map[string]tagRow, name string) string {
	name = strings.TrimSpace(name)
	if name == "" {
		return ""
	}
	if _, ok := editions[name]; ok {
		return name
	}
	best := ""
	for p := range editions {
		if p == "" {
			continue
		}
		if strings.HasPrefix(p, name+"/") || strings.HasPrefix(name, p+"/") {
			if best == "" || len(p) < len(best) {
				best = p
			}
		}
	}
	return best
}

func loadTags(src *sql.DB) (map[string][]tagRow, error) {
	rows, err := src.Query(`
SELECT source_id, text_id, project, licence_status, licence_project, heldout_id, blocklist, etcsl_composite
FROM text_tags`)
	if err != nil {
		return nil, fmt.Errorf("text_tags: %w", err)
	}
	defer rows.Close()
	grouped := map[string]map[string]tagRow{}
	order := map[string][]string{}
	for rows.Next() {
		var srcID, textID string
		var project, status, licProject, heldout sql.NullString
		var block, etcsl sql.NullInt64
		if err := rows.Scan(&srcID, &textID, &project, &status, &licProject, &heldout, &block, &etcsl); err != nil {
			return nil, err
		}
		key := srcID + "\x00" + textID
		bucket := strings.TrimSpace(firstNonEmpty(project.String, licProject.String))
		row := tagRow{
			project:        strings.TrimSpace(project.String),
			licenceProject: strings.TrimSpace(licProject.String),
			licenceStatus:  strings.TrimSpace(status.String),
			heldout:        heldout.String,
			blocklist:      int(block.Int64),
			etcsl:          int(etcsl.Int64),
		}
		m := grouped[key]
		if m == nil {
			m = map[string]tagRow{}
			grouped[key] = m
		}
		if prev, ok := m[bucket]; ok {
			prev.licenceStatus = stricterStatus(prev.licenceStatus, row.licenceStatus)
			prev.blocklist = maxInt(prev.blocklist, row.blocklist)
			prev.etcsl = maxInt(prev.etcsl, row.etcsl)
			prev.heldout = mergeHeldoutJSON(prev.heldout, row.heldout)
			if prev.project == "" {
				prev.project = row.project
			}
			if prev.licenceProject == "" {
				prev.licenceProject = row.licenceProject
			}
			m[bucket] = prev
			continue
		}
		m[bucket] = row
		order[key] = append(order[key], bucket)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	out := map[string][]tagRow{}
	for key, buckets := range order {
		for _, b := range buckets {
			out[key] = append(out[key], grouped[key][b])
		}
	}
	return out, nil
}

func loadPairEditions(src *sql.DB) (map[string][]tagRow, error) {
	rows, err := src.Query(`
SELECT source_id, text_id, edition_project, licence_project, licence_status, blocklist, etcsl_composite
FROM pair_tags
WHERE trim(coalesce(edition_project,'')) <> '' OR trim(coalesce(licence_project,'')) <> ''`)
	if err != nil {
		return nil, fmt.Errorf("pair_tags: %w", err)
	}
	defer rows.Close()
	grouped := map[string]map[string]tagRow{}
	for rows.Next() {
		var srcID, textID string
		var edition, licProject, status sql.NullString
		var block, etcsl sql.NullInt64
		if err := rows.Scan(&srcID, &textID, &edition, &licProject, &status, &block, &etcsl); err != nil {
			return nil, err
		}
		if srcID == "" || textID == "" {
			continue
		}
		edP := strings.TrimSpace(edition.String)
		licP := strings.TrimSpace(licProject.String)
		p := edP
		if p == "" || strings.ContainsAny(p, ": ") {
			p = licP
		}
		if p == "" || strings.ContainsAny(p, ": ") {
			continue
		}
		// licence_status describes licence_project. Do not paint it onto a
		// different edition_project (etcsri text credited under epsd2/royal).
		useStatus := strings.TrimSpace(status.String)
		if edP != "" && licP != "" && edP != licP && !strings.ContainsAny(edP, ": ") && !strings.ContainsAny(licP, ": ") {
			useStatus = ""
		}
		key := srcID + "\x00" + textID
		m := grouped[key]
		if m == nil {
			m = map[string]tagRow{}
			grouped[key] = m
		}
		prev := m[p]
		prev.project = p
		if prev.licenceProject == "" {
			prev.licenceProject = licP
		}
		prev.licenceStatus = stricterStatus(prev.licenceStatus, useStatus)
		prev.blocklist = maxInt(prev.blocklist, int(block.Int64))
		prev.etcsl = maxInt(prev.etcsl, int(etcsl.Int64))
		m[p] = prev
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	out := map[string][]tagRow{}
	for key, m := range grouped {
		for _, row := range m {
			out[key] = append(out[key], row)
		}
	}
	return out, nil
}

func loadAuthorProjects(src *sql.DB) (map[string][]string, error) {
	rows, err := src.Query(`
SELECT source_id, text_id, trim(substr(author, 15))
FROM translations
WHERE author_type = 'human' AND lower(author) LIKE 'oracc project %'
GROUP BY source_id, text_id, trim(substr(author, 15))`)
	if err != nil {
		return nil, fmt.Errorf("translation projects: %w", err)
	}
	defer rows.Close()
	out := map[string][]string{}
	seen := map[string]map[string]struct{}{}
	for rows.Next() {
		var srcID, textID, name string
		if err := rows.Scan(&srcID, &textID, &name); err != nil {
			return nil, err
		}
		name = strings.TrimSpace(name)
		if srcID == "" || textID == "" || name == "" || strings.ContainsAny(name, ": ") {
			continue
		}
		key := srcID + "\x00" + textID
		if seen[key] == nil {
			seen[key] = map[string]struct{}{}
		}
		if _, ok := seen[key][name]; ok {
			continue
		}
		seen[key][name] = struct{}{}
		out[key] = append(out[key], name)
	}
	return out, rows.Err()
}

func pairFeatures(db *sql.DB, schemaName string) (pairSQL, error) {
	ok, err := tableExists(db, schemaName, "pair_tags")
	if err != nil || !ok {
		return pairSQL{}, err
	}
	var f pairSQL
	f.enabled, err = hasColumnOn(db, schemaName, "pair_tags", "edition_project")
	if err != nil || !f.enabled {
		return pairSQL{}, err
	}
	f.status, err = hasColumnOn(db, schemaName, "pair_tags", "licence_status")
	if err != nil {
		return pairSQL{}, err
	}
	f.blocklist, err = hasColumnOn(db, schemaName, "pair_tags", "blocklist")
	if err != nil {
		return pairSQL{}, err
	}
	f.etcsl, err = hasColumnOn(db, schemaName, "pair_tags", "etcsl_composite")
	if err != nil {
		return pairSQL{}, err
	}
	f.effective, err = hasColumnOn(db, schemaName, "pair_tags", "effective_licence")
	if err != nil {
		return pairSQL{}, err
	}
	f.html, err = hasColumnOn(db, schemaName, "pair_tags", "html_project")
	if err != nil {
		return pairSQL{}, err
	}
	return f, nil
}

func tableExists(db *sql.DB, schemaName, name string) (bool, error) {
	q := `SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?`
	if schemaName != "" && schemaName != "main" {
		q = `SELECT COUNT(*) FROM ` + schemaName + `.sqlite_master WHERE type='table' AND name=?`
	}
	var n int
	if err := db.QueryRow(q, name).Scan(&n); err != nil {
		return false, err
	}
	return n > 0, nil
}

func hasColumnOn(db *sql.DB, schemaName, table, col string) (bool, error) {
	q := `PRAGMA table_info(` + table + `)`
	if schemaName != "" && schemaName != "main" {
		q = `PRAGMA ` + schemaName + `.table_info(` + table + `)`
	}
	rows, err := db.Query(q)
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
