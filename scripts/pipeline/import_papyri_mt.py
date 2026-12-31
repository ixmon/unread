#!/usr/bin/env python3
"""Import machine-translated Greek papyri (DDbDP / DCLP) into site records.

Reads source JSONL and machine-translation chunk JSONL, joins chunks per papyrus
in chunk_idx order, and writes the files the reader and search load:

  OUT/catalog.json          metadata only (tradition, record type, licence)
  OUT/search.json           local search rows (Greek + display English)
  OUT/texts/manifest.json   packaged reader ids
  OUT/texts/<file>.json     reader records (english_clean / loop display_text)
  OUT/artifacts/*.json      unread-artifact/0.2 records

The raw model field `english` is never written to site output. Loop-flagged
cap-hit chunks use `display_text`. A loop flag on a passage that finished
normally is ignored. The machine-draft label, model, and loop flags stay
on the record metadata. Translations are marked eval-excluded and not for
training. When a chunk includes `chunk_greek`, the importer aligns Greek line
groups to English sentences inside that chunk.

Usage:
  python3 scripts/pipeline/import_papyri_mt.py \\
    --src papyri_src.jsonl --mt papyri_mt.jsonl --out data/greek
  python3 scripts/pipeline/import_papyri_mt.py --dir /path/to/jsonl --out data/greek

A directory may contain the two files, or several shards named *src*.jsonl and
*mt*.jsonl. The full corpus is not stored in this repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_artifact as va  # noqa: E402
import align_papyri as align  # noqa: E402

LABEL = (
    "Machine draft: Unread Atlas Greek LoRA v1 (Qwen3-4B-Base, step 4000), "
    "not reviewed by a specialist"
)
LOOP_NOTE = "Machine output was cut at a repetition."
MODEL = "unread-atlas-greek-lora-v1@step-4000"
MODEL_ALIAS = "Unread Atlas Greek LoRA v1"
SRC_MT = "ua:src:unread-greek-mt"
SRC_DDB = "ua:src:papyri-ddbdp"
SRC_DCLP = "ua:src:papyri-dclp"
RETRIEVED = "2026-12-29"


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{n}: invalid JSON ({exc})") from exc
    return rows


def discover(directory: Path) -> tuple[list[Path], list[Path]]:
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix == ".jsonl")
    src = [p for p in files if re.search(r"src", p.name, re.I)]
    mt = [p for p in files if re.search(r"(^|[^a-z])mt([^a-z]|$)|_mt|mt_", p.name, re.I)]
    if not src or not mt:
        raise SystemExit(
            f"{directory}: need source JSONL (*src*.jsonl) and machine-translation JSONL (*mt*.jsonl)"
        )
    return src, mt


def file_id(papyrus_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", papyrus_id).strip("-") or "papyrus"


def source_kind(rec: dict) -> str:
    src = str(rec.get("source") or "")
    ids = rec.get("source_ids") or {}
    idp = str(ids.get("idp_file") or "")
    if "dclp" in src or idp.upper().startswith("DCLP") or ids.get("dclp"):
        return "dclp"
    return "ddbdp"


def papyri_links(rec: dict) -> dict:
    ids = rec.get("source_ids") or {}
    tm = str(ids.get("tm") or rec.get("tm_id") or "").strip()
    kind = source_kind(rec)
    links = {}
    if kind == "dclp":
        dclp = str(ids.get("dclp") or ids.get("dclp-id") or "").strip()
        if not dclp and ids.get("idp_file"):
            m = re.search(r"(\d+)\.xml$", str(ids["idp_file"]))
            dclp = m.group(1) if m else ""
        if dclp:
            links["edition"] = f"https://papyri.info/dclp/{dclp}"
    else:
        hybrid = str(ids.get("ddb-hybrid") or "").strip()
        if hybrid:
            links["edition"] = f"https://papyri.info/ddbdp/{hybrid}"
    hgv = str(ids.get("hgv") or tm).strip()
    if hgv:
        links["tm"] = f"https://papyri.info/hgv/{hgv}"
    if tm:
        links["trismegistos"] = f"https://www.trismegistos.org/text/{tm}"
    return links


def attribution_for(rec: dict, links: dict) -> str:
    kind = source_kind(rec)
    if kind == "dclp":
        base = (
            "Duke Databank of Literary Papyri (DCLP), CC BY 3.0, via papyri.info"
        )
    else:
        base = (
            "© Duke Databank of Documentary Papyri (DDbDP), CC BY 3.0, via papyri.info"
        )
    bits = [base]
    if links.get("edition"):
        bits.append(links["edition"])
    if links.get("tm"):
        bits.append(f"TM {rec.get('tm_id') or (rec.get('source_ids') or {}).get('tm')}: {links['tm']}")
    return ". ".join(bits)


_TRAILING_CREDIT = re.compile(r"\s+Translation:\s+\S.*\Z", re.S)
_LEADING_HEADER = re.compile(r"^Translation:\s+[^\n]*\n+", re.I)


def reader_english(text: str) -> str:
    """Display text only. Drop a leftover Translation header or credit the cleaner missed."""
    s = (text or "").strip()
    s = _LEADING_HEADER.sub("", s).strip()
    s = _TRAILING_CREDIT.sub("", s).strip()
    return s


def display_chunk(chunk: dict) -> dict:
    """Choose the English a reader may see. Never returns the raw `english` field."""
    label = chunk.get("label") or LABEL
    if label != LABEL:
        label = LABEL
    # Only a length-cap hit may use the trimmed display_text. A loop flag on a
    # passage that finished normally is ignored, so older inputs cannot cut
    # formulaic text that the model completed.
    cap = bool(chunk.get("cap_hit"))
    loop = cap and bool(chunk.get("display_text") or chunk.get("loop_flag"))
    if loop:
        text = reader_english(chunk.get("display_text") or "")
        if not text:
            return {
                "chunk_idx": chunk.get("chunk_idx"),
                "chunk_count": chunk.get("chunk_count"),
                "loop_flag": True,
                "hidden": True,
                "text": "",
                "note": LOOP_NOTE,
                "label": label,
            }
        return {
            "chunk_idx": chunk.get("chunk_idx"),
            "chunk_count": chunk.get("chunk_count"),
            "loop_flag": True,
            "hidden": False,
            "text": text,
            "note": LOOP_NOTE,
            "display_truncated": bool(chunk.get("display_truncated")),
            "label": label,
        }
    text = reader_english(chunk.get("english_clean") or "")
    return {
        "chunk_idx": chunk.get("chunk_idx"),
        "chunk_count": chunk.get("chunk_count"),
        "loop_flag": False,
        "hidden": not text,
        "text": text,
        "note": "" if text else "No cleaned machine English is available for this chunk.",
        "label": label,
    }


def greek_lines(greek: str) -> list[str]:
    lines = [ln.rstrip() for ln in str(greek or "").splitlines()]
    return [ln for ln in lines if ln.strip()] or ([greek.strip()] if str(greek or "").strip() else [])


def rights(license_id: str, use: list[str], attribution: str, source: str) -> dict:
    return {
        "license": license_id,
        "use": use,
        "attribution": attribution,
        "source": source,
    }


def identifiers(rec: dict) -> list[dict]:
    ids = rec.get("source_ids") or {}
    out = []
    tm = str(ids.get("tm") or rec.get("tm_id") or "").strip()
    if tm:
        out.append({"scheme": "tm", "value": tm, "role": "primary"})
    mapping = [
        ("ddb-hybrid", "ddb-hybrid", "crosswalk"),
        ("ddb-filename", "ddb-filename", "crosswalk"),
        ("ddb-perseus", "ddb-perseus", "crosswalk"),
        ("hgv", "hgv", "crosswalk"),
        ("dclp", "dclp", "crosswalk"),
        ("publication", "publication", "alt"),
    ]
    for key, scheme, role in mapping:
        val = ids.get(key)
        if val:
            out.append({"scheme": scheme, "value": str(val), "role": role})
    if not out:
        out.append({"scheme": "tm", "value": str(rec.get("id") or "unknown"), "role": "primary"})
    return out


def artifact_record(rec: dict, chunks: list[dict], links: dict, attr: str) -> dict:
    src_id = SRC_DCLP if source_kind(rec) == "dclp" else SRC_DDB
    greek = rec.get("greek") or ""
    lines_txt = greek_lines(greek)
    line_objs = []
    for i, ln in enumerate(lines_txt, 1):
        line_objs.append({"id": f"l{i:04d}", "translit": ln, "atf": ln})
    refs = [ln["id"] for ln in line_objs] or ["l0001"]
    if not line_objs:
        line_objs = [{"id": "l0001", "translit": greek or "…", "atf": greek or "…"}]
        greek = greek or "…"
    shown = [display_chunk(c) for c in chunks]
    aligned = align.align_record(greek, chunks, lambda c: _chunk_english(c))
    tr_lines = []
    for seg in aligned["segments"]:
        seg_refs = [f"l{n:04d}" for n in seg["lines"] if 1 <= n <= len(line_objs)]
        tr_lines.append({"refs": seg_refs or refs, "text": seg["text"]})
    if not tr_lines:
        tr_lines = [{"refs": refs, "text": "[No machine English chunks were supplied.]"}]
    body = greek if greek.strip() else "…"
    src_sha = rec.get("src_sha256") or sha256_text(body)
    mt_blob = json.dumps(
        [{"chunk_idx": c.get("chunk_idx"), "english_clean": c.get("english_clean"),
          "display_text": c.get("display_text"), "loop_flag": c.get("loop_flag")} for c in chunks],
        ensure_ascii=False, sort_keys=True,
    )
    generated = RETRIEVED
    for c in chunks:
        utc = str(c.get("utc") or "")
        if re.match(r"\d{4}-\d{2}-\d{2}", utc):
            generated = utc[:10]
            break
    complete = bool(chunks) and sorted(c.get("chunk_idx") for c in chunks) == list(range(chunks[0].get("chunk_count") or len(chunks)))
    artifact_id = rec.get("artifact_id") or f"ua:artifact:tm-{rec.get('tm_id')}"
    text_id = f"ua:text:tm-{rec.get('tm_id') or file_id(rec['id'])}"
    greek_rights = rights("CC-BY-3.0", ["eval", "display", "link"], attr, src_id)
    mt_rights = rights("CC-BY-3.0", ["display", "link"], attr, SRC_MT)
    domain = rec.get("domain") or ("papyrus_literary" if source_kind(rec) == "dclp" else "papyrus_documentary")
    return {
        "schema": "unread-artifact/0.2",
        "id": artifact_id,
        "record_type": "artifact",
        "identifiers": identifiers(rec),
        "object": {"type": "papyrus"},
        "context": {"note": domain},
        "metadata_rights": greek_rights,
        "texts": [
            {
                "id": text_id,
                "language": "grc",
                "script": "Grek",
                "genre": "literary papyrus" if source_kind(rec) == "dclp" else "documentary papyrus",
                "encoding": {
                    "format": "unicode",
                    "body": body,
                    "sha256": sha256_text(body),
                    "source": src_id,
                    "rights": greek_rights,
                },
                "lines": line_objs,
                "lines_rights": greek_rights,
                "translations": [
                    {
                        "id": "greek-lora-v1",
                        "lang": "en",
                        "kind": "machine",
                        "source": SRC_MT,
                        "model": MODEL,
                        "model_alias": MODEL_ALIAS,
                        "generated": generated,
                        "label": LABEL,
                        "status": "complete" if complete else "partial",
                        "rights": mt_rights,
                        "lines": tr_lines,
                        "coverage": {
                            "translated": len(chunks),
                            "total": (chunks[0].get("chunk_count") if chunks else 0) or len(chunks),
                        },
                    }
                ],
            }
        ],
        "provenance": [
            {
                "field": "texts[0].encoding",
                "source": src_id,
                "retrieved": RETRIEVED,
                               "sha256": src_sha if re.fullmatch(r"[0-9a-f]{64}", src_sha) else sha256_text(body),
                "note": "Greek source record from the papyri MT import JSONL.",
            },
            {
                "field": "texts[0].translations[0]",
                "source": SRC_MT,
                "retrieved": generated,
                "sha256": sha256_text(mt_blob),
                "note": "Machine draft. Eval-excluded and not for training.",
            },
        ],
        "references": [
            {"type": "online-record", "cite": f"papyri.info TM {rec.get('tm_id')}", "url": links.get("tm") or links.get("edition")}
        ] if (links.get("tm") or links.get("edition")) else [],
    }


def _chunk_english(chunk: dict) -> str:
    item = display_chunk(chunk)
    return "" if item["hidden"] else item["text"]


def reader_record(rec: dict, chunks: list[dict], links: dict, attr: str) -> dict:
    shown = [display_chunk(c) for c in chunks]
    lines_txt = greek_lines(rec.get("greek") or "")
    aligned = align.align_record(rec.get("greek") or "", chunks, _chunk_english)
    lines = [
        {"type": "line", "n": str(i), "atf": ln, "translit": ln, "align": aligned["line_align"][i - 1]}
        for i, ln in enumerate(lines_txt, 1)
    ]
    pub = (rec.get("source_ids") or {}).get("publication")
    tm = rec.get("tm_id") or (rec.get("source_ids") or {}).get("tm")
    designation = pub or (f"TM {tm}" if tm else rec["id"])
    kind = source_kind(rec)
    english_bits = [seg["text"] for seg in aligned["segments"] if seg.get("text")]
    expected = chunks[0].get("chunk_count") if chunks else 0
    missing = max(0, (expected or 0) - len(chunks))
    return {
        "id": rec["id"],
        "file": file_id(rec["id"]),
        "designation": designation,
        "genre": "Literary papyrus" if kind == "dclp" else "Documentary papyrus",
        "language": "Greek",
        "tradition": "greece",
        "record_type": "artifact",
        "domain": rec.get("domain"),
        "tm_id": tm,
        "source": rec.get("source"),
        "source_ids": rec.get("source_ids") or {},
        "licence": rec.get("licence") or "CC-BY-3.0",
        "rights": rights("CC-BY-3.0", ["display", "link"], attr, SRC_DCLP if kind == "dclp" else SRC_DDB),
        "translation_rights": rights("CC-BY-3.0", ["display", "link"], attr, SRC_MT),
        "eval_excluded": True,
        "not_for_training": True,
        "attribution": attr,
        "papyri_url": links.get("edition"),
        "tm_url": links.get("tm"),
        "links": links,
        "greek": rec.get("greek") or "",
        "lines": lines,
        "content_lines": len(lines),
        "machine_chunks": shown,
        "english_segments": aligned["segments"],
        "alignment": aligned["quality"],
        "english": " ".join(english_bits),
        "english_kind": "machine",
        "machine_label": LABEL,
        "chunks_present": len(chunks),
        "chunk_count": expected or len(chunks),
        "chunks_missing": missing,
        "has_machine_draft": bool(shown),
        "translation_meta": {
            "model": MODEL_ALIAS,
            "model_version": "step-4000",
            "kind": "machine_draft",
            "label": LABEL,
        },
        "status": "greek-sample",
        "open_english": False,
    }


def catalog_item(reader: dict) -> dict:
    search = " ".join(
        [
            reader["id"],
            reader.get("designation") or "",
            f"TM {reader.get('tm_id') or ''}",
            reader.get("greek") or "",
            reader.get("english") or "",
            "Greek papyrus",
        ]
    )
    return {
        "id": reader["id"],
        "file": reader["file"],
        "designation": reader["designation"],
        "genre": reader["genre"],
        "language": reader["language"],
        "tradition": "greece",
        "record_type": "artifact",
        "period": "",
        "provenience": "",
        "site": "",
        "content_lines": reader["content_lines"],
        "licence": reader["licence"],
        "tm_id": reader.get("tm_id"),
        "papyri_url": reader.get("papyri_url"),
        "tm_url": reader.get("tm_url"),
        "eval_excluded": True,
        "not_for_training": True,
        "has_machine_draft": reader.get("has_machine_draft"),
        "open_english": False,
        "search": search,
    }


def search_row(reader: dict) -> dict:
    snippet = ""
    for ch in reader.get("machine_chunks") or []:
        if ch.get("text"):
            snippet = ch["text"]
            break
    return {
        "id": reader["id"],
        "designation": reader["designation"],
        "tradition": "greece",
        "record_type": "artifact",
        "language": "Greek",
        "genre": reader["genre"],
        "greek": reader.get("greek") or "",
        "english": reader.get("english") or "",
        "snippet": snippet,
        "tm_id": reader.get("tm_id"),
    }


def load_inputs(src_paths: list[Path], mt_paths: list[Path]) -> tuple[dict, dict]:
    sources = {}
    for path in src_paths:
        for rec in read_jsonl(path):
            if not rec.get("id"):
                raise SystemExit(f"{path}: source record missing id")
            sources[rec["id"]] = rec
    chunks = defaultdict(list)
    for path in mt_paths:
        for rec in read_jsonl(path):
            if not rec.get("id"):
                raise SystemExit(f"{path}: MT chunk missing id")
            chunks[rec["id"]].append(rec)
    for pid, rows in chunks.items():
        rows.sort(key=lambda r: int(r.get("chunk_idx") or 0))
        seen = set()
        for row in rows:
            idx = row.get("chunk_idx")
            if idx in seen:
                raise SystemExit(f"{pid}: duplicate chunk_idx {idx}")
            seen.add(idx)
    return sources, chunks


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def import_corpus(src_paths: list[Path], mt_paths: list[Path], out: Path, validate: bool = True) -> dict:
    sources, chunks = load_inputs(src_paths, mt_paths)
    out.mkdir(parents=True, exist_ok=True)
    (out / "texts").mkdir(exist_ok=True)
    (out / "artifacts").mkdir(exist_ok=True)
    catalog = []
    search = []
    manifest = []
    failures = []
    align_methods = {}
    align_groups = 0
    align_cue = 0
    missing_src = sorted(set(chunks) - set(sources))
    for pid in missing_src:
        failures.append(f"{pid}: MT chunks have no source record")
    for pid in sorted(sources, key=lambda s: (len(s), s)):
        rec = sources[pid]
        rows = chunks.get(pid) or []
        links = papyri_links(rec)
        attr = attribution_for(rec, links)
        reader = reader_record(rec, rows, links, attr)
        artifact = artifact_record(rec, rows, links, attr)
        if validate:
            errs = va.validate_doc(artifact, None, va.load_registry(va.REGISTRY_PATH))
            if errs:
                failures.append(f"{pid}: " + "; ".join(errs[:4]))
                continue
        write_json(out / "texts" / f"{reader['file']}.json", reader)
        write_json(out / "artifacts" / f"greek-{reader['file']}.json", artifact)
        quality = reader.get("alignment") or {}
        method = quality.get("method") or "none"
        align_methods[method] = align_methods.get(method, 0) + 1
        align_groups += int(quality.get("groups") or 0)
        align_cue += int(quality.get("cue_groups") or 0)
        catalog.append(catalog_item(reader))
        search.append(search_row(reader))
        manifest.append({"id": reader["id"], "file": reader["file"], "designation": reader["designation"]})
    write_json(out / "catalog.json", {
        "generated": "import_papyri_mt.py",
        "count": len(catalog),
        "tradition": "greece",
        "note": "Greek papyrus slice. Not part of the cuneiform catalogue counts.",
        "items": catalog,
    })
    write_json(out / "search.json", {"count": len(search), "items": search})
    write_json(out / "texts" / "manifest.json", manifest)
    report = {
        "sources": len(sources),
        "written": len(catalog),
        "failures": failures,
        "out": str(out),
        "alignment": {
            "methods": align_methods,
            "groups": align_groups,
            "cue_groups": align_cue,
            "note": (
                "Chunk boundaries are hard anchors when chunk_greek is present. "
                "Inside a chunk, English is grouped with Greek lines by numbers, "
                "names, and relative length. This is not a line-by-line translation alignment."
            ),
        },
    }
    write_json(out / "import-report.json", report)
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", action="append", type=Path, help="source JSONL (repeatable)")
    ap.add_argument("--mt", action="append", type=Path, help="machine-translation JSONL (repeatable)")
    ap.add_argument("--dir", type=Path, help="directory of *src*.jsonl and *mt*.jsonl files")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "greek")
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args(argv)
    src_paths = list(args.src or [])
    mt_paths = list(args.mt or [])
    if args.dir:
        found_src, found_mt = discover(args.dir)
        src_paths.extend(found_src)
        mt_paths.extend(found_mt)
    if not src_paths or not mt_paths:
        ap.error("provide --src and --mt, or --dir")
    for path in src_paths + mt_paths:
        if not path.is_file():
            raise SystemExit(f"missing file: {path}")
    report = import_corpus(src_paths, mt_paths, args.out, validate=not args.no_validate)
    print(
        f"import_papyri_mt: sources {report['sources']} · written {report['written']} · "
        f"failures {len(report['failures'])} · out {report['out']}"
    )
    al = report.get("alignment") or {}
    if al:
        print(
            f"alignment: methods {al.get('methods')} · groups {al.get('groups')} · "
            f"cue groups {al.get('cue_groups')}"
        )
    for fail in report["failures"][:20]:
        print("  FAIL", fail)
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
