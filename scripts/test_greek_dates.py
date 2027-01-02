#!/usr/bin/env python3
"""Tests for HGV/DCLP date and place mapping (scripts/pipeline/hgv_context.py)
and for the importer writing context into Greek records.

Run: python3 scripts/test_greek_dates.py
Uses the real HGV/DCLP files when the staging clone is present, and small
inline EpiDoc otherwise.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import hgv_context as hc  # noqa: E402
import import_papyri_mt as imp  # noqa: E402
import validate_artifact as va  # noqa: E402

STAGE = Path.home() / "cursor/unread-db/staging/greek-pipeline-20261223/idp-hgv-20270101"
ok = True


def check(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))
    ok = ok and bool(cond)


TEI_OPEN = ('<?xml version="1.0" encoding="UTF-8"?>\n<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>'
            '<sourceDesc><msDesc><history>')
TEI_CLOSE = '</history></msDesc></sourceDesc></fileDesc></teiHeader><text><body/></text></TEI>\n'


def write_meta(d: Path, name: str, history: str) -> Path:
    p = d / name
    p.write_text(TEI_OPEN + history + TEI_CLOSE, encoding="utf-8")
    return p


def ctx_of(path: Path, label="HGV", pleiades=None):
    return hc.build_context([(label, path.stem, hc.parse_meta(path))], pleiades)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="greek-dates-"))
    # day-precision when
    p = write_meta(tmp, "1.xml", '<origin><origPlace>Pathyris</origPlace><origDate when="-0124-08-22">22. Aug. 124 v.Chr.</origDate></origin>'
                   '<provenance type="located"><p><placeName type="ancient" ref="https://pleiades.stoa.org/places/786084 https://www.trismegistos.org/place/1628">Pathyris</placeName>'
                   '<placeName type="ancient" subtype="nome" ref="https://www.trismegistos.org/place/2849">Pathyrites</placeName></p></provenance>')
    c = ctx_of(p, pleiades={"786084": (25.369659, 32.473946, "precise")})
    d0 = c["context"]["dates"][0]
    check("when day: from=to=-124, iso kept, precision day", d0["from"] == -124 and d0["to"] == -124 and d0["iso_from"] == "-0124-08-22" and d0["precision"] == "day", d0)
    check("date_point set for a single day", c["context"].get("date_point") == -124)
    fs = c["context"]["findspot"]
    check("findspot keeps Pleiades and TM ids", fs["pleiades"] == "786084" and {"scheme": "tm", "id": "1628"} in fs["ids"], fs)
    check("nome goes to part_of", fs["part_of"][0]["name"] == "Pathyrites" and fs["part_of"][0]["level"] == "nome", fs)
    check("coordinates from Pleiades", c["summary"]["lat"] == 25.369659 and c["summary"]["lon"] == 32.473946, c["summary"])
    check("period Ptolemaic", c["summary"]["period"] == "Ptolemaic")

    # century wording
    p = write_meta(tmp, "2210.xml", '<origin><origPlace>Philadelphia (Arsinoites)</origPlace><origDate notBefore="-0275" notAfter="-0226" precision="low">Mitte III v.Chr.</origDate></origin>')
    c = ctx_of(p)
    d0 = c["context"]["dates"][0]
    check("century range: precision century, precision=low -> probable", d0["precision"] == "century" and d0.get("certainty") == "probable" and d0["text"] == "Mitte III v.Chr.", d0)
    check("midpoint year -250", c["summary"]["year"] == -250, c["summary"])

    # alternatives
    p = write_meta(tmp, "249.xml", '<origin><origPlace>Arsinoites</origPlace>'
                   '<origDate xml:id="dateAlternativeX" when="-0152-03-13"><certainty locus="value" match="../year-from-date(@when)"/>13. März 152 v.Chr. (Jahr unsicher)</origDate>'
                   '<origDate xml:id="dateAlternativeY" when="-0141-03-10"><certainty locus="value" match="../year-from-date(@when)"/>10. März 141 v.Chr. (Jahr unsicher)</origDate></origin>')
    c = ctx_of(p)
    ds = c["context"]["dates"]
    check("alternatives kept as two entries", len(ds) == 2 and "alternative X" in ds[0]["basis"] and "alternative Y" in ds[1]["basis"], ds)
    check("year uncertain -> certainty uncertain", all(d.get("certainty") == "uncertain" for d in ds), ds)
    check("alternative envelope is the date_range", c["context"]["date_range"] == [-152, -141], c["context"])

    # open bound
    p = write_meta(tmp, "247.xml", '<origin><origPlace>Arsinoites</origPlace><origDate notBefore="-0181-08-27"><offset type="after" n="1">nach</offset> 27. Aug. 181 v.Chr.</origDate></origin>')
    c = ctx_of(p)
    d0 = c["context"]["dates"][0]
    check("open bound keeps from and omits to", d0["from"] == -181 and "to" not in d0 and "offset after" in d0["basis"], d0)
    check("open bound writes no closed date_range", "date_range" not in c["context"] and c["summary"]["date_to"] is None and c["summary"]["date_from"] == -181, c)

    # day uncertain
    p = write_meta(tmp, "122.xml", '<origin><origPlace>Pathyris (?)</origPlace><origDate notBefore="-0113-11-19" notAfter="-0113-12-18"><certainty locus="value" match="../day-from-date(@notBefore)"/>19. Nov. - 18. Dez. 113 v.Chr. (Tag unsicher)</origDate></origin>'
                   '<provenance type="located"><p><placeName type="ancient">Pathyris</placeName></p></provenance>')
    c = ctx_of(p)
    d0 = c["context"]["dates"][0]
    check("day uncertain lowers precision to month", d0["precision"] == "month" and d0["iso_from"] == "-0113-11-19", d0)
    check("origPlace (?) marks findspot uncertain", c["context"]["findspot"].get("certainty") == "uncertain", c["context"]["findspot"])

    # unknown date text only
    p = write_meta(tmp, "9.xml", '<origin><origPlace>unbekannt</origPlace><origDate>unbekannt</origDate></origin>')
    c = ctx_of(p)
    check("unknown date and place give no dates and no findspot", "dates" not in c["context"] and "findspot" not in c["context"] and c["summary"]["period"] == "", c)

    # found vs composed
    p = write_meta(tmp, "8831.xml", '<origin><origPlace>Schreibort: Arsinoites; Fundort: Gurob</origPlace><origDate notBefore="-0300" notAfter="-0201" precision="low">III v.Chr.</origDate></origin>'
                   '<provenance n="1" type="composed"><p><placeName type="ancient" subtype="nome">Arsinoites</placeName><placeName type="ancient" subtype="region">Ägypten</placeName></p></provenance>'
                   '<provenance n="2" type="found"><p><placeName type="ancient" ref="https://pleiades.stoa.org/places/736943">Gurob</placeName></p></provenance>')
    c = ctx_of(p)
    check("findspot is the place found, composed place kept in places", c["context"]["findspot"]["name"] == "Gurob" and c["context"]["places"][0]["name"] == "Arsinoites", c["context"])

    # DCLP order by n, modern name
    p = write_meta(tmp, "756865.xml", '<origin><origPlace>Fundort: Karanis (= Kom Aushim) (Arsinoites, Egypt) - 1930</origPlace><origDate notBefore="0101" notAfter="0200" precision="low">II</origDate></origin>'
                   '<provenance n="2" type="found" when="1930"><p><placeName n="1" type="ancient" subtype="nome">Arsinoites</placeName><placeName n="2" type="ancient" subtype="region">Egypt</placeName>'
                   '<placeName n="3" type="ancient" ref="https://www.trismegistos.org/place/1008 https://pleiades.stoa.org/places/736932">Karanis</placeName><placeName n="4" type="modern">Kom Aushim</placeName></p></provenance>')
    c = ctx_of(p, "DCLP")
    fs = c["context"]["findspot"]
    check("DCLP findspot picks the settlement and keeps the modern name", fs["name"] == "Karanis" and fs.get("modern_name") == "Kom Aushim" and [x["name"] for x in fs["part_of"]] == ["Arsinoites", "Egypt"], fs)
    check("DCLP basis names the source", fs and c["context"]["dates"][0]["basis"].endswith("DCLP 756865"), c["context"]["dates"])

    # region-only place is not pinned
    p = write_meta(tmp, "5.xml", '<origin><origPlace>Ägypten</origPlace><origDate notBefore="0101" notAfter="0200">II</origDate></origin>'
                   '<provenance type="located"><p><placeName type="ancient" subtype="region" ref="https://pleiades.stoa.org/places/701683">Ägypten</placeName></p></provenance>')
    c = ctx_of(p, pleiades={"701683": (26.0, 30.0, "rough")})
    check("region-only place gets coordinates in context but no map pin", c["context"]["findspot"].get("lat") == 26.0 and c["summary"]["lat"] is None, c)

    # multiple HGV ids
    (tmp / "HGV_meta_EpiDoc" / "HGV1").mkdir(parents=True)
    (tmp / "HGV_meta_EpiDoc" / "HGV2").mkdir(parents=True)
    write_meta(tmp / "HGV_meta_EpiDoc" / "HGV1", "10a.xml", '<origin><origDate when="0100">100</origDate></origin>')
    write_meta(tmp / "HGV_meta_EpiDoc" / "HGV2", "11.xml", '<origin><origDate when="0200">200</origDate></origin>')
    idx = hc.MetaIndex(tmp / "HGV_meta_EpiDoc", None)
    hits = idx.lookup({"source_ids": {"hgv": "10a 11", "tm": "10"}})
    check("multiple HGV ids resolve to both files", [h[1] for h in hits] == ["10a", "11"], hits)
    c = hc.build_context([(l, m, hc.parse_meta(pth)) for l, m, pth in hits], None)
    check("multiple HGV ids give one date entry each, labelled", len(c["context"]["dates"]) == 2 and c["context"]["dates"][1]["basis"] == "HGV 11" and c["context"]["date_range"] == [100, 200], c["context"])

    # period boundaries
    cases = {-400: "Pre-Ptolemaic", -332: "Ptolemaic", -31: "Ptolemaic", -30: "Roman", 283: "Roman", 284: "Byzantine",
             640: "Byzantine", 641: "Early Arabic", 969: "Early Arabic", 970: "Medieval", None: ""}
    check("period boundaries", all(hc.period_for_year(y) == v for y, v in cases.items()), {y: hc.period_for_year(y) for y in cases})

    # real files, when available
    real = STAGE / "repo" / "HGV_meta_EpiDoc"
    if real.is_dir():
        c = ctx_of(real / "HGV3" / "2210.xml")
        check("real tm:2210 date Mitte III v.Chr.", c["context"]["dates"][0]["text"] == "Mitte III v.Chr." and c["context"]["date_range"] == [-275, -226], c["context"]["dates"])
        c = ctx_of(real / "HGV1" / "1.xml")
        check("real tm:1 date 22 Aug 124 BCE", c["context"]["dates"][0]["iso_from"] == "-0124-08-22", c["context"]["dates"])
    else:
        print("SKIP real HGV files not on this machine")

    # importer writes context, index fields, and valid artifacts
    fix = ROOT / "tests" / "fixtures" / "papyri"
    src_rows = [json.loads(l) for l in (fix / "papyri_src_sample.jsonl").read_text().splitlines() if l.strip()]
    hgv_dir = tmp / "imp_hgv" / "HGV1"
    hgv_dir.mkdir(parents=True)
    for r in src_rows:
        hid = str((r.get("source_ids") or {}).get("hgv") or r.get("tm_id")).split()[0]
        write_meta(hgv_dir, f"{hid}.xml", '<origin><origPlace>Oxyrhynchos</origPlace><origDate when="0150-03-04">4. März 150</origDate></origin>'
                   '<provenance type="located"><p><placeName type="ancient" ref="https://pleiades.stoa.org/places/736983">Oxyrhynchos</placeName></p></provenance>')
    pl = tmp / "places.csv"
    pl.write_text("id,representative_latitude,representative_longitude,location_precision\n736983,28.54,30.66,precise\n", encoding="utf-8")
    out = tmp / "out"
    rep = imp.import_corpus([fix / "papyri_src_sample.jsonl"], [fix / "papyri_mt_sample.jsonl"], out, validate=True,
                            meta=(tmp / "imp_hgv", None, pl, "test"))
    check("import with metadata has no failures", rep["written"] == len(src_rows) and not rep["failures"], rep["failures"])
    index = json.loads((out / "index.json").read_text())
    it = index["items"][0]
    check("index item carries period, provenience, site, dates, coordinates", it["period"] == "Roman" and it["site"] == "Oxyrhynchos" and it["provenience"] == "Oxyrhynchos" and it["date_from"] == 150 and it["lat"] == 28.54, it)
    reader = json.loads((out / "texts" / f"{it['file']}.json").read_text())
    check("text file carries the context block and date text", reader["context"]["dates"][0]["iso_from"] == "0150-03-04" and reader["date_text"] == "4. März 150", reader.get("context"))
    art = json.loads((out / "artifacts" / f"greek-{it['file']}.json").read_text())
    errs = va.validate_doc(art, None, va.load_registry(va.REGISTRY_PATH))
    check("artifact with context validates against schema 0.2", not errs and art["context"]["period"] == "Roman", errs)
    check("artifact provenance records the metadata file", any(p.get("field") == "context" for p in art["provenance"]), art["provenance"])

    out2 = tmp / "out2"
    imp.import_corpus([fix / "papyri_src_sample.jsonl"], [fix / "papyri_mt_sample.jsonl"], out2, validate=True)
    it2 = json.loads((out2 / "index.json").read_text())["items"][0]
    check("without metadata the index keeps blank period, provenience, site", it2["period"] == "" and it2["site"] == "" and "lat" not in it2, it2)

    print("greek dates tests:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
