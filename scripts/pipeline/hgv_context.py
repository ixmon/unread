#!/usr/bin/env python3
"""HGV / DCLP metadata -> unread-artifact/0.2 context (dates and places).

Sources (papyri.info idp.data, CC BY 3.0):
  HGV_meta_EpiDoc/<bucket>/<hgv>.xml   documentary papyri, joined on source_ids.hgv
  DCLP/<bucket>/<tm>.xml              literary papyri, which carry their own
                                      origDate / provenance and have no HGV record
Coordinates come from the Pleiades gazetteer (places.csv representative point,
CC BY 3.0), joined on the Pleiades id in the placeName ref.

Date mapping (origDate -> context.dates[]):
  when                      from = to = year; iso_from = iso_to = value
  notBefore / notAfter      from / to; a missing side stays missing (open bound)
  precision                 from the ISO shape and the span:
                              when with day / month            -> day / month
                              range inside one month, days     -> day
                              range inside one year, months    -> month
                              range within 1 year              -> year
                              range within 10 years            -> decade
                              range within 100 years           -> century
                              wider                            -> unknown
  certainty                 cert="low" -> uncertain; precision="low",
                            <precision degree<=0.5> ("ca.") -> probable;
                            <certainty match="..year/month/day-from-date"> lowers
                            certainty and, for month/day, the precision
  alternatives              several origDate (xml:id dateAlternativeX/Y) ->
                            one entry each, basis names the alternative
  offset type=after/before  "nach"/"vor": open bound, written in basis
  text                      the HGV wording as printed (German)
  kind                      composition for origDate; mentioned for
                            <date type="mentioned">
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

TEI = "{http://www.tei-c.org/ns/1.0}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
ISO_RE = re.compile(r"^(-?)(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")
UNKNOWN_PLACE = re.compile(r"^(unbekannt|unknown|unbestimmbar|\?|-)?\s*(\(\?\))?$", re.I)

# Coarse period labels for the Period filter, by representative year
# (midpoint of the composition date range; signed years, negative = BCE).
#   -332  Alexander takes Egypt            -> Ptolemaic starts
#   -30   Octavian takes Egypt             -> Roman starts
#   284   Diocletian                       -> Byzantine (late antique) starts
#   641   Arab conquest of Egypt           -> Early Arabic starts
#   969   Fatimid conquest                 -> end of Early Arabic
PERIOD_BOUNDS = [
    (None, -333, "Pre-Ptolemaic"),
    (-332, -31, "Ptolemaic"),
    (-30, 283, "Roman"),
    (284, 640, "Byzantine"),
    (641, 969, "Early Arabic"),
    (970, None, "Medieval"),
]


def period_for_year(y: int | None) -> str:
    if y is None:
        return ""
    for lo, hi, label in PERIOD_BOUNDS:
        if (lo is None or y >= lo) and (hi is None or y <= hi):
            return label
    return ""


def text_of(el) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_iso(v: str | None):
    if not v:
        return None
    m = ISO_RE.match(v.strip())
    if not m:
        return None
    sign, y, mo, d = m.groups()
    year = int(y) * (-1 if sign else 1)
    shape = "day" if d else ("month" if mo else "year")
    return {"year": year, "month": int(mo) if mo else None, "day": int(d) if d else None, "shape": shape, "iso": v.strip()}


def _span_precision(a: dict | None, b: dict | None) -> str:
    if a is None and b is None:
        return "unknown"
    if a is None or b is None:
        p = (a or b)
        return p["shape"]
    span = b["year"] - a["year"]
    if span < 0:
        span = -span
    if span == 0:
        if a["shape"] == "day" and b["shape"] == "day":
            if a["month"] == b["month"] and a["day"] == b["day"]:
                return "day"
            # same year, different days: within a month -> day-level endpoints, month precision
            if a["month"] == b["month"]:
                return "day" if abs((a["day"] or 0) - (b["day"] or 0)) <= 0 else "month"
            return "month" if abs((a["month"] or 0) - (b["month"] or 0)) <= 1 else "year"
        if a["shape"] in ("month", "day") and b["shape"] in ("month", "day"):
            return "month"
        return "year"
    if span == 1 and a["shape"] != "year" and b["shape"] != "year":
        return "month" if a["month"] and b["month"] and ((12 - a["month"]) + b["month"]) <= 1 else "year"
    if span <= 1:
        return "year"
    if span <= 10:
        return "decade"
    if span <= 100:
        return "century"
    return "unknown"


def date_entry(d, kind: str, alt_count: int, source_label: str) -> dict | None:
    text = text_of(d)
    w = parse_iso(d.get("when"))
    nb = parse_iso(d.get("notBefore"))
    na = parse_iso(d.get("notAfter"))
    e: dict = {"kind": kind}
    basis = []
    if w:
        e["from"] = e["to"] = w["year"]
        e["iso_from"] = e["iso_to"] = w["iso"]
        prec = w["shape"]
    elif nb or na:
        if nb:
            e["from"] = nb["year"]
            e["iso_from"] = nb["iso"]
        if na:
            e["to"] = na["year"]
            e["iso_to"] = na["iso"]
        prec = _span_precision(nb, na)
        if nb and not na:
            basis.append("open end: notBefore only")
        elif na and not nb:
            basis.append("open start: notAfter only")
    else:
        if not text or UNKNOWN_PLACE.match(text) or text == "#NAME?":
            return None
        prec = "unknown"
    # offsets: "nach" (after) / "vor" (before)
    for off in d.findall(f"{TEI}offset"):
        t = off.get("type")
        if t in ("after", "before"):
            basis.append(f"offset {t}" + (f" {off.get('n')}" if off.get("n") and off.get("n") != "1" else ""))
    # certainty
    certainty = None
    if d.get("cert") == "low":
        certainty = "uncertain"
    elif d.get("precision") == "low":
        certainty = "probable"
    for p in d.findall(f"{TEI}precision"):
        try:
            deg = float(p.get("degree")) if p.get("degree") is not None else None
        except ValueError:
            deg = None
        if deg is None or deg <= 0.5:
            certainty = certainty or "probable"
            basis.append("ca.")
    order = ["day", "month", "year", "decade", "century", "unknown"]
    for c in d.findall(f"{TEI}certainty"):
        m = c.get("match") or ""
        if c.get("given"):
            continue
        if "day-from-date" in m:
            basis.append("day uncertain")
            if prec == "day":
                prec = "month"
            certainty = certainty or "probable"
        elif "month-from-date" in m:
            basis.append("month uncertain")
            if prec in ("day", "month"):
                prec = "year"
            certainty = certainty or "probable"
        elif "year-from-date" in m:
            basis.append("year uncertain")
            certainty = "uncertain"
        elif "offset" in m:
            basis.append("offset uncertain")
            certainty = certainty or "probable"
        else:
            certainty = certainty or "probable"
    if "from" in e or "to" in e:
        e["precision"] = prec
    else:
        e["precision"] = "unknown"
    if certainty:
        e["certainty"] = certainty
    if text:
        e["text"] = text
    xid = d.get(XML_ID) or ""
    if alt_count > 1:
        label = xid.replace("dateAlternative", "") or d.get("n") or ""
        basis.append(f"alternative {label}".strip())
    if d.get("datingMethod"):
        basis.append(f"datingMethod {d.get('datingMethod')}")
    if d.get("when-custom") and not w:
        basis.append(f"when-custom {d.get('when-custom')}")
    basis.append(source_label)
    e["basis"] = "; ".join(dict.fromkeys(b for b in basis if b))
    return e


def place_from_name(p) -> dict:
    out: dict = {"name": text_of(p)}
    ids = []
    for r in (p.get("ref") or "").split():
        m = re.search(r"pleiades\.stoa\.org/places/(\d+)", r)
        if m:
            ids.append({"scheme": "pleiades", "id": m.group(1)})
            out.setdefault("pleiades", m.group(1))
            continue
        m = re.search(r"trismegistos\.org/place/(\d+)", r)
        if m:
            ids.append({"scheme": "tm", "id": m.group(1)})
            continue
        m = re.search(r"geonames\.org/(\d+)", r)
        if m:
            ids.append({"scheme": "geonames", "id": m.group(1)})
            out.setdefault("geonames", m.group(1))
    if ids:
        out["ids"] = ids
    if p.get("subtype"):
        out["level"] = p.get("subtype")
    elif (p.get("type") or "") == "ancient":
        out["level"] = "site"
    if p.get("type") == "modern":
        out["level"] = "modern"
    return out


LEVEL_RANK = {"site": 0, None: 0, "": 0, "nome": 1, "province": 2, "region": 3}


def provenance_places(prov) -> list[dict]:
    """One place object per <p>: most specific ancient place, with part_of chain."""
    groups = []
    for p in prov.findall(f"{TEI}p"):
        names = p.findall(f"{TEI}placeName")
        ancient = [n for n in names if n.get("type") != "modern"]
        modern = [text_of(n) for n in names if n.get("type") == "modern" and text_of(n)]
        if not ancient:
            if modern:
                groups.append({"name": modern[0], "level": "modern"})
            continue
        objs = [place_from_name(n) for n in ancient]
        objs = [o for o in objs if o.get("name")]
        if not objs:
            continue
        ranked = sorted(enumerate(objs), key=lambda t: (LEVEL_RANK.get(t[1].get("level"), 0), t[0]))
        ordered = [o for _, o in ranked]
        main = dict(ordered[0])
        if modern:
            main["modern_name"] = modern[0]
        if len(ordered) > 1:
            main["part_of"] = [dict(o) for o in ordered[1:]]
        groups.append(main)
    return groups


def parse_meta(path: Path) -> dict:
    root = ET.parse(path).getroot()
    out = {"origPlace": [], "dates": [], "mentioned": [], "prov": []}
    for hist in root.iter(f"{TEI}history"):
        for origin in hist.findall(f"{TEI}origin"):
            for op in origin.findall(f"{TEI}origPlace"):
                t = text_of(op)
                if t:
                    out["origPlace"].append({"text": t, "attrs": dict(op.attrib)})
            ds = origin.findall(f"{TEI}origDate")
            for d in ds:
                out["dates"].append((d, len(ds)))
        for prov in hist.findall(f"{TEI}provenance"):
            out["prov"].append((prov.get("type") or "", provenance_places(prov), prov.get("when")))
    for d in root.iter(f"{TEI}date"):
        if d.get("type") == "mentioned":
            out["mentioned"].append(d)
    return out


def _clean_orig_place(t: str) -> str:
    t = re.sub(r"\s+", " ", t or "").strip(" ;")
    return "" if UNKNOWN_PLACE.match(t) else t


def build_context(metas: list[tuple[str, str, dict]], pleiades: dict | None = None) -> dict:
    """metas: [(source_label, hgv_or_tm_id, parse_meta())]. Returns context plus site summary."""
    dates = []
    provs = []
    orig_places = []
    for label, mid, m in metas:
        src = f"{label} {mid}" if len(metas) > 1 or label != "HGV" else label
        for d, n in m["dates"]:
            e = date_entry(d, "composition", n, src)
            if e:
                dates.append(e)
        for d in m["mentioned"]:
            e = date_entry(d, "mentioned", 1, src)
            if e:
                dates.append(e)
        for t, groups, when in m["prov"]:
            for g in groups:
                provs.append((t, g, label))
        for op in m["origPlace"]:
            c = _clean_orig_place(op["text"])
            if c:
                orig_places.append((c, op["attrs"]))

    ctx: dict = {}
    if dates:
        ctx["dates"] = dates
    # drop exact duplicate entries (HGV repeats some mentioned dates)
    uniq, seen_d = [], set()
    for d in dates:
        k = json.dumps(d, sort_keys=True, ensure_ascii=False)
        if k not in seen_d:
            seen_d.add(k)
            uniq.append(d)
    dates = uniq
    if dates:
        ctx["dates"] = dates
    elif "dates" in ctx:
        del ctx["dates"]
    comp = [d for d in dates if d["kind"] == "composition" and ("from" in d or "to" in d)]
    open_bound = any(("from" in d) != ("to" in d) for d in comp)
    if comp:
        los = [d.get("from", d.get("to")) for d in comp]
        his = [d.get("to", d.get("from")) for d in comp]
        lo, hi = min(los), max(his)
        # An open bound ("nach"/"vor", only notBefore or only notAfter) has no
        # known other end, so no closed [earliest, latest] range is written.
        if not open_bound:
            ctx["date_range"] = [lo, hi]
            if lo == hi and all(d.get("from") == d.get("to") for d in comp):
                ctx["date_point"] = lo

    # places
    def add_coords(pl: dict) -> dict:
        if pleiades and pl.get("pleiades") and pl["pleiades"] in pleiades:
            lat, lon, prec = pleiades[pl["pleiades"]]
            pl["lat"] = lat
            pl["lon"] = lon
        return pl

    found = [g for t, g, _ in provs if t == "found"]
    located = [g for t, g, _ in provs if t in ("located", "")]
    composed = [g for t, g, _ in provs if t == "composed"]
    primary = found or located or composed
    others = []
    if primary:
        main = add_coords(dict(primary[0]))
        if "part_of" in main:
            main["part_of"] = [add_coords(dict(x)) for x in main["part_of"]]
        ctx["findspot"] = main
        others.extend(primary[1:])
    for g in (located if found else []) + (composed if (found or located) else []):
        others.append(g)
    for t, g, _ in provs:
        if t not in ("found", "located", "", "composed"):
            others.append(g)
    seen = set()
    plist = []
    main_key = None
    if "findspot" in ctx:
        main_key = (ctx["findspot"].get("name"), ctx["findspot"].get("pleiades"))
        seen.add(main_key)
    for g in others:
        k = (g.get("name"), g.get("pleiades"))
        if k in seen:
            continue
        seen.add(k)
        plist.append(add_coords(dict(g)))
    if plist:
        ctx["places"] = plist

    # summary for site index
    summary = {"period": "", "provenience": "", "site": "", "lat": None, "lon": None,
               "date_from": None, "date_to": None, "year": None}
    if comp:
        los = [d.get("from", d.get("to")) for d in comp]
        his = [d.get("to", d.get("from")) for d in comp]
        lo, hi = min(los), max(his)
        if not open_bound:
            summary["date_from"], summary["date_to"] = lo, hi
        elif all("from" in d and "to" not in d for d in comp):
            summary["date_from"] = lo
        elif all("to" in d and "from" not in d for d in comp):
            summary["date_to"] = hi
        else:
            summary["date_from"], summary["date_to"] = lo, hi
        mid = int(round((lo + hi) / 2.0))
        summary["year"] = mid
        summary["period"] = period_for_year(mid)
    if summary["period"]:
        ctx["period"] = summary["period"]
    if orig_places:
        summary["provenience"] = orig_places[0][0]
    fs = ctx.get("findspot")
    if fs:
        summary["site"] = fs.get("name") or ""
        if not summary["provenience"]:
            summary["provenience"] = fs.get("name") or ""
        # pin: the most specific place, unless it is only a region/province
        cand = fs
        if cand.get("lat") is None and cand.get("part_of"):
            pass
        if cand.get("lat") is not None and cand.get("level") not in ("region", "province"):
            summary["lat"], summary["lon"] = cand["lat"], cand["lon"]
    if fs and orig_places:
        t0, a0 = orig_places[0]
        if "?" in t0 or a0.get("cert") == "low" or a0.get("precision") == "low" or a0.get("evidence") == "conjecture":
            fs["certainty"] = "uncertain"
    return {"context": ctx, "summary": summary}


class MetaIndex:
    def __init__(self, hgv_dir: Path | None, dclp_dir: Path | None):
        self.hgv = {}
        self.dclp = {}
        if hgv_dir:
            for p in Path(hgv_dir).glob("*/*.xml"):
                self.hgv[p.stem] = p
        if dclp_dir:
            for p in Path(dclp_dir).glob("*/*.xml"):
                self.dclp[p.stem] = p

    def lookup(self, rec: dict) -> list[tuple[str, str, Path]]:
        s = rec.get("source_ids") or {}
        ids = str(s.get("hgv") or "").split()
        hits = [("HGV", i, self.hgv[i]) for i in ids if i in self.hgv]
        if hits:
            return hits
        tm = str(s.get("tm") or rec.get("tm_id") or "")
        if tm and tm in self.hgv:
            return [("HGV", tm, self.hgv[tm])]
        if tm and tm in self.dclp:
            return [("DCLP", tm, self.dclp[tm])]
        idp = str(s.get("idp_file") or "")
        if idp.startswith("DCLP/"):
            stem = Path(idp).stem
            if stem in self.dclp:
                return [("DCLP", stem, self.dclp[stem])]
        return []


def load_pleiades(path: Path | None) -> dict:
    out = {}
    if not path:
        return out
    csv.field_size_limit(10**9)
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            lat, lon = r.get("representative_latitude"), r.get("representative_longitude")
            if lat and lon:
                try:
                    out[r["id"]] = (round(float(lat), 6), round(float(lon), 6), r.get("location_precision") or "")
                except ValueError:
                    pass
    return out

