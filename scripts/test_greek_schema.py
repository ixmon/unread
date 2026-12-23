#!/usr/bin/env python3
"""Greek 0.2 schema extensions stay backwards-compatible with existing artifact/sentence records.

Run: python3 scripts/test_greek_schema.py
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schema" / "unread-artifact-0.2.schema.json").read_text(encoding="utf-8"))

try:
    import jsonschema
except ImportError:
    sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
    from validate_artifact import _fallback_validate  # type: ignore

    jsonschema = None


def rights(**extra):
    row = {"license": "CC-BY-4.0", "use": ["eval", "display", "link"], "attribution": "Test"}
    row.update(extra)
    return row


def base_artifact():
    return {
        "schema": "unread-artifact/0.2",
        "id": "ua:artifact:p000001",
        "identifiers": [{"scheme": "cdli", "value": "P000001", "role": "primary"}],
        "object": {"type": "tablet"},
        "context": {"period": "Old Babylonian"},
        "metadata_rights": rights(),
        "texts": [
            {
                "id": "ua:text:p000001",
                "language": "akk",
                "script": "Xsux",
                "encoding": {
                    "format": "atf",
                    "body": "1. a-na",
                    "source": "ua:src:cdli",
                    "rights": rights(),
                },
                "lines": [{"id": "l0001", "translit": "a-na"}],
                "lines_rights": rights(),
            }
        ],
        "provenance": [
            {
                "field": "texts[0].encoding",
                "source": "ua:src:cdli",
                "retrieved": "2026-01-01",
                "sha256": "0" * 64,
            }
        ],
    }


def errors(doc):
    if jsonschema is not None:
        v = jsonschema.Draft202012Validator(SCHEMA)
        return [e.message for e in v.iter_errors(doc)]
    return _fallback_validate(doc, SCHEMA, SCHEMA)


def check(name, doc, expect_ok):
    errs = errors(doc)
    ok = (not errs) if expect_ok else bool(errs)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {errs[:3]}"))
    return ok


def main() -> int:
    if jsonschema is not None:
        jsonschema.Draft202012Validator.check_schema(SCHEMA)
        print("PASS schema is valid draft 2020-12")
    ok = True
    artifact = base_artifact()
    ok &= check("existing 0.2 artifact still passes", artifact, True)

    sentence = copy.deepcopy(artifact)
    sentence["id"] = "ua:artifact:tla-1"
    sentence["record_type"] = "sentence"
    sentence.pop("object")
    sentence["texts"][0]["unit"] = "sentence"
    ok &= check("sentence record may omit object", sentence, True)

    missing_object = copy.deepcopy(artifact)
    missing_object.pop("object")
    ok &= check("artifact without object still fails", missing_object, False)

    work = copy.deepcopy(artifact)
    work["id"] = "ua:artifact:tlg0012-tlg001"
    work["record_type"] = "work"
    work.pop("object")
    work["identifiers"] = [
        {"scheme": "cts-urn", "value": "urn:cts:greekLit:tlg0012.tlg001", "role": "primary"},
        {"scheme": "tlg", "value": "tlg0012.tlg001", "role": "crosswalk"},
    ]
    work["texts"][0]["language"] = "grc"
    work["texts"][0]["script"] = "Grek"
    work["texts"][0]["unit"] = "section"
    work["texts"][0]["encoding"]["format"] = "tei"
    work["metadata_rights"]["basis_year"] = 1920
    work["texts"][0]["translations"] = [
        {
            "id": "iliad-en",
            "lang": "en",
            "kind": "human",
            "by": "Test translator",
            "source": "ua:src:perseus",
            "rights": rights(license="CC-BY-SA-4.0"),
            "lines": [{"refs": ["l0001"], "text": "Sing, goddess"}],
            "covers": ["ua:artifact:tm-100", "ua:artifact:tm-101"],
        }
    ]
    ok &= check("work + section + Greek ids + basis_year + covers pass", work, True)

    bad_covers = copy.deepcopy(work)
    bad_covers["texts"][0]["translations"][0]["covers"] = ["P000001"]
    ok &= check("covers must be artifact IDs", bad_covers, False)

    for scheme, value in (
        ("ldab", "1234"),
        ("dclp", "5678"),
        ("isicily", "ISic0001"),
        ("edr", "EDR0001"),
        ("edh", "EDH0001"),
    ):
        rec = copy.deepcopy(artifact)
        rec["identifiers"].append({"scheme": scheme, "value": value, "role": "crosswalk"})
        ok &= check(f"identifier scheme {scheme} accepted", rec, True)

    print("schema tests:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
