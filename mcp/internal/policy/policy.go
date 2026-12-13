// Package policy is the display policy for the Unread Atlas MCP corpus.
//
// Decisions made here are applied by the importer so excluded text is never
// written to unread.sqlite. The server applies the same row checks again when
// it reads, in case a later edit inserts a row the importer would have dropped.
//
// Display uses translations.can_republish and sources.can_republish_*.
// can_train is not an input to any function in this package.
package policy

import (
	"regexp"
	"sort"
	"strings"
	"unicode"
)

const (
	// PolicyVersion is stored in unread.sqlite meta and reported by corpus_stats.
	PolicyVersion = "2026-12-13.2"

	// MachineLabel is the only label served for machine English.
	// It is the d871547 draft, not the B2c text the live site shows.
	MachineLabel = "Machine draft: Unread Atlas ATF-to-English model (version d871547), not reviewed by a specialist"

	// ModelPrefix is the accepted machine-English version prefix (d871547…).
	ModelPrefix = "d871547"

	SetGate          = "gate"
	SetValSite       = "val_site"
	SetValMix        = "val_mix"
	SetTestSiteFinal = "test_site_final"
)

// AuthorRule is one configurable author/credit denial.
// Mode "substr" matches anywhere, case-insensitive.
// Mode "word" matches a whole word, so "seal" does not match "sealed".
type AuthorRule struct {
	Mode    string `json:"mode"`
	Pattern string `json:"pattern"`
}

// DefaultAuthorRules are always enforced. A config file can add rules; it
// cannot remove these.
func DefaultAuthorRules() []AuthorRule {
	return []AuthorRule{
		{Mode: "substr", Pattern: "Wasserman"},
		{Mode: "substr", Pattern: "AkkLove"},
		{Mode: "word", Pattern: "seal"},
	}
}

// MergeAuthorRules returns the built-in denials plus extra rules.
// Extra rules that duplicate a built-in are skipped.
func MergeAuthorRules(extra []AuthorRule) []AuthorRule {
	out := DefaultAuthorRules()
	seen := map[string]struct{}{}
	for _, r := range out {
		seen[ruleKey(r)] = struct{}{}
	}
	for _, r := range extra {
		r.Mode = strings.ToLower(strings.TrimSpace(r.Mode))
		r.Pattern = strings.TrimSpace(r.Pattern)
		if r.Pattern == "" || (r.Mode != "substr" && r.Mode != "word") {
			continue
		}
		k := ruleKey(r)
		if _, ok := seen[k]; ok {
			continue
		}
		seen[k] = struct{}{}
		out = append(out, r)
	}
	return out
}

func ruleKey(r AuthorRule) string {
	return strings.ToLower(r.Mode) + "\x00" + strings.ToLower(r.Pattern)
}

// Registry is one licence_registry row.
type Registry struct {
	Project      string
	SourceID     string
	Status       string
	CanRepublish int // recorded for audit; display does not consult it
	Flags        string
}

// TextInput is the text-level information the importer knows before it copies lines.
type TextInput struct {
	SourceID                string
	TextID                  string
	CanonicalID             string
	Project                 string
	LicenceProject          string
	LicenceStatus           string // text_tags.licence_status
	SourceLicense           string
	CanRepublishATF         int
	CanRepublishTranslation int
	Blocklist               bool
	EtcslComposite          bool
	InEtcslList             bool
	InAffected              bool
	HeldoutSets             []string
	Registry                []Registry
}

// TextDecision is the importer's per-text result.
// HeldOut and HeldoutSets are internal and must not be returned by tools.
type TextDecision struct {
	Exclude      bool
	AllowATF     bool
	AllowHuman   bool
	AllowMachine bool
	EvalOnly     bool
	Restricted   bool
	IsEBL        bool
	Blocklist    bool
	Etcsl        bool
	HeldOut      bool
	HeldoutSets  string
	TextWithheld string
	Reasons      []string
}

// DecideText applies every text-level license rule.
// Row-level human/machine checks are HideHuman and HideMachine.
func DecideText(in TextInput) TextDecision {
	d := TextDecision{AllowATF: true, AllowHuman: true, AllowMachine: true}
	held, exclude, sets := classifyHeldout(in.HeldoutSets)
	if exclude {
		d.Exclude = true
		d.AllowATF, d.AllowHuman, d.AllowMachine = false, false, false
		d.Reasons = append(d.Reasons, "test_site_final")
		return d
	}
	d.HeldOut = held
	d.HeldoutSets = sets

	if in.SourceID == "ebl" || in.CanRepublishATF == 0 {
		denyAllText(&d)
		d.EvalOnly, d.Restricted = true, true
		if in.SourceID == "ebl" {
			d.IsEBL = true
			d.TextWithheld = "ebl"
		} else {
			d.TextWithheld = "atf_closed"
		}
		d.Reasons = append(d.Reasons, "atf_not_republishable")
	}
	if in.EtcslComposite || in.InEtcslList {
		denyAllText(&d)
		d.Etcsl = true
		d.EvalOnly, d.Restricted = true, true
		if d.TextWithheld == "" {
			d.TextWithheld = "etcsl"
		}
		d.Reasons = append(d.Reasons, "etcsl")
	}
	if why, ok := licenseRestricts(in); ok {
		denyAllText(&d)
		d.EvalOnly, d.Restricted = true, true
		if d.TextWithheld == "" {
			d.TextWithheld = "restricted"
		}
		d.Reasons = append(d.Reasons, why)
	}
	if in.Blocklist || in.InAffected || ProjectBlocked(in.Project) {
		d.Blocklist = true
		d.AllowHuman = false
		d.Reasons = append(d.Reasons, "blocklist")
	}
	if in.CanRepublishTranslation == 0 {
		d.AllowHuman = false
		d.Reasons = append(d.Reasons, "source_translation_closed")
	}
	if in.SourceID == "hayden_pairs" {
		d.AllowHuman = false
		d.AllowMachine = false
		d.Reasons = append(d.Reasons, "hayden_pairs")
	}
	return d
}

func denyAllText(d *TextDecision) {
	d.AllowATF = false
	d.AllowHuman = false
	d.AllowMachine = false
}

// classifyHeldout splits held-out set names.
// test_site_final excludes the tablet. Every other set is an internal flag.
func classifyHeldout(sets []string) (heldOut, exclude bool, stored string) {
	seen := map[string]struct{}{}
	var keep []string
	for _, s := range sets {
		s = strings.TrimSpace(s)
		if s == "" {
			continue
		}
		if _, ok := seen[s]; ok {
			continue
		}
		seen[s] = struct{}{}
		if s == SetTestSiteFinal {
			exclude = true
			continue
		}
		keep = append(keep, s)
	}
	sort.Strings(keep)
	if len(keep) > 0 {
		heldOut = true
	}
	return heldOut, exclude, strings.Join(keep, ",")
}

// ProjectBlocked is the blocklist.sql project test (saao/% and rinap/%).
func ProjectBlocked(project string) bool {
	p := strings.ToLower(strings.TrimSpace(project))
	return strings.HasPrefix(p, "saao/") || strings.HasPrefix(p, "rinap/")
}

// HideHuman reports whether a human-English row must not be stored or served.
// canRepublish is enforced by the caller (it must be 1); this function does
// not read can_train.
func HideHuman(author, license, version, edition, project string, rules []AuthorRule) bool {
	return HideHumanCore(author, license, version, edition, project) ||
		MatchAuthor(author, license, version, edition, rules)
}

// HideHumanCore is the fixed blocklist (project, ETCSL, the named authors, NC).
// Author-denial rules are separate so the importer can apply a config file
// without process-global state.
func HideHumanCore(author, license, version, edition, project string) bool {
	if ProjectBlocked(project) {
		return true
	}
	// An importer provenance note may say "(not ETCSL)", as the etcsri rows do
	// ("project license CC BY-SA 3.0 (not ETCSL)"). That denies nothing.
	version = strings.ReplaceAll(strings.ToLower(version), "(not etcsl)", "")
	blob := strings.ToLower(strings.Join([]string{author, license, edition, version}, " "))
	if strings.Contains(blob, "etcsl") {
		return true
	}
	if likeTadmor.MatchString(author) || likeNovotny.MatchString(author) || likeWeiersh.MatchString(author) {
		return true
	}
	if LicenseIsNC(license) {
		return true
	}
	return false
}

// HideMachine reports whether a model row must not be stored or served.
// Only d871547 drafts pass. B2c, CDLI automated-translation, and eBL do not.
func HideMachine(sourceID, version, author, license string) bool {
	if sourceID == "ebl" || sourceID == "hayden_pairs" {
		return true
	}
	if !strings.HasPrefix(version, ModelPrefix) {
		return true
	}
	blob := strings.ToLower(version + " " + author)
	if strings.Contains(blob, "b2c") || strings.Contains(blob, "automated-translation") {
		return true
	}
	if LicenseIsNC(license) {
		return true
	}
	return false
}

// MatchAuthor reports whether author/license/version/edition hits a denial rule.
func MatchAuthor(author, license, version, edition string, rules []AuthorRule) bool {
	blob := author + " " + license + " " + version + " " + edition
	low := strings.ToLower(blob)
	for _, r := range rules {
		p := strings.ToLower(strings.TrimSpace(r.Pattern))
		if p == "" {
			continue
		}
		switch strings.ToLower(r.Mode) {
		case "word":
			if ContainsWord(low, p) {
				return true
			}
		default:
			if strings.Contains(low, p) {
				return true
			}
		}
	}
	return false
}

// ContainsWord reports whether word is a whole token of s.
// s and word must already be lower-cased. A token is a run of letters and digits.
func ContainsWord(s, word string) bool {
	if word == "" {
		return false
	}
	n := len(word)
	for i := 0; i+n <= len(s); i++ {
		if s[i:i+n] != word {
			continue
		}
		before := i == 0 || !isWordByte(s[i-1])
		after := i+n == len(s) || !isWordByte(s[i+n])
		if before && after {
			return true
		}
	}
	return false
}

func isWordByte(b byte) bool {
	return (b >= 'a' && b <= 'z') || (b >= '0' && b <= '9')
}

// LicenseIsNC reports whether a license string is non-commercial.
// "CC BY-SA" and "CC0" are not. "CC BY-NC" and "NonCommercial" are.
func LicenseIsNC(s string) bool {
	l := strings.ToLower(s)
	if strings.Contains(l, "noncommercial") || strings.Contains(l, "non-commercial") || strings.Contains(l, "non commercial") {
		return true
	}
	for _, tok := range tokens(l) {
		if tok == "nc" || strings.HasPrefix(tok, "nc-") || strings.Contains(tok, "-nc") {
			return true
		}
	}
	return false
}

func tokens(s string) []string {
	return strings.FieldsFunc(s, func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsDigit(r) && r != '-'
	})
}

// EnglishLang reports whether a translation lang code should be imported.
// Empty means the source did not set a language; those rows are kept and the
// other rules still apply. Explicit non-English rows are dropped.
func EnglishLang(lang string) bool {
	l := strings.ToLower(strings.TrimSpace(lang))
	if l == "" || l == "en" || l == "eng" || l == "english" || strings.HasPrefix(l, "en-") {
		return true
	}
	return false
}

func licenseRestricts(in TextInput) (string, bool) {
	if LicenseIsNC(in.SourceLicense) {
		return "source_license_nc", true
	}
	if statusRestricts(in.LicenceStatus) {
		return "tag_status_" + normalizeStatus(in.LicenceStatus), true
	}
	projects := []string{
		strings.TrimSpace(in.LicenceProject),
		strings.TrimSpace(in.Project),
	}
	for _, reg := range in.Registry {
		if reg.SourceID != "" && reg.SourceID != in.SourceID {
			continue
		}
		if strings.TrimSpace(reg.Project) == "" || !projectMatch(reg.Project, projects) {
			continue
		}
		if statusRestricts(reg.Status) {
			return "registry_status_" + normalizeStatus(reg.Status), true
		}
		if strings.Contains(reg.Flags, "NC") {
			return "registry_nc", true
		}
	}
	return "", false
}

func projectMatch(project string, candidates []string) bool {
	p := strings.TrimSpace(project)
	for _, c := range candidates {
		if c != "" && c == p {
			return true
		}
	}
	return false
}

func statusRestricts(status string) bool {
	switch normalizeStatus(status) {
	case "review", "unverified", "copyright-only", "excluded", "reserved":
		return true
	default:
		return false
	}
}

func normalizeStatus(status string) string {
	s := strings.ToLower(strings.TrimSpace(status))
	s = strings.ReplaceAll(s, "_", "-")
	switch s {
	case "under review", "under-review", "in-review", "in review":
		return "review"
	case "copyright only":
		return "copyright-only"
	default:
		return s
	}
}

var (
	likeTadmor  = mustLike(`Tadmor, Hayim & Yamada%`)
	likeNovotny = mustLike(`Novotny, Jamie & Jeffers%`)
	likeWeiersh = mustLike(`Weiersh%Novotny%`)
)

func mustLike(pattern string) *regexp.Regexp {
	var b strings.Builder
	b.WriteString("^")
	for i := 0; i < len(pattern); i++ {
		if pattern[i] == '%' {
			b.WriteString(".*")
			continue
		}
		b.WriteString(regexp.QuoteMeta(pattern[i : i+1]))
	}
	b.WriteString("$")
	return regexp.MustCompile(b.String())
}
