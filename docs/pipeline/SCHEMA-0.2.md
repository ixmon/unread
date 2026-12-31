# unread-artifact/0.2

Schema: `schema/unread-artifact-0.2.schema.json` (JSON Schema 2020-12, strict). The 0.1 schema stays in `schema/` and is still used for 0.1 records. `validate_artifact.py` reads each record's own `schema` field and picks the matching schema, so 0.1 and 0.2 records can sit in one directory.

## What changed from 0.1

| Area | 0.2 |
|---|---|
| Identifiers | `identifiers[]` of `{scheme, value, role, source, note}` replaces the 0.1 dictionary. Roles: primary, alt, crosswalk. Duplicates are an error (R7). Greek schemes include `cts-urn`, `tlg`, `ldab`, `dclp`, `isicily`, `edr`, `edh` beside `tm` and the cuneiform schemes. |
| Joins | `joins[]` of `{kind, artifact or inventory, source, note}`. `direct` is `+`, `indirect` is `(+)`, `unspecified` is a migrated 0.1 join. A join to an artifact that is not in the set uses `inventory`. |
| Dates | `context.dates[]` of `{kind, from, to, precision, certainty, iso_from, iso_to, text, basis}`: day-precision HGV dates and "mentioned" dates fit. |
| Places | `place` carries `ids`, `level` and `part_of`, so Pleiades/TM hierarchies fit. |
| Record type | `record_type: "sentence"` makes `object` optional (TLA sentence rows). `record_type: "work"` does the same for a literary work that may span several artifacts. |
| Text | `unit` (line, sentence, section, ...), `role`, `parts[]` (tree via `parent`, optional `artifact` and `hand`), `hands[]`, `apparatus[]`. `section` is for literary divisions (book, chapter, Stephanus page). |
| Lines | `part`, `hand`, `cont` (line continues a word from the previous line, `lb break=no`), `witness[]`, `lang`, `forms{}` (parallel forms: cuneiform, hieroglyph, ...), `tokens[]` (form, span, lemma, pos, gloss, lang, class, note), `reg[]` (orig/reg and sic/corr pairs with span). |
| Damage/markup spans | New kinds: `supplied`, `implied`, `unreadable`, `gap`, `expanded`, `added`, `deleted`, `erased`, `surplus`, `numeral`, `formatted`, `foreign`. New properties: `place` (added/deleted/erased only), `quantity`, `unit`, `certainty`, `at_least`, `reason`, `value`, `render`, `resp`, `lang`, `note`. |
| Apparatus | Entries `{line, span, type, lem, readings, text, lang, resp}`: app, note, vacat, paragraphos, symbols, hand shifts, footnotes. |
| Translations | `status` (complete, partial, pointer...), `derived_from` (another translation of the same text), `pivot_lang`, `pointer` (stub translations without lines), contributor objects `by[] {name, role, kind}`, optional `covers[]` of artifact IDs when one translation spans several papyri. |
| Encoding | `encoding.format` adds `aoxml` and `tla-json` next to the 0.1 values (`epidoc` and `atf` were already there). |
| Rights | `rights.license_url` and `rights.license_evidence {scope, text, sha256, where, file_sha256, url}`. `rights.license_statements[]` stores every statement that applies (id, where, text, role) — for TLHdig, both Zenodo CC BY 4.0 and the hethport.net footer CC BY-SA 4.0. `rights.release_terms` is the reading used when releasing or deriving a work (`license`, `share_alike`, `attribution_required`); for TLHdig this is the stricter of the two (CC BY-SA 4.0 plus attribution). Optional `rights.basis_year` is the print-edition year used for public-domain tier checks. |
| Sources | Registry rows add `train_grant_scope`, `train_approved_by`, `train_approved_on`, `train_approval_note`, `attribution_must_include`, `share_alike`, `citation`, and `record_must_carry` (the statements and release terms every record from that source must carry). `snapshot` may also carry `manifest`, `manifest_sha256`, `file_count`, `commit`, `doi`, `version`, `published`. File-hash manifests live in `data/pipeline/manifests/`. |

## New validator rules

**R6, licenses and attribution travel with the record.**
- Every CC BY or CC BY-SA rights object needs its own `attribution`. It must still contain every `attribution_must_include` string of its source (so a rewrite cannot drop the credit).
- `train` on a CC BY (non-SA) field needs `license_evidence`: the grant as written in the record. The text must hash to `sha256`, name the license ("Attribution 3.0", "by/3.0"...), and when `where` starts with `encoding` it must occur verbatim in the stored encoding. Otherwise `file_sha256` must match a provenance entry of that source.
- `scope: record` means the grant is in the data record's own header. `scope: dataset` means only the dataset-level deposit says it, and is accepted only for sources whose registry row has `train_grant_scope: dataset` (TLHdig). A source with `train_grant_scope: record` (papyri.info) keeps any field without its own license line at eval/display/link.
- The source needs `train_approved: true` in the registry. Registry rows with `train_approved: true` need approver, date, scope, attribution and `train` in `allowed_use`.
- When the source has `record_must_carry` (TLHdig): every rights object lists both required `license_statements` (matching id, and `where` / `text` containing the required substrings) and `release_terms` matching the source (for TLHdig: `CC-BY-SA-4.0`, `share_alike: true`, `attribution_required: true`). A registry row whose `license.other_statements` use a different id than the primary license must itself have `record_must_carry`.
- When the source has `record_must_carry` (TLHdig): every rights object lists both required `license_statements` (matching id, and `where` / `text` containing the required substrings) and `release_terms` matching the source (for TLHdig: `CC-BY-SA-4.0`, `share_alike: true`, `attribution_required: true`). A registry row whose `license.other_statements` use a different id than the primary license must itself have `record_must_carry`.
- CC BY-SA and public-domain fields do not need evidence (R1 already allows train); NC, ND, custom, unknown follow R1 unchanged.

**R7, structure.**
- `reg`, `tokens` and apparatus spans lie inside the line, and `orig` / token `form` equal the line text at that span.
- `part`, `hand`, `witness` resolve; part tree has no loops; hands referenced by parts exist; witnesses are listed in `text.witnesses`.
- Gap needs `quantity` or `certainty: unknown`; `place` only on added/deleted/erased; numeral needs `value`.
- Sentence text has exactly one line; no duplicate identifiers; no self-join.
- `translation.covers`, when present, lists `ua:artifact:…` IDs.
- Translation: pointer translations have `pointer` and no lines; a status other than pointer needs lines; `derived_from` names another translation of the same text.

R1 to R5 are unchanged.

## Migration from 0.1

`python3 scripts/pipeline/migrate_artifact.py OUT_DIR FILE...` converts 0.1 files to 0.2 and validates before writing:
- identifier dictionary becomes `identifiers[]` with no invented roles;
- joins become `kind: unspecified`;
- a note is added to the record saying it was migrated.

No field is invented and no license is upgraded. A 0.1 file whose rights lack what R6 demands fails the migration with the R6 message. That is expected: the 20 Greek pilot 0.1 files (`work/artifacts/greek-pilot/artifacts/greek-tm-*.json`) have `lines_rights.attribution` rewritten to "Normalized from ...", so they fail R6. Regenerate those from source with `epidoc_to_artifact.py` instead of migrating them.

## Tools

| Tool | Use |
|---|---|
| `scripts/pipeline/validate_artifact.py` | validate (`FILES`, `--check-registry`, `--selftest GOOD_FILE`); `--schema` overrides the auto pick |
| `scripts/pipeline/migrate_artifact.py` | 0.1 to 0.2 |
| `scripts/pipeline/epidoc_to_artifact.py` | EpiDoc (DDbDP + HGV + translations) to 0.2 |
| `scripts/pipeline/tla_tlhdig_to_artifact.py` | TLA sentence rows and TLHdig AOxml to 0.2 |
| `scripts/pipeline/attribution_list.py` | model-card attribution list and eval-only list |
| `scripts/pipeline/cuneiform_to_artifact.py` | CDLI ATF to 0.1 (unchanged; not yet ported) |
