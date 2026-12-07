#!/usr/bin/env python3
"""TLA sentence rows (Egyptian) and TLHdig AOxml files (Hittite) -> unread-artifact/0.2.

Usage:
  python3 scripts/pipeline/tla_tlhdig_to_artifact.py pilot --tla-dir DIR --tlh-dir DIR --out OUT_DIR
  python3 scripts/pipeline/tla_tlhdig_to_artifact.py tla --jsonl FILE --kind earlier|late|demotic --row N --out OUT_DIR
  python3 scripts/pipeline/tla_tlhdig_to_artifact.py tlh --xml FILE --folder "CTH 69_XML_SVH" --out OUT_DIR

TLA (Thesaurus Linguae Aegyptiae premium sentence sets, CC BY-SA 4.0): each row becomes a record_type=sentence
artifact with one line, the full token layer (lemma, UPOS, gloss), the hieroglyph string in line.forms, the
German translation (status complete, translator objects with person/project kind) and dated entries.

TLHdig (Beta 0.4, CC BY 4.0 on Zenodo): each file becomes a composite artifact plus one stub artifact per
physical piece listed in AO:Manuscripts. Pieces are parts (kind fragment) with their artifact IDs, lines carry
part/witness for '{€1+2}' lines, '+' and '(+)' become typed direct/indirect joins between the stubs, del_in/del_fin
= broken, laes_in/laes_fin = damaged, ras = erased, clause breaks, footnotes, determinative/Sumerogram/Akkadogram
rendering and the per-line cuneiform Unicode string are all kept. Rights: the XML has no license line, so license_evidence has scope 'dataset' (the Zenodo record;
train_grant_scope=dataset is approved). Every rights object records both licence statements (Zenodo
CC BY 4.0 and the hethport.net/TLHdig footer CC BY-SA 4.0) and release_terms = the stricter reading
(CC BY-SA 4.0 share-alike plus attribution to TLHdig).
"""
from __future__ import annotations

import argparse
import collections
import copy
import datetime as dt
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_artifact as va  # noqa: E402

TODAY = dt.date.today().isoformat()
PLACEHOLDER = "…"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_s(s: str) -> str:
    return sha(s.encode("utf-8"))


# =============================================================================== TLA
TLA = {
    "earlier": ("tla-Earlier_Egyptian_original-v18-premium", "ua:src:tla-earlier-egyptian-v18", "Egyp", "Earlier Egyptian (Old/Middle)"),
    "demotic": ("tla-demotic-v18-premium", "ua:src:tla-demotic-v18", "Egyd", "Demotic"),
    "late": ("tla-late_egyptian-v19-premium", "ua:src:tla-late-egyptian-v19", "Egyp", "Late Egyptian"),
}


def contributors(authors: str):
    out = []
    for a in [x.strip() for x in (authors or "").split(";") if x.strip()]:
        for piece in ([a] if not a.startswith("AV ") else [p.strip() for p in a.split(", ")]):
            out.append({"name": piece, "role": "translator", "kind": "project" if piece.startswith("AV ") else "person"})
    return out


def tla_artifact(registry: dict, key: str, idx: int, rows_raw: list[bytes], file_sha: str, jsonl_path: str):
    name, src, script, stage = TLA[key]
    raw = rows_raw[idx]
    row = json.loads(raw)
    body = raw.decode("utf-8").rstrip("\n")
    rid = sha(raw)[:10]
    srow = registry.get(src, {})
    attribution = (srow.get("attribution") or f"Thesaurus Linguae Aegyptiae, {name}, CC BY-SA 4.0")
    base_use = ["eval", "display", "link"]
    use = ["train"] + base_use if srow.get("train_approved") else base_use
    rights = {"license": "CC-BY-SA-4.0", "use": use, "source": src, "attribution": attribution, "license_url": "https://creativecommons.org/licenses/by-sa/4.0/"}
    translit = row["transliteration"]
    toks = translit.split()
    lem, upos, gloss = row.get("lemmatization", "").split(), row.get("UPOS", "").split(), row.get("glossing", "").split()
    tokens, off = [], 0
    for i, f in enumerate(toks):
        a = translit.index(f, off); off = a + len(f)
        t = {"form": f, "span": [a, off]}
        if i < len(lem):
            lid, _, lm = lem[i].partition("|")
            t["lemma"] = lm or lem[i]
            t["note"] = f"TLA lemma {lid}"
        if i < len(upos): t["pos"] = upos[i]
        if i < len(gloss): t["gloss"] = gloss[i]
        tokens.append(t)
    line = {"id": "l0001", "n": "1", "translit": translit, "tokens": tokens}
    if row.get("hieroglyphs"):
        line["forms"] = {"hieroglyph": row["hieroglyphs"]}
    census = {"fields": sorted(row), "tokens": len(toks), "token_arrays_aligned": len(toks) == len(lem) == len(upos) == len(gloss),
              "hieroglyph_g_tags": len(re.findall(r"<g>", row.get("hieroglyphs") or "")), "has_authors": "authors" in row}
    lossy: dict[str, int] = {}
    gaps = {"sentence row has no ID of its own (row index + sha256 prefix used)": 1,
            "no object, text or position of the sentence inside its source text": 1,
            "no English translation (German only)": 1}
    if not row.get("authors"): gaps["translator not named for this row"] = 1
    if re.search(r"\$[^$]+\$", row.get("translation", "")): lossy["TLA inline markup ($...$) kept verbatim inside the German translation"] = 1
    if "<g>" in row.get("hieroglyphs", ""): lossy["Gardiner <g> codes kept inline in the hieroglyph string (not parsed)"] = census["hieroglyph_g_tags"]
    art = {
        "schema": "unread-artifact/0.2", "record_type": "sentence", "id": f"ua:artifact:tla-{key}-{rid}",
        "identifiers": [{"scheme": "tla-dataset", "value": name, "role": "primary", "source": src},
                        {"scheme": "tla-row", "value": str(idx), "role": "alt", "source": src, "note": "position in the jsonl file; not stable across dataset versions"},
                        {"scheme": "sha256-prefix", "value": rid, "role": "alt", "source": src, "note": "first 10 hex of the row's sha256"}],
        "context": {"period": stage, "note": "Findspot, object and text are not in the premium sets."}, "images": [],
        "metadata_rights": {**rights, "use": base_use},
        "texts": [{
            "id": f"ua:text:tla-{key}-{rid}", "language": "egy", "script": script, "unit": "sentence", "genre": "sentence",
            "encoding": {"format": "tla-json", "body": body, "sha256": sha_s(body), "source": src, "language_code_in_source": "egy", "rights": rights},
            "lines": [line], "lines_rights": {**rights, "note": "Transliteration and token layer of the sentence."},
            "translations": [{"id": "tr-de", "lang": "de", "kind": "human", "source": src,
                              "by": contributors(row.get("authors")) or "TLA editors (not named per sentence in this dataset)", "status": "complete",
                              "rights": {**rights}, "lines": [{"refs": ["l0001"], "text": row["translation"]}]}]}],
        "provenance": [{"field": "texts[0].encoding", "source": src, "retrieved": TODAY, "retrieved_basis": "download from huggingface.co (train.jsonl)",
                        "sha256": file_sha, "snapshot": jsonl_path, "note": "sha256 covers the whole jsonl file; the row has no identifier of its own."},
                       {"field": "texts[0].translations[0]", "source": src, "retrieved": TODAY, "sha256": file_sha, "snapshot": jsonl_path},
                       {"field": "context", "source": src, "retrieved": TODAY, "sha256": file_sha, "snapshot": jsonl_path}],
        "references": [{"type": "online-record", "cite": name, "url": f"https://huggingface.co/datasets/thesaurus-linguae-aegyptiae/{name}", "source": src}],
        "record": {"created": TODAY, "tool": "scripts/pipeline/tla_tlhdig_to_artifact.py"}}
    try:
        a, b = int(row.get("dateNotBefore")), int(row.get("dateNotAfter"))
        art["context"]["date_range"] = [a, b]
        art["context"]["dates"] = [{"kind": "composition", "from": a, "to": b, "precision": "year", "text": f"{row['dateNotBefore']}..{row['dateNotAfter']}"}]
    except (TypeError, ValueError):
        gaps["no usable date range"] = 1
    summ = {"id": art["id"], "tradition": "Egyptian", "lines": 1, "tokens": len(tokens), "census": census, "lossy": lossy, "source_gaps": gaps}
    return art, summ


# =============================================================================== TLHdig
SURF = {"Vs.": "obverse", "Rs.": "reverse", "lk. Rd.": "left edge", "r. Rd.": "right edge", "u. Rd.": "lower edge", "o. Rd.": "upper edge"}
LANG = {"Hit": "hit", "Hat": "xht", "Hur": "xhu", "Luw": "xlu", "Akk": "akk", "Sum": "sux", "Pal": "plq"}


def strip_markup(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()


def tlh_artifacts(registry: dict, path: str, folder: str):
    raw_bytes = open(path, "rb").read()
    raw = raw_bytes.decode("utf-8")
    root = ET.fromstring(raw_bytes)
    docid = root.find(".//docID").text.strip()
    man_raw = re.search(r"<AO:Manuscripts>.*?</AO:Manuscripts>", raw, re.S).group(0)
    pieces = []
    for m in re.finditer(r"<AO:(TxtPubl|InvNr)>(.*?)</AO:\1>\s*\{€(\d+)\}\s*(\(\+\)|\+)?", man_raw):
        name = m.group(2).strip()
        inner = re.search(r"\s(\(\+\)|\+)$", name)
        pieces.append({"kind": m.group(1), "name": re.sub(r"\s*\(?\+\)?$", "", name).strip(), "n": m.group(3), "join_next": m.group(4), "inner": inner.group(1) if inner else None})
    cth = re.match(r"CTH (\S+?)_XML_(\w+)", folder)
    cth_no, sub = cth.group(1), cth.group(2)
    slug = re.sub(r"[^a-z0-9]+", "-", docid.lower()).strip("-")
    src = "ua:src:tlhdig-0.4"
    srow = registry.get(src, {})
    base_use = ["eval", "display", "link"]
    use = ["train"] + base_use if srow.get("train_approved") else base_use
    ev_text = "Zenodo record 24373727 (TLHdig Beta Version 0.4, published 2026-11-19), license: cc-by-4.0"
    website_text = "This work is licensed under a Creative Commons Attribution-ShareAlike 4.0 International License"
    attr = srow.get("attribution") or "Müller, Gerfrid; Prechel, Doris; Rieken, Elisabeth; Schwemer, Daniel. Thesaurus Linguarum Hethaeorum digitalis (TLHdig) Beta Version 0.4. Zenodo, 2026-11-19. https://doi.org/10.5281/zenodo.24373727."
    statements = [
        {"id": "CC-BY-4.0", "role": "deposit", "where": "https://zenodo.org/records/24373727", "url": "https://creativecommons.org/licenses/by/4.0/",
         "text": ev_text},
        {"id": "CC-BY-SA-4.0", "role": "website", "where": "https://hethport.net/TLHdig/ (site footer)", "url": "https://creativecommons.org/licenses/by-sa/4.0/",
         "text": website_text},
    ]
    release_terms = {"license": "CC-BY-SA-4.0", "share_alike": True, "attribution_required": True, "attribution": attr,
                     "note": "Stricter of the two statements on this record (Zenodo CC BY 4.0 and hethport.net/TLHdig CC BY-SA 4.0). Derived work and republished transliterations are released under CC BY-SA 4.0 with attribution to TLHdig."}
    rights = {"license": "CC-BY-4.0", "use": use, "source": src, "license_url": "https://creativecommons.org/licenses/by/4.0/",
              "attribution": attr,
              "license_evidence": {"scope": "dataset", "text": ev_text, "sha256": sha_s(ev_text), "where": "https://zenodo.org/api/records/24373727", "url": "https://zenodo.org/records/24373727"},
              "license_statements": statements,
              "release_terms": release_terms,
              "note": "The XML carries no license line; the training grant is the Zenodo deposit (CC BY 4.0, dataset scope, approved 2026-12-06). Both licence statements are recorded; release_terms are the stricter reading (CC BY-SA 4.0 + attribution to TLHdig)."}
    meta_rights = copy.deepcopy({k: v for k, v in rights.items() if k != "license_evidence"}); meta_rights["use"] = list(base_use)
    snap = f"zenodo:24373727/{folder}/{os.path.basename(path)}"
    fsha = sha(raw_bytes)
    stubs = []
    for p in pieces:
        pid = f"ua:artifact:tlhdig-{slug}-p{p['n']}"
        p["artifact"] = pid
        stubs.append({"schema": "unread-artifact/0.2", "id": pid,
                      "identifiers": [{"scheme": "publication" if p["kind"] == "TxtPubl" else "inventory", "value": p["name"], "role": "primary", "source": src},
                                      {"scheme": "tlhdig-piece", "value": f"€{p['n']}", "role": "alt", "source": src, "note": f"piece marker in {docid}"}],
                      "object": {"type": "tablet fragment"}, "context": {}, "images": [], "metadata_rights": meta_rights, "texts": [],
                      "provenance": [{"field": "identifiers", "source": src, "retrieved": TODAY, "retrieved_basis": "Zenodo download", "sha256": fsha, "snapshot": snap}],
                      "references": [], "record": {"created": TODAY, "tool": "scripts/pipeline/tla_tlhdig_to_artifact.py", "notes": [f"Stub derived from the AO:Manuscripts join list of {docid}; TLHdig holds no data of its own for this piece."]}})
    for i, p in enumerate(pieces[:-1]):
        if p["join_next"]:
            stubs[i]["joins"] = [{"kind": "direct" if p["join_next"] == "+" else "indirect", "artifact": stubs[i + 1]["id"], "source": src,
                                  "note": f"'{p['join_next']}' after {p['name']} in AO:Manuscripts of {docid}"}]
    piece_by_n = {p["n"]: p for p in pieces}

    lost, gaps, kept = collections.Counter(), collections.Counter(), collections.Counter()
    ex = collections.defaultdict(list)
    text_el = root.find(".//text")
    lines, apparatus, annotations = [], [], []
    st = {"cur": None, "open": [], "pending_ann": []}

    def new_line(lb):
        flush()
        lnr = lb.get("lnr") or ""
        m = re.match(r"\s*(?:\{€([\d+]+)\}\s*)?(.*)$", lnr)
        pc, rest = m.group(1), m.group(2).strip()
        sm = re.match(r"(?:(\S+)/)?(?:(Vs\.|Rs\.|lk\. Rd\.|r\. Rd\.|u\. Rd\.|o\. Rd\.)\s*)?(?:(?P<col>[IVX]+)\s+)?(?P<n>\S+)$", rest)
        surface = column = None
        if sm:
            surface = SURF.get(sm.group(2) or "", sm.group(2)); column = sm.group("col")
        nums = [x for x in (pc or "").split("+") if x]
        wit = [piece_by_n[x]["artifact"] for x in nums if x in piece_by_n]
        if len(wit) != len(nums): gaps["line cites a piece marker not in AO:Manuscripts"] += 1
        c = {"n": rest, "pieces": nums, "wit": wit, "surface": surface, "column": f"column {column}" if column else None, "chars": [], "spans": [], "app": [], "lg": lb.get("lg"), "cu": lb.get("cu")}
        st["cur"] = c
        for ok in st["open"]: ok["start"] = 0
        for a in st["pending_ann"]: a["_bind"] = len(lines) + 1
        annotations.extend(st["pending_ann"]); st["pending_ann"] = []
        if len(wit) > 1: kept["line spanning two pieces -> line.witness"] += 1

    def flush():
        c = st["cur"]
        if c is None: return
        for ok in st["open"]:
            if len(c["chars"]) > ok["start"]: c["spans"].append({"span": [ok["start"], len(c["chars"])], "kind": ok["kind"], **ok["meta"]})
        while c["chars"] and c["chars"][-1] == " ": c["chars"].pop()
        text = "".join(c["chars"]); n = len(text)
        sp = []
        for s in c["spans"]:
            a, b = s["span"][0], min(s["span"][1], n)
            if b > a: sp.append({**s, "span": [a, b], "text": text[a:b]})
        sp.sort(key=lambda s: (s["span"][0], s["span"][1], s["kind"]))
        lid = f"l{len(lines) + 1:04d}"
        d = {"id": lid, "n": c["n"], "translit": text}
        if c["wit"]:
            d["part"] = f"frag-{c['pieces'][0]}"
            if len(c["wit"]) > 1: d["witness"] = c["wit"]
            else: d["witness"] = c["wit"]
        if c["surface"]: d["surface"] = c["surface"]
        if c["column"]: d["column"] = c["column"]
        lg = LANG.get(c["lg"] or "")
        if lg and lg != "hit": d["lang"] = lg
        if c["cu"]: d["forms"] = {"cuneiform": c["cu"]}
        if sp: d["damage"] = sp
        # tokens: one per word from the recorded word offsets
        if c.get("words"):
            d["tokens"] = [{"form": text[a:b], "span": [a, b], **({"lang": lg} if lg else {})} for a, b in c["words"] if b > a and b <= n and text[a:b].strip()]
        for e in c["app"]:
            a = {"line": lid, "type": e["type"], "text": e["text"]}
            if e.get("lang"): a["lang"] = e["lang"]
            if e["start"] <= n: a["span"] = [min(e["start"], n), min(e["start"], n)]
            apparatus.append(a)
        lines.append(d); st["cur"] = None

    def addc(s):
        c = st["cur"]
        if c is None: return
        for ch in s:
            if ch.isspace():
                if c["chars"] and c["chars"][-1] != " ": c["chars"].append(" ")
            else: c["chars"].append(ch)

    def op(kind, **meta): st["open"].append({"kind": kind, "start": len(st["cur"]["chars"]) if st["cur"] else 0, "meta": meta})

    def cl(kind):
        for i in range(len(st["open"]) - 1, -1, -1):
            if st["open"][i]["kind"] == kind:
                ok = st["open"].pop(i); c = st["cur"]
                if c is not None and len(c["chars"]) > ok["start"]: c["spans"].append({"span": [ok["start"], len(c["chars"])], "kind": kind, **ok["meta"]})
                return

    def span_around(kind, text, **meta):
        c = st["cur"]
        s0 = len(c["chars"]); addc(text)
        if len(c["chars"]) > s0: c["spans"].append({"span": [s0, len(c["chars"])], "kind": kind, **meta})

    def evt(typ, text, lang=None):
        c = st["cur"]
        if c is not None: c["app"].append({"type": typ, "text": text, "start": len(c["chars"]), **({"lang": lang} if lang else {})})

    def word(w):
        c = st["cur"]
        if c is None: return
        if c["chars"] and c["chars"][-1] != " ": c["chars"].append(" ")
        w_start = len(c["chars"])

        def rec(e):
            t = e.tag.split("}")[-1]
            if t == "del_in": op("broken"); return
            if t == "del_fin": cl("broken"); return
            if t == "laes_in": op("damaged"); return
            if t == "laes_fin": cl("damaged"); return
            if t == "ras_in": op("erased", render="Rasur"); kept["ras -> erased"] += 1; return
            if t == "ras_fin": cl("erased"); return
            if t == "add_in": op("added", place="other"); kept["add -> added"] += 1; return
            if t == "add_fin": cl("added"); return
            if t == "surpl": lost["surpl element dropped"] += 1; return
            if t == "corr":
                s0 = len(c["chars"])
                while s0 > 0 and c["chars"][s0 - 1] not in " -": s0 -= 1
                cc = e.get("c") or ""
                if s0 < len(c["chars"]):
                    if "?" in cc: c["spans"].append({"span": [s0, len(c["chars"])], "kind": "uncertain"})
                    if "!" in cc: c["spans"].append({"span": [s0, len(c["chars"])], "kind": "corrected"})
                if cc and not set(cc) <= set("?!"): lost[f"corr c={cc} not understood"] += 1
                kept["corr c=?/! -> uncertain/corrected"] += 1; return
            if t == "note":
                body = strip_markup(re.sub(r"&lt;.*?&gt;", "", e.get("c") or ""))
                evt("footnote", body or "(empty footnote)", "de"); kept["note -> apparatus.footnote"] += 1
                if len(ex["footnote"]) < 2: ex["footnote"].append(body[:140])
                return
            if t == "space": evt("other", f"space c={e.get('c')}"); kept["space -> apparatus"] += 1; return
            if t == "gap":
                lab = e.get("c") or ""
                if "Rasur" in lab:
                    span_around("erased", PLACEHOLDER, render=lab, reason=lab)
                else:
                    span_around("gap", PLACEHOLDER, reason=lab or "unspecified", certainty="unknown", unit="unknown")
                kept["gap c=label -> gap/erased"] += 1; return
            if t == "clb": evt("other", f"clause {e.get('id')}"); kept["clb -> apparatus(clause)"] += 1; return
            if t == "d":
                span_around("formatted", "°" + (e.text or "") + "°", render="determinative"); kept["d -> formatted(determinative)"] += 1; return
            if t in ("sGr", "aGr"):
                s0 = len(c["chars"])
                addc(e.text or "")
                for ch in e: rec(ch); addc(ch.tail or "")
                if len(c["chars"]) > s0: c["spans"].append({"span": [s0, len(c["chars"])], "kind": "formatted", "render": "sumerogram" if t == "sGr" else "akkadogram"})
                kept[f"{t} -> formatted"] += 1; return
            if e is not w and t not in ("num", "w"): lost[f"element not mapped: {t}"] += 1
            addc(e.text or "")
            for ch in e: rec(ch); addc(ch.tail or "")
        rec(w)
        c.setdefault("words", []).append((w_start, len(c["chars"])))

    for el in text_el:
        t = el.tag.split("}")[-1]
        if t == "lb": new_line(el)
        elif t == "w": word(el)
        elif t in ("parsep", "parsep_dbl"):
            st["pending_ann"].append({"kind": "state", "text": "paragraph line" + (" (double)" if t.endswith("dbl") else "")}); kept["parsep -> annotation"] += 1
        elif t == "clb": evt("other", f"clause {el.get('id')}"); kept["clb -> apparatus(clause)"] += 1
        elif t == "gap":
            c = st["cur"]
            lab = el.get("c") or ""
            if c is not None:
                span_around("erased" if "Rasur" in lab else "gap", PLACEHOLDER, **({"render": lab, "reason": lab} if "Rasur" in lab else {"reason": lab or "unspecified", "certainty": "unknown", "unit": "unknown"}))
                kept["gap c=label -> gap/erased"] += 1
        elif t == "note":
            evt("footnote", strip_markup(re.sub(r"&lt;.*?&gt;", "", el.get("c") or "")) or "(empty footnote)", "de"); kept["note -> apparatus.footnote"] += 1
        elif t in ("tabsep",): lost["tabsep dropped"] += 1
        elif t == "text:tab": lost["tab dropped"] += 1
        elif t == "Manuscripts": pass  # read above (joins, pieces)
        else: lost[f"element not mapped: {t}"] += 1
    flush()
    ann_out = []
    for a in annotations:
        b = a.pop("_bind", None)
        if b and b <= len(lines): a["before"] = f"l{b:04d}"
        ann_out.append(a)
    for a in st["pending_ann"]: ann_out.append(a)
    # raw per-line fragments
    ed = raw[raw.find("<text "):]
    offs = [m.start() for m in re.finditer(r"<lb\b", ed)]
    segs = [ed[o:(offs[i + 1] if i + 1 < len(offs) else len(ed))].strip() for i, o in enumerate(offs)]
    aligned = len(segs) == len(lines)
    if aligned:
        for i, l in enumerate(lines): l["atf"] = segs[i]
    else: lost["raw line alignment failed"] += 1
    gaps["no translations in the dataset"] = 1
    gaps["no date, findspot or material in the dataset"] = 1
    for p in pieces:
        if p["inner"] and p["join_next"] and p["inner"] != p["join_next"]:
            gaps["join marker inside AO:TxtPubl text disagrees with the marker after {€n}"] += 1
            if len(ex["join_marker"]) < 3: ex["join_marker"].append(f"{p['name']} inner '{p['inner']}' vs after-marker '{p['join_next']}'")
    parts = [{"id": f"frag-{p['n']}", "kind": "fragment", "label": p["name"], "artifact": p["artifact"]} for p in pieces]
    text = {"id": f"ua:text:tlhdig-{slug}", "language": "hit", "script": "Xsux", "unit": "line", "genre": f"CTH {cth_no} ({sub})", "title": docid,
            "witnesses": [p["artifact"] for p in pieces],
            "encoding": {"format": "aoxml", "body": raw, "sha256": fsha, "source": src, "language_code_in_source": "Hit", "rights": rights},
            "lines": lines, "lines_rights": {**rights, "note": "Normalized from the TLHdig XML; same rights as the XML it derives from."}, "parts": parts}
    if apparatus: text["apparatus"] = apparatus
    if ann_out: text["annotations"] = ann_out
    art = {"schema": "unread-artifact/0.2", "id": f"ua:artifact:tlhdig-{slug}",
           "identifiers": [{"scheme": "tlhdig-docid", "value": docid, "role": "primary", "source": src}, {"scheme": "cth", "value": cth_no, "role": "crosswalk", "source": src},
                           {"scheme": "tlhdig-file", "value": f"{folder}/{os.path.basename(path)}", "role": "alt", "source": src}],
           "object": {"type": "composite (join of tablet fragments)", "fragments": [p["name"] for p in pieces]},
           "context": {"note": "TLHdig carries no findspot, date or material for this text."}, "images": [], "metadata_rights": meta_rights, "texts": [text],
           "provenance": [{"field": "texts[0].encoding", "source": src, "retrieved": TODAY, "retrieved_basis": "Zenodo download", "sha256": fsha, "snapshot": snap}],
           "references": [{"type": "online-record", "cite": "TLHdig Beta 0.4 dataset", "url": "https://zenodo.org/records/24373727", "source": src}],
           "record": {"created": TODAY, "tool": "scripts/pipeline/tla_tlhdig_to_artifact.py", "notes": [f"{len(pieces)} pieces from AO:Manuscripts: " + " ".join(f"{p['name']}{(' ' + p['join_next']) if p['join_next'] else ''}" for p in pieces)]}}
    summ = {"id": art["id"], "tradition": "Hittite", "docid": docid, "pieces": len(pieces), "lines": len(lines), "damage_spans": sum(len(l.get("damage", [])) for l in lines),
            "tokens": sum(len(l.get("tokens", [])) for l in lines), "apparatus": len(apparatus), "direct_joins": sum(1 for p in pieces if p["join_next"] == "+"),
            "indirect_joins": sum(1 for p in pieces if p["join_next"] == "(+)"), "kept": dict(kept), "lossy": dict(lost), "source_gaps": dict(gaps), "lossy_examples": dict(ex),
            "raw_line_alignment_ok": aligned, "bytes": len(raw_bytes)}
    return art, stubs, summ


# =============================================================================== CLI
def write(out: Path, name: str, doc: dict):
    (out / "artifacts").mkdir(parents=True, exist_ok=True)
    (out / "artifacts" / name).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def run_tla(registry, args_out: Path, key: str, jsonl: str, row_idx: int | None, results: dict):
    data = open(jsonl, "rb").read()
    rows_raw = [l for l in data.split(b"\n") if l.strip()]
    if row_idx is None:  # pilot rule: first row matching a feature we want to stress
        pred = {"earlier": lambda r: "<g>" in r.get("hieroglyphs", "") and len(r["transliteration"].split()) >= 8,
                "late": lambda r: True,
                "demotic": lambda r: ";" in r.get("authors", "") and len(r["transliteration"].split()) >= 8}[key]
        row_idx = next(i for i, rr in enumerate(rows_raw) if pred(json.loads(rr)))
    art, summ = tla_artifact(registry, key, row_idx, rows_raw, sha(data), jsonl)
    errs = va.validate_doc(art, None, registry)
    write(args_out, f"egyptian-{art['id'].split(':')[-1]}.json", art)
    summ["validation"] = "PASS" if not errs else "FAIL"; summ["validation_errors"] = errs[:5]
    results["records"].append(summ)
    print(art["id"], f"row {row_idx}", summ["validation"])


def run_tlh(registry, out: Path, xml: str, folder: str, results: dict):
    art, stubs, summ = tlh_artifacts(registry, xml, folder)
    errs = va.validate_doc(art, None, registry)
    nm = art["id"].split(":")[-1]
    write(out, f"hittite-{nm}.json", art)
    stub_fail = 0
    for s in stubs:
        e = va.validate_doc(s, None, registry)
        stub_fail += 1 if e else 0
        write(out, f"hittite-{s['id'].split(':')[-1]}.json", s)
        if e: summ.setdefault("stub_errors", []).extend(e[:2])
    summ["validation"] = "PASS" if not errs else "FAIL"; summ["validation_errors"] = errs[:5]
    summ["stubs"] = len(stubs); summ["stubs_failed"] = stub_fail
    results["records"].append(summ)
    print(art["id"], summ["lines"], "lines", summ["pieces"], "pieces", summ["validation"], f"stubs {len(stubs) - stub_fail}/{len(stubs)} ok", "align" if summ["raw_line_alignment_ok"] else "NOALIGN")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--registry", type=Path, default=va.REGISTRY_PATH)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("pilot"); p.add_argument("--tla-dir", required=True); p.add_argument("--tlh-dir", required=True); p.add_argument("--out", required=True)
    p = sp.add_parser("tla"); p.add_argument("--jsonl", required=True); p.add_argument("--kind", choices=list(TLA), required=True); p.add_argument("--row", type=int); p.add_argument("--out", required=True)
    p = sp.add_parser("tlh"); p.add_argument("--xml", required=True); p.add_argument("--folder", required=True); p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    registry = va.load_registry(a.registry)
    out = Path(a.out)
    results = {"tool": "tla_tlhdig_to_artifact.py", "date": TODAY, "records": []}
    if a.cmd == "pilot":
        for key in ("earlier", "late", "demotic"):
            run_tla(registry, out, key, f"{a.tla_dir}/{TLA[key][0]}.jsonl", None, results)
        base = next(d for d in os.listdir(a.tlh_dir) if d.startswith("TLHbasis"))
        for folder, fn in (("CTH 492_XML_BESRIT", "KBo 51.101+.xml"), ("CTH 69_XML_SVH", "KUB 19.49+.xml"), ("CTH 450_XML_BESRIT", "KUB 30.16+.xml")):
            run_tlh(registry, out, f"{a.tlh_dir}/{base}/{folder}/{fn}", folder, results)
    elif a.cmd == "tla":
        run_tla(registry, out, a.kind, a.jsonl, a.row, results)
    else:
        run_tlh(registry, out, a.xml, a.folder, results)
    (out / "results-tla-tlh.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if all(r["validation"] == "PASS" for r in results["records"]) else 1


if __name__ == "__main__":
    sys.exit(main())
