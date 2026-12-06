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
