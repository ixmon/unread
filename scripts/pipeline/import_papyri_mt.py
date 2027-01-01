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
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_artifact as va  # noqa: E402
import hgv_context as hc  # noqa: E402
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
RETRIEVED_META = "2027-01-01"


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


# A leftover "Translation: ..." header on its own first line.
_LEADING_HEADER = re.compile(r"^Translation:\s+[^\n]*\n+", re.I)
# An inline leading citation on the same line as the translation, e.g.
# "Translation: from P.Oxy. 1 Cyrax to Theon, greeting." Only the citation goes.
_LEADING_INLINE_CITE = re.compile(
    r"^Translation:\s+from\s*:?\s+(?:P|O|BGU|SB|C)\.[^\s]*\s+\d+\w*(?:\s+\d+\w*)?(?=\s+\S)",
    re.I,
)
# A chunk whose whole output is a credit line, e.g. "Translator: B. Van Beek, BASP 51 (2014) 161".
_LEADING_CREDIT_ONLY = re.compile(r"^(?:Translation|Translator)\s*:\s*", re.I)
# A parenthetical credit on the first line, e.g. "(Translation: P. L. Bat. 25.38)".
_LEADING_PAREN_CREDIT = re.compile(
    r"^\(\s*Translations?(?:\s+from)?\s*:[^)\n]{0,80}\)\s*",
    re.I,
)
# Any later "Translation:" / "Translator:" marker (also parenthesised).
_MARKER = re.compile(r"\(?\b(?:Translation|Translator)\s*:", re.I)
# "Translation: from P.Oxy. 12" is a citation the model copied in front of the
# next passage. Only the citation itself is removed.
_FROM_CITE = re.compile(
    r"\(?\bTranslation\s*:\s+from\s*:?\s+(?:P|O|BGU|SB|C)\.[^\s]*\s+\d+\w*(?:\s+\d+\w*(?=\s+[A-Z]))?",
    re.I,
)
# Publication sigla and credit cues that mark a genuine credit / citation.
_CREDIT_CUE = re.compile(
    r"(?:\b(?:P|O|BGU|SB|C|BASP|ZPE|JJP|APF)\.\s?[A-Z]|©|\b(?:BASP|ZPE|JJP|APF)\s+\d|\bwith slight modifications\b|\btransl(?:ated)? by\b)",
)
_CREDIT_MAX_CHARS = 120
_CREDIT_MAX_WORDS = 18


def _looks_like_credit(tail: str) -> bool:
    """True when the text after a later 'Translation:' is a short credit or citation."""
    t = tail.strip().rstrip(")").strip()
    if not t:
        return True
    if len(t) > _CREDIT_MAX_CHARS or len(t.split()) > _CREDIT_MAX_WORDS:
        return False
    return bool(_CREDIT_CUE.search(t))


def _strip_later_markers(s: str) -> str:
    out = []
    pos = 0
    for m in _MARKER.finditer(s):
        if m.start() < pos:
            continue
        # Only markers that follow some translation text on the same chunk.
        if not s[: m.start()].strip():
            continue
        line_end = s.find("\n", m.end())
        if line_end == -1:
            line_end = len(s)
        tail = s[m.end() : line_end]
        cite = _FROM_CITE.match(s, m.start())
        if cite:
            # Citation copied in front of the next passage: drop only the citation.
            out.append(s[pos : m.start()])
            pos = cite.end()
            if s.startswith(")", pos) and s[m.start()] == "(":
                pos += 1
            continue
        if _looks_like_credit(tail):
            # Genuine credit / citation line: drop the marker and that line only.
            out.append(s[pos : m.start()])
            pos = line_end
            continue
        # Otherwise the words after "Translation:" are translation: drop the label only.
        out.append(s[pos : m.start()])
        pos = m.end()
    out.append(s[pos:])
    return "".join(out)


def reader_english(text: str) -> str:
    """Display text only. Drop leftover Translation headers, inline citation
    prefixes, and genuine credit / citation lines, but keep translation text
    that follows a copied "Translation: from P.Oxy. N" citation."""
    s = (text or "").strip()
    s = _LEADING_PAREN_CREDIT.sub("", s).strip()
    s = _LEADING_HEADER.sub("", s).strip()
    s = _LEADING_INLINE_CITE.sub("", s).strip()
    m = _LEADING_CREDIT_ONLY.match(s)
    if m and "\n" not in s and _looks_like_credit(s[m.end():]):
        s = ""
    s = _strip_later_markers(s)
    # Markers can leave doubled spaces or blank lines behind.
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n[ \t]+", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


FRACTION_LOOP_NOTE = "Machine output was cut at a repeated fraction run."
_FRAC_TOKEN = re.compile(r"\S+")
_FRAC_SHAPE = re.compile(r"(\d*)/(\d[\d,]*)")


def _fraction_denominator(token: str):
    w = token.strip(",;.():")
    m = _FRAC_SHAPE.fullmatch(w)
    if not m:
        return None
    try:
        return int(m.group(2).replace(",", ""))
    except ValueError:
        return None


def _fraction_runs(text: str, min_len: int = 6) -> list[list[tuple[int, int, int]]]:
    toks = []
    for m in _FRAC_TOKEN.finditer(text):
        toks.append((m.start(), m.end(), _fraction_denominator(m.group(0))))
    runs = []
    i = 0
    while i < len(toks):
        if toks[i][2] is None:
            i += 1
            continue
        j = i
        while j + 1 < len(toks) and toks[j + 1][2] is not None:
            j += 1
        if j - i + 1 >= min_len:
            runs.append(toks[i : j + 1])
        i = j + 1
    return runs


def _is_fraction_loop(run: list[tuple[int, int, int]]) -> bool:
    dens = [d for _, _, d in run]
    steps = len(dens) - 1
    if steps <= 0:
        return False
    rising = sum(1 for a, b in zip(dens, dens[1:]) if b > a) / steps
    if rising < 0.8:
        return False
    # A runaway run either reaches denominators no real fraction series uses,
    # or simply counts on for a dozen or more terms.
    return max(dens) >= 256 or len(run) >= 12


def trim_fraction_loop(text: str) -> tuple[str, bool]:
    """Cut a cap-hit output at the first runaway fraction run. Returns (text, cut)."""
    s = text or ""
    for run in _fraction_runs(s):
        if not _is_fraction_loop(run):
            continue
        # Keep the first fraction of the run (often a real amount), drop the rest of it.
        cut_at = run[1][0]
        kept = s[:cut_at].rstrip(" ,;")
        return kept.rstrip(), True
    return s, False


HIDDEN_LATIN_NOTE = "Source chunk is mostly not Greek; no machine translation is shown."
HIDDEN_ECHO_NOTE = "Machine output repeated the Greek instead of translating it."
LATIN_SOURCE_SHARE = 0.5
GREEK_ECHO_SHARE = 0.5


def _script_shares(text: str) -> tuple[float, float, int]:
    """Share of letters that are Greek, share that are Latin, and letter count."""
    greek = latin = total = 0
    for ch in str(text or ""):
        if not ch.isalpha():
            continue
        total += 1
        name = unicodedata.name(ch, "")
        if "GREEK" in name:
            greek += 1
        elif "LATIN" in name:
            latin += 1
    if not total:
        return 0.0, 0.0, 0
    return greek / total, latin / total, total


def hidden_reason(chunk: dict, shown_text: str) -> str:
    """Why a chunk must not be shown as a translation, or '' when it may be shown."""
    src = chunk.get("chunk_greek")
    if src:
        greek, latin, total = _script_shares(src)
        if total >= 8 and latin > LATIN_SOURCE_SHARE and greek < 0.5:
            return "latin_source"
    if shown_text:
        greek, _latin, total = _script_shares(shown_text)
        if total >= 3 and greek > GREEK_ECHO_SHARE:
            return "greek_echo"
    return ""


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
        text, frac_cut = trim_fraction_loop(text)
        return {
            "chunk_idx": chunk.get("chunk_idx"),
            "chunk_count": chunk.get("chunk_count"),
            "loop_flag": True,
            "hidden": not text,
            "text": text,
            "fraction_loop_trimmed": frac_cut,
            "note": FRACTION_LOOP_NOTE if frac_cut else LOOP_NOTE,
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


_display_chunk_base = display_chunk


def display_chunk(chunk: dict) -> dict:  # noqa: F811
    item = _display_chunk_base(chunk)
    reason = hidden_reason(chunk, "" if item.get("hidden") else item.get("text") or "")
    if reason:
        item = dict(item)
        item["hidden"] = True
        item["text"] = ""
        item["hidden_reason"] = reason
        item["note"] = HIDDEN_LATIN_NOTE if reason == "latin_source" else HIDDEN_ECHO_NOTE
    return item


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
    meta = rec.get("_meta") or {}
    context = dict(meta.get("context") or {})
    context["note"] = domain
    prov_meta = list(meta.get("provenance") or [])
    return {
        "schema": "unread-artifact/0.2",
        "id": artifact_id,
        "record_type": "artifact",
        "identifiers": identifiers(rec),
        "object": {"type": "papyrus"},
        "context": context,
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
        ] + prov_meta,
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
    out = {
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
    meta = rec.get("_meta") or {}
    if meta:
        summary = meta.get("summary") or {}
        out["context"] = dict(meta.get("context") or {})
        for k in ("period", "provenience", "site"):
            out[k] = summary.get(k) or ""
        if summary.get("year") is not None:
            out["year"] = summary["year"]
        if summary.get("date_from") is not None:
            out["date_from"] = summary["date_from"]
        if summary.get("date_to") is not None:
            out["date_to"] = summary["date_to"]
        if summary.get("lat") is not None and summary.get("lon") is not None:
            out["lat"] = summary["lat"]
            out["lon"] = summary["lon"]
        if meta.get("date_text"):
            out["date_text"] = meta["date_text"]
    return out



SRC_HGV = "ua:src:papyri-hgv-meta"


def attach_metadata(sources: dict, hgv_dir: Path | None, dclp_dir: Path | None,
                    pleiades_csv: Path | None, snapshot: str = "") -> dict:
    """Join HGV (or DCLP) metadata onto each source record as rec["_meta"]."""
    index = hc.MetaIndex(hgv_dir, dclp_dir)
    pleiades = hc.load_pleiades(pleiades_csv)
    stats = {"hgv": 0, "dclp": 0, "none": 0, "pleiades_places": len(pleiades)}
    cache: dict = {}
    for pid, rec in sources.items():
        hits = index.lookup(rec)
        if not hits:
            stats["none"] += 1
            continue
        metas = []
        prov = []
        for label, mid, path in hits:
            key = str(path)
            if key not in cache:
                cache[key] = hc.parse_meta(path)
            metas.append((label, mid, cache[key]))
            stats[label.lower()] += 1
            prov.append({
                "field": "context",
                "source": SRC_HGV if label == "HGV" else "ua:src:papyri-dclp",
                "retrieved": RETRIEVED_META,
                "retrieved_basis": snapshot or "git clone of papyri/idp.data",
                "sha256": hc.sha256_file(path),
                "snapshot": f"{snapshot + ':' if snapshot else ''}{label}/{path.parent.name}/{path.name}",
                "note": "Dates and places from the HGV metadata EpiDoc." if label == "HGV"
                        else "Dates and places from the DCLP EpiDoc header (no HGV record).",
            })
        built = hc.build_context(metas, pleiades)
        texts = [d.get("text") for d in built["context"].get("dates", []) if d.get("kind") == "composition" and d.get("text")]
        rec["_meta"] = {
            "context": built["context"],
            "summary": built["summary"],
            "provenance": prov,
            "date_text": " / ".join(dict.fromkeys(texts)) if texts else "",
        }
    return stats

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
    item = {
        "id": reader["id"],
        "file": reader["file"],
        "designation": reader["designation"],
        "genre": reader["genre"],
        "language": reader["language"],
        "tradition": "greece",
        "record_type": "artifact",
        "period": reader.get("period") or "",
        "provenience": reader.get("provenience") or "",
        "site": reader.get("site") or "",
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
    for k in ("year", "date_from", "date_to", "lat", "lon"):
        if reader.get(k) is not None:
            item[k] = reader[k]
    return item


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


SEARCH_SHARDS = 64
INDEX_FIELDS = (
    "id", "file", "designation", "genre", "language", "tradition", "record_type",
    "period", "provenience", "site", "year", "date_from", "date_to", "lat", "lon",
    "content_lines", "licence", "tm_id",
    "eval_excluded", "not_for_training", "has_machine_draft", "open_english",
)


def write_json_compact(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def shard_for(papyrus_id: str, shards: int = SEARCH_SHARDS) -> int:
    """Stable shard number for a papyrus id (FNV-1a 32-bit over UTF-8, mod shards).

    web/js/greek-corpus.js uses the same function.
    """
    h = 0x811C9DC5
    for b in str(papyrus_id).encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h % shards


def slim_item(item: dict) -> dict:
    return {k: item.get(k) for k in INDEX_FIELDS if k in item}


def import_corpus(src_paths: list[Path], mt_paths: list[Path], out: Path, validate: bool = True,
                 meta: tuple | None = None) -> dict:
    sources, chunks = load_inputs(src_paths, mt_paths)
    meta_stats = attach_metadata(sources, *meta) if meta else None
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
    # Slim index for first load: metadata only, no Greek or English text.
    write_json_compact(out / "index.json", {
        "generated": "import_papyri_mt.py",
        "count": len(catalog),
        "tradition": "greece",
        "format": "greek-index/1",
        "search": {"shards": SEARCH_SHARDS, "path": "search-shards", "hash": "fnv1a32"},
        "note": "Greek papyrus slice. Not part of the cuneiform catalogue counts.",
        "items": [slim_item(it) for it in catalog],
    })
    buckets = {i: [] for i in range(SEARCH_SHARDS)}
    for row in search:
        buckets[shard_for(row["id"])].append(row)
    shard_dir = out / "search-shards"
    shard_dir.mkdir(exist_ok=True)
    for i, rows in buckets.items():
        write_json_compact(shard_dir / f"{i:02d}.json", {"shard": i, "shards": SEARCH_SHARDS, "count": len(rows), "items": rows})
    report = {
        "sources": len(sources),
        "written": len(catalog),
        **({"metadata": meta_stats} if meta_stats is not None else {}),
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
    ap.add_argument("--hgv-dir", type=Path, help="HGV_meta_EpiDoc directory from papyri/idp.data (dates and places)")
    ap.add_argument("--dclp-dir", type=Path, help="DCLP directory from papyri/idp.data, used for literary papyri with no HGV record")
    ap.add_argument("--pleiades", type=Path, help="Pleiades places.csv, for coordinates of places with a Pleiades id")
    ap.add_argument("--meta-snapshot", default="", help="snapshot label written to artifact provenance, e.g. git:papyri/idp.data@fe57e84c1c02")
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
    meta_stats = None
    if args.hgv_dir or args.dclp_dir:
        for d in (args.hgv_dir, args.dclp_dir, args.pleiades):
            if d is not None and not d.exists():
                raise SystemExit(f"missing metadata path: {d}")
    report = import_corpus(src_paths, mt_paths, args.out, validate=not args.no_validate,
                           meta=(args.hgv_dir, args.dclp_dir, args.pleiades, args.meta_snapshot)
                           if (args.hgv_dir or args.dclp_dir) else None)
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
