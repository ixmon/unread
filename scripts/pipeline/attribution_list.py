#!/usr/bin/env python3
"""Generate the attribution list for a model card, and the list of records that stay eval-only.

Usage:
  python3 scripts/pipeline/attribution_list.py --out-md data/pipeline/ATTRIBUTION.md
  python3 scripts/pipeline/attribution_list.py --artifacts work/artifacts/v0.2/artifacts \\
        --out-md data/pipeline/ATTRIBUTION.md --eval-only-md docs/pipeline/eval-only.md [--json OUT.json]

Sources: every registry row with train_approved=true (name, license, DOI/link, the exact attribution string,
share-alike notes). Records (with --artifacts): every rights object whose license needs attribution is listed
with its own attribution string, split into 'train' and 'eval-only' (no license line in the record, or the
source does not allow train). Nothing here starts a data build; it only reads registry and artifact files.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_artifact as va  # noqa: E402


def source_section(registry: dict) -> list[str]:
    out = ["# Attribution for training data", "",
           "Sources approved for training, with the attribution each license requires. Generated from `data/pipeline/source-registry.json` by `scripts/pipeline/attribution_list.py`; edit the registry, not this file.", ""]
    approved = [r for r in registry.values() if r.get("train_approved")]
    for r in sorted(approved, key=lambda r: r["id"]):
        cit = r.get("citation", {})
        out += [f"## {r['name']}", "",
                f"- Source ID: `{r['id']}`",
                f"- License: {r['license']['id']} ({r['license'].get('url', '')})" + ("; share-alike notice applies if the BY-SA reading holds" if r.get("share_alike") else ""),
                f"- Link: {r['url']}"]
        if cit.get("doi"): out.append(f"- DOI: https://doi.org/{cit['doi']}")
        if cit.get("text"): out.append(f"- Cite as: {cit['text']}")
        out.append(f"- Attribution string: {r['attribution']}")
        out.append(f"- Training grant read from: {'each record' if r.get('train_grant_scope') == 'record' else 'the dataset deposit'}; approved by {r.get('train_approved_by')} on {r.get('train_approved_on')}")
        for o in r["license"].get("other_statements", []):
            out.append(f"- Other statement ({o['where']}): {o.get('id', '')} \"{o['text']}\"")
        out.append("")
    return out


def record_rights(art: dict):
    for path, r, holder, kind in va.iter_rights(art):
        if isinstance(r, dict) and va.license_class(r.get("license", "")) in {"by", "by-sa"}:
            yield path, r, kind


def collect(artifacts_dir: Path, registry: dict):
    rows = []
    for f in sorted(artifacts_dir.glob("*.json")):
        art = json.loads(f.read_text(encoding="utf-8"))
        for path, r, kind in record_rights(art):
            src = registry.get(r.get("source"), {})
            train = "train" in r.get("use", [])
            if train:
                reason = ""
            elif not src.get("train_approved"):
                reason = "source not approved for training (CC BY-SA, no train approval recorded)" if r["license"].upper().startswith("CC-BY-SA") else "source not approved for training"
            elif "license_evidence" not in r:
                reason = "no license line in the record"
            else:
                reason = "train not requested"
            rows.append({"file": f.name, "artifact": art["id"], "field": path, "kind": kind, "source": r.get("source"), "license": r["license"],
                         "train": train, "reason": reason, "attribution": r.get("attribution", "")})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--registry", type=Path, default=va.REGISTRY_PATH)
    ap.add_argument("--artifacts", type=Path)
    ap.add_argument("--out-md", type=Path)
    ap.add_argument("--eval-only-md", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    registry = va.load_registry(a.registry)
    md = source_section(registry)
    rows = []
    if a.artifacts:
        rows = collect(a.artifacts, registry)
        tr = [r for r in rows if r["train"]]
        ev = [r for r in rows if not r["train"] and r["kind"] in {"encoding", "lines", "translation"}]
        by_src = collections.Counter(r["source"] for r in tr)
        md += ["## Records in the checked artifact set", "", f"Fields with a CC BY / CC BY-SA license: {len(rows)}; allowed for training: {len(tr)}; eval-only: {len(ev)}.", ""]
        md += [f"- `{s}`: {n} training fields" for s, n in sorted(by_src.items())] + [""]
        md += ["Each record keeps its own attribution string (preserved verbatim in the artifact's `rights.attribution`); the validator checks it still contains the source's required wording.", ""]
        if a.eval_only_md:
            files = collections.defaultdict(list)
            for r in ev:
                files[(r["artifact"], r["field"], r["source"])].append(r)
            lines = ["# Records that stay eval-only", "",
                     "Generated by `scripts/pipeline/attribution_list.py`. A field is eval-only when its own record carries no license line (so the grant cannot be read from the record) or its source is not approved for training.", "",
                     "| artifact | field | source | reason |", "|---|---|---|---|"]
            for (art, fld, src), rs in sorted(files.items()):
                lines.append(f"| {art} | {fld} | {src} | {rs[0]['reason']} |")
            lines += ["", f"Total eval-only fields: {len(files)}.", ""]
            a.eval_only_md.write_text("\n".join(lines), encoding="utf-8")
    if a.out_md:
        a.out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    if a.json:
        a.json.write_text(json.dumps({"sources": [r for r in registry.values() if r.get("train_approved")], "records": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not (a.out_md or a.json):
        print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
