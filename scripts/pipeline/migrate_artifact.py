#!/usr/bin/env python3
"""Migrate unread-artifact/0.1 records to unread-artifact/0.2.

Usage:
  python3 scripts/pipeline/migrate_artifact.py OUT_DIR FILE...        # writes OUT_DIR/<name>.json
  python3 scripts/pipeline/migrate_artifact.py --in-place FILE...     # only when you really mean it

What changes (everything else is copied unchanged, so 0.1 content, hashes and damage spans survive):
  * schema            "unread-artifact/0.1" -> "unread-artifact/0.2"
  * identifiers       {"cdli": "P1", "museum": ["BM 1", "BM 2"]} -> [{"scheme":"cdli","value":"P1"}, ...]
                      Scheme names are lower-cased with '_' turned into '-'. No role is invented: roles
                      (primary/alt/former/crosswalk) were not recorded in 0.1, so the field is left out.
  * joins             ["ua:artifact:X"] -> [{"kind":"unspecified","artifact":"ua:artifact:X"}]
                      0.1 did not record direct (+) versus indirect ((+)) joins; 'unspecified' says so.
  * record.notes      gets one line saying the record was migrated.
The migrated record is validated with validate_artifact.py rules; nothing is written if it fails
unless --force is given. Records that are already 0.2 are copied as they are.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_artifact as va  # noqa: E402


def scheme_name(key: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", key.lower().replace("_", "-")).strip("-") or "id"


def migrate(doc: dict) -> dict:
    if doc.get("schema") == "unread-artifact/0.2":
        return doc
    if doc.get("schema") != "unread-artifact/0.1":
        raise ValueError(f"unknown schema {doc.get('schema')!r}")
    out = copy.deepcopy(doc)
    out["schema"] = "unread-artifact/0.2"
    ids = []
    for key, val in doc.get("identifiers", {}).items():
        for v in (val if isinstance(val, list) else [val]):
            ids.append({"scheme": scheme_name(key), "value": v})
    out["identifiers"] = ids
    if "joins" in out:
        out["joins"] = [{"kind": "unspecified", "artifact": a} for a in doc["joins"]]
    rec = out.setdefault("record", {})
    rec.setdefault("notes", []).append("Migrated from unread-artifact/0.1 by scripts/pipeline/migrate_artifact.py; identifier roles and join kinds were not recorded in 0.1.")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="OUT_DIR followed by files, or just files with --in-place")
    ap.add_argument("--in-place", action="store_true")
    ap.add_argument("--force", action="store_true", help="write even if the migrated record fails validation")
    ap.add_argument("--registry", type=Path, default=va.REGISTRY_PATH)
    args = ap.parse_args(argv)
    if args.in_place:
        outdir, files = None, args.paths
    else:
        if len(args.paths) < 2:
            ap.error("give OUT_DIR and at least one file")
        outdir, files = Path(args.paths[0]), args.paths[1:]
        outdir.mkdir(parents=True, exist_ok=True)
    registry = va.load_registry(args.registry)
    rc = 0
    for f in files:
        doc = va.load_json(Path(f))
        new = migrate(doc)
        errs = va.validate_doc(new, None, registry)
        status = "OK  " if not errs else "FAIL"
        print(f"{status} {f}" + ("" if not errs else f": {len(errs)} error(s)"))
        for e in errs[:8]:
            print("   " + e)
        if errs:
            rc = 1
            if not args.force:
                continue
        target = Path(f) if args.in_place else outdir / Path(f).name
        target.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())
