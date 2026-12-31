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
