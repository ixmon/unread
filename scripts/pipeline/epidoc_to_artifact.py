#!/usr/bin/env python3
"""EpiDoc (papyri.info idp.data: DDbDP + HGV metadata + translations) -> unread-artifact/0.2.

Usage:
  python3 scripts/pipeline/epidoc_to_artifact.py --idp /path/to/idp.data --out OUT_DIR TM [TM ...]
  python3 scripts/pipeline/epidoc_to_artifact.py --idp ... --out OUT_DIR --tm-file tms.txt [--no-validate]

For each Trismegistos number it reads DDbDP/<TM//1000>/<TM>.xml, HGV_meta_EpiDoc/*/<TM>.xml and
Translations/<TM//1000>/<TM>-*.xml, writes OUT_DIR/artifacts/greek-tm-<TM>.json, a per-text
OUT_DIR/census/greek-tm-<TM>.json, and OUT_DIR/results.json (counts, validation pass/fail, failures by
reason, lossy fields). Every output is run through validate_artifact.py unless --no-validate is given.

What it keeps (so nothing is flattened that 0.2 can hold):
  * the DDbDP EpiDoc file verbatim with sha256, plus each line's verbatim EpiDoc fragment in line.atf
  * Leiden editorial markup as stand-off spans: supplied/lost -> broken, unclear -> damaged, ex -> expanded,
    add/del/erasure with place, surplus, gap (quantity/unit/certainty/at_least), num (value), hi, foreign
  * choice orig/reg and sic/corr as line.reg entries (translit keeps the document's own form)
  * app lem/rdg, footnotes, vacat, paragraphos, symbols (g) as text.apparatus entries
  * textpart/column/fragment tree as text.parts, handShift as text.hands + line.hand, lb break=no as line.cont
  * typed identifiers (TM, DDbDP hybrid/filename/perseus, HGV, publications, APIS, inventory), dated entries
    with day precision and 'mentioned' dates, place hierarchy with Pleiades/TM IDs
  * every translation file: line-aligned when its (n) markers resolve, pointer stubs as status=pointer,
    translator names from the file header or trailing credit, per-file license evidence
Rights are read from the files themselves: a DDbDP or translation file that carries the CC BY line in its own
header gets license_evidence (scope=record) and, if the registry source has train approval, 'train'.
Files without such a line (HGV metadata, 15 of the 20 pilot texts' translation files) stay eval/display/link.

What it cannot express even in 0.2 is counted under `lossy` in the census (e.g. attributes it does not read,
markup inside notes, abbr/expan nesting).
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_artifact as va  # noqa: E402

TEI = "{http://www.tei-c.org/ns/1.0}"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
SRC_DDB, SRC_HGV, SRC_TR = "ua:src:papyri-ddbdp", "ua:src:papyri-hgv-meta", "ua:src:papyri-translations"
PLACEHOLDER = "…"  # one character per gap; the gap span carries the measured extent


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_s(s: str) -> str:
    return sha(s.encode("utf-8"))


def local(tag: str) -> str:
    return tag.split("}")[-1]


def slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s or "x"


def text_of(el) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# ----------------------------------------------------------------------------- line builder
class Builder:
    def __init__(self):
        self.lines: list[dict] = []
        self.cur: dict | None = None
        self.stack: list[dict] = []
        self.parts: list[dict] = []          # part entries, in order
        self.part_stack: list[dict] = []
        self.hand: str | None = None
        self.hands: list[dict] = []
        self.lost = collections.Counter()    # lossy: information the mapping could not keep
        self.kept = collections.Counter()    # mapped into a 0.2 field, by feature
        self.gaps = collections.Counter()    # information the SOURCE does not have (no translator, no line markers, no license line)
        self.ex: dict[str, list] = collections.defaultdict(list)

    def example(self, key, val, limit=3):
        if len(self.ex[key]) < limit:
            self.ex[key].append(val)

    # lines
    def _new(self, n=None, brk=None):
        return {"n": n, "brk": brk, "chars": [], "spans": [], "reg": [], "app": [], "hand": self.hand,
                "part": self.part_stack[-1]["id"] if self.part_stack else None, "partlabels": [p["label"] for p in self.part_stack], "partkinds": [p["kind"] for p in self.part_stack]}

    def start_line(self, n, brk):
        self._flush()
        self.cur = self._new(n, brk)
        if brk == "no" and self.lines:
            self.lines[-1]["cont"] = True
            self.kept["lb_break_no -> line.cont"] += 1
        for sp in self.stack:  # a span open across <lb> is cut in two
            sp["start"] = 0
            self.kept["span_split_at_lb"] += 1
        for ap in self.stack_app:
            pass

    stack_app: list = []

    def ensure(self):
        if self.cur is None:
            self.cur = self._new()
        return self.cur

    def pos(self) -> int:
        return len(self.ensure()["chars"])

    def add_text(self, s):
        if not s:
            return
        ch = self.ensure()["chars"]
        for c in s:
            if c.isspace():
                if ch and ch[-1] != " ":
                    ch.append(" ")
            else:
                ch.append(c)

    def open(self, kind, **meta):
        self.ensure()
        self.stack.append({"kind": kind, "start": len(self.cur["chars"]), "meta": meta})

    def close(self):
        sp = self.stack.pop()
        end = len(self.cur["chars"])
        if end > sp["start"]:
            self.cur["spans"].append({"span": [sp["start"], end], "kind": sp["kind"], **sp["meta"]})

    def event(self, bucket: str, /, **data):
        """Anchor an apparatus/reg entry at the current position of the current line; returns the entry."""
        c = self.ensure()
        e = {"start": len(c["chars"]), "end": None, **data}
        c[bucket].append(e)
        return e, c

    def _flush(self):
        c = self.cur
        if c is None:
            return
        if c["n"] is None and not c["chars"] and not c["spans"] and not c["app"] and not c["reg"]:
            self.cur = None
            return
        for sp in self.stack:
            end = len(c["chars"])
            if end > sp["start"]:
                c["spans"].append({"span": [sp["start"], end], "kind": sp["kind"], **sp["meta"]})
        while c["chars"] and c["chars"][-1] == " ":
            c["chars"].pop()
        n = len(c["chars"])
        text = "".join(c["chars"])
        spans = []
        for s in c["spans"]:
            a, b = s["span"]
            b = min(b, n)
            if b > a:
                spans.append({**s, "span": [a, b], "text": text[a:b]})
        spans.sort(key=lambda s: (s["span"][0], s["span"][1], s["kind"]))
        line = {"n": c["n"], "translit": text, "damage": spans, "reg": [], "app": [], "hand": c["hand"], "part": c["part"],
                "partlabels": c["partlabels"], "partkinds": c["partkinds"], "brk": c["brk"]}
        for e in c["reg"]:
            a = min(e["start"], n); b = min(e["end"] if e["end"] is not None else n, n)
            if b >= a:
                line["reg"].append({**e, "span": [a, b]})
        for e in c["app"]:
            a = min(e["start"], n); b = min(e["end"] if e["end"] is not None else a, n)
            line["app"].append({**e, "span": [a, max(a, b)]})
        self.lines.append(line)
        self.cur = None

    def finish(self):
        self._flush()


# ----------------------------------------------------------------------------- source parsing
def census_raw(raw: str) -> dict:
    """Independent regex census of the edition, so the mapping cannot hide what it drops."""
    body = raw[raw.find('type="edition"'):]
    c = collections.Counter()
    for m in re.finditer(r"<(\w+)((?:\s+[\w:.-]+=\"[^\"]*\")*)\s*/?>", body):
        t, a = m.group(1), m.group(2)
        c[t] += 1
        for k, v in re.findall(r"([\w:.-]+)=\"([^\"]*)\"", a):
            if k in ("reason", "rend", "place", "type", "subtype", "unit", "break", "precision", "cert", "extent", "atLeast", "atMost", "evidence", "resp"):
                c[f"{t}@{k}={v}" if k not in ("atLeast", "atMost", "resp") else f"{t}@{k}"] += 1
    return dict(c)


def parse_hgv(path: str) -> dict:
    r = ET.parse(path).getroot()
    out = collections.defaultdict(list)
    for i in r.iterfind(f".//{TEI}publicationStmt/{TEI}idno"):
        out[i.get("type")].append((i.text or "").strip())
    meta = {"idno": out}
    t = r.find(f".//{TEI}titleStmt/{TEI}title")
    meta["title"] = text_of(t) if t is not None else ""
    meta["kw"] = [text_of(x) for x in r.iterfind(f".//{TEI}keywords/{TEI}term")]
    meta["material"] = [text_of(x) for x in r.iterfind(f".//{TEI}support/{TEI}material")]
    meta["dates"] = [{**d.attrib, "text": text_of(d)} for d in r.iterfind(f".//{TEI}origin/{TEI}origDate")]
    meta["places"] = [{**p.attrib, "text": text_of(p)} for p in r.iterfind(f".//{TEI}provenance/{TEI}p/{TEI}placeName")]
    meta["graphics"] = [g.get("url") for g in r.iterfind(f".//{TEI}graphic") if g.get("url")]
    pub = r.find(f".//{TEI}bibl[@subtype='principal']")
    if pub is not None:
        title = pub.find(f"{TEI}title")
        nums = [text_of(b) for b in pub.iterfind(f"{TEI}biblScope")]
        meta["principal"] = ((title.text if title is not None and title.text else "") + " " + " ".join(nums)).strip()
    meta["other_pubs"] = [text_of(b) for b in r.iterfind(f".//{TEI}bibl[@subtype='other']")]
    meta["translation_bibl"] = [text_of(b) for b in r.iterfind(f".//{TEI}bibl[@type='translations']")]
    meta["commentary"] = [text_of(d) for d in r.iterfind(f".//{TEI}div[@type='commentary'][@subtype='general']")]
    meta["mentioned_dates"] = [{**d.attrib, "text": text_of(d)} for d in r.iterfind(f".//{TEI}date[@type='mentioned']")]
    meta["has_availability"] = r.find(f".//{TEI}availability") is not None
    return meta


CREDIT_RE = re.compile(r"\(([A-ZÀ-Þ][\w.’'-]*\.?(?:\s+[A-ZÀ-Þ][\w.’'-]*\.?){0,4})\)\s*$")


def parse_translation(path: str) -> dict:
    raw = open(path, "rb").read()
    r = ET.fromstring(raw)
    ids = collections.defaultdict(list)
    for i in r.iterfind(f".//{TEI}publicationStmt/{TEI}idno"):
        ids[i.get("type")].append((i.text or "").strip())
    inv = [text_of(i) for i in r.iterfind(f".//{TEI}msIdentifier/{TEI}idno")]
    avail = r.find(f".//{TEI}availability")
    lic_text = lic_url = None
    if avail is not None:
        lic_text = norm_ws("".join(avail.itertext())).replace(" .", ".")
        ref = avail.find(f".//{TEI}ref[@type='license']")
        lic_url = ref.get("target") if ref is not None else None
    auth = r.find(f".//{TEI}publicationStmt/{TEI}authority")
    author_el = r.find(f".//{TEI}titleStmt/{TEI}author")
    div = r.find(f".//{TEI}div[@type='translation']")
    lang = (div.get(XML_LANG) if div is not None else None) or r.get(XML_LANG) or "und"
    parts = []

    def rec(e):
        t = local(e.tag)
        if t == "milestone" and e.get("unit") == "line":
            parts.append(f"\u0001{e.get('n')}\u0002")
        if e.text:
            parts.append(e.text)
        for ch in e:
            rec(ch)
            if ch.tail:
                parts.append(ch.tail)
        if t in ("p", "ab", "div"):
            parts.append("\n")
    if div is not None:
        rec(div)
    text = re.sub(r"[ \t]+", " ", "".join(parts))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    plain = re.sub(r"\u0001([^\u0002]*)\u0002 ?", r"(\1) ", text).strip()
    credit = CREDIT_RE.search(plain)
    by = None
    if author_el is not None and text_of(author_el) and text_of(author_el).lower() not in ("unknown", ""):
        by = {"name": text_of(author_el), "basis": "header"}
    elif credit and not re.search(r"\d", credit.group(1)) and len(credit.group(1)) > 3 and credit.group(1).lower() not in ("front", "back", "recto", "verso"):
        by = {"name": credit.group(1), "basis": "trailing credit in the translation text"}
    return {"path": path, "raw": raw, "sha": sha(raw), "ids": dict(ids), "inv": inv, "lic_text": lic_text, "lic_url": lic_url,
            "authority": auth.text.strip() if auth is not None and auth.text else None, "lang": lang, "marked": text, "plain": plain, "by": by,
            "stub": bool(re.match(r"\s*For a translation, see", plain)),
            "stub_target": re.sub(r"^\s*For a translation, see( the)?( record for)?\s*", "", plain).strip(" .") if plain.startswith("For a translation, see") else None}


# ----------------------------------------------------------------------------- date / place helpers
def year_of(s):
    if not s:
        return None
    m = re.match(r"(-?)(\d{4})", s)
    return int(m.group(2)) * (-1 if m.group(1) else 1) if m else None


def iso_of(s):
    return s if s and re.fullmatch(r"-?[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", s) else None


def date_entry(d: dict, kind: str) -> dict | None:
    e: dict = {"kind": kind}
    w = d.get("when")
    if w:
        e["from"] = e["to"] = year_of(w)
        e["precision"] = "day" if re.fullmatch(r"-?\d{4}-\d{2}-\d{2}", w) else ("month" if re.fullmatch(r"-?\d{4}-\d{2}", w) else "year")
        if iso_of(w): e["iso_from"] = e["iso_to"] = w
    else:
        a, b = year_of(d.get("notBefore")), year_of(d.get("notAfter"))
        if a is None and b is None:
            if not d.get("text"):
                return None
        else:
            e["from"] = a if a is not None else b
            e["to"] = b if b is not None else a
            e["precision"] = "year"
            if iso_of(d.get("notBefore")): e["iso_from"] = d["notBefore"]
            if iso_of(d.get("notAfter")): e["iso_to"] = d["notAfter"]
    if d.get("cert") in ("low", "medium"):
        e["certainty"] = "uncertain" if d["cert"] == "low" else "probable"
    elif d.get("precision") == "low":
        e["certainty"] = "probable"
    if d.get("text"):
        e["text"] = d["text"]
    if d.get("datingMethod"):
        e["basis"] = f"datingMethod {d['datingMethod']}"
    return e


def place_obj(p: dict) -> dict:
    out = {"name": p["text"]}
    refs = (p.get("ref") or "").split()
    ids = []
    for r in refs:
        m = re.search(r"pleiades\.stoa\.org/places/(\d+)", r)
        if m:
            ids.append({"scheme": "pleiades", "id": m.group(1)}); out.setdefault("pleiades", m.group(1))
        m = re.search(r"trismegistos\.org/place/(\d+)", r)
        if m:
            ids.append({"scheme": "tm", "id": m.group(1)})
        m = re.search(r"geonames\.org/(\d+)", r)
        if m:
            ids.append({"scheme": "geonames", "id": m.group(1)}); out.setdefault("geonames", m.group(1))
    if ids:
        out["ids"] = ids
    if p.get("subtype"):
        out["level"] = p["subtype"]
    return out


# ----------------------------------------------------------------------------- conversion
def convert(idp: str, tm: str, commit: str, today: str, registry: dict):
    n = int(tm)
    ddb_path = f"{idp}/DDbDP/{n // 1000}/{tm}.xml"
    if not os.path.exists(ddb_path):
        raise FileNotFoundError("no DDbDP edition")
    raw_bytes = open(ddb_path, "rb").read()
    raw = raw_bytes.decode("utf-8")
    root = ET.fromstring(raw_bytes)
    hg = glob.glob(f"{idp}/HGV_meta_EpiDoc/*/{tm}.xml")
    if not hg:
        raise FileNotFoundError("no HGV metadata")
    hgv_path = hg[0]
    hgv = parse_hgv(hgv_path)
    trs = [parse_translation(p) for p in sorted(glob.glob(f"{idp}/Translations/{n // 1000}/{tm}-*.xml"))]
    edition = root.find(f".//{TEI}div[@type='edition']")
    if edition is None:
        raise ValueError("no edition div")

    B = Builder()
    B.stack_app = []
    census = census_raw(raw)
    consumed: collections.Counter = collections.Counter()   # (tag, attr) read by the mapping
    seen_attrs: collections.Counter = collections.Counter()  # (tag, attr) present in the edition
    skipped_elems: collections.Counter = collections.Counter()

    def use(el, *names):
        for nm in names:
            if nm in el.attrib:
                consumed[(local(el.tag), nm)] += 1

    def hand_id(new):
        h = slug(new or "m")
        if not re.match(r"[a-z]", h): h = "h-" + h
        return h

    def part_open(el):
        sub, nn = el.get("subtype"), el.get("n")
        kind = {"column": "column", "fragment": "fragment", "recto": "face", "verso": "face", "r": "face", "v": "face", "face": "face"}.get(sub, "textpart")
        label = f"{sub or 'part'} {nn}".strip() if nn else (sub or "part")
        pid = f"{kind[:3]}-{slug(nn or sub or 'x')}"
        existing = {p["id"] for p in B.parts}
        base, k = pid, 2
        while pid in existing:
            pid, k = f"{base}-{k}", k + 1
        part = {"id": pid, "kind": kind, "label": label}
        if el.get(XML_ID):
            part["note"] = f"xml:id {el.get(XML_ID)}"
        if B.part_stack:
            part["parent"] = B.part_stack[-1]["id"]
        B.parts.append(part)
        B.part_stack.append(part)
        B._flush()  # lines before this div keep their own part

    def walk(el, depth=0):
        t = local(el.tag)
        for a in el.attrib:
            seen_attrs[(t, a)] += 1
        if t == "lb":
            use(el, "n", "break", "rend")
            B.start_line(el.get("n"), el.get("break"))
            B.kept["lb -> line"] += 1
            if el.get("rend"):
                B.event("app", type="other", text=f"lb rend={el.get('rend')}")
                B.kept["lb@rend -> apparatus"] += 1
            return
        if t == "head" and B.part_stack:
            B.part_stack[-1]["note"] = ("head: " + text_of(el))[:200]
            B.kept["head -> part.note"] += 1
            return
        if t in ("desc", "certainty", "head"):
            skipped_elems[t] += 1
            B.lost[f"element_dropped:{t}"] += 1
            B.example(f"element_dropped:{t}", text_of(el)[:80] or dict(el.attrib))
            return
        if t == "note":
            body = text_of(el)
            e, c = B.event("app", type="footnote", text=body)
            B.kept["note -> apparatus.footnote"] += 1
            if len(el):
                B.lost["markup_inside_note_flattened"] += 1
            return
        if t == "div":
            use(el, "type", "subtype", "n", XML_ID)
            opened = False
            if el.get("type") == "textpart":
                part_open(el); opened = True
                B.kept["textpart -> parts"] += 1
            for ch in el:
                walk(ch, depth + 1)
            if opened:
                B._flush_for_part = True
                B.part_stack.pop()
            return
        closers = 0
        if t == "supplied":
            use(el, "reason", "cert")
            reason = el.get("reason")
            B.open("broken" if reason == "lost" else "supplied", **({} if reason in ("lost", "omitted") else {"reason": reason or "undefined"}))
            closers += 1
            B.kept[f"supplied/{reason} -> {'broken' if reason == 'lost' else 'supplied'}"] += 1
            if el.get("cert") == "low":
                B.open("uncertain"); closers += 1
        elif t == "unclear":
            use(el, "reason")
            B.open("damaged"); closers += 1; B.kept["unclear -> damaged"] += 1
        elif t == "ex":
            use(el, "cert")
            B.open("expanded"); closers += 1; B.kept["ex -> expanded"] += 1
        elif t == "del":
            use(el, "rend")
            rend = el.get("rend")
            if rend == "erasure":
                B.open("erased", render=rend)
            else:
                B.open("deleted", render=rend or "deleted", place="overstrike")
            closers += 1; B.kept["del -> deleted/erased"] += 1
        elif t == "add":
            use(el, "place")
            pl = el.get("place") or "other"
            place = {"above": "above", "below": "below", "margin": "margin", "interlinear": "interlinear", "inline": "inline", "overstrike": "overstrike"}.get(pl.split()[0], "other")
            B.open("added", place=place)
            closers += 1; B.kept["add -> added(place)"] += 1
            if place == "other":
                B.lost["add_place_other"] += 1; B.example("add_place_other", pl)
        elif t == "surplus":
            B.open("surplus"); closers += 1; B.kept["surplus -> surplus"] += 1
        elif t == "gap":
            use(el, "reason", "quantity", "unit", "extent", "precision", "atLeast", "atMost")
            q, unit, ext, reason = el.get("quantity"), el.get("unit"), el.get("extent"), el.get("reason")
            at_least = el.get("atLeast")
            meta: dict = {"reason": reason or "undefined"}
            if q:
                meta["quantity"] = float(q) if "." in q else int(q)
            elif at_least:
                meta["quantity"] = int(at_least); meta["at_least"] = True
            if el.get("atMost"):
                meta["note"] = f"atMost {el.get('atMost')}"
            meta["unit"] = {"character": "character", "line": "line", "column": "column", "word": "word", "page": "page"}.get(unit, "unknown")
            meta["certainty"] = "unknown" if (ext == "unknown" or not (q or at_least)) else ("approx" if el.get("precision") == "low" else "exact")
            if "quantity" not in meta and meta["certainty"] != "unknown":
                meta["certainty"] = "unknown"
            B.open("gap", **meta); B.add_text(PLACEHOLDER); B.close()
            B.kept["gap -> gap(quantity/unit/certainty)"] += 1
            return
        elif t == "space":
            use(el, "quantity", "unit", "extent", "type")
            B.event("app", type="other", text=("vacat " + " ".join(x for x in (el.get("quantity") or el.get("extent") or "", el.get("unit") or "") if x)).strip())
            B.kept["space -> apparatus(vacat)"] += 1
            return
        elif t == "handShift":
            use(el, "new")
            hid = hand_id(el.get("new"))
            if hid not in {h["id"] for h in B.hands}:
                B.hands.append({"id": hid, "label": el.get("new") or hid})
            if B.cur is None or not B.cur["chars"]:
                B.ensure()["hand"] = hid
            else:
                B.event("app", type="other", text=f"hand shift to {el.get('new')}")
            B.hand = hid
            B.kept["handShift -> hands/line.hand"] += 1
            return
        elif t in ("milestone", "pb", "cb"):
            use(el, "unit", "rend", "n", "type")
            B.event("app", type="other", text=f"{t} {el.get('unit') or ''} {el.get('rend') or ''}".strip())
            B.kept[f"{t} -> apparatus"] += 1
            return
        elif t == "g":
            use(el, "type", "ref", "rend")
            B.event("app", type="other", text=(f"symbol {el.get('type') or el.get('ref') or ''} {('rend=' + el.get('rend')) if el.get('rend') else ''}").strip())
            B.kept["g -> apparatus(symbol)"] += 1
            return
        elif t == "choice":
            kids = {local(c.tag): c for c in el}
            keep = kids.get("orig") if kids.get("orig") is not None else kids.get("sic")
            if keep is None and len(el):
                keep = el[0]
            alt = kids.get("reg") if kids.get("reg") is not None else kids.get("corr")
            if alt is not None and keep is not None:
                kind = "sic" if local(keep.tag) == "sic" else "orig"
                regtxt = _flat(alt)
                e, c = B.event("reg", kind=kind, reg=regtxt)
                for k2 in alt.iter():
                    for a in k2.attrib: seen_attrs[(local(k2.tag), a)] += 1
                use(alt, "cert", "resp")
                if alt.get("cert"): e["note"] = f"cert={alt.get('cert')}"
                B.kept[f"choice({local(keep.tag)}/{local(alt.tag)}) -> reg"] += 1
                walk_children(keep)
                e["end"] = B.pos() if B.cur is c else None
                if B.cur is not c:
                    B.kept["reg_across_lb"] += 1
            else:
                if keep is not None:
                    walk_children(keep)
            return
        elif t == "app":
            use(el, "type", "resp")
            lem = next((c for c in el if local(c.tag) == "lem"), None)
            rdgs = [c for c in el if local(c.tag) == "rdg"]
            if lem is not None:
                use(lem, "resp")
                e, c = B.event("app", type={"alternative": "alternative", "editorial": "editorial"}.get(el.get("type"), "other"),
                               lem=_flat(lem), readings=[{"text": _flat(r), **({"resp": r.get("resp")} if r.get("resp") else {})} for r in rdgs])
                if lem.get("resp") or el.get("resp"):
                    e["resp"] = lem.get("resp") or el.get("resp")
                for r in rdgs:
                    use(r, "resp")
                walk_children(lem)
                e["end"] = B.pos() if B.cur is c else None
                B.kept["app lem/rdg -> apparatus"] += 1
            return
        elif t == "num":
            use(el, "value", "rend", "atLeast", "atMost", "type")
            val = el.get("value")
            if val is None:
                val = _flat(el); B.gaps["num without value attribute (value taken from the text)"] += 1
            nm: dict = {"value": str(val)}
            if el.get("rend"): nm["render"] = el.get("rend")
            notes = [f"{k}={el.get(k)}" for k in ("atLeast", "atMost", "type") if el.get(k)]
            if notes: nm["note"] = "num " + " ".join(notes)
            B.open("numeral", **nm); closers += 1; B.kept["num -> numeral(value/render)"] += 1
        elif t == "hi":
            use(el, "rend")
            B.open("formatted", render=el.get("rend") or "hi"); closers += 1; B.kept["hi -> formatted(render)"] += 1
        elif t == "foreign":
            use(el)
            lang = (el.get(XML_LANG) or "und")
            B.open("foreign", lang=lang if re.fullmatch(r"[a-z]{2,3}", lang) else "und"); closers += 1; B.kept["foreign -> foreign(lang)"] += 1
        elif t in ("abbr", "expan", "subst", "orig", "reg", "sic", "corr", "lem", "rdg", "ab", "p", "w", "seg", "q", "date", "ref", "title", "name", "persName", "placeName", "geogName", "orgName", "term", "span", "lg", "l"):
            if t in ("abbr", "expan"):
                B.lost["abbr_expan_nesting_flattened"] += 1 if t == "expan" else 0
        else:
            B.lost[f"element_unknown_walked:{t}"] += 1
        walk_children(el)
        for _ in range(closers):
            B.close()

    def _flat(el) -> str:
        parts = []

        def r(e):
            parts.append(e.text or "")
            for ch in e:
                if local(ch.tag) == "lb":
                    parts.append("" if ch.get("break") == "no" else " ")
                else:
                    r(ch)
                parts.append(ch.tail or "")
        r(el)
        return norm_ws("".join(parts))

    def walk_children(el):
        B.add_text(el.text)
        for ch in el:
            walk(ch)
            B.add_text(ch.tail)

    walk_children(edition)
    B.finish()

    # unread attributes -> lossy
    for (tg, at), cnt in seen_attrs.items():
        if consumed[(tg, at)] == 0 and at not in (XML_LANG, "{http://www.w3.org/XML/1998/namespace}space"):
            B.lost[f"attr_not_read:{tg}@{at}"] += cnt

    # raw per-line fragments for lines[].atf
    ed_start = raw.find('type="edition"')
    ed_raw = raw[ed_start:]
    skip_iv = [(m.start(), m.end()) for tg in ("reg", "rdg", "corr", "note") for m in re.finditer(rf"<{tg}\b.*?</{tg}>", ed_raw, re.S)]
    offs = [m.start() for m in re.finditer(r"<lb\b", ed_raw) if not any(a <= m.start() < b for a, b in skip_iv)]
    raw_segs = [ed_raw[o:(offs[i + 1] if i + 1 < len(offs) else len(ed_raw))].strip() for i, o in enumerate(offs)]
    aligned = len(raw_segs) == len(B.lines)

    # hands: lines before the first handShift belong to an implicit first hand
    if B.hands:
        first = B.hands[0]["id"]
        if first != "m1" and "m1" not in {h["id"] for h in B.hands}:
            B.hands.insert(0, {"id": "m1", "label": "m1", "note": "implicit first hand (before the first handShift)"})
            for ln in B.lines:
                if ln["hand"] is None: ln["hand"] = "m1"
        else:
            for ln in B.lines:
                if ln["hand"] is None: ln["hand"] = first

    # lines
    lines, apparatus = [], []
    for i, ln in enumerate(B.lines):
        lid = f"l{i + 1:04d}"
        d = {"id": lid, "translit": ln["translit"]}
        if ln["n"]: d["n"] = ln["n"]
        if ln["part"]: d["part"] = ln["part"]
        if ln["hand"]: d["hand"] = ln["hand"]
        # legacy display strings
        face = next((l for l, k in zip(ln["partlabels"], ln["partkinds"]) if k in ("fragment", "face", "textpart")), None)
        col = next((l for l, k in zip(ln["partlabels"], ln["partkinds"]) if k == "column"), None)
        if face: d["surface"] = face
        if col: d["column"] = col
        if ln.get("cont"): d["cont"] = True
        if aligned: d["atf"] = raw_segs[i]
        if ln["damage"]: d["damage"] = ln["damage"]
        if ln["reg"]:
            d["reg"] = [{"span": e["span"], "kind": e["kind"], "orig": ln["translit"][e["span"][0]:e["span"][1]], "reg": e["reg"], **({"note": e["note"]} if e.get("note") else {})} for e in ln["reg"]]
        for e in ln["app"]:
            a = {"line": lid, "type": e["type"]}
            if e["span"][1] > e["span"][0]: a["span"] = e["span"]
            for k in ("lem", "readings", "text", "resp"):
                if e.get(k): a[k] = e[k]
            apparatus.append(a)
        lines.append(d)
    if not aligned:
        B.lost["raw_line_alignment_failed"] += 1
    seen = collections.Counter((l.get("part"), l.get("n")) for l in lines)
    dup = sum(1 for v in seen.values() if v > 1)
    if dup: B.gaps["duplicate printed line numbers inside one part (kept as printed)"] += dup
    # a lb break=no on the first line of a part cannot point at a previous line of the same part
    # (kept in line.cont of the previous line, which may be in another part)

    # ---- identifiers
    idn = hgv["idno"]
    idents: list[dict] = [{"scheme": "tm", "value": tm, "role": "primary", "source": SRC_HGV}]
    for key, scheme in (("ddb-hybrid", "ddb-hybrid"), ("ddb-filename", "ddb-filename"), ("ddb-perseus-style", "ddb-perseus"), ("HGV", "hgv")):
        for v in idn.get(key, [])[:1]:
            idents.append({"scheme": scheme, "value": v, "role": "crosswalk", "source": SRC_HGV})
    if hgv.get("principal"):
        idents.append({"scheme": "publication", "value": hgv["principal"], "role": "crosswalk", "source": SRC_HGV})
    for p in hgv["other_pubs"]:
        idents.append({"scheme": "publication", "value": p, "role": "former", "source": SRC_HGV})
    apis = sorted({a for t in trs for a in t["ids"].get("apisid", [])})
    inv = sorted({a for t in trs for a in t["inv"]})
    for a in apis: idents.append({"scheme": "apis", "value": a, "role": "crosswalk", "source": SRC_TR})
    for v in inv: idents.append({"scheme": "inventory", "value": v, "role": "crosswalk", "source": SRC_TR})
    ddb_also = sorted({a for t in trs for a in t["ids"].get("ddbdp", [])} - {(idn.get("ddb-filename") or [""])[0]})
    for v in ddb_also: idents.append({"scheme": "ddb-filename", "value": v, "role": "alt", "source": SRC_TR})
    ddb_hyb_tr = sorted({a for t in trs for a in t["ids"].get("ddb-hybrid", [])} - set(idn.get("ddb-hybrid", [])))
    for v in ddb_hyb_tr: idents.append({"scheme": "ddb-hybrid", "value": v, "role": "former", "source": SRC_TR, "note": "named by a translation file; usually an earlier publication of the same piece"})
    seen_i, uniq = set(), []
    for i in idents:
        k = (i["scheme"], i["value"])
        if k not in seen_i:
            seen_i.add(k); uniq.append(i)
    idents = uniq
    frags = []
    for v in inv:
        frags += [x.strip() for x in v.split(" + ") if x.strip()]

    # ---- context
    ctx: dict = {}
    pl = [p for p in hgv["places"] if p.get("type") == "ancient"]
    if pl:
        main = place_obj(pl[0]); main["certainty"] = "certain"
        if len(pl) > 1:
            main["part_of"] = [place_obj(p) for p in pl[1:]]
        ctx["findspot"] = main
        B.kept["place hierarchy -> findspot.part_of"] += 1
    others = [p for p in hgv["places"] if p.get("type") != "ancient"]
    if others:
        ctx["places"] = [place_obj(p) for p in others]
    dates = []
    for d in hgv["dates"]:
        e = date_entry(d, "composition")
        if e: dates.append(e)
    for d in hgv["mentioned_dates"]:
        e = date_entry(d, "mentioned")
        if e: dates.append(e)
    if dates:
        ctx["dates"] = dates
        e0 = dates[0]
        if "from" in e0:
            ctx["date_range"] = [e0["from"], e0["to"]]
            if e0["from"] == e0["to"]: ctx["date_point"] = e0["from"]
        if e0.get("text"): ctx["period"] = e0["text"]
    if hgv["commentary"]:
        ctx["note"] = "HGV commentary (German): " + " ".join(hgv["commentary"])

    # ---- rights
    def src_row(sid): return registry.get(sid, {})
    def trainable(sid): return bool(src_row(sid).get("train_approved")) and "train" in src_row(sid).get("allowed_use", [])
    ddb_lic = None
    m = re.search(r"<availability>(.*?)</availability>", raw, re.S)
    if m:
        t = norm_ws(re.sub(r"<[^>]+>", "", m.group(1))).replace(" .", ".")
        if re.search(r"by/3\.0|Attribution 3\.0", m.group(1)):
            ddb_lic = t
    base_use = ["eval", "display", "link"]

    def rights_for(sid, evidence_text, where, file_sha=None, attribution=""):
        use = list(base_use)
        r = {"license": "CC-BY-3.0", "use": use, "source": sid, "attribution": attribution}
        if evidence_text:
            ev = {"scope": "record", "text": evidence_text, "sha256": sha_s(evidence_text), "where": where}
            if file_sha: ev["file_sha256"] = file_sha
            r["license_evidence"] = ev
            r["license_url"] = "https://creativecommons.org/licenses/by/3.0/"
            if trainable(sid):
                r["use"] = ["train"] + use
        else:
            r["note"] = "No license line in this record; license taken from the idp.data README (CC BY 3.0, copyright with the respective projects). Stays eval/display/link."
        return r

    hyb = (idn.get("ddb-hybrid") or [""])[0]
    ddb_attr = (ddb_lic or "© Duke Databank of Documentary Papyri (DDbDP), CC BY 3.0") + f" Via papyri.info, https://papyri.info/ddbdp/{hyb}"
    enc_rights = rights_for(SRC_DDB, ddb_lic, "encoding", attribution=ddb_attr)
    lines_rights = rights_for(SRC_DDB, ddb_lic, "encoding", attribution=ddb_attr)
    lines_rights["note"] = "Normalized from the DDbDP edition; same rights as the EpiDoc it derives from."
    meta_rights = rights_for(SRC_HGV, None, "", attribution="© Heidelberger Gesamtverzeichnis der griechischen Papyrusurkunden Ägyptens (HGV), CC BY 3.0, via papyri.info")

    # ---- translations
    prov_tr: list[dict] = []
    tr_entries = []
    snap = f"git:papyri/idp.data@{commit}"
    n_lines = len(lines)
    unlicensed = []
    for t in trs:
        tid = os.path.basename(t["path"])[:-4]
        eid = f"tr-{tid}"
        lic_ok = bool(t["lic_text"] and re.search(r"by/3\.0|Attribution 3\.0", (t["lic_url"] or "") + " " + t["lic_text"]))
        by = "unattributed in the source file" if not t["by"] else [{"name": t["by"]["name"], "role": "translator", "kind": "person"}]
        if t["by"]: B.kept[f"translator named ({t['by']['basis']})"] += 1
        else: B.gaps["translator not named in the translation file"] += 1
        attr = (t["lic_text"] + " Via papyri.info." if lic_ok else f"Translation record {tid} ({t['authority'] or 'DC3/HGV'}), via papyri.info")
        entry = {"id": eid, "lang": t["lang"] if re.fullmatch(r"[a-z]{2,3}", t["lang"]) else "und", "kind": "human", "source": SRC_TR, "by": by,
                 "rights": rights_for(SRC_TR, t["lic_text"] if lic_ok else None, f"Translations/{n // 1000}/{tid}.xml teiHeader/fileDesc/publicationStmt/availability",
                                      file_sha=t["sha"], attribution=attr)}
        if not lic_ok:
            unlicensed.append(eid); B.gaps["translation file has no license line (eval/display/link only)"] += 1
        if t["stub"]:
            entry.update(status="pointer", pointer=t["stub_target"] or "see source", lines=[])
            B.kept["translation pointer stub -> status=pointer"] += 1
        else:
            blocks = _align(t["marked"], lines)
            if blocks is None:
                entry["lines"] = [{"refs": [l["id"] for l in lines], "text": t["plain"]}]
                entry["status"] = "complete"
                if re.search(r"\u0001", t["marked"]):
                    B.lost["translation (n) markers could not be resolved to lines -> whole-text alignment"] += 1
                    B.example("translation_markers_unresolved", {"tr": tid, "text": t["plain"][:100]})
                else:
                    B.gaps["translation has no (n) line markers (whole-text alignment is all the source supports)"] += 1
            else:
                entry["lines"] = blocks
                covered = {r for b in blocks for r in b["refs"]}
                entry["status"] = "complete" if len(covered) == n_lines else "partial"
                entry["coverage"] = {"translated": len(covered), "total": n_lines}
                B.kept["translation (n) markers -> line alignment"] += 1
        tr_entries.append(entry)
        prov_tr.append({"field": f"texts[0].translations[{len(tr_entries) - 1}]", "source": SRC_TR, "retrieved": today,
                        "retrieved_basis": f"git clone of papyri/idp.data @ {commit[:12]}", "sha256": t["sha"], "snapshot": f"{snap}:{os.path.relpath(t['path'], idp)}"})
    if len(tr_entries) > 1:
        # a translation in another language than English may be a source for an English one only if the file says so; we do not guess
        pass

    # ---- assemble
    ddb_name = os.path.relpath(ddb_path, idp)
    text = {"id": f"ua:text:tm-{tm}.1", "language": "grc", "script": "Grek", "unit": "line", "title": hgv["title"],
            "genre": "; ".join(hgv["kw"][:4]) if hgv["kw"] else "",
            "encoding": {"format": "epidoc", "body": raw, "sha256": sha(raw_bytes), "source": SRC_DDB, "language_code_in_source": (edition.get(XML_LANG) or ""), "rights": enc_rights},
            "lines": lines, "lines_rights": lines_rights}
    if not text["genre"]: del text["genre"]
    if B.parts: text["parts"] = B.parts
    if B.hands: text["hands"] = B.hands
    if apparatus: text["apparatus"] = apparatus
    if tr_entries: text["translations"] = tr_entries
    obj = {"type": "papyrus"}
    if hgv["material"]: obj["material"] = hgv["material"][0].lower()
    if len(frags) > 1: obj["fragments"] = frags
    images = [{"url": g, "view": "unspecified", "credit": "linked from HGV record", "source": SRC_HGV,
               "rights": {"license": "unknown", "use": ["link"], "source": SRC_HGV, "note": "Image terms are set by the holding institution; only the link is recorded."}} for g in hgv["graphics"]]
    hgv_rel = os.path.relpath(hgv_path, idp)
    prov = [{"field": "texts[0].encoding", "source": SRC_DDB, "retrieved": today, "retrieved_basis": f"git clone of papyri/idp.data @ {commit[:12]}", "sha256": sha(raw_bytes), "snapshot": f"{snap}:{ddb_name}"},
            {"field": "context", "source": SRC_HGV, "retrieved": today, "retrieved_basis": f"git clone of papyri/idp.data @ {commit[:12]}", "sha256": sha(open(hgv_path, "rb").read()), "snapshot": f"{snap}:{hgv_rel}"}] + prov_tr
    refs_out = [{"type": "online-record", "cite": f"papyri.info DDbDP {hyb}", "url": f"https://papyri.info/ddbdp/{hyb}"},
                {"type": "catalogue", "cite": f"Trismegistos {tm}", "url": f"https://www.trismegistos.org/text/{tm}"}]
    if hgv.get("principal"): refs_out.append({"type": "edition", "cite": hgv["principal"]})
    for p in hgv["other_pubs"]: refs_out.append({"type": "edition", "cite": p})
    for p in hgv["translation_bibl"]: refs_out.append({"type": "other", "cite": "Published translation: " + p})
    art = {"schema": "unread-artifact/0.2", "id": f"ua:artifact:tm-{tm}", "identifiers": idents, "object": obj, "context": ctx, "images": images,
           "metadata_rights": meta_rights, "texts": [text], "provenance": prov, "references": refs_out,
           "record": {"created": today, "tool": "scripts/pipeline/epidoc_to_artifact.py",
                      "notes": [f"HGV title: {hgv['title']}", f"HGV keywords (German): {'; '.join(hgv['kw'])}"] + (["Join inferred from APIS inventory numbers joined with ' + '; no artifact IDs for the pieces."] if len(frags) > 1 else [])}}
    if len(frags) > 1 and len(inv) > 1: B.gaps["join known only as an inventory string (no artifact for the other piece)"] += 1
    kept_n = sum(B.kept.values())
    lossy_n = sum(B.lost.values())
    summary = {"tm": tm, "title": hgv["title"], "publication": hgv.get("principal"), "lines": len(lines),
               "damage_spans": sum(len(l.get("damage", [])) for l in lines), "reg": sum(len(l.get("reg", [])) for l in lines), "apparatus": len(apparatus),
               "parts": len(B.parts), "hands": len(B.hands),
               "translations": [{"id": e["id"], "lang": e["lang"], "status": e["status"], "aligned_blocks": len(e["lines"]),
                                 "train": "train" in e["rights"]["use"], "license_in_file": "license_evidence" in e["rights"]} for e in tr_entries],
               "unlicensed_translation_files": unlicensed, "edition_license_line": bool(ddb_lic),
               "census": census, "kept": dict(B.kept), "lossy": dict(B.lost), "source_gaps": dict(B.gaps), "lossy_examples": dict(B.ex),
               "raw_line_alignment_ok": aligned, "bytes": len(raw_bytes), "kept_items": kept_n, "lossy_items": lossy_n}
    return art, summary


def _align(marked: str, lines: list[dict]):
    """Split a translation on its (n) milestones. A marker starts a segment that runs up to the line before the
    next marker's line (N-to-N), the last segment to the end of the text. Markers are matched to printed line
    numbers by walking forward, so repeated numbers (recto/verso) resolve in order. None = cannot align."""
    pieces = re.split(r"\u0001([^\u0002]*)\u0002", marked)
    if len(pieces) < 3:
        return None
    lead = pieces[0].strip()
    labels, texts = pieces[1::2], pieces[2::2]
    starts, pointer = [], 0
    for lab in labels:
        m = re.fullmatch(r"\s*(\d+[a-z]?)(?:\s*[-–]\s*(\d+[a-z]?))?\s*", lab)
        if not m:
            return None
        j = next((k for k in range(pointer, len(lines)) if lines[k].get("n") == m.group(1)), None)
        if j is None:
            return None
        end = j
        if m.group(2):
            end = next((k for k in range(j, len(lines)) if lines[k].get("n") == m.group(2)), None)
            if end is None:
                return None
        starts.append((j, end))
        pointer = end + 1
    out = []
    for i, ((j, end), tx) in enumerate(zip(starts, texts)):
        stop = starts[i + 1][0] - 1 if i + 1 < len(starts) else len(lines) - 1
        stop = max(stop, end)
        body = norm_ws(tx.replace("\n", " "))
        if i == 0 and lead:
            body = (lead + " " + body).strip()
        if body:
            out.append({"refs": [lines[k]["id"] for k in range(j, stop + 1)], "text": body})
    return out or None


def default_registry():
    return va.load_registry(va.REGISTRY_PATH)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tms", nargs="*")
    ap.add_argument("--idp", required=True, help="idp.data checkout")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tm-file")
    ap.add_argument("--registry", type=Path, default=va.REGISTRY_PATH)
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args(argv)
    tms = list(args.tms)
    if args.tm_file:
        tms += [x.split()[0] for x in open(args.tm_file) if x.strip() and not x.startswith("#")]
    commit = subprocess.check_output(["git", "-C", args.idp, "rev-parse", "HEAD"], text=True).strip()
    today = dt.date.today().isoformat()
    registry = va.load_registry(args.registry)
    out = Path(args.out)
    (out / "artifacts").mkdir(parents=True, exist_ok=True); (out / "census").mkdir(parents=True, exist_ok=True)
    results = {"tool": "epidoc_to_artifact.py", "idp_commit": commit, "date": today, "requested": len(tms), "converted": 0, "valid": 0, "invalid": 0,
               "failures": {}, "validation_errors": {}, "texts": []}
    fails = collections.defaultdict(list)
    for tm in tms:
        try:
            art, summ = convert(args.idp, tm, commit, today, registry)
        except Exception as exc:  # noqa: BLE001
            reason = f"{type(exc).__name__}: {exc}"
            fails[reason].append(tm)
            print(f"{tm} CONVERT-FAIL {reason}")
            continue
        results["converted"] += 1
        fn = out / "artifacts" / f"greek-tm-{tm}.json"
        fn.write_text(json.dumps(art, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        status = "not-validated"
        if not args.no_validate:
            errs = va.validate_doc(art, None, registry)
            if errs:
                results["invalid"] += 1; status = "FAIL"
                for e in errs:
                    key = re.sub(r"\[\d+\]", "[]", e.split(":")[0])[:90] + ": " + re.sub(r"[0-9a-f]{64}", "<sha>", e.split(":", 1)[-1])[:120]
                    results["validation_errors"].setdefault(key, []).append(tm)
            else:
                results["valid"] += 1; status = "PASS"
        summ["validation"] = status
        (out / "census" / f"greek-tm-{tm}.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        results["texts"].append({k: summ[k] for k in ("tm", "publication", "lines", "damage_spans", "reg", "apparatus", "parts", "hands", "kept_items", "lossy_items", "validation", "raw_line_alignment_ok")}
                                | {"translations": summ["translations"], "unlicensed_translation_files": summ["unlicensed_translation_files"]})
        print(f"{tm} {summ['lines']} lines {summ['damage_spans']} spans {summ['reg']} reg {summ['apparatus']} app {len(summ['translations'])} tr {status} {'align' if summ['raw_line_alignment_ok'] else 'NOALIGN'}")
    results["failures"] = {k: v for k, v in fails.items()}
    (out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if not fails and not results["invalid"] else 1


if __name__ == "__main__":
    sys.exit(main())
