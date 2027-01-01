# Greek papyrus machine-draft import

The first Greek slice is machine English for untranslated DDbDP and DCLP papyri from papyri.info (CC BY 3.0). The importer joins ordered chunks per papyrus and writes the reader, search, and schema records the site loads.

## Command

From the repository root, with the two JSONL files:

```
python3 scripts/pipeline/import_papyri_mt.py \
  --src papyri_src.jsonl \
  --mt papyri_mt.jsonl \
  --out data/greek
```

Or a directory that contains `*src*.jsonl` and `*mt*.jsonl` shards:

```
python3 scripts/pipeline/import_papyri_mt.py --dir /path/to/papyri-jsonl --out data/greek
```

`--src` and `--mt` may be repeated when the full set arrives as several files.

The committed tree holds only the imported sample used by the local reader. Do not commit the full corpus (about 53,000 papyri). Re-run the same command when the full JSONL is supplied; `--out` can point at a directory outside git.

## What the importer keeps

- Source Greek from the source JSONL.
- Display English from `english_clean`. The raw `english` field is not written to site files. A leftover leading `Translation:` header or trailing `Translation:` credit is dropped from the display text.
- Only a chunk with `cap_hit` may show `display_text`. `loop_flag` and `display_text` on a passage that did not hit the length cap are ignored, and the reader keeps `english_clean`. The cut flag and the note stay in the record metadata for a real cap hit. The reader’s English column shows the translation only.
- The label `Machine draft: Unread Atlas Greek LoRA v1 (Qwen3-4B-Base, step 4000), not reviewed by a specialist` stays on the record metadata. The English column does not repeat it.
- Attribution and licence per record: papyri.info DDbDP or DCLP, CC BY 3.0, with the papyri.info edition link and the TM link built from `source_ids`. The reader shows that credit block in the Meta panel.
- Optional `chunk_greek`: the Greek lines that chunk was translated from. Chunk boundaries are hard anchors. Inside a chunk, the importer groups Greek lines with English sentences or clauses using numbers, names, and relative length. Without `chunk_greek`, alignment falls back to the whole document and is marked `document-fallback`. This is a group alignment, not a line-by-line translation.
- Translation rights `display` and `link` only. Catalog rows set `eval_excluded` and `not_for_training`. Schema machine translations must not list `train`.

## Local reader

`web/data` is a gitignored symlink to `data/`. The map reader loads `data/catalog.json` for cuneiform and `data/greek/catalog.json` for this slice. Search on the list view merges local Greek hits with the cuneiform `/api/search` results and does not change cuneiform totals from that API.

Cuneiform `corpus_stats.json` counts stay the live cuneiform figures.


## Dates and places

The source JSONL has no dates or places, so the importer joins metadata when `--hgv-dir` is given:

```
python3 scripts/pipeline/import_papyri_mt.py \
  --src papyri_src_full.jsonl --mt shard_0000_mt.jsonl [--mt ...] \
  --hgv-dir <idp.data>/HGV_meta_EpiDoc \
  --dclp-dir <idp.data>/DCLP \
  --pleiades <pleiades>/places.csv \
  --meta-snapshot git:papyri/idp.data@<commit> \
  --out /path/outside/git
```

Sources: papyri.info `idp.data` `HGV_meta_EpiDoc` (Heidelberger Gesamtverzeichnis, CC BY 3.0), joined on `source_ids.hgv` (several ids when a record lists several). The 2,068 literary papyri with no HGV id and no HGV file use their own DCLP EpiDoc header (`--dclp-dir`, joined on the TM id), which carries the same `origDate` and `provenance` markup. Coordinates are the Pleiades representative point for the Pleiades id in the placeName `ref` (Pleiades, CC BY 3.0). Mapping code: `scripts/pipeline/hgv_context.py`.

What goes into schema 0.2 `context` (text files and `artifacts/`):

| HGV | `context` |
|---|---|
| `origDate/@when` | one `dates[]` entry, `from` = `to` = year, `iso_from` = `iso_to` = the value as given (day or month kept) |
| `origDate/@notBefore`, `@notAfter` | `from`, `to`, `iso_from`, `iso_to`; a missing side stays missing (open bound, "nach"/"vor") |
| HGV wording ("Mitte III v.Chr.") | `text` |
| `precision="low"`, `<precision degree>` ("ca.") | `certainty: probable` |
| `cert="low"`, `<certainty match="..year-from-date(..)">` | `certainty: uncertain` |
| `<certainty match="..day/month-from-date(..)">` | precision lowered to month/year, noted in `basis` |
| `<offset type="after/before">` | noted in `basis` |
| several `origDate` (dateAlternativeX/Y) | one entry each, `basis` names the alternative |
| several HGV ids | entries from each file, `basis` names the HGV id |
| `<date type="mentioned">` | `dates[]` with `kind: mentioned` (not used for period or range) |
| `date_range` | envelope of the composition dates; not written when a bound is open |
| `date_point` | set when every composition date is the same single year |
| provenance places | `findspot`: the place found (`type="found"`) when given, else the place located, else the place written; most specific place first, nome/region in `part_of`, modern name in `modern_name`, Pleiades/TM ids in `ids`, Pleiades coordinates in `lat`/`lon`. Other provenance places go to `places[]`. |
| origPlace text | kept as the index `provenience`; "(?)" marks the findspot `certainty: uncertain` |

`precision` on a `dates[]` entry: day or month from the ISO shape; a range within one month with days is `day`, within one year `month` or `year`, up to 10 years `decade`, up to 100 years `century`, wider `unknown`.

Coarse `period` (index, text files, `context.period`), from the midpoint of the composition dates:

| Period | Years |
|---|---|
| Pre-Ptolemaic | to 333 BCE |
| Ptolemaic | 332 BCE to 31 BCE |
| Roman | 30 BCE to 283 CE |
| Byzantine | 284 CE to 640 CE |
| Early Arabic | 641 CE to 969 CE |
| Medieval | 970 CE on |

Index items also carry `year` (midpoint), `date_from`, `date_to`, and `lat`/`lon` when the most specific place is a site or nome (region-only places are not pinned). The text file carries `date_text`, the HGV date wording, shown as "Date" in the Meta panel. The list search applies the period and site filters to Greek rows by looking them up in the index, so the search shards are unchanged.
