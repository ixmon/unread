package policy

import "testing"

func TestMachineLabelExact(t *testing.T) {
	const want = "Machine draft: Unread Atlas ATF-to-English model (version d871547), not reviewed by a specialist"
	if MachineLabel != want {
		t.Fatalf("label %q", MachineLabel)
	}
}

func TestLicenseIsNC(t *testing.T) {
	yes := []string{"CC BY-NC", "CC BY-NC-SA 4.0", "CC-BY-NC", "NonCommercial", "non-commercial", "NC"}
	no := []string{"", "CC0", "CC BY-SA 3.0", "CC BY 4.0", "MIT", "CDLI (reuse with citation)", "sync", "function", "public domain"}
	for _, s := range yes {
		if !LicenseIsNC(s) {
			t.Errorf("LicenseIsNC(%q) = false, want true", s)
		}
	}
	for _, s := range no {
		if LicenseIsNC(s) {
			t.Errorf("LicenseIsNC(%q) = true, want false", s)
		}
	}
}

func TestContainsWordSeal(t *testing.T) {
	if !ContainsWord("edition seal team", "seal") {
		t.Fatal("SEAL word")
	}
	if ContainsWord("sealed tablet clerk", "seal") {
		t.Fatal("sealed must not match seal")
	}
	if ContainsWord("unseal", "seal") {
		t.Fatal("unseal")
	}
	if !ContainsWord("(seal)", "seal") {
		t.Fatal("parenthesized seal")
	}
}

func TestDefaultAuthorRulesAlwaysPresent(t *testing.T) {
	rules := MergeAuthorRules([]AuthorRule{{Mode: "substr", Pattern: "zzbannedcredit"}})
	if !MatchAuthor("Wasserman, Nathan", "", "", "", rules) {
		t.Fatal("Wasserman")
	}
	if !MatchAuthor("Oracc (AkkLove)", "", "", "", rules) {
		t.Fatal("AkkLove")
	}
	if !MatchAuthor("Edition SEAL team", "", "", "", rules) {
		t.Fatal("SEAL")
	}
	if MatchAuthor("sealed tablet clerk", "", "", "", rules) {
		t.Fatal("sealed clerk must stay")
	}
	if !MatchAuthor("notes by zzbannedcredit", "", "", "", rules) {
		t.Fatal("extra rule")
	}
}

func TestHideHumanRules(t *testing.T) {
	rules := DefaultAuthorRules()
	cases := []struct {
		name    string
		author  string
		license string
		version string
		edition string
		project string
		hide    bool
	}{
		{"open", "Fake Scholar", "CC0", "cdli", "", "good/proj", false},
		{"etcsl author", "etcsl (CDLI translation_source)", "CDLI", "cdli", "", "good/proj", true},
		{"etcsl in license", "Fake Scholar", "ETCSL reuse", "", "", "good/proj", true},
		{"etcsl edition", "Fake Scholar", "CC0", "", "ETCSL composite", "good/proj", true},
		{"etcsri allowed", "ETCSRI", "CC BY-SA 3.0", "", "", "etcsri/proj", false},
		{"etcsri version says not ETCSL", "ORACC project etcsri", "CC BY-SA 3.0 (ORACC project etcsri)", "ETCSRI Oracc HTML 2026-10-09; project license CC BY-SA 3.0 (not ETCSL)", "", "etcsri", false},
		{"etcsl in version still hidden", "Fake Scholar", "CC0", "ETCSL import (not ETCSL-free)", "", "good/proj", true},
		{"saao project", "Fake Scholar", "CC0", "", "", "saao/saa01", true},
		{"rinap project", "Fake Scholar", "CC0", "", "", "rinap/rinap1", true},
		{"SAAO case", "Fake Scholar", "CC0", "", "", "SAAO/foo", true},
		{"tadmor", "Tadmor, Hayim & Yamada, Shigeo", "CC0", "", "", "good/proj", true},
		{"novotny", "Novotny, Jamie & Jeffers, Joshua", "CC0", "", "", "good/proj", true},
		{"weiersh", "Weiershäuser, Greta & Novotny, Jamie", "CC0", "", "", "good/proj", true},
		{"wasserman republishable upstream", "Wasserman, Nathan (CDLI translation_source)", "CDLI (reuse with citation)", "cdli", "", "good/proj", true},
		{"seal word", "Edition SEAL team", "CC0", "", "", "good/proj", true},
		{"sealed kept", "sealed tablet clerk", "CC0", "", "", "good/proj", false},
		{"akklove", "Oracc (AkkLove)", "CC BY", "", "", "good/proj", true},
		{"row nc", "Fake Scholar", "CC BY-NC", "", "", "good/proj", true},
		{"row cc by sa kept", "Fake Scholar", "CC BY-SA 3.0", "", "", "good/proj", false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := HideHuman(tc.author, tc.license, tc.version, tc.edition, tc.project, rules)
			if got != tc.hide {
				t.Fatalf("HideHuman = %v, want %v", got, tc.hide)
			}
		})
	}
}

func TestHideMachineRules(t *testing.T) {
	full := "d871547f92875415dbbc7f4a37fd65e35f8ac97d"
	cases := []struct {
		name, src, version, author, license string
		hide                                bool
	}{
		{"d871547", "cdli", full, "montycrypto/atf-to-english", "MIT", false},
		{"prefix only", "oracc", "d871547", "montycrypto/atf-to-english", "MIT", false},
		{"ebl", "ebl", full, "montycrypto/atf-to-english", "MIT", true},
		{"hayden", "hayden_pairs", full, "montycrypto/atf-to-english", "MIT", true},
		{"b2c author", "cdli", full, "montycrypto/t5large-B2c", "MIT", true},
		{"b2c version", "cdli", "ckpt-22000-B2c", "montycrypto/t5large", "MIT", true},
		{"automated", "cdli", "cdli-api automated-translation", "cdli", "CDLI", true},
		{"automated stamped", "cdli", full + "-automated-translation", "x", "MIT", true},
		{"b4", "cdli", "B4-splice-v3", "montycrypto/atf-to-english", "MIT", true},
		{"other model", "cdli", "ckpt-22000-hybrid-ct2bf16", "montycrypto/t5large", "MIT", true},
		{"nc license", "cdli", full, "montycrypto/atf-to-english", "CC BY-NC", true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := HideMachine(tc.src, tc.version, tc.author, tc.license)
			if got != tc.hide {
				t.Fatalf("HideMachine = %v, want %v", got, tc.hide)
			}
		})
	}
}

func TestDecideText(t *testing.T) {
	open := TextInput{
		SourceID: "cdli", CanRepublishATF: 1, CanRepublishTranslation: 1,
		Project: "good/proj", LicenceStatus: "approved",
		Registry: []Registry{{SourceID: "cdli", Project: "good/proj", Status: "approved", CanRepublish: 1}},
	}
	d := DecideText(open)
	if !d.AllowATF || !d.AllowHuman || !d.AllowMachine || d.EvalOnly || d.Exclude || d.HeldOut {
		t.Fatalf("open text: %+v", d)
	}

	// Registry can_republish is ignored. display-only still shows text.
	disp := open
	disp.LicenceStatus = "display-only"
	disp.Registry = []Registry{{SourceID: "cdli", Project: "good/proj", Status: "display-only", CanRepublish: 0}}
	d = DecideText(disp)
	if !d.AllowATF || !d.AllowHuman || d.EvalOnly {
		t.Fatalf("display-only should keep text: %+v", d)
	}

	train := open
	train.LicenceStatus = "train_approval_needed"
	train.Registry = []Registry{{SourceID: "cdli", Project: "good/proj", Status: "train_approval_needed", CanRepublish: 1}}
	d = DecideText(train)
	if !d.AllowATF || !d.AllowHuman || d.EvalOnly {
		t.Fatalf("train_approval_needed should keep text: %+v", d)
	}

	ebl := open
	ebl.SourceID = "ebl"
	ebl.CanRepublishATF = 0
	ebl.CanRepublishTranslation = 0
	ebl.SourceLicense = "CC BY-NC"
	d = DecideText(ebl)
	if d.AllowATF || d.AllowHuman || d.AllowMachine || !d.IsEBL || !d.EvalOnly || !d.Restricted || d.TextWithheld != "ebl" {
		t.Fatalf("ebl: %+v", d)
	}

	closed := open
	closed.SourceID = "closed"
	closed.CanRepublishATF = 0
	d = DecideText(closed)
	if d.AllowATF || d.AllowHuman || d.AllowMachine || d.IsEBL || d.TextWithheld != "atf_closed" || !d.EvalOnly {
		t.Fatalf("can_republish_atf=0: %+v", d)
	}

	noTr := open
	noTr.CanRepublishTranslation = 0
	d = DecideText(noTr)
	if !d.AllowATF || !d.AllowMachine || d.AllowHuman || d.EvalOnly {
		t.Fatalf("translation closed keeps ATF and machine: %+v", d)
	}

	comp := open
	comp.EtcslComposite = true
	d = DecideText(comp)
	if d.AllowATF || d.AllowHuman || d.AllowMachine || !d.Etcsl || d.TextWithheld != "etcsl" {
		t.Fatalf("etcsl composite: %+v", d)
	}

	list := open
	list.InEtcslList = true
	d = DecideText(list)
	if d.AllowATF || d.AllowHuman || d.AllowMachine || !d.Etcsl {
		t.Fatalf("etcsl id list: %+v", d)
	}

	bl := open
	bl.Blocklist = true
	d = DecideText(bl)
	if !d.AllowATF || !d.AllowMachine || d.AllowHuman || !d.Blocklist || d.EvalOnly {
		t.Fatalf("blocklist tag keeps ATF and machine: %+v", d)
	}

	aff := open
	aff.InAffected = true
	d = DecideText(aff)
	if d.AllowHuman || !d.AllowATF || !d.Blocklist {
		t.Fatalf("affected ids: %+v", d)
	}

	saao := open
	saao.Project = "saao/saa01"
	saao.Registry = []Registry{{SourceID: "cdli", Project: "saao/saa01", Status: "approved"}}
	d = DecideText(saao)
	if d.AllowHuman || !d.AllowATF || !d.Blocklist || d.EvalOnly {
		t.Fatalf("saao project: %+v", d)
	}

	hay := open
	hay.SourceID = "hayden_pairs"
	d = DecideText(hay)
	if d.AllowHuman || d.AllowMachine || !d.AllowATF {
		t.Fatalf("hayden_pairs: %+v", d)
	}

	final := open
	final.HeldoutSets = []string{"gate", SetTestSiteFinal}
	d = DecideText(final)
	if !d.Exclude || d.AllowATF || d.HeldOut {
		t.Fatalf("test_site_final excludes and does not keep a held_out row: %+v", d)
	}

	gate := open
	gate.HeldoutSets = []string{"gate"}
	d = DecideText(gate)
	if d.Exclude || !d.AllowATF || !d.AllowHuman || !d.HeldOut || d.HeldoutSets != "gate" {
		t.Fatalf("gate: %+v", d)
	}

	mix := open
	mix.HeldoutSets = []string{"val_mix", "val_site", "val_mix"}
	d = DecideText(mix)
	if !d.HeldOut || d.HeldoutSets != "val_mix,val_site" || !d.AllowATF {
		t.Fatalf("val sets: %+v", d)
	}

	// NC, unverified, copyright-only, review, excluded, reserved: metadata only.
	for _, st := range []string{"review", "under review", "unverified", "copyright-only", "excluded", "reserved"} {
		in := open
		in.LicenceStatus = st
		in.Registry = nil
		d = DecideText(in)
		if d.AllowATF || d.AllowHuman || d.AllowMachine || !d.EvalOnly || !d.Restricted || d.TextWithheld != "restricted" {
			t.Fatalf("status %s: %+v", st, d)
		}
	}

	nc := open
	nc.Registry = []Registry{{SourceID: "cdli", Project: "good/proj", Status: "review", Flags: "NC-wording"}}
	nc.LicenceStatus = "review"
	d = DecideText(nc)
	if d.AllowATF || !d.EvalOnly {
		t.Fatalf("NC-wording: %+v", d)
	}

	ncsrc := open
	ncsrc.SourceLicense = "CC BY-NC-SA 4.0"
	ncsrc.LicenceStatus = "approved"
	ncsrc.Registry = []Registry{{SourceID: "cdli", Project: "good/proj", Status: "approved"}}
	d = DecideText(ncsrc)
	if d.AllowATF || !d.Restricted || d.TextWithheld != "restricted" {
		t.Fatalf("source NC license: %+v", d)
	}

	// Approved registry on a different project must not leak onto this text.
	other := open
	other.Project = "good/proj"
	other.Registry = []Registry{{SourceID: "cdli", Project: "other/proj", Status: "excluded", Flags: "NC-wording"}}
	d = DecideText(other)
	if !d.AllowATF || d.EvalOnly {
		t.Fatalf("unrelated registry row: %+v", d)
	}
}

func TestEnglishLang(t *testing.T) {
	for _, l := range []string{"", "en", "EN", "eng", "english", "en-US"} {
		if !EnglishLang(l) {
			t.Errorf("EnglishLang(%q)", l)
		}
	}
	for _, l := range []string{"de", "fr", "akk", "sux"} {
		if EnglishLang(l) {
			t.Errorf("EnglishLang(%q) should be false", l)
		}
	}
}
