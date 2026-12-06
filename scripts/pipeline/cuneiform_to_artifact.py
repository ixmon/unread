#!/usr/bin/env python3
"""Convert packaged cuneiform tablets (data/texts/P*.json) into unread-artifact/0.1 records.

Usage:
  python3 scripts/pipeline/cuneiform_to_artifact.py                 # the default sample set
  python3 scripts/pipeline/cuneiform_to_artifact.py P236901 P404959 # chosen tablets
  python3 scripts/pipeline/cuneiform_to_artifact.py --out work/artifacts --no-validate

Writes work/artifacts/<P-number>.json, then validates each with validate_artifact.py. Nothing is
committed, published, or uploaded. Reads only data/texts and data/pipeline/source-registry.json.

What the converter does with ATF (the format notes are in docs/pipeline/DESIGN.md):
  * encoding.body keeps the packaged ATF exactly as stored (sha256 recorded).
  * each content line becomes {id, n, surface, column, translit, atf, damage[]}. 'translit' has the
    editorial marks removed; the marks are stored as stand-off spans over it:
        [ ] broken   # damaged   ? uncertain   ! corrected   * collated   << >> erroneous
        < > supplied   <( )> implied   x unreadable
  * '$ ...' state lines and '# ...' comments go to text.annotations, before the next line.
  * the d871547 machine English becomes one kind=machine translation with model@version, aligned by
    line ID. Lines past the packaged cap are simply absent (coverage records translated/total).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import validate_artifact as va  # noqa: E402

TEXTS = ROOT / "data" / "texts"
DEFAULT_IDS = ["P236901", "P404959", "P480691", "P281811", "P131746", "P241509"]

SRC_CDLI = "ua:src:cdli"
SRC_MODEL = "ua:src:atf-to-english-d871547"
LANG = {"Sumerian": "sux", "Akkadian": "akk", "Eblaite": "xeb", "Elamite": "elx", "Hittite": "hit", "": "und"}
SURFACE = {"obverse": "o", "reverse": "r", "left": "le", "right": "re", "top": "t", "bottom": "b"}
CDLI_RIGHTS = {"license": "CDLI-terms", "use": ["eval", "display", "link"], "source": SRC_CDLI}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def file_date(p: Path) -> str:
    return dt.datetime.fromtimestamp(p.stat().st_mtime).date().isoformat()


# --------------------------------------------------------------------------- ATF damage parsing
SIGN_BOUNDARY = set(" \t-.{}_:")


def parse_damage(atf: str) -> tuple[str, list[dict]]:
    """Strip ATF editorial marks from one line and return (clean_text, damage_spans)."""
    out: list[str] = []
    spans: list[dict] = []
    stack: list[tuple[str, int]] = []
    i, n = 0, len(atf)
    flag_kind = {"#": "damaged", "?": "uncertain", "!": "corrected", "*": "collated"}
    while i < n:
        c = atf[i]
        two = atf[i:i + 2]
        if c == "[":
            stack.append(("broken", len(out)))
        elif c == "]":
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == "broken":
                    _, s = stack.pop(k)
                    spans.append({"span": [s, len(out)], "kind": "broken"})
                    break
        elif two == "<<":
            stack.append(("erroneous", len(out))); i += 1
        elif two == ">>":
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == "erroneous":
                    _, s = stack.pop(k)
                    spans.append({"span": [s, len(out)], "kind": "erroneous"})
                    break
            i += 1
        elif two == "<(":
            stack.append(("implied", len(out))); i += 1
        elif two == ")>":
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == "implied":
                    _, s = stack.pop(k)
                    spans.append({"span": [s, len(out)], "kind": "implied"})
                    break
            i += 1
        elif c == "<":
            stack.append(("supplied", len(out)))
        elif c == ">":
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == "supplied":
                    _, s = stack.pop(k)
                    spans.append({"span": [s, len(out)], "kind": "supplied"})
                    break
        elif c in flag_kind and out and out[-1] not in " \t":
            # the flag marks the sign element just written: walk back to its boundary
            e = len(out)
            s = e
            while s > 0 and out[s - 1] not in SIGN_BOUNDARY:
                s -= 1
            if s < e:
                spans.append({"span": [s, e], "kind": flag_kind[c]})
        else:
            out.append(c)
        i += 1
    clean = "".join(out)
    # unreadable signs: a lone x/X element
    for m in re.finditer(r"(?<![\w])[xX](?![\w])", clean):
        spans.append({"span": [m.start(), m.end()], "kind": "unreadable"})
    for sp in spans:
        sp["text"] = clean[sp["span"][0]:sp["span"][1]]
    spans.sort(key=lambda d: (d["span"][0], d["span"][1], d["kind"]))
    return clean, spans


# --------------------------------------------------------------------------- field helpers
def parse_designation(d: dict) -> dict:
    ident: dict = {"cdli": d["id"]}
    museum = (d.get("museum_no") or "").strip()
    # '—' placeholders mean the museum number is unknown ('BM —', 'NMSI —')
    if museum and "—" not in museum:
        ident["museum"] = museum
    pub = (d.get("primary_publication") or d.get("designation") or "").strip()
    if pub:
        ident["publication"] = pub
    header = d["atf"].splitlines()[0] if d.get("atf") else ""
    m = re.match(r"&P\d+\s*=\s*(.+?)(?:\s+\((.+)\))?\s*$", header)
    if m:
        ident["cdli_designation"] = m.group(1).strip()
    return ident


def fragments_from_designation(d: dict) -> list[str]:
    """Pieces named in the ATF header designation when it is a '+' join, e.g. 'K 8730 + 79-7-8, 107'."""
    header = d["atf"].splitlines()[0] if d.get("atf") else ""
    m = re.match(r"&P\d+\s*=\s*(.+?)(?:\s+\(.+\))?\s*$", header)
    if not m or " + " not in m.group(1):
        return []
    return [x.strip() for x in m.group(1).split(" + ") if x.strip()]


def date_range(period: str) -> list[int] | None:
    m = re.search(r"(\d{3,4})\s*[-–]\s*(\d{3,4})\s*BC", period or "")
    return [-int(m.group(1)), -int(m.group(2))] if m else None


def place(d: dict) -> dict | None:
    prov = (d.get("provenience") or "").strip()
    if not prov:
        return None
    m = re.match(r"(.+?)\s*\(mod\.\s*(.+?)\)$", prov)
    pl = {"name": m.group(1) if m else prov}
    if m:
        pl["modern_name"] = m.group(2)
    if isinstance(d.get("lat"), (int, float)) and isinstance(d.get("lon"), (int, float)):
        pl["lat"], pl["lon"] = d["lat"], d["lon"]
    return pl


def build_lines(d: dict):
    """Return (lines, annotations, line_id_by_index) from the packaged line list."""
    lines, notes = [], []
    pending: list[dict] = []
    for item in d["lines"]:
        t = item.get("type")
        if t == "line":
            lid = f"l{len(lines) + 1:04d}"
            clean, spans = parse_damage(item["atf"])
            ln = {"id": lid, "translit": clean, "atf": item["atf"]}
            if item.get("n"):
                ln["n"] = item["n"]
            if item.get("surface"):
                ln["surface"] = item["surface"]
            if item.get("column"):
                ln["column"] = item["column"]
            if spans:
                ln["damage"] = spans
            lines.append(ln)
            for a in pending:
                a["before"] = lid
                notes.append(a)
            pending = []
        elif t in ("note", "raw"):
            txt = (item.get("text") or "").rstrip()
            kind = "state" if txt.startswith("$") else "comment" if txt.startswith("#") else "other"
            a = {"kind": kind, "text": txt}
            if item.get("surface"):
                a["surface"] = item["surface"]
            if item.get("column"):
                a["column"] = item["column"]
            pending.append(a)
    notes.extend(pending)  # trailing notes have no 'before'
    return lines, notes


def machine_translation(d: dict, lines: list[dict], src_file: Path) -> dict | None:
    meta = d.get("translation_meta")
    eng = d.get("english")
    if not meta or not eng:
        return None
    # d['english'] is the list of model lines for the first N content lines, in order; the per-line
    # 'english' on d['lines'] is the same data. Use the per-line values so alignment is by line.
    aligned, k = [], 0
    for item in d["lines"]:
        if item.get("type") != "line":
            continue
        k += 1
        if item.get("english"):
            aligned.append({"refs": [f"l{k:04d}"], "text": item["english"]})
    version = meta["model_version"]
    return {
        "id": "mt-d871547",
        "lang": "en",
        "kind": "machine",
        "source": SRC_MODEL,
        "model": f"{meta['model_repo'].split('/')[-1]}@{version}",
        "model_alias": meta.get("model"),
        "prompt": meta.get("prompt"),
        "generated": meta["translated_on"],
        "generated_basis": meta.get("date_basis"),
        "coverage": {"translated": len(aligned), "total": len(lines)},
        "label": "Machine draft",
        "rights": {"license": "CC-BY-SA-4.0", "use": ["display", "link"], "source": SRC_MODEL,
                   "attribution": "Machine draft by atf-to-english (montycrypto/atf-to-english @ d871547), CC BY-SA.",
                   "note": "Model output. Not a human translation; never used for training."},
        "lines": aligned,
    }


def convert(pid: str) -> dict:
    src_file = TEXTS / f"{pid}.json"
    d = json.loads(src_file.read_text(encoding="utf-8"))
    snap_sha = sha256_bytes(src_file.read_bytes())
    snap_date = file_date(src_file)
    lines, annotations = build_lines(d)
    lang = LANG.get(d.get("language", ""), "und")
    atf_body = d["atf"]
    credit = d.get("atf_source") or "CDLI"
    ident = parse_designation(d)
    frags = fragments_from_designation(d)
    cdli_attr = f"CDLI (https://cdli.earth); transliteration credit: {credit}"
    ctx: dict = {}
    pl = place(d)
    if pl:
        ctx["findspot"] = pl
    if d.get("period"):
        ctx["period"] = d["period"]
    dr = date_range(d.get("period", ""))
    if dr:
        ctx["date_range"] = dr
    if isinstance(d.get("year"), int):
        ctx["date_point"] = d["year"]

    obj: dict = {"type": "tablet"}
    if frags:
        obj["fragments"] = frags

    text: dict = {
        "id": f"ua:text:{pid}.1",
        "language": lang,
        "script": "Xsux",
        "encoding": {
            "format": "atf",
            "body": atf_body,
            "sha256": hashlib.sha256(atf_body.encode("utf-8")).hexdigest(),
            "source": SRC_CDLI,
            "language_code_in_source": (re.search(r"#atf:\s*lang\s+(\S+)", atf_body) or [None, ""])[1],
            "rights": {**CDLI_RIGHTS, "attribution": cdli_attr},
        },
        "lines": lines,
        "lines_rights": {**CDLI_RIGHTS, "attribution": cdli_attr,
                         "note": "Normalized from the encoding; same rights as the ATF it derives from."},
    }
    if d.get("genre"):
        text["genre"] = d["genre"] + (f" / {d['subgenre']}" if d.get("subgenre") else "")
    if annotations:
        text["annotations"] = annotations
    mt = machine_translation(d, lines, src_file)
    if mt:
        text["translations"] = [{k: v for k, v in mt.items() if v is not None}]
    # no human translation is packaged for any of these tablets

    rel = src_file.relative_to(ROOT).as_posix()
    prov = [
        {"field": "texts[0].encoding", "source": SRC_CDLI, "retrieved": snap_date, "retrieved_basis": "file modification date",
         "sha256": snap_sha, "snapshot": rel,
         "note": "sha256 covers the packaged data/texts file, not the original CDLI download (its hash was not logged)."},
        {"field": "context", "source": SRC_CDLI, "retrieved": snap_date, "retrieved_basis": "file modification date",
         "sha256": snap_sha, "snapshot": rel},
    ]
    if mt:
        prov.append({"field": "texts[0].translations[0]", "source": SRC_MODEL, "retrieved": snap_date,
                     "retrieved_basis": "file modification date",
                     "sha256": snap_sha, "snapshot": rel,
                     "note": f"translated_on {d['translation_meta']['translated_on']}; sha256 covers the packaged file that carries the draft."})

    refs = []
    if d.get("cdli_url"):
        refs.append({"type": "catalogue", "cite": f"CDLI {pid}", "url": d["cdli_url"], "source": SRC_CDLI})
    if d.get("primary_publication"):
        refs.append({"type": "edition", "cite": d["primary_publication"]})

    notes = []
    if d.get("translation_status"):
        notes.append(f"repo translation_status: {d['translation_status']} ({d.get('translation_label', '')})")
    if frags:
        notes.append("Join pieces are listed in object.fragments (no artifact IDs exist for them in the repo data).")
    if lang == "und":
        notes.append("Source language field is empty; language set to 'und'.")
    if d.get("language") in ("Elamite", "Eblaite") and mt:
        notes.append(f"The machine draft used the Akkadian prompt prefix on {d['language']} text.")

    art = {
        "schema": "unread-artifact/0.1",
        "id": f"ua:artifact:cdli-{pid}",
        "identifiers": ident,
        "object": obj,
        "context": ctx,
        "images": [],
        "metadata_rights": {**CDLI_RIGHTS, "attribution": cdli_attr},
        "texts": [text],
        "provenance": prov,
        "references": refs,
        "record": {"created": dt.date.today().isoformat(), "tool": "scripts/pipeline/cuneiform_to_artifact.py", "notes": notes},
    }
    return art


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*", help=f"P-numbers (default: {' '.join(DEFAULT_IDS)})")
    ap.add_argument("--out", type=Path, default=ROOT / "work" / "artifacts")
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    ids = args.ids or DEFAULT_IDS
    schema = va.load_schema()
    registry = va.load_registry(None)
    rc = 0
    for pid in ids:
        art = convert(pid)
        path = args.out / f"{pid}.json"
        path.write_text(json.dumps(art, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        t = art["texts"][0]
        dmg = sum(len(l.get("damage", [])) for l in t["lines"])
        mt = len(t["translations"][0]["lines"]) if t.get("translations") else 0
        line = f"wrote {path.relative_to(ROOT)}: {len(t['lines'])} lines, {dmg} damage spans, {mt} machine lines"
        if not args.no_validate:
            errs = va.validate_doc(art, schema, registry)
            line += "  VALID" if not errs else f"  INVALID ({len(errs)})"
            print(line)
            for e in errs[:10]:
                print("   ", e)
            rc |= 1 if errs else 0
        else:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main())
