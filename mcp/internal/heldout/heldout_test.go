package heldout

import (
	"os"
	"path/filepath"
	"testing"
)

func TestRefuseContentFile(t *testing.T) {
	dir := t.TempDir()
	content := filepath.Join(dir, "test_site_final.json")
	if err := os.WriteFile(content, []byte(`{"pairs":[{"english":"zzz-secret-content-file"}]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := RefuseContentPath(content); err == nil {
		t.Fatal("expected refusal")
	}
	link := filepath.Join(dir, "blocked_alias.json")
	if err := os.Symlink(content, link); err != nil {
		t.Fatal(err)
	}
	if err := RefuseContentPath(link); err == nil {
		t.Fatal("symlink to test_site_final.json must be refused")
	}
	ok := filepath.Join(dir, "blocked_tablets.json")
	if err := os.WriteFile(ok, []byte(`{"test_site_final":["ZZ-1"]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := RefuseContentPath(ok); err != nil {
		t.Fatal(err)
	}
}

func TestLoadIDsOnly(t *testing.T) {
	dir := t.TempDir()
	gate := filepath.Join(dir, "fair_split.json")
	if err := os.WriteFile(gate, []byte(`{
		"splits": {"60_40": {
			"gate_ids": ["fair:1", "zzz-secret-gate-pair"],
			"gate_tablets": ["ZZ-GATE-1"],
			"confirm_tablets": ["ZZ-CONFIRM"],
			"english": "zzz-secret-eval-english",
			"atf": "zzz-secret-eval-atf"
		}}
	}`), 0o644); err != nil {
		t.Fatal(err)
	}
	ids, err := LoadGateTablets(gate)
	if err != nil {
		t.Fatal(err)
	}
	if len(ids) != 1 || ids[0] != "ZZ-GATE-1" {
		t.Fatalf("gate ids %v", ids)
	}

	val := filepath.Join(dir, "val_mix.json")
	if err := os.WriteFile(val, []byte(`{"pairs":[{
		"atf":"zzz-secret-eval-atf","english":"zzz-secret-eval-english",
		"tablet":"ZZ-VALMIX-1",
		"prov":{"text_id":"zzz-secret-prov-id","canonical_id":"zzz-secret-prov-id"}
	}]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	ids, err = LoadPairTablets(val)
	if err != nil {
		t.Fatal(err)
	}
	if len(ids) != 1 || ids[0] != "ZZ-VALMIX-1" {
		t.Fatalf("pair ids %v", ids)
	}

	blocked := filepath.Join(dir, "blocked_tablets.json")
	if err := os.WriteFile(blocked, []byte(`{"note":"ids","gate":["ZZ-OTHER"],"test_site_final":["ZZ-FINAL-1"]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	ids, err = LoadTestSiteFinal(blocked)
	if err != nil {
		t.Fatal(err)
	}
	if len(ids) != 1 || ids[0] != "ZZ-FINAL-1" {
		t.Fatalf("final ids %v", ids)
	}

	obj := filepath.Join(dir, "blocked_obj.json")
	if err := os.WriteFile(obj, []byte(`{"test_site_final":{"ids":["ZZ-A","ZZ-B"]}}`), 0o644); err != nil {
		t.Fatal(err)
	}
	ids, err = LoadTestSiteFinal(obj)
	if err != nil {
		t.Fatal(err)
	}
	if len(ids) != 2 {
		t.Fatalf("object form %v", ids)
	}
}

func TestAuthorRules(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "authors.txt")
	if err := os.WriteFile(path, []byte("# comment\nsubstr zzbannedcredit\nword seal\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	rules, err := LoadAuthorRules(path)
	if err != nil {
		t.Fatal(err)
	}
	if len(rules) != 2 || rules[0].Pattern != "zzbannedcredit" || rules[1].Mode != "word" {
		t.Fatalf("%+v", rules)
	}
}
