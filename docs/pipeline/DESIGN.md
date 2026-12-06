# Unread Atlas multi-culture pipeline: design

> Status 2026-12-06: the 0.2 schema, validator, converters and rights rules are described in `SCHEMA-0.2.md`; results in `RESULTS-0.2.md`. This document describes 0.1 and the original design.

Status: draft v0.1, 2026-12-05. Uncommitted. Covers the pipeline, the artifact record format, the
rights rules, and one-page triage cards for five candidate cultures. Everything here is a plan; the
only code that exists is the cuneiform pilot listed in section 10.

Files that go with this document:

| File | Purpose |
| --- | --- |
| `schema/unread-artifact-0.1.schema.json` | JSON Schema (draft 2020-12) for the artifact record and the source-registry row |
| `data/pipeline/source-registry.json` | Source registry (two rows so far: CDLI and the d871547 machine-draft model) |
| `scripts/pipeline/validate_artifact.py` | Schema check plus the rule checks in section 5 (`--selftest` proves each rule fires) |
| `scripts/pipeline/cuneiform_to_artifact.py` | Converts packaged cuneiform tablets in `data/texts/` into artifact records |
| `work/artifacts/*.json` | Six converted sample tablets |

## 1. Shape of the pipeline

One pipeline, one small adapter per culture. A culture runs on one of two tracks.

- **Translation track**: the script is read and there is parallel text to learn from (cuneiform
  Sumerian and Akkadian, Greek documentary papyri, Egyptian via the German-annotated TLA sentences).
- **Analysis track**: the script is undeciphered (Indus, Proto-Elamite). There is nothing to train a
  translation model on, so the track ends in sign statistics, clustering, and a reader that shows
  the signs. No machine translation is produced and none is claimed.

```mermaid
flowchart LR
  A[1 Triage] --> B[2 Source registry]
  B --> C[3 Acquire]
  C --> D[4 Normalize]
  D --> E[5 Lexicon and glosses]
  D --> F[6 Translation inventory]
  E --> G{Deciphered?}
  F --> G
  G -- yes --> H[7 Splits and gate set] --> I[8 Model] --> J[9 Machine drafts]
  G -- no --> K[8b Sign statistics and clustering]
  J --> L[10 Reader]
  K --> L
  L --> M[11 Wiki]
  M --> N[12 Publish and metrics]
```

| # | Stage | Input | Output | Done when |
| --- | --- | --- | --- | --- |
| 1 | Triage | Public sources | One-page card (section 8) | Card has a go / wait call and every claim is marked verified or unverified |
| 2 | Source registry | Card | One registry row per source (section 4) | License read at the source and dated; allowed uses set |
| 3 | Acquire | Registry row | Raw snapshot under a dated folder, never edited, plus its SHA-256 | Hash and retrieval date recorded; one scraper or downloader per source |
| 4 | Normalize | Snapshot | `unread-artifact/0.1` records (section 3) | Records validate; original encoding is stored verbatim next to the normalized lines |
| 5 | Lexicon and glosses | Records | Per-language sign list, dictionary, name list, linked to corpus words | Each linked word cites its lexicon source |
| 6 | Translation inventory | Records | Aligned human translations (with license) and a list of untranslated texts | Untranslated texts are the target list; human and machine are never mixed |
| 7 | Splits and gate set | Aligned pairs | Locked held-out lines and leakage report (section 6) | Gate lines frozen before any training |
| 8 | Model | Train-licensed pairs only | One fine-tuned model per language, labeled with version | Passes the gate before any confirm-split scoring |
| 8b | Sign statistics | Records | Frequency, position, n-gram, clustering and comparison tables | Reproducible from the records |
| 9 | Machine drafts | Untranslated texts + model | `kind: machine` translations with `model@version` | Each carries the label from section 7 |
| 10 | Reader | Records, drafts | One page per text: signs, transliteration, human translation, labeled draft, damage drawn in | Damage spans render; rights decide what shows |
| 11 | Wiki | Corpus + cited sources | Articles with confidence labels (likely, debated, long shot) | Speech-bleed check passed |
| 12 | Publish and metrics | Reader, wiki | Preview first, then live, with visitor tracking per tradition | Explicit sign-off before live |

Cross-cutting rules that apply to every stage:

- Nothing is published, uploaded, committed, or promoted without sign-off. Preview first.
- Raw snapshots are never edited. Every record field traces to a snapshot hash.
- Every field carries its own license and permitted uses (section 5).
- One culture is added at a time, each with its own gate set. No culture shares a model with another
  until a mixed model has beaten the single-language one on that language's own gate set.

## 2. Tracks, side by side

| | Translation track | Analysis track |
| --- | --- | --- |
| Entry test | Readable script and at least a few thousand aligned lines under train-allowed licenses | Undeciphered, or no usable parallel text |
| Stages used | 1 to 12 | 1 to 8b, then 10 to 12 |
| Model | Fine-tuned translator, one per language | Statistical tools, no translator |
| Outputs shown | Human translation where licensed, labeled machine draft, damage | Signs, positional tables, concordances, comparison charts |
| Claims allowed | "Machine draft", with coverage and confidence | "Pattern", with the debate stated; never "reads" or "translation" |
| Pilot candidates | Greek documentary papyri | Proto-Elamite |

A script moves from analysis to translation only when a published decipherment is accepted and open
parallel text exists; that is a new triage card, not an automatic switch.

## 3. Artifact record (`unread-artifact/0.1`)

The artifact (tablet, papyrus, seal) is the top-level record and texts sit inside it. One artifact
can carry several texts (a bilingual, a sealed envelope). One text can span several joined fragments
held in different museums (`text.witnesses`, `joins`, `object.fragments`).

The format stays thin. It points at existing standards instead of inventing new ones: IIIF for
images, Pleiades and GeoNames for places, and a mapping to Linked Art later if museums want to
ingest the data.

Top-level fields:

| Field | Content |
| --- | --- |
| `schema`, `id` | `unread-artifact/0.1`; `ua:artifact:<slug>` |
| `identifiers` | CDLI P-number, museum numbers, publication, TM/TLA numbers, any other external ID |
| `object` | type, material, dimensions, `fragments` (piece names when a join has no records of its own) |
| `joins` | Artifact IDs this one physically joins |
| `context` | findspot (`name`, `modern_name`, `pleiades`, `geonames`, `lat`, `lon`), period, `date_range` (signed years), `date_point` |
| `images` | IIIF `info.json` or manifest URL, or a plain URL; `view`; credit; `rights` |
| `metadata_rights` | License and uses for the catalogue fields above |
| `texts[]` | `language` (ISO 639-3), `script` (ISO 15924), `genre`, `encoding`, `lines`, `lines_rights`, `annotations`, `translations` |
| `provenance[]` | `field`, `source`, `retrieved`, `sha256`, `snapshot` path; `retrieved_basis` if the date is not a logged retrieval |
| `references[]` | edition, catalogue, commentary, photo, or online record, with URL or DOI |

Inside a text:

- **`encoding`** holds the original encoding exactly as received (`format`: `atf`, `epidoc`, `mdc`,
  `tei`, `unicode`, `json`, `other`), its `sha256`, and its own `rights`. The validator re-computes the
  hash, so the verbatim rule is checked.
- **`lines`** are our normalized view: stable `id` (`l0001`), printed number `n`, `surface`, `column`,
  `translit` with editorial marks removed, the verbatim line in `atf`, and `damage` as stand-off
  spans `[start, end)` over `translit`. Damage kinds: `broken`, `damaged`, `uncertain`, `corrected`,
  `collated`, `erroneous`, `supplied`, `implied`, `unreadable`. ATF marks map directly
  (`[ ]`, `#`, `?`, `!`, `*`, `<< >>`, `< >`, `<( )>`, `x`). Leiden conventions (Greek) and Egyptian
  markup map onto the same set; the mapping tables for those belong in each culture's adapter.
- **`annotations`** keep state lines (`$ beginning broken`) and comments (`# ...`) with a `before`
  pointer to the next line.
- **`translations[]`** are separate entries with `kind` `human` or `machine`, never merged into one
  field. A human entry names `by` and has no `model`. A machine entry needs `model` as `name@version`,
  may carry `confidence`, `prompt`, `generated`, `coverage`, and a public `label`, and may not name a
  human translator. Each entry aligns by line ID, and one entry can cover several source lines
  (`refs: ["l0004","l0005"]`), so multi-line pairs stay N-to-N.
- **Sources are separate records.** Records point at them by `ua:src:<slug>`; the validator fails any
  unresolved ID. A license change is made once, in the registry.

Short example (abridged from `work/artifacts/P236901.json`):

```json
{
  "schema": "unread-artifact/0.1",
  "id": "ua:artifact:cdli-P236901",
  "identifiers": {"cdli": "P236901", "publication": "TBP 44", "cdli_designation": "K 8730 + 79-7-8, 107"},
  "object": {"type": "tablet", "fragments": ["K 8730", "79-7-8, 107"]},
  "context": {"findspot": {"name": "Nineveh", "modern_name": "Kuyunjik", "lat": 36.36, "lon": 43.15},
              "period": "Neo-Assyrian (ca. 911-612 BC)", "date_range": [-911, -612]},
  "metadata_rights": {"license": "CDLI-terms", "use": ["eval", "display", "link"], "source": "ua:src:cdli"},
  "texts": [{
    "id": "ua:text:P236901.1", "language": "akk", "script": "Xsux",
    "encoding": {"format": "atf", "body": "&P236901 = ...", "sha256": "...", "source": "ua:src:cdli",
                 "rights": {"license": "CDLI-terms", "use": ["eval", "display", "link"]}},
    "lines": [{"id": "l0001", "n": "1", "translit": "...kala zarah2 dib_-su", "atf": "...dib_-su#",
               "damage": [{"span": [69, 71], "kind": "damaged", "text": "su"}]}],
    "translations": [{"id": "mt-d871547", "lang": "en", "kind": "machine",
                      "model": "atf-to-english@d871547f92875415dbbc7f4a37fd65e35f8ac97d",
                      "coverage": {"translated": 48, "total": 62},
                      "lines": [{"refs": ["l0001"], "text": "..."}]}]
  }],
  "provenance": [{"field": "texts[0].encoding", "source": "ua:src:cdli", "retrieved": "2026-10-09",
                  "sha256": "...", "snapshot": "data/texts/P236901.json"}]
}
```

## 4. Source registry

One row per source, in `data/pipeline/source-registry.json`, validated against `$defs/source`.

| Field | Meaning |
| --- | --- |
| `id` | `ua:src:<slug>`, referenced by artifacts |
| `name`, `type`, `publisher` | What it is. Types: corpus, catalogue, translation, lexicon, sign-list, image, model, bibliography |
| `url` | Where it lives |
| `license` | `id` (SPDX-style or `CDLI-terms`, `public-domain`, `unknown`), `url`, a one-line `text` of what the source says, `verified`, `verified_on` |
| `attribution` | The exact credit line we must show |
| `allowed_use` | Subset of `train`, `eval`, `display`, `link` |
| `status` | `approved`, `eval-only`, `display-only`, `link-only`, `unreviewed`, `blocked` |
| `train_approved` | Required before `train` on a CC BY source: sign-off that the attribution duty is met |
| `retrieved`, `snapshot` | Retrieval date; snapshot `path` and `sha256` (hosted model revisions may omit the hash and record the revision in a note) |
| `languages`, `cultures`, `notes` | Scope and anything a reviewer needs |

A source starts as `unreviewed` with `allowed_use: ["link"]` and moves up only after the license is
read at the source. `verified: false` means the statement was not read at the source on the date
given.

## 5. License and use rules

These are the cuneiform rules, adopted as the default for every culture.

Allowed for training: CC BY-SA, CC0, public domain, and CC BY 4.0 only from sources signed off in the
registry (`train_approved: true`), always with attribution. Anything else is not train data.

| License class | Examples | Allowed `use` |
| --- | --- | --- |
| Public domain, CC0, CC BY-SA | `CC0-1.0`, `CC-BY-SA-4.0`, `public-domain` | train, eval, display, link |
| CC BY | `CC-BY-4.0`, `CC-BY-3.0` | the same, but `train` needs `train_approved` on the source |
| Custom terms | `CDLI-terms` | eval, display, link (not train until reviewed) |
| NC without ND | `CC-BY-NC-4.0` | eval, link (NC material is evaluation only) |
| ND, with or without NC | `CC-BY-NC-ND-4.0` | link only |
| Unknown | `unknown` | link only |

Hard exclusions, enforced by the validator and by `status: blocked` in the registry:

- ETCSL text, and anything linked to or composited from it.
- eBL text. eBL material is not republished.
- SEAL, AkkLove, and Wasserman (CC BY-NC-ND): never trained on, never shown.
- Output of any NC-trained model, the B2c model, and the `t5large-B4-splice-v3` hybrid.
- Pirate sites.
- Copyrighted articles and editions: link and cite, never copy their text.

What the validator checks (exit code 1 on any failure):

1. **R1** A rights object lists only uses its license class allows (table above). `train` on NC, ND,
   unknown, or custom licenses fails; `train` on CC BY needs `train_approved`.
2. **R2** Every rights object resolves to a registry source, uses stay inside that source's
   `allowed_use`, and a blocked source cannot back any field.
3. **R3** A machine translation needs `model@version`, may not list `train`, and may not come from a
   never-use model. A human translation may not carry a model.
4. **R4** Every `ua:src:*` ID in the record exists in the registry.
5. **R5** Encoding hash matches the body; damage spans sit inside their line; translation refs point
   at real lines; IDs are unique; `provenance.field` paths exist; each encoding, translation, and
   image source has a provenance entry with date and hash.

## 6. Gate set and leakage rules

- **Lock first.** The held-out gate lines are chosen and frozen before any training data is
  assembled. Each language has its own gate set; no pooled number stands in for it.
- **Leakage checks** run by text ID and by near-duplicate text (normalized transliteration with
  damage marks removed; shared lines across joins, duplicates in other museums, and composite texts
  count as the same text). Overlap found later removes the line from training, never from the gate.
- **Gate lines are never trained on**, except in a clearly labeled throwaway leakage test.
- **Multi-line pairs stay N-to-N.** Alignment uses `refs` lists; a pair is split across train and
  gate only if all its lines go to the same side.
- **No peeking.** The final held-out site set is never scored or inspected; only ID and hash checks
  are allowed. The confirm split is scored only for a checkpoint that has passed its language's gate.
- **Training is opt-in.** No training round starts automatically, and an agent cannot approve one.
  GPU training needs explicit owner sign-off.
- **Eval-only material** (NC sources) may build evaluation sets but never training pairs, and
  evaluation sets built from it stay out of the training export.
- **Reporting** gives n, chrF/BLEU with a paired bootstrap interval for every slice, and lists
  placeholder and very short lines separately, as the cuneiform model card does.

## 7. Machine-draft labeling

- Every machine translation is its own `kind: machine` entry. It is never stored in a field that
  also holds, or is later overwritten by, a human translation.
- Required: `model` as `name@version`, `generated` date (with `generated_basis` when the date is a
  file date), `coverage` (translated of total lines), the public `label` ("Machine draft"), and
  rights that exclude `train`.
- Optional: `confidence` (0 to 1, only when the model actually produces a score), `prompt`.
- On the site the label sits directly with the text, never behind a hover; coverage is stated when
  it is partial ("48 of 62 lines").
- Machine drafts are never used as training targets, evaluation references, or sources for wiki
  claims. Articles use the likely, debated, and long shot confidence labels for interpretations.
- A new model version produces a new entry beside the old one. It does not replace it.

## 8. Triage cards

Each claim is marked **verified** (read at a source on 2026-12-05 or 2026-12-06), **secondary** (only
a third-party description), or **unverified** (not checked). Sizes are as published, and counts differ
by what is counted (texts, tablets, fragments, sentences).

### 8.1 Greek documentary papyri (papyri.info, EpiDoc) — translation track, go

| Item | Finding | Status |
| --- | --- | --- |
| Source | Papyri.info IDP data: [github.com/papyri/idp.data](https://github.com/papyri/idp.data) (DDbDP texts, HGV metadata and translations, DCLP literary papyri, APIS metadata) | verified |
| Format | EpiDoc XML (`DDB_EpiDoc_XML`, `HGV_meta_EpiDoc`, `HGV_trans_EpiDoc`, `DCLP`) | verified |
| License | CC BY 3.0, "with copyright and attribution to the respective projects" (repo README) | verified |
| Fit with our rules | CC BY 3.0 is not CC BY 4.0, so `train` needs an explicit sign-off first; per-translation terms inside HGV translations were not checked | verified (rule); unverified (per-file terms) |
| Size | DDbDP is "an electronic corpus of published Greek and Latin documents written on papyrus, ostraca, or wooden tablets" (papyri.info). 55,080 texts in an older review; 67,980 DDbDP XML files and 14,843 DCLP XML files in a third-party listing | text verified; counts secondary |
| Translations | HGV translations in English or German exist for some texts (`HGV_trans_EpiDoc`); how many texts have an English translation was not counted | folder verified; coverage unverified |
| Untranslated backlog | Many documents have Greek text and no English translation | unverified (no count) |
| Damage markup | Leiden conventions via EpiDoc elements; maps onto the damage kinds in section 3 | unverified (not re-checked) |
| Images | APIS holds images and metadata for some papyri; image terms are per holder | secondary |

Risks: sign-off on CC BY 3.0; translation licenses; Greek and Latin mixed in the same databank (the
adapter must split by language). Live site pages and counts could not be fetched by script (bot
check); read them in a browser before the data-acquisition step.

### 8.2 Egyptian (TLA, Manuel de Codage) — translation track via German, wait on pivot design

| Item | Finding | Status |
| --- | --- | --- |
| Source | Thesaurus Linguae Aegyptiae raw data, released as JSON and TEI/EpiDoc XML; Hugging Face sets such as `thesaurus-linguae-aegyptiae/tla-Earlier_Egyptian_original-v18-premium`, `tla-demotic-v18-premium`, `tla-late_egyptian-v19-premium` | verified |
| License | CC BY-SA 4.0 on the released sets. The publisher says "in der Regel CC BY-SA" and includes only texts whose authors agreed to that license | verified |
| Fit with our rules | CC BY-SA is train-allowed. The published subset is not the whole corpus, so it is a sample of what the editors hold | verified |
| Translations | Every sentence has a German translation; some also have English or French (TLA introduction). The HF premium sets are German | verified |
| Size | Earlier Egyptian original set: 12,773 intact sentences out of 55,026 in corpus v18. Demotic v18: bin "10K-100K" rows. Late Egyptian v19: bin "1K-10K" rows. The editorial system holds about 1.69 million lemma tokens; the legacy TLA had about 1.2 million by 2014 | verified (bins are Hugging Face size categories, not exact counts) |
| Manuel de Codage | The TLA introduction says a growing number of hieroglyphic and hieratic texts quote words as JSesh Manuel de Codage and Unicode. The Late Egyptian set we read shows Unicode hieroglyphs, transliteration, lemma IDs, POS, glossing, and German translation | verified |
| Translation direction | Training to German and handing off to English means a pivot; a German-to-English step is a second machine step and must be labeled as such | design note |
| Hieroglyph OCR | A separate project, not needed for the TLA text sets | design note |

Risks: pivot quality; the Egyptian side is well read already, so the "unread" value is mostly
making German scholarship reachable in English, plus Demotic and Late Egyptian texts.

### 8.3 Proto-Elamite (CDLI) — analysis track, go as the first analysis pilot

| Item | Finding | Status |
| --- | --- | --- |
| Script status | Largely undeciphered except numbers (Wikipedia). A decipherment was announced in 2020 (Desset); reception not checked. A March 2026 Zenodo preprint ("Reading Proto-Elamite") claims semantic readings for 272 signs; it was not evaluated and is treated as unreviewed | status verified; proposals unverified |
| Corpus size | "More than 1600 texts and fragments" (CDLI wiki, archived 2008); "just over 1,600 pieces, around 10,000 lines of text" (Englund 2004 chapter hosted by CDLI); mostly Susa (Louvre and National Museum of Iran) | verified (all are older sources) |
| In CDLI now | The preprint says 1,275 tablets are digitized in CDLI; Wikipedia says nearly 1,600 are online. The two disagree, and CDLI's own live count was not read | unverified |
| Signs | About 1,200 after recent collation, per the archived CDLI wiki page | verified (old page) |
| Format | CDLI ATF with proto-Elamite sign names; Unicode encoding is at proposal stage (Aug 2023, per Wikipedia) | status secondary |
| License | CDLI terms: text may be freely copied and re-used under fair academic practice with CDLI cited; images are non-commercial and belong to the holding institutions | verified |
| Fit with our rules | `CDLI-terms` is custom: eval, display, link. The analysis track does not need training rights, but sign-table releases should cite CDLI | verified |

Why first: it shares CDLI, ATF, and our reader with cuneiform, so only the sign list and statistics
stage are new.

### 8.4 Persepolis Fortification Archive, Elamite — translation track, wait on licensing

| Item | Finding | Status |
| --- | --- | --- |
| Source | Persepolis Fortification Archive Project, University of Chicago ISAC, editions and images in OCHRE | verified |
| Size | Elamite cuneiform pieces are the remains of about 15,000 to 18,000 original documents (ISAC). Hallock's 1969 edition has 2,087 Elamite texts. As of 2017: 2,284 published, about 2,550 more cited from Hallock's drafts, about 1,550 recorded since 2006 (Encyclopaedia Iranica). OCHRE states "editions of over 7,500 texts" without a date | verified (counts differ by date and definition) |
| Unpublished | Most of the archive is unpublished or published only as draft editions; a full edition of Hallock's papers by Henkelman is in preparation | verified |
| Format | OCHRE database records, not ATF. Whether a bulk export exists was not checked | unverified |
| License | No license statement found on the ISAC or OCHRE pages. Hallock's translations are published works and presumably copyrighted | unverified |
| Fit with our rules | Until a license is read, the source is `unreviewed`, link-only | rule |
| Parallel text | Hallock's English renderings are the obvious parallel text, and are likely not train-allowed. The Elamite lexicon is only partly understood | unverified |

Risks: licensing and no bulk export could block the translation track; the realistic first step is a
reader that links to OCHRE records, plus a request to ISAC about terms (draft only, sent by the owner).

### 8.5 Indus script — analysis track, separate statistics project

| Item | Finding | Status |
| --- | --- | --- |
| Script status | Undeciphered | verified |
| Corpus size | Mahadevan 1977: 2,906 legible inscribed objects (from 3,455 considered), 3,573 lines of text, 417 signs, average text length 5 signs, longest line 14 signs. About 3,700 objects across the three CISI volumes (Yadav et al.); about 10% growth since 1977. A figure of 4,000 to 5,000 inscriptions was not found in any source we read | verified (classic corpora); 4,000-5,000 unverified |
| Debate | Farmer, Sproat and Witzel (2004) argued the signs may not encode language; Rao et al., Science 324 (2009), "Entropic evidence for linguistic structure in the Indus script", argued the opposite. A rebuttal page by Rao exists. The 2004 paper was not opened; its description comes from the Science paper's introduction | Rao 2009 verified; Farmer 2004 secondary |
| Sign lists | Mahadevan's concordance carries an Archaeological Survey of India copyright (1977). CISI volumes (Joshi and Parpola 1987; Shah and Parpola 1991; Parpola et al.) are published works; no license was found, so they are treated as copyrighted | M77 verified; CISI presumed |
| Open corpora | Wells's Interactive Corpus of Indus Texts site was reported down as of 2021-06. Fuls's online Indus database has documentation marked © Andreas Fuls and no license terms were found. No open license was found for any Indus corpus | secondary |
| Fit with our rules | Everything is `unknown` or copyrighted until a license is read: link only. Sign-sequence statistics derived from facts may be defensible, but that is a legal question for a license audit, not a coding choice | rule |

Plan: audit first, then work only from sources with open terms or with written permission; hold the
statistics (frequencies, position, n-grams, comparison with known scripts) to the analysis track and
state the non-language debate on every page.

## 9. First steps

1. Move cuneiform onto this structure (the pilot in section 10) and fix the gaps it exposes.
2. Run license reads for Papyri.info (CC BY 3.0 sign-off), TLA (confirm the specific HF versions),
   and CDLI (decide whether `CDLI-terms` may ever carry `train`).
3. Pilot Greek documentary papyri on the translation track and Proto-Elamite on the analysis track
   in parallel, so both tracks get tested early.
4. Egyptian after a decision on the German pivot. Persepolis and Indus wait on license answers.

## 10. Cuneiform pilot: what was converted and where the format strained

`scripts/pipeline/cuneiform_to_artifact.py` converted six tablets from `data/texts/` into
`work/artifacts/`: P236901 (Neo-Assyrian omen, a join, machine draft 48 of 62 lines), P404959
(Neo-Babylonian medical, machine draft all 203 lines), P480691 (Elamite, Susa, machine draft all
326 lines), P281811 (Neo-Assyrian medical, no draft), P131746 (Ur III Sumerian, comment lines), and
P241509 (Eblaite composite, machine draft 48 of 834 lines). All six validate.

Places where the format did not fit the repo data:

1. **No upstream snapshot hash or retrieval date.** The repo keeps packaged JSON, not the original
   CDLI download. Provenance hashes the packaged file and uses its modification date, flagged with
   `retrieved_basis`. Real acquisition (stage 3) has to log both.
2. **Per-text credit is a name, not a source.** `atf_source` holds contributors ("BabMed Team",
   "Veldhuis, Niek (dcclt)", "cdlistaff", "cdlistaff (check)"). The repo does not say which upstream
   project license applies, so every tablet maps to CDLI terms. Some of these may be CC BY-SA
   upstream (DCCLT's page states CC BY-SA 3.0), which means the registry under-counts what is
   trainable until each contributor is traced.
3. **Joins have no IDs.** `K 8730 + 79-7-8, 107` lists pieces by museum number, so they sit in
   `object.fragments`; `joins` stays empty until pieces get records.
4. **Placeholder museum numbers** such as "BM —" and "NMSI —" are dropped, not stored.
5. **Places have coordinates but no Pleiades or GeoNames IDs.** Not filled in. A CDLI-provenience to
   Pleiades/GeoNames crosswalk exists on Zenodo (CIGS); its license was not checked.
6. **No images in the repo data.** `images` is empty, so the IIIF path is only exercised by the
   validator's self-test, not by real data. CDLI images are non-commercial and were not fetched.
7. **Language codes.** ATF `qeb` (Eblaite) maps to ISO 639-3 `xeb`; 11 of 52 packaged tablets have an
   empty language and would become `und`.
8. **"translit" is not sign-level.** It is ATF with damage marks removed; logogram underscores,
   determinative braces, and `!(X)` correction notation stay in the text, and a damage span can
   straddle an underscore. Real sign tokens, readings, and lemmas belong to stage 5.
9. **Machine drafts.** Packaged English is line-aligned but capped (48 lines on many texts) and has
   no per-line score, so `confidence` is omitted. The model's documented prompt prefix says
   "Akkadian" for every language, so the draft for the Elamite name list in P480691 is a low-value
   output and is labeled like any other. The translation date is the file date, not a logged run.
10. **A line numbered "0"** in P480691 sits where "10" should be; the ATF as stored has "0.". Kept
    as printed; line IDs are ours.
11. **Comment lines of unknown origin.** P131746 carries 80 `# calculation: ...` comments inside the
    packaged ATF. If these are our annotations rather than CDLI's, the "verbatim original" rule is
    already broken for that file. Origin not yet traced.
12. **Public model page.** At the time of this run, the Hugging Face model page's current head is the
    B2c revision, which is on the never-use list; the drafts in the repo are from d871547. The page
    text shows no license line, so the d871547 license is recorded in the registry as not verified.

## 11. Unverified claims (to read before relying on them)

- Papyri.info: exact text counts, how many texts have English translations, per-translation
  licenses, and the size of the untranslated backlog. The site blocks scripted fetches.
- Leiden-to-damage mapping for Greek (not re-checked).
- CDLI's live Proto-Elamite count (1,275 vs nearly 1,600) and the exact text of Desset's 2020
  proposal and the 2026 preprint.
- OCHRE/PFA license, bulk-export availability, and the license of Hallock's translations.
- CISI copyright terms; Farmer, Sproat and Witzel 2004 (not opened); "4,000 to 5,000 inscriptions".
- License of `montycrypto/atf-to-english` at revision d871547 (the page read this run shows none).
- Upstream licenses of the individual CDLI transliteration contributors.
- Hallock-style Elamite lexicon coverage and the share of Elamite texts with open English.
