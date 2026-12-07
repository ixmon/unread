# 0.2 converter results (2026-12-06)

Inputs: papyri/idp.data commit `41eac595d60a0672f8ae70f138db0bf2621794ed` (20 Greek papyri, same TM numbers as the pilot), three TLA sentence rows (one per pilot set, same selection rule as the pilot), three TLHdig Beta 0.4 files (`KBo 51.101+`, `KUB 19.49+`, `KUB 30.16+`). Output (not committed; rebuildable): `work/artifacts/v0.2/`. Nothing here is a training build.

## Counts

| Set | Requested | Converted | Validation pass | Validation fail | Failures by reason |
|---|---|---|---|---|---|
| Greek papyri (DDbDP + HGV + translations) | 20 | 20 | 20 | 0 | none |
| TLA sentence rows (Earlier, Late, Demotic) | 3 | 3 | 3 | 0 | none |
| TLHdig composites | 3 | 3 | 3 | 0 | none |
| TLHdig piece stubs (from AO:Manuscripts) | 34 | 34 | 34 | 0 | none |
| **Total 0.2 artifacts** | **60** | **60** | **60** | **0** | none |

Same 60 artifact count as the 0.1 pilot (20 + 3 + 3 + 34). The converters run the validator on every record and fail the record, not the batch, on an error.

Other checks:
- 0.1 records still validate with the new validator: 66 of 66 PASS (6 `work/artifacts/P*.json` + 60 greek-pilot). Registry check OK.
- Self-test: 21 of 21 on a 0.1 sample, 43 of 43 on that sample migrated to 0.2 (the 22 extra are the R6/R7 cases).
- Migration 0.1 to 0.2: 6 of 6 `P*.json` and the 40 non-papyri pilot artifacts (3 TLA, 3 TLH composites, 34 stubs) migrate and validate (46 OK). The 20 Greek pilot files fail migration with R6 (`lines_rights.attribution` was rewritten in the pilot to "Normalized from the DDbDP edition ..." and no longer contains "Duke Databank of Documentary Papyri"). That is the new rule working; regenerate those with `epidoc_to_artifact.py` (done above).

## Greek (20 papyri)

717 lines, 3,335 damage/markup spans, 121 regularization pairs, 148 apparatus entries, 42 hands, 41 parts.

Lossy (information not carried into the structured fields; the raw EpiDoc is kept in `encoding.body`, so nothing is gone from the record):
- `abbr`/`expan` nesting flattened to a single `expanded` span: 549 spans (18 texts)
- `certainty` element dropped (with its `match` and `locus` attributes): 1
- `add place` value outside the schema's list, stored as `other`: 1
- one translation whose `(n)` markers could not be resolved to lines, stored as whole-text alignment: 1

Source gaps (limits of the source files, not conversion loss):
- 21 translation files with no license line (15 texts)
- 19 translations with no `(n)` line markers
- 16 translator credits missing in the file (9 texts)
- 6 duplicate printed line numbers (3 texts)
- 2 joins known only as inventory strings
- 2 `num` elements with no `value` attribute (value taken from the text)

## TLA (3 sentence rows)

Token layer complete (transliteration, lemma id kept in `note`, UPOS, gloss; array lengths aligned in all 29,762 rows of the three sets). Lossy: Gardiner `<g>` codes kept inline in the hieroglyph string (2 rows), TLA `$...$` markup kept inside the German text (1 row). Source gaps in every row: no row ID, no object/text/position, German only; translator not named in 2 of 3 rows (the Demotic row has authors, three contributors).

## TLHdig (3 files, 34 pieces)

| File | Lines | Tokens | Pieces | Direct `+` | Indirect `(+)` | Damage spans | Apparatus |
|---|---|---|---|---|---|---|---|
| KBo 51.101+ | 94 | 522 | 12 | 5 | 6 | 621 | 197 |
| KUB 19.49+ | 183 | 1,441 | 11 | 10 | 0 | 1,153 | 220 |
| KUB 30.16+ | 173 | 773 | 11 | 10 | 0 | 698 | 199 |

Every line carries its raw AOxml fragment (`line.atf`, aligned to the XML 1:1) and its cuneiform Unicode string (`forms.cuneiform`). Lossy: one `materlect` element not mapped (KUB 30.16+). Source gaps: no translations, no date or findspot; in KUB 30.16+ the manuscripts list carries `(+)` inside five publication names while the marker after `{€n}` says `+`. The marker after `{€n}` is used and the conflict is recorded.

## Rights outcome

Fields with a CC BY or BY-SA license: 145. Allowed for training: 55 (papyri.info DDbDP 40, papyri.info translations 9, TLHdig 6). Eval-only: 30, of which 21 are papyri translation fields with no license line (listed in `eval-only.md`) and 9 are TLA fields (source not approved for training).

The 21 papyri translation files without a license line belong to 15 texts, TM 20910, 27663, 18220, 16831, 30422, 32868, 31395, 16832, 22194, 17687, 26918, 16223, 20767, 17632, 16818. Of those, 11 have no trainable translation at all (the remaining four, 18220, 16831, 30422, 16832, each have one licensed file and one unlicensed one; those other files are listed). HGV metadata has no license line in any file and stays eval/display/link.

Attribution list for the model card: `data/pipeline/ATTRIBUTION.md` (TLHdig, papyri.info DDbDP/HGV/translations, KASKAL with DOIs and links).

## Provenance pin (2026-12-06, 8:33 PM ET)

Hayden confirmed (relayed by The Golden Age, going with Musashi's recommendation) that the Zenodo dataset licence (CC BY 4.0, DOI 10.5281/zenodo.24373727, Beta 0.4) covers every TLHdig file, so `train_grant_scope=dataset` is finalized as approved. Conditions: both licence statements are stored on each TLHdig record, and `release_terms` are the stricter reading (CC BY-SA 4.0 share-alike plus attribution to TLHdig). The validator enforces those fields via `record_must_carry` on `ua:src:tlhdig-0.4`.

Per-file sha256 manifests (referenced from the registry snapshot) are in `data/pipeline/manifests/`:

- TLHdig Beta 0.4: 24,324 files from the extracted Zenodo deposit (547 `.DS_Store` files omitted). Zip sha256 `3ec8ca10fde9d73106310f346b1790bf11ce538bcf855721cd75fa92b2d0f798`.
- papyri.info `idp.data` commit `41eac595d60a0672f8ae70f138db0bf2621794ed`: 144,008 files. Train is still allowed only when the record's own license line carries the grant.

## How the 0.2 schema held up in this stress test

This pass is an ingestion-pipeline test (does the schema work?), not a model-building pass. The 60 converted records (20 Greek papyri, 3 TLA sentence rows, 3 TLHdig composites, 34 piece stubs) all validate, as do the 66 existing 0.1 records under the same validator.

**What fit cleanly.** The identifiers array and typed joins (`direct` `+` vs `indirect` `(+)`) absorbed the TLHdig manuscript lists and the DDbDP/HGV/TM/APIS crosswalk without inventing fields. Parts, hands, witnesses and `line.cont` mapped the Greek multi-column/multi-hand papyri and the TLHdig fragment tree. Parallel `line.forms` held hieroglyph strings and cuneiform Unicode next to the transliteration. The optional token layer held TLA lemma/UPOS/gloss and TLHdig word spans with aligned forms. `record_type: sentence` made TLA rows legal without inventing an object. `encoding.format` values `epidoc`, `aoxml` and `tla-json` kept the raw source in `encoding.body`, so every lossy mapping below is still recoverable. Damage kinds (broken, damaged, erased, gap with quantity/unit/certainty, expanded, numeral, formatted, foreign, added/deleted) and apparatus entries covered the bulk of EpiDoc and AOxml markup (see kept-item counts in the converter results). Translation `status`, pointer stubs, `derived_from` and contributor objects handled the mixed papyri translation files. License evidence plus `train_grant_scope` correctly left unlicensed papyri translations and all HGV metadata at eval/display/link, and (once approved) allowed TLHdig train at dataset scope. 0.1 records kept validating unchanged.

**What needed workarounds or was lossy.** Greek `abbr`/`expan` nesting was flattened to a single `expanded` span (549 times). One `certainty` element (and its `match`/`locus` attributes) was dropped. One `add@place` value outside the schema's list was stored as `other`. One translation whose `(n)` markers could not be resolved was stored as whole-text alignment. TLA rows have no stable sentence ID or object, so the converter uses a sha256 prefix plus a jsonl row index, and Gardiner `<g>` codes and `$...$` markup stay inline rather than parsed. TLHdig has no translations, dates or findspots in the deposit; one `materlect` element was not mapped; five join markers in KUB 30.16+ disagree between the publication name and the marker after `{€n}` (the `{€n}` marker is used and the conflict is recorded as a gap). Determinatives are wrapped with `°` in the transliteration so they remain visible as `formatted` spans. Clause breaks become apparatus type `other`. Migrating the 20 Greek 0.1 pilot files fails R6 because the pilot rewrote `lines_rights.attribution` — the right fix is to regenerate, not to loosen the rule. Dual-licence and `release_terms` had to be added to the 0.2 schema in this pass (optional fields, required by the validator only for sources with `record_must_carry`) so TLHdig records can carry both statements without a 0.3 bump.

**Suggestions for 0.3.** Nested `abbr`/`expan` (or a recursive `expanded` span) so the flattening can go. A first-class `certainty` attachment on a span or a line, including `match`/`locus`. A `materlect` / phonetic-complement kind (or a `class` on tokens). A place to record conflicting join evidence instead of picking one marker and noting a gap. Stable TLA sentence identifiers if the source ever provides them, and parsed hieroglyph tokens. Encoding-format-specific extension objects (epidoc, aoxml) so rare attributes do not have to be either flattened or dropped. None of these block ingestion or the later model-building pass.

## To-dos for the model-building pass

These are **not** done in this pass (Hayden, 8:34 PM ET: this pass is only an ingestion-pipeline stress test). They belong to a later model-building pass, which also must not start training or build a training mix until Hayden approves a separate experiment against a control.

1. **Freeze a TLHdig held-out set, split by tablet.** Group by manuscript so all fragments and joins of one manuscript stay on one side (using the join information). Where duplicates of a CTH composition exist, keep the whole CTH composition on one side. Pick a reasonable held-out size and state why. Make the split deterministic (seeded, documented). Store IDs and hashes in a frozen manifest. Use the same approach for the papyri.info train-eligible set if that is straightforward; otherwise record why not.
2. **Overlap check.** Compare the new held-out set (and the TLHdig / papyri train-eligible pool) against every existing frozen held-out set in the repos (the 965-line gate, the confirm split, the fair-eval sets, `test_site_final`, and others) by tablet ID and normalized text hash. `test_site_final` may be touched only for ID and hash checks, never scored or inspected. The confirm split must not be scored. Do not commit `runs/fair-eval-v1/pairs.json` or `analysis.json`. Report overlap counts per set and resolve any overlaps by moving items out of the train pool.

