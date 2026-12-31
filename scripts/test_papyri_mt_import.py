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
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("papyri mt import tests:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
