#!/usr/bin/env python3
"""Greek papyrus MT import: chunk join, display English, label, licence, guardrails.

Run: python3 scripts/test_papyri_mt_import.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import import_papyri_mt as imp  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "papyri"
LABEL = imp.LABEL


def main() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))
        ok = ok and bool(cond)

    raw_src = [json.loads(l) for l in (FIX / "papyri_src_sample.jsonl").read_text().splitlines() if l.strip()]
    raw_mt = [json.loads(l) for l in (FIX / "papyri_mt_sample.jsonl").read_text().splitlines() if l.strip()]
    check("fixture has a short papyrus and a multi-chunk papyrus", {r["id"] for r in raw_src} == {"tm:3579", "tm:4175"})
    loop = next(c for c in raw_mt if c["id"] == "tm:4175" and c.get("loop_flag"))
    check("fixture loop chunk has raw english the importer must not publish", "english" in loop and loop["english"] != loop.get("display_text"))
    check("fixture loop chunk is a length-cap hit", bool(loop.get("cap_hit")) and bool(loop.get("display_text")))

    tmp = Path(tempfile.mkdtemp(prefix="papyri-mt-"))
    try:
        report = imp.import_corpus(
            [FIX / "papyri_src_sample.jsonl"],
            [FIX / "papyri_mt_sample.jsonl"],
            tmp,
            validate=True,
        )
        check("import writes both fixture papyri", report["written"] == 2 and not report["failures"], report["failures"])
        short = json.loads((tmp / "texts" / "tm-3579.json").read_text())
        multi = json.loads((tmp / "texts" / "tm-4175.json").read_text())
        blob = json.dumps(short) + json.dumps(multi)
        check("site output does not carry the raw english field", '"english":' not in blob or short.get("english") == short["machine_chunks"][0]["text"])
        # reader records use english for the joined display text; raw model english must not appear
        check("short papyrus shows english_clean", short["machine_chunks"][0]["text"] == "Horos, son of Horos")
        check("short papyrus label is exact", short["machine_chunks"][0]["label"] == LABEL and short["machine_label"] == LABEL)
        check("multi-chunk papyrus keeps chunk order", [c["chunk_idx"] for c in multi["machine_chunks"]] == [0, 1])
        loop_chunk = multi["machine_chunks"][0]
        check("loop chunk shows display_text", loop_chunk["loop_flag"] and loop_chunk["text"] == imp.reader_english(loop["display_text"]))
        check("display English drops a leftover Translation credit", "Translation:" not in loop_chunk["text"])
        check("loop chunk keeps the cut flag in metadata", loop_chunk["note"] == imp.LOOP_NOTE and loop_chunk["loop_flag"])
        check("reader English omits the cut note and chunk label", imp.LOOP_NOTE not in multi["english"] and LABEL not in multi["english"])
        check("loop chunk does not show raw english", loop["english"] not in json.dumps(multi["machine_chunks"]))
        check("aligned fixture uses chunk_greek", multi["alignment"]["method"] == "chunk" and multi["alignment"]["chunks_anchored"] == 2)
        check("short papyrus has one alignment group", short["alignment"]["groups"] == 1 and short["lines"][0]["align"] == 0)
        # Chunk boundary: line 34 of tm:4175 is the first line of chunk 1.
        line34 = next(ln for ln in multi["lines"] if ln["n"] == "34")
        chunk0_aligns = {ln["align"] for ln in multi["lines"] if int(ln["n"]) <= 33}
        check("chunk boundary stays a hard anchor", line34["align"] not in chunk0_aligns)
        check("english segments cover the displayed translation", " ".join(s["text"] for s in multi["english_segments"]) == multi["english"])
        check("every chunk label is exact", all(c["label"] == LABEL for c in multi["machine_chunks"]))
        check("licence is CC BY 3.0", short["licence"] == "CC-BY-3.0" and "CC BY 3.0" in short["attribution"])
        check("papyri.info edition link uses ddb-hybrid", short["papyri_url"] == "https://papyri.info/ddbdp/upz;2;178")
        check("TM link is built from source_ids", short["tm_url"] == "https://papyri.info/hgv/3579")
        check("translations are eval-excluded and not for training", short["eval_excluded"] and short["not_for_training"])
        check("translation rights omit train and eval", short["translation_rights"]["use"] == ["display", "link"])
        art = json.loads((tmp / "artifacts" / "greek-tm-4175.json").read_text())
        tr = art["texts"][0]["translations"][0]
        check("artifact machine translation has no train use", "train" not in tr["rights"]["use"] and "eval" not in tr["rights"]["use"])
        check("artifact label is exact", tr["label"] == LABEL)
        cat = json.loads((tmp / "catalog.json").read_text())
        check("catalog marks greece tradition", all(i["tradition"] == "greece" for i in cat["items"]))
        # directory discovery
        shard = tmp / "shards"
        shard.mkdir()
        shutil.copy(FIX / "papyri_src_sample.jsonl", shard / "batch_src.jsonl")
        shutil.copy(FIX / "papyri_mt_sample.jsonl", shard / "batch_mt.jsonl")
        srcs, mts = imp.discover(shard)
        check("directory mode finds src and mt jsonl", len(srcs) == 1 and len(mts) == 1)
        # Fallback when chunk_greek is absent.
        bare = tmp / "bare"
        bare.mkdir()
        stripped = []
        for line in (FIX / "papyri_mt_sample.jsonl").read_text().splitlines():
            rec = json.loads(line)
            rec.pop("chunk_greek", None)
            stripped.append(rec)
        (bare / "mt.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in stripped))
        report2 = imp.import_corpus([FIX / "papyri_src_sample.jsonl"], [bare / "mt.jsonl"], bare / "out", validate=True)
        fallback = json.loads((bare / "out" / "texts" / "tm-4175.json").read_text())
        check("missing chunk_greek falls back", report2["written"] == 2 and fallback["alignment"]["method"] == "document-fallback")
        check("fallback still aligns every Greek line", all(ln.get("align") is not None for ln in fallback["lines"]))
        # Older inputs may still carry loop_flag/display_text on a normal finish.
        older = tmp / "older"
        older.mkdir()
        rewritten = []
        for line in (FIX / "papyri_mt_sample.jsonl").read_text().splitlines():
            rec = json.loads(line)
            if rec["id"] == "tm:3579":
                rec["cap_hit"] = False
                rec["loop_flag"] = True
                rec["display_text"] = "Horos"
                rec["english_clean"] = "Horos, son of Horos"
            rewritten.append(rec)
        (older / "mt.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rewritten))
        report3 = imp.import_corpus([FIX / "papyri_src_sample.jsonl"], [older / "mt.jsonl"], older / "out", validate=True)
        kept = json.loads((older / "out" / "texts" / "tm-3579.json").read_text())
        check("non-cap loop flag does not trim english_clean", report3["written"] == 2 and kept["machine_chunks"][0]["text"] == "Horos, son of Horos" and not kept["machine_chunks"][0]["loop_flag"])
        check("non-cap display_text is not published", "Horos, son of Horos" in kept["english"] and kept["english"] != "Horos")

        # --- credit / citation cleaning (full papyri run) ---
        re_ = imp.reader_english
        check(
            "later 'Translation: from P.Oxy. N' citation keeps the translation after it (tm:4562 c1)",
            re_("... of the pyrsanoi ... Translation: from P.Oxy. 12\n ... and for the phoricae ... write to me")
            == "... of the pyrsanoi ...\n... and for the phoricae ... write to me",
            re_("... of the pyrsanoi ... Translation: from P.Oxy. 12\n ... and for the phoricae ... write to me"),
        )
        check(
            "later same-line 'Translation: from P.Oxy. N' citation keeps the translation after it",
            re_("... for 200 drachmae. Translation: from P.Oxy. 2 To Eutychius for the tax")
            == "... for 200 drachmae. To Eutychius for the tax",
        )
        check(
            "later citation-only 'Translation: from P.Oxy. 12' at the end is dropped",
            re_("Year 6, Payni 20. Translation: from P.Oxy. 12") == "Year 6, Payni 20.",
        )
        check(
            "genuine trailing credit is dropped",
            re_("I, Didymos, steward, agree. Translation: B. Van Beek in P.Petr.Kleon, p. 108, © Peeters")
            == "I, Didymos, steward, agree.",
        )
        check(
            "genuine trailing credit with a translator name is dropped",
            re_("... total 10 dr. Translation: N. Gonis, P. Harr. 3 288") == "... total 10 dr.",
        )
        check(
            "credit line in the middle drops only that line",
            re_("first part. Translation: B.P. Grenfell – A.S. Hunt, P.Fay. 12\nsecond part.") == "first part.\nsecond part.",
        )
        check(
            "lowercase trailing credit is dropped",
            re_("... to be ... translation: B. Van Beek in P.Petr.Kleon, p. 113, © Peeters") == "... to be ...",
        )
        check(
            "'Translation:' followed by real translation drops only the label",
            re_("... the house. Translation: You, the prophet, son of a prophet, Chaeremon")
            == "... the house. You, the prophet, son of a prophet, Chaeremon",
        )
        check(
            "inline leading 'Translation: from P.Oxy. 1' prefix is stripped, translation kept",
            re_("Translation: from P.Oxy. 1 Cyrax to Theon, greeting. Give to Lucius, charioteer, one knidian of wine.")
            == "Cyrax to Theon, greeting. Give to Lucius, charioteer, one knidian of wine.",
        )
        check(
            "leading header line is still stripped",
            re_("Translation: from P.Oxy. 12\n ... of the assistants ...") == "... of the assistants ...",
        )
        check(
            "leading parenthetical credit is stripped, translation kept",
            re_("(Translation: P. L. Bat. 25.38)\n (Signed) I, S[alas], son of Pats[e]us") == "(Signed) I, S[alas], son of Pats[e]us",
        )
        check(
            "chunk that is only a credit becomes empty",
            re_("Translator: B. Van Beek, BASP 51 (2014) 161") == "" and re_("(Translation: P. L. Bat. 19.36)") == "",
        )
        check(
            "two later citations are both removed and both passages kept",
            re_("25th. To the Iseum. Translation: from P.Oxy. 13\n 26th. To the temple. Translation: from P.Oxy. 14\n 27th.")
            == "25th. To the Iseum.\n26th. To the temple.\n27th.",
            
        )

        # --- trimming only on cap hits; hiding Latin-source and Greek-echo chunks ---
        normal = {"english_clean": "Horos, son of Horos, to Horos, greeting.", "cap_hit": False, "loop_flag": True,
                  "display_text": "Horos", "chunk_greek": "Ὧρος Ὥρου Ὥρωι χαίρειν"}
        check("EOS row with loop_flag is not trimmed", imp.display_chunk(normal)["text"] == "Horos, son of Horos, to Horos, greeting.")
        capped = {"english_clean": "a b c a b c a b c", "cap_hit": True, "loop_flag": True, "display_text": "a b c",
                  "chunk_greek": "α β γ"}
        check("cap-hit loop row uses display_text", imp.display_chunk(capped)["text"] == "a b c")
        latin = {"english_clean": "Licinn ... date above ... thirty", "cap_hit": False,
                 "chunk_greek": "… Licinn ……qu……… triginta date suprascripta uinis ……"}
        lat_item = imp.display_chunk(latin)
        check("mostly Latin source chunk is hidden", lat_item["hidden"] and lat_item["text"] == "" and lat_item.get("hidden_reason") == "latin_source")
        echo = {"english_clean": "χρείαν διὰ χειρὸς ἐξ οἴκου σου κεφαλαίου", "cap_hit": False, "chunk_greek": "χρείαν διὰ χειρὸς ἐξ οἴκου σου κεφαλαίου"}
        echo_item = imp.display_chunk(echo)
        check("Greek-echo output is hidden", echo_item["hidden"] and echo_item["text"] == "" and echo_item.get("hidden_reason") == "greek_echo")
        mixed = {"english_clean": "Isidorus, vir perfectissimus, prefect of Egypt", "cap_hit": False,
                 "chunk_greek": "Ἰσίδωρος … καὶ … στρατηγὸς … νομοῦ … βασιλικὸς … γραμματεὺς …"}
        check("Greek source with Latin names in the English stays shown", not imp.display_chunk(mixed)["hidden"])


        # --- fraction-run loops on cap hits only ---
        frac_loop = "The 14th year of Trajanus Hadrianus Augustus, Choiak 20. Heraclides paid 6 1/21 1/13 1/23 1/33 1/43 1/53 1/63 1/73 1/83 1/93 1/103 1/113"
        trimmed, cut = imp.trim_fraction_loop(frac_loop)
        check("fraction-run loop is cut after the first fraction", cut and trimmed == "The 14th year of Trajanus Hadrianus Augustus, Choiak 20. Heraclides paid 6 1/21", trimmed)
        doubling = "wine, private money: 1/2 1/8 1/16 1/32 1/64 1/128 1/256 1/512 1/1024 1/2048 1/4096"
        trimmed2, cut2 = imp.trim_fraction_loop(doubling)
        check("doubling fraction loop is cut", cut2 and trimmed2 == "wine, private money: 1/2", trimmed2)
        comma = "For sown land 2,535 1/2 1/6 1/8 1/12 1/24 1/36 1/48 1/60 1/72 1/96 1/120 1/144 1/192 1/288 1/384 1/576 1/768 1/1,152 1/1,536"
        trimmed3, cut3 = imp.trim_fraction_loop(comma)
        check("fraction loop with thousands separators is cut", cut3 and trimmed3.endswith("2,535 1/2"), trimmed3)
        short = "of wheat 3 1/2 1/4 1/8 1/16 1/32 1/64 artabas"
        check("short real fraction series is kept", imp.trim_fraction_loop(short) == (short, False))
        cap_row = {"english_clean": frac_loop, "display_text": frac_loop, "cap_hit": True, "loop_flag": True, "chunk_greek": "ἔτους"}
        cap_item = imp.display_chunk(cap_row)
        check("cap-hit chunk uses the fraction trim", cap_item["text"] == trimmed and cap_item.get("fraction_loop_trimmed") is True and cap_item["note"] == imp.FRACTION_LOOP_NOTE)
        eos_row = {"english_clean": frac_loop, "display_text": "Heraclides", "cap_hit": False, "loop_flag": False, "chunk_greek": "ἔτους"}
        eos_item = imp.display_chunk(eos_row)
        check("EOS chunk with a fraction run is never trimmed", eos_item["text"] == frac_loop and not eos_item.get("fraction_loop_trimmed"))
        eos_loopflag = {"english_clean": frac_loop, "display_text": "Heraclides", "cap_hit": False, "loop_flag": True, "chunk_greek": "ἔτους"}
        check("EOS chunk with a stale loop flag is never trimmed", imp.display_chunk(eos_loopflag)["text"] == frac_loop)

        # --- slim index and search shards ---
        idx_dir = Path(tempfile.mkdtemp(prefix="papyri-index-"))
        try:
            rep = imp.import_corpus([FIX / "papyri_src_sample.jsonl"], [FIX / "papyri_mt_sample.jsonl"], idx_dir, validate=True)
            index = json.loads((idx_dir / "index.json").read_text())
            check("index.json lists the fixture papyri", rep["written"] == 2 and index["count"] == 2 and {i["id"] for i in index["items"]} == {"tm:3579", "tm:4175"})
            check("index.json carries no Greek or English text", all(not ({"search", "greek", "english"} & set(i)) for i in index["items"]))
            check("index.json keeps browse and filter fields", all({"id", "file", "designation", "genre", "language", "tradition", "content_lines"} <= set(i) for i in index["items"]))
            n = index["search"]["shards"]
            shard_files = sorted((idx_dir / "search-shards").glob("*.json"))
            check("search shards are written", n == imp.SEARCH_SHARDS and len(shard_files) == n)
            found = {}
            for sf in shard_files:
                sd = json.loads(sf.read_text())
                for row in sd["items"]:
                    found[row["id"]] = (int(sf.stem), sd["shard"])
            check("every search row is in the shard its id hashes to", set(found) == {"tm:3579", "tm:4175"} and all(imp.shard_for(pid, n) == a == b for pid, (a, b) in found.items()), found)
            check("shard lookup is stable", imp.shard_for("tm:3725") == imp.shard_for("tm:3725") and 0 <= imp.shard_for("tm:3725") < n)
            check("legacy catalog.json is still written", json.loads((idx_dir / "catalog.json").read_text())["count"] == 2)
        finally:
            shutil.rmtree(idx_dir, ignore_errors=True)

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("papyri mt import tests:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
