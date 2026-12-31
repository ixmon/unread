#!/usr/bin/env python3
"""Validate unread-artifact records (0.1 and 0.2): JSON Schema plus the rule checks the schema can't express.

The schema is chosen from the record's own "schema" field (unread-artifact/0.1 or /0.2). 0.1 records keep
validating unchanged; the R6/R7 rules below apply to 0.2 only. To move a 0.1 record to 0.2 use
scripts/pipeline/migrate_artifact.py (see docs/pipeline/SCHEMA-0.2.md).

Usage:
  python3 scripts/pipeline/validate_artifact.py work/artifacts/*.json
  python3 scripts/pipeline/validate_artifact.py --registry data/pipeline/source-registry.json FILE...
  python3 scripts/pipeline/validate_artifact.py --check-registry
  python3 scripts/pipeline/validate_artifact.py --selftest FILE      # prove each rule fires

Exit code 0 = everything passed, 1 = at least one error.

Rules beyond the schema (see docs/pipeline/DESIGN.md, "License and use rules"):
  R1  A rights object (artifact metadata, image, encoding, lines, translation) may only list uses its
      license class allows. 'train' needs CC0, public domain, CC BY-SA, or CC BY on a source with
      train_approved=true. NC/ND/unknown/custom licenses never carry 'train'.
        CC0 / public domain / CC BY-SA : train, eval, display, link
        CC BY (any version)            : same, but 'train' also needs source.train_approved
        custom (e.g. CDLI-terms)       : eval, display, link
        NC (no ND)                     : eval, link
        ND (with or without NC)        : link only
        unknown                        : link only
  R2  Every rights object must resolve to a source in the registry, and its uses must be a subset of
      that source's allowed_use. Blocked sources (ETCSL, eBL text, SEAL, AkkLove, Wasserman, or
      status=blocked) may not back any field; they can only appear in references.
  R3  Machine translations need model@version, must not list 'train', and must not come from a
      blocked model.
  R4  Every ua:src:* ID anywhere in the record must exist in the registry.
  R5  Encoding sha256 (if present) matches the body. Damage spans lie inside their line. Translation
      refs point at real line IDs. Text, line, and translation IDs are unique. provenance.field paths
      exist. Every encoding/lines/translation/image source has a provenance entry.
  R6  (0.2) Licenses and attribution travel with the record.
        - CC BY / CC BY-SA rights objects carry a non-empty attribution, and it still contains every string in
          the source's attribution_must_include.
        - 'train' on a CC BY (non-SA) field needs source.train_approved=true AND a license_evidence block.
          Evidence scope 'record' (the record's own header/license line) is always accepted; scope 'dataset'
          (README / Zenodo metadata only) is accepted only when the source has train_grant_scope='dataset'.
          A source with train_grant_scope='record' therefore keeps every record without its own license line
          eval-only. The evidence text must hash to its sha256, must name the field's license, and when
          its location is 'encoding' it must occur verbatim in the stored encoding.
        - When the source has record_must_carry (TLHdig): every rights object lists both required
          license_statements (id, and where/text containing the required substrings) and release_terms
          matching the source (for TLHdig: CC-BY-SA-4.0, share_alike, attribution_required).
  R7  (0.2) Structure: reg/token/apparatus spans and lines resolve, line.part/hand/witness resolve, parts form
      a tree, gap spans carry quantity unless the extent is unknown, additions carry a place only on
      added/deleted/erased spans, pointer translations have no lines, derived_from resolves, joins do not point
      at the record itself, identifiers are unique, sentence texts hold one line.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATHS = {
    "unread-artifact/0.1": ROOT / "schema" / "unread-artifact-0.1.schema.json",
    "unread-artifact/0.2": ROOT / "schema" / "unread-artifact-0.2.schema.json",
}
LATEST = "unread-artifact/0.2"
SCHEMA_PATH = SCHEMA_PATHS[LATEST]  # registry rows and --schema default to the newest schema
REGISTRY_PATH = ROOT / "data" / "pipeline" / "source-registry.json"

try:  # prefer the real library; fall back to a minimal checker if it is missing
    import jsonschema  # type: ignore
    HAVE_JSONSCHEMA = True
except ImportError:  # pragma: no cover
    jsonschema = None
    HAVE_JSONSCHEMA = False

ALL_USES = {"train", "eval", "display", "link"}
BLOCKED_SOURCE_RE = re.compile(r"(^|[:\-_. ])(etcsl|ebl|seal|akklove|wasserman)([:\-_. ]|$)", re.I)
BLOCKED_MODEL_RE = re.compile(r"(^|[^a-z0-9])(b2c|t5large-b4-splice-v3)([^a-z0-9]|$)", re.I)
SRC_ID_RE = re.compile(r"^ua:src:[a-z0-9][a-z0-9._-]*$")


# --------------------------------------------------------------------------- license classes
def license_class(lic: str) -> str:
    """Map a license string to one of: pd, by-sa, by, custom, nc, nd, unknown."""
    raw = (lic or "").strip()
    if not raw or raw.lower() in {"unknown", "unlicensed", "unverified", "all-rights-reserved", "copyright"}:
        return "unknown"
    toks = [t for t in re.split(r"[^A-Z0-9.]+", raw.upper()) if t]
    if "ND" in toks:
        return "nd"
    if "NC" in toks:
        return "nc"
    if "UNKNOWN" in toks or "UNVERIFIED" in toks:
        return "unknown"
    if toks[:1] == ["CC0"] or toks[:1] == ["PDM"] or raw.lower() in {"public-domain", "public domain", "pd"}:
        return "pd"
    if toks[:2] == ["CC", "BY"]:
        return "by-sa" if "SA" in toks else "by"
    return "custom"


ALLOWED_BY_CLASS = {
    "pd": ALL_USES,
    "by-sa": ALL_USES,
    "by": ALL_USES,  # 'train' additionally gated on source.train_approved
    "custom": {"eval", "display", "link"},
    "nc": {"eval", "link"},
    "nd": {"link"},
    "unknown": {"link"},
}


# --------------------------------------------------------------------------- helpers
def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def load_json(path: Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_schema() -> dict:
    return load_json(SCHEMA_PATH)


_SCHEMA_CACHE: dict[str, dict] = {}


def schema_for(doc, override: dict | None = None) -> tuple[str, dict]:
    """Pick the schema from the record's own 'schema' field. Returns (version, schema)."""
    ver = doc.get("schema") if isinstance(doc, dict) else None
    if ver not in SCHEMA_PATHS:
        ver = LATEST  # unknown/missing: validate against the newest schema so the error says what is wrong
    if override is not None:
        return ver, override
    if ver not in _SCHEMA_CACHE:
        _SCHEMA_CACHE[ver] = load_json(SCHEMA_PATHS[ver])
    return ver, _SCHEMA_CACHE[ver]


def load_registry(path: Path | None) -> dict[str, dict]:
    path = path or REGISTRY_PATH
    if not path.exists():
        return {}
    data = load_json(path)
    rows = data["sources"] if isinstance(data, dict) else data
    return {r["id"]: r for r in rows if isinstance(r, dict) and "id" in r}


def resolve_path(doc, path: str):
    """Resolve 'texts[0].encoding' style paths. Raises KeyError/IndexError if missing."""
    cur = doc
    for part in path.split("."):
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)((?:\[\d+\])*)", part)
        if not m:
            raise KeyError(part)
        cur = cur[m.group(1)]
        for idx in re.findall(r"\[(\d+)\]", m.group(2)):
            cur = cur[int(idx)]
    return cur


# --------------------------------------------------------------------------- minimal fallback validator
def _fallback_validate(instance, schema, root, path="$") -> list[str]:
    """Tiny subset of draft 2020-12: type, required, properties, additionalProperties=false, items,
    enum, const, pattern, minimum/maximum, minItems/maxItems, minLength, uniqueItems, oneOf, anyOf,
    allOf, if/then, not, $ref (local). Used only when jsonschema isn't installed."""
    errs: list[str] = []
    if "$ref" in schema:
        ref = schema["$ref"]
        assert ref.startswith("#/"), ref
        node = root
        for p in ref[2:].split("/"):
            node = node[p]
        errs += _fallback_validate(instance, node, root, path)
    t = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
    if t and not (isinstance(instance, types[t]) and not (t in ("integer", "number") and isinstance(instance, bool))):
        return errs + [f"{path}: expected {t}"]
    if "const" in schema and instance != schema["const"]:
        errs.append(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} not in {schema['enum']}")
    if isinstance(instance, str):
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errs.append(f"{path}: does not match {schema['pattern']}")
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errs.append(f"{path}: too short")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errs.append(f"{path}: below minimum")
        if "maximum" in schema and instance > schema["maximum"]:
            errs.append(f"{path}: above maximum")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errs.append(f"{path}: not above exclusiveMinimum")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errs.append(f"{path}: too few items")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errs.append(f"{path}: too many items")
        if schema.get("uniqueItems") and len({json.dumps(i, sort_keys=True) for i in instance}) != len(instance):
            errs.append(f"{path}: items not unique")
        if "items" in schema:
            for i, it in enumerate(instance):
                errs += _fallback_validate(it, schema["items"], root, f"{path}[{i}]")
    if isinstance(instance, dict):
        for k in schema.get("required", []):
            if k not in instance:
                errs.append(f"{path}: missing required '{k}'")
        props = schema.get("properties", {})
        for k, v in instance.items():
            if k in props:
                errs += _fallback_validate(v, props[k], root, f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected property '{k}'")
            elif isinstance(schema.get("additionalProperties"), dict):
                errs += _fallback_validate(v, schema["additionalProperties"], root, f"{path}.{k}")
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            errs.append(f"{path}: too few properties")
    if "oneOf" in schema:
        n = sum(1 for s in schema["oneOf"] if not _fallback_validate(instance, s, root, path))
        if n != 1:
            errs.append(f"{path}: must match exactly one of oneOf (matched {n})")
    if "anyOf" in schema and not any(not _fallback_validate(instance, s, root, path) for s in schema["anyOf"]):
        errs.append(f"{path}: must match at least one of anyOf")
    for s in schema.get("allOf", []):
        errs += _fallback_validate(instance, s, root, path)
    if "not" in schema and not _fallback_validate(instance, schema["not"], root, path):
        errs.append(f"{path}: matches a forbidden shape")
    if "if" in schema:
        if_ok = not _fallback_validate(instance, schema["if"], root, path)
        if if_ok and "then" in schema:
            errs += _fallback_validate(instance, schema["then"], root, path)
        if not if_ok and "else" in schema:
            errs += _fallback_validate(instance, schema["else"], root, path)
    return errs


def schema_errors(instance, schema, sub: str | None = None) -> list[str]:
    """Schema check. sub = '#/$defs/source' validates against a sub-schema instead of the root."""
    target = schema if sub is None else {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": sub}
    if HAVE_JSONSCHEMA:
        v = jsonschema.Draft202012Validator(target, format_checker=jsonschema.FormatChecker())
        out = []
        for e in sorted(v.iter_errors(instance), key=lambda e: list(e.absolute_path)):
            loc = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in e.absolute_path)
            out.append(f"{loc}: {e.message[:300]}")
        return out
    node = schema if sub is None else {"$ref": sub}
    return _fallback_validate(instance, node, schema)


# --------------------------------------------------------------------------- rule checks
def iter_rights(doc: dict):
    """Yield (path, rights_dict, holder_dict, kind) for every rights object in the record."""
    yield "metadata_rights", doc.get("metadata_rights"), doc, "metadata"
    for i, im in enumerate(doc.get("images", [])):
        yield f"images[{i}].rights", im.get("rights"), im, "image"
    for ti, t in enumerate(doc.get("texts", [])):
        enc = t.get("encoding", {})
        yield f"texts[{ti}].encoding.rights", enc.get("rights"), enc, "encoding"
        # lines are derived from the encoding, so the encoding's source is the fallback source
        yield f"texts[{ti}].lines_rights", t.get("lines_rights"), enc, "lines"
        for tri, tr in enumerate(t.get("translations", [])):
            yield f"texts[{ti}].translations[{tri}].rights", tr.get("rights"), tr, "translation"


def rule_errors(doc: dict, registry: dict[str, dict]) -> list[str]:
    errs: list[str] = []

    # R4: every ua:src id anywhere resolves
    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                yield from walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                yield from walk(v, f"{path}[{i}]")
        elif isinstance(o, str) and SRC_ID_RE.match(o):
            yield path, o

    for p, sid in walk(doc, "$"):
        if sid not in registry:
            errs.append(f"R4 {p}: source ID {sid} is not in the source registry")

    # R1/R2 per rights object
    for path, r, holder, kind in iter_rights(doc):
        if not isinstance(r, dict):
            continue  # schema reports missing/invalid rights
        lic = r.get("license", "")
        uses = set(r.get("use", []))
        cls = license_class(lic)
        allowed = ALLOWED_BY_CLASS[cls]
        bad = sorted(uses - allowed)
        if bad:
            why = {"nc": "NC material is eval-only", "nd": "ND material is never used (link only)",
                   "unknown": "unknown license is link-only", "custom": "this license is not on the allowed training list"}.get(cls, "")
            errs.append(f"R1 {path}: use {bad} not allowed for license '{lic}' ({cls}); {why}".rstrip("; "))
        sid = r.get("source") or holder.get("source")
        src = registry.get(sid) if sid else None
        if not sid:
            errs.append(f"R2 {path}: no source (set rights.source or the holder's source)")
        elif src is None:
            pass  # R4 already reported the unresolved ID
        else:
            if BLOCKED_SOURCE_RE.search(sid) or BLOCKED_SOURCE_RE.search(src.get("name", "")) or src.get("status") == "blocked":
                errs.append(f"R2 {path}: source {sid} is blocked and cannot back a field")
            extra = sorted(uses - set(src.get("allowed_use", [])))
            if extra:
                errs.append(f"R2 {path}: use {extra} exceeds source {sid} allowed_use {sorted(src.get('allowed_use', []))}")
            if "train" in uses and cls == "by" and not src.get("train_approved"):
                errs.append(f"R1 {path}: 'train' on a CC BY license needs source {sid} train_approved=true")
            if "train" in uses and src.get("license", {}).get("id") and license_class(src["license"]["id"]) != cls:
                errs.append(f"R1 {path}: field license '{lic}' differs from source license '{src['license']['id']}' on a 'train' field")

    # R3 machine translations
    for ti, t in enumerate(doc.get("texts", [])):
        for tri, tr in enumerate(t.get("translations", [])):
            p = f"texts[{ti}].translations[{tri}]"
            if tr.get("kind") == "machine":
                model = tr.get("model", "")
                if not re.fullmatch(r"[^@\s]+@[^@\s]+", model or ""):
                    errs.append(f"R3 {p}: machine translation needs model@version (got {model!r})")
                elif BLOCKED_MODEL_RE.search(model) or BLOCKED_MODEL_RE.search(tr.get("model_alias", "")):
                    errs.append(f"R3 {p}: model {model} is on the never-use list")
                if "train" in tr.get("rights", {}).get("use", []):
                    errs.append(f"R3 {p}: machine translations must not be used for training")
            elif tr.get("kind") == "human" and tr.get("model"):
                errs.append(f"R3 {p}: a human translation must not carry a model")

    # R5 consistency
    seen_text = set()
    for ti, t in enumerate(doc.get("texts", [])):
        p = f"texts[{ti}]"
        if t.get("id") in seen_text:
            errs.append(f"R5 {p}: duplicate text id {t.get('id')}")
        seen_text.add(t.get("id"))
        enc = t.get("encoding", {})
        if enc.get("sha256") and enc.get("body") is not None and enc["sha256"] != sha256_text(enc["body"]):
            errs.append(f"R5 {p}.encoding: sha256 does not match body (the original encoding must be stored verbatim)")
        line_ids, seen = [], set()
        for li, ln in enumerate(t.get("lines", [])):
            if ln.get("id") in seen:
                errs.append(f"R5 {p}.lines[{li}]: duplicate line id {ln.get('id')}")
            seen.add(ln.get("id"))
            line_ids.append(ln.get("id"))
            n = len(ln.get("translit", ""))
            for di, d in enumerate(ln.get("damage", [])):
                s, e = d.get("span", [0, 0])
                if not (0 <= s <= e <= n):
                    errs.append(f"R5 {p}.lines[{li}].damage[{di}]: span {d.get('span')} outside line of length {n}")
        for ai, a in enumerate(t.get("annotations", [])):
            if a.get("before") and a["before"] not in seen:
                errs.append(f"R5 {p}.annotations[{ai}]: before={a['before']} is not a line of this text")
        tids = set()
        for tri, tr in enumerate(t.get("translations", [])):
            tp = f"{p}.translations[{tri}]"
            if tr.get("id") in tids:
                errs.append(f"R5 {tp}: duplicate translation id")
            tids.add(tr.get("id"))
            for ri, ent in enumerate(tr.get("lines", [])):
                for ref in ent.get("refs", []):
                    if ref not in seen:
                        errs.append(f"R5 {tp}.lines[{ri}]: ref {ref} is not a line of this text")
                        break
            cov = tr.get("coverage")
            if cov and cov["translated"] > cov["total"]:
                errs.append(f"R5 {tp}: coverage translated > total")

    # provenance paths exist, and every backing source has a provenance entry
    prov_sources_by_field = {}
    for pi, pe in enumerate(doc.get("provenance", [])):
        try:
            resolve_path(doc, pe["field"])
        except (KeyError, IndexError, TypeError):
            errs.append(f"R5 provenance[{pi}]: field path '{pe.get('field')}' does not exist in the record")
        prov_sources_by_field.setdefault(pe.get("source"), set()).add(pe.get("field"))
    for path, r, holder, kind in iter_rights(doc):
        sid = (r or {}).get("source") or holder.get("source")
        if sid and kind in {"encoding", "translation", "image"} and sid not in prov_sources_by_field:
            errs.append(f"R5 {path}: source {sid} has no provenance entry (retrieval date and sha256 required)")
    if doc.get("schema") == "unread-artifact/0.2":
        errs += rule_errors_v2(doc, registry)
    return errs


# --------------------------------------------------------------------------- 0.2 rules (R6, R7)
def _strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


def norm_ws(s: str) -> str:
    """Whitespace-collapsed text with markup tags removed, so a license sentence that is wrapped across
    lines and tags in the source XML can still be compared with the stored copy."""
    return re.sub(r"\s+", " ", _strip_tags(s)).replace(" .", ".").strip()


def evidence_names_license(lic: str, text: str) -> bool:
    """The evidence text must name the license the field claims (CC-BY-3.0 -> 'by/3.0' or 'Attribution 3.0')."""
    t = text.lower()
    m = re.fullmatch(r"cc-by(-sa)?-([0-9]\.[0-9])", (lic or "").lower())
    if not m:
        return bool(t)
    sa, ver = m.group(1), m.group(2)
    if sa:
        return f"by-sa/{ver}" in t or f"attribution-sharealike {ver}" in t or f"cc-by-sa-{ver}" in t or f"cc by-sa {ver}" in t
    return (f"by/{ver}" in t or f"attribution {ver}" in t or f"cc-by-{ver}" in t or f"cc by {ver}" in t
            or f"cc-by-{ver}".replace("-", "") in t.replace("-", "").replace(" ", ""))


def rule_errors_v2(doc: dict, registry: dict[str, dict]) -> list[str]:
    errs: list[str] = []
    prov_by_source: dict[str, set[str]] = {}
    for pe in doc.get("provenance", []):
        prov_by_source.setdefault(pe.get("source"), set()).add(pe.get("sha256"))

    # ---- R6: attribution and train evidence
    for path, r, holder, kind in iter_rights(doc):
        if not isinstance(r, dict):
            continue
        lic = r.get("license", "")
        cls = license_class(lic)
        uses = set(r.get("use", []))
        sid = r.get("source") or holder.get("source")
        src = registry.get(sid) if sid else None
        attr = r.get("attribution") or ""
        if cls in {"by", "by-sa"} and uses:
            if not attr.strip():
                errs.append(f"R6 {path}: license '{lic}' requires a per-record attribution")
            elif src:
                for need in src.get("attribution_must_include", []):
                    if need not in attr:
                        errs.append(f"R6 {path}: attribution must still contain {need!r} (source {sid}); got {attr[:80]!r}")
        if "train" in uses and cls == "by":
            ev = r.get("license_evidence")
            if not isinstance(ev, dict):
                errs.append(f"R6 {path}: 'train' on a CC BY field needs license_evidence (the grant as written in the record)")
                continue
            scope = ev.get("scope")
            need_scope = (src or {}).get("train_grant_scope", "record")
            if need_scope == "record" and scope != "record":
                errs.append(f"R6 {path}: source {sid} needs the grant in the record's own license field (train_grant_scope=record); evidence scope is '{scope}', so this field stays eval-only")
            if ev.get("sha256") != sha256_text(ev.get("text", "")):
                errs.append(f"R6 {path}.license_evidence: sha256 does not match text (the license statement must be preserved intact)")
            if not evidence_names_license(lic, ev.get("text", "")):
                errs.append(f"R6 {path}.license_evidence: text does not name license '{lic}'")
            where = ev.get("where", "")
            m = re.match(r"texts\[(\d+)\]", path)
            if where.startswith("encoding") and m:
                body = (doc["texts"][int(m.group(1))].get("encoding") or {}).get("body", "")
                if norm_ws(ev.get("text", "")) not in norm_ws(body):
                    errs.append(f"R6 {path}.license_evidence: text is not found verbatim in the stored encoding")
            elif scope == "record":
                fsha = ev.get("file_sha256")
                if not fsha:
                    errs.append(f"R6 {path}.license_evidence: record-scope evidence outside the stored encoding needs file_sha256")
                elif fsha not in prov_by_source.get(sid, set()):
                    errs.append(f"R6 {path}.license_evidence: file_sha256 matches no provenance entry for {sid}")
            if src is not None and not src.get("train_approved"):
                errs.append(f"R6 {path}: source {sid} has no train approval")
        # Dual licence statements + release terms (TLHdig and any source with record_must_carry)
        must = (src or {}).get("record_must_carry")
        if must:
            stmts = r.get("license_statements") or []
            by_id = {}
            for st in stmts:
                if isinstance(st, dict) and st.get("id"):
                    by_id.setdefault(st["id"], []).append(st)
            for need in must.get("license_statements") or []:
                nid = need.get("id")
                hits = by_id.get(nid) or []
                if not hits:
                    errs.append(f"R6 {path}: source {sid} requires license_statements id {nid!r} (dual-licence field missing)")
                    continue
                where_need = (need.get("where_must_contain") or "").lower()
                text_need = need.get("text_must_contain") or ""
                if where_need and not any(where_need in (h.get("where") or "").lower() for h in hits):
                    errs.append(f"R6 {path}: license_statements id {nid!r} must have where containing {need['where_must_contain']!r}")
                if text_need and not any(text_need.lower() in (h.get("text") or "").lower() for h in hits):
                    errs.append(f"R6 {path}: license_statements id {nid!r} must have text containing {text_need!r}")
            need_rt = must.get("release_terms") or {}
            rt = r.get("release_terms")
            if not isinstance(rt, dict):
                errs.append(f"R6 {path}: source {sid} requires release_terms (stricter of the recorded licences)")
            else:
                if need_rt.get("license") and rt.get("license") != need_rt["license"]:
                    errs.append(f"R6 {path}.release_terms: license must be {need_rt['license']!r} (stricter reading), got {rt.get('license')!r}")
                if "share_alike" in need_rt and rt.get("share_alike") is not need_rt["share_alike"]:
                    errs.append(f"R6 {path}.release_terms: share_alike must be {need_rt['share_alike']}")
                if "attribution_required" in need_rt and rt.get("attribution_required") is not need_rt["attribution_required"]:
                    errs.append(f"R6 {path}.release_terms: attribution_required must be {need_rt['attribution_required']}")
                if rt.get("attribution_required") and src:
                    attr_rt = rt.get("attribution") or attr
                    for need_s in src.get("attribution_must_include", []):
                        if need_s not in (attr_rt or ""):
                            errs.append(f"R6 {path}.release_terms: attribution must still contain {need_s!r}")

    # ---- R7: structure
    self_id = doc.get("id")
    seen_ident = set()
    for i, ident in enumerate(doc.get("identifiers", [])):
        key = (ident.get("scheme"), ident.get("value"))
        if key in seen_ident:
            errs.append(f"R7 identifiers[{i}]: duplicate {key[0]}={key[1]}")
        seen_ident.add(key)
    for i, j in enumerate(doc.get("joins", [])):
        if j.get("artifact") == self_id:
            errs.append(f"R7 joins[{i}]: an artifact cannot join itself")
    for ti, t in enumerate(doc.get("texts", [])):
        p = f"texts[{ti}]"
        parts = {x.get("id"): x for x in t.get("parts", [])}
        hands = {x.get("id") for x in t.get("hands", [])}
        if len(parts) != len(t.get("parts", [])):
            errs.append(f"R7 {p}.parts: duplicate part id")
        if len(hands) != len(t.get("hands", [])):
            errs.append(f"R7 {p}.hands: duplicate hand id")
        for pid, part in parts.items():
            par = part.get("parent")
            if par and par not in parts:
                errs.append(f"R7 {p}.parts[{pid}]: parent {par} is not a part of this text")
            seen, cur = {pid}, par
            while cur in parts:
                if cur in seen:
                    errs.append(f"R7 {p}.parts[{pid}]: parent chain loops")
                    break
                seen.add(cur)
                cur = parts[cur].get("parent")
            if part.get("hand") and part["hand"] not in hands:
                errs.append(f"R7 {p}.parts[{pid}]: hand {part['hand']} is not a hand of this text")
        wit = set(t.get("witnesses", []))
        lines = {ln.get("id"): ln for ln in t.get("lines", [])}
        if t.get("unit") == "sentence" and len(t.get("lines", [])) != 1:
            errs.append(f"R7 {p}: a sentence text must hold exactly one line")
        for tri, tr in enumerate(t.get("translations", [])):
            covers = tr.get("covers")
            if covers is None:
                continue
            if not isinstance(covers, list) or not covers:
                errs.append(f"R7 {p}.translations[{tri}].covers: must be a non-empty list of artifact IDs")
                continue
            for cid in covers:
                if not isinstance(cid, str) or not cid.startswith("ua:artifact:"):
                    errs.append(f"R7 {p}.translations[{tri}].covers: {cid!r} is not an artifact ID")
        for li, ln in enumerate(t.get("lines", [])):
            lp = f"{p}.lines[{li}]"
            n = len(ln.get("translit", ""))
            if ln.get("part") and ln["part"] not in parts:
                errs.append(f"R7 {lp}: part {ln['part']} is not a part of this text")
            if ln.get("hand") and ln["hand"] not in hands:
                errs.append(f"R7 {lp}: hand {ln['hand']} is not a hand of this text")
            for w in ln.get("witness", []):
                if w not in wit:
                    errs.append(f"R7 {lp}: witness {w} is not listed in text.witnesses")
            for ri, rg in enumerate(ln.get("reg", [])):
                a, b = rg.get("span", [0, 0])
                if not (0 <= a <= b <= n):
                    errs.append(f"R7 {lp}.reg[{ri}]: span {rg.get('span')} outside line of length {n}")
                elif rg.get("orig") is not None and ln["translit"][a:b] != rg["orig"]:
                    errs.append(f"R7 {lp}.reg[{ri}]: orig {rg['orig']!r} differs from translit[{a}:{b}]={ln['translit'][a:b]!r}")
            for ki, tk in enumerate(ln.get("tokens", [])):
                if tk.get("span"):
                    a, b = tk["span"]
                    if not (0 <= a <= b <= n):
                        errs.append(f"R7 {lp}.tokens[{ki}]: span {tk['span']} outside line of length {n}")
                    elif ln["translit"][a:b] != tk.get("form"):
                        errs.append(f"R7 {lp}.tokens[{ki}]: form {tk.get('form')!r} differs from translit[{a}:{b}]={ln['translit'][a:b]!r}")
            for di, d in enumerate(ln.get("damage", [])):
                dp = f"{lp}.damage[{di}]"
                if d.get("kind") == "gap" and d.get("quantity") is None and d.get("certainty") != "unknown":
                    errs.append(f"R7 {dp}: a gap needs quantity (or certainty 'unknown')")
                if d.get("place") and d.get("kind") not in {"added", "deleted", "erased"}:
                    errs.append(f"R7 {dp}: place only applies to added/deleted/erased spans")
                if d.get("kind") == "numeral" and d.get("value") is None:
                    errs.append(f"R7 {dp}: a numeral span needs value")
        for ai, ap in enumerate(t.get("apparatus", [])):
            ap_ln = lines.get(ap.get("line"))
            if ap_ln is None:
                errs.append(f"R7 {p}.apparatus[{ai}]: line {ap.get('line')} is not a line of this text")
            elif ap.get("span") and not (0 <= ap["span"][0] <= ap["span"][1] <= len(ap_ln.get("translit", ""))):
                errs.append(f"R7 {p}.apparatus[{ai}]: span {ap['span']} outside line")
        tids = {tr.get("id") for tr in t.get("translations", [])}
        for tri, tr in enumerate(t.get("translations", [])):
            tp = f"{p}.translations[{tri}]"
            st = tr.get("status")
            if st == "pointer":
                if tr.get("lines"):
                    errs.append(f"R7 {tp}: a pointer translation must have no lines")
                if not tr.get("pointer"):
                    errs.append(f"R7 {tp}: a pointer translation needs 'pointer'")
            elif st in {"complete", "partial", "draft"} and not tr.get("lines"):
                errs.append(f"R7 {tp}: status '{st}' needs lines")
            elif not st and not tr.get("lines"):
                errs.append(f"R7 {tp}: no lines and no status")
            df = tr.get("derived_from") or {}
            if df.get("translation") and (df["translation"] not in tids or df["translation"] == tr.get("id")):
                errs.append(f"R7 {tp}.derived_from: translation {df['translation']} is not another translation of this text")
    return errs


def validate_doc(doc: dict, schema: dict | None, registry: dict[str, dict]) -> list[str]:
    """schema=None picks the schema from the record's own 'schema' field; pass a dict to force one."""
    _, schema = schema_for(doc, schema)
    errs = [f"SCHEMA {e}" for e in schema_errors(doc, schema)]
    if not errs or isinstance(doc, dict):
        try:
            errs += rule_errors(doc, registry)
        except Exception as exc:  # malformed docs can break rule code; the schema errors explain why
            errs.append(f"RULES could not run on a malformed record ({type(exc).__name__}: {exc})")
    return errs


def registry_errors(path: Path, schema: dict) -> list[str]:
    data = load_json(path)
    rows = data["sources"] if isinstance(data, dict) else data
    errs, seen = [], set()
    for i, row in enumerate(rows):
        errs += [f"SCHEMA sources[{i}] {e}" for e in schema_errors(row, schema, "#/$defs/source")]
        if row.get("id") in seen:
            errs.append(f"sources[{i}]: duplicate id {row.get('id')}")
        seen.add(row.get("id"))
        cls = license_class(row.get("license", {}).get("id", ""))
        extra = sorted(set(row.get("allowed_use", [])) - ALLOWED_BY_CLASS[cls])
        if extra:
            errs.append(f"R1 sources[{i}] {row.get('id')}: allowed_use {extra} not allowed for license '{row['license']['id']}' ({cls})")
        if "train" in row.get("allowed_use", []) and cls == "by" and not row.get("train_approved"):
            errs.append(f"R1 sources[{i}] {row.get('id')}: CC BY source lists 'train' without train_approved")
        if row.get("train_approved"):
            for k in ("train_grant_scope", "train_approved_by", "train_approved_on", "attribution_must_include"):
                if not row.get(k):
                    errs.append(f"R6 sources[{i}] {row.get('id')}: train_approved=true needs {k}")
            if "train" not in row.get("allowed_use", []):
                errs.append(f"R6 sources[{i}] {row.get('id')}: train_approved=true but 'train' is not in allowed_use")
        if cls in {"by", "by-sa"} and not row.get("attribution", "").strip():
            errs.append(f"R6 sources[{i}] {row.get('id')}: {row['license']['id']} needs an attribution string")
        for need in row.get("attribution_must_include", []):
            if need not in row.get("attribution", ""):
                errs.append(f"R6 sources[{i}] {row.get('id')}: attribution does not contain attribution_must_include {need!r}")
        other_ids = {o.get("id") for o in row.get("license", {}).get("other_statements", []) if o.get("id")}
        if other_ids - {row.get("license", {}).get("id")} and not row.get("record_must_carry"):
            errs.append(f"R6 sources[{i}] {row.get('id')}: conflicting license statements need record_must_carry (dual licence + release_terms on every record)")
        must = row.get("record_must_carry")
        if must:
            if not (must.get("license_statements") and must.get("release_terms")):
                errs.append(f"R6 sources[{i}] {row.get('id')}: record_must_carry needs license_statements and release_terms")
            rt = (must.get("release_terms") or {})
            if "share_alike" in rt and rt["share_alike"] and not row.get("share_alike"):
                errs.append(f"R6 sources[{i}] {row.get('id')}: record_must_carry.release_terms is share-alike but source.share_alike is not true")
        if (BLOCKED_SOURCE_RE.search(row.get("id", "")) or BLOCKED_SOURCE_RE.search(row.get("name", ""))) and (
            row.get("status") != "blocked" or row.get("allowed_use")):
            errs.append(f"R2 sources[{i}] {row.get('id')}: looks like a blocked source; status must be 'blocked' with an empty allowed_use")
    return errs


# --------------------------------------------------------------------------- self-test
def selftest(sample: Path, schema: dict, registry: dict[str, dict]) -> int:
    """Mutate a known-good record and confirm each rule fires. Also checks the good record passes."""
    good = load_json(sample)
    base = validate_doc(good, schema, registry)
    results = []
    results.append(("baseline record passes", not base, base[:2]))
    reg2 = copy.deepcopy(registry)
    reg2["ua:src:test-by"] = {"id": "ua:src:test-by", "name": "CC BY test", "status": "approved",
                              "allowed_use": ["train", "eval", "display", "link"], "license": {"id": "CC-BY-4.0"}}
    reg2["ua:src:etcsl"] = {"id": "ua:src:etcsl", "name": "ETCSL", "status": "blocked", "allowed_use": [],
                            "license": {"id": "unknown"}}

    def case(name, mutate, expect, reg=None):
        d = copy.deepcopy(good)
        mutate(d)
        errs = validate_doc(d, schema, reg or registry)
        hit = [e for e in errs if expect in e]
        results.append((name, bool(hit), errs[:2] if not hit else []))

    def enc(d): return d["texts"][0]["encoding"]
    def mt(d):
        for tr in d["texts"][0]["translations"]:
            if tr["kind"] == "machine":
                return tr
        raise SystemExit("selftest needs a sample with a machine translation, e.g. P236901")

    case("train + CC BY-NC license fails", lambda d: enc(d)["rights"].update(license="CC-BY-NC-4.0", use=["train"]), "R1")
    case("train + CC BY-NC-ND license fails", lambda d: enc(d)["rights"].update(license="CC-BY-NC-ND-4.0", use=["train"]), "R1")
    case("display + CC BY-NC-ND license fails (ND = link only)", lambda d: enc(d)["rights"].update(license="CC-BY-NC-ND-4.0", use=["display"]), "R1")
    case("train + unknown license fails", lambda d: enc(d)["rights"].update(license="unknown", use=["train"]), "R1")
    case("train + CDLI-terms (custom) fails", lambda d: enc(d)["rights"].update(license="CDLI-terms", use=["train"]), "R1")
    case("train + CC BY without source approval fails",
         lambda d: (enc(d).update(source="ua:src:test-by"), enc(d)["rights"].update(license="CC-BY-4.0", use=["train"], source="ua:src:test-by")),
         "train_approved", reg2)
    case("use beyond the source's allowed_use fails", lambda d: enc(d)["rights"].update(license="CC0-1.0", use=["train"]), "R2")
    case("blocked source (ETCSL) backing a field fails",
         lambda d: (enc(d).update(source="ua:src:etcsl"), enc(d)["rights"].update(source="ua:src:etcsl", use=["link"])), "R2", reg2)
    case("machine translation without model fails", lambda d: mt(d).pop("model"), "SCHEMA")
    case("machine translation with model but no @version fails", lambda d: mt(d).update(model="atf-to-english"), "R3")
    case("machine translation with train use fails",
         lambda d: mt(d)["rights"].update(license="CC0-1.0", use=["train"]), "R3")
    case("B2c model on the never-use list fails", lambda d: mt(d).update(model="atf-to-english@b2c"), "R3")
    case("human translation carrying a model fails",
         lambda d: mt(d).update(kind="human", by="A. Scribe"), "SCHEMA")
    case("unresolved source ID fails", lambda d: enc(d).update(source="ua:src:does-not-exist"), "R4")
    case("encoding sha256 mismatch fails", lambda d: enc(d).update(sha256="0" * 64), "sha256 does not match")
    case("damage span outside line fails", lambda d: d["texts"][0]["lines"][0].update(damage=[{"span": [0, 9999], "kind": "broken"}]), "outside line")
    case("translation ref to missing line fails",
         lambda d: mt(d)["lines"].__setitem__(0, {"refs": ["l9999"], "text": "x"}), "not a line of this text")
    case("provenance path that doesn't exist fails",
         lambda d: d["provenance"][0].update(field="texts[7].encoding"), "does not exist")
    case("bad Pleiades ID fails",
         lambda d: d["context"].update(findspot={"name": "X", "pleiades": "not-a-number"}), "SCHEMA")

    # the CC BY-SA positive case should raise no R1 error; run it separately
    d = copy.deepcopy(good); enc(d)["rights"].update(license="CC-BY-SA-4.0")
    r1 = [e for e in validate_doc(d, schema, registry) if e.startswith("R1")]
    results.append(("CC BY-SA license + train raises no R1 error", not r1, r1[:2]))

    if good.get("schema") == "unread-artifact/0.2":
        v2_cases(good, registry, results)

    ok = True
    for name, passed, detail in results:
        print(("PASS " if passed else "FAIL ") + name + ("" if passed else f"  -> {detail}"))
        ok &= passed
    print(f"\nselftest: {sum(1 for r in results if r[1])}/{len(results)} checks behaved as expected")
    return 0 if ok else 1


def v2_cases(good: dict, registry: dict[str, dict], results: list) -> None:
    """0.2-only checks (R6 license evidence/attribution, R7 structure) on a CC BY sample built from `good`."""
    lic_text = "This work is licensed under a Creative Commons Attribution 3.0 License."
    reg = copy.deepcopy(registry)
    reg["ua:src:test-by"] = {"id": "ua:src:test-by", "name": "CC BY test", "status": "approved", "train_approved": True,
                             "train_grant_scope": "record", "attribution_must_include": ["TestBy"],
                             "allowed_use": ["train", "eval", "display", "link"], "license": {"id": "CC-BY-3.0"}}

    def by_doc():
        d = copy.deepcopy(good)
        enc = d["texts"][0]["encoding"]
        enc["body"] = enc["body"] + f"\n<availability><p>{lic_text}</p></availability>"
        enc["sha256"] = sha256_text(enc["body"])
        enc["source"] = "ua:src:test-by"
        enc["rights"] = {"license": "CC-BY-3.0", "use": ["train", "eval", "display", "link"], "source": "ua:src:test-by",
                         "attribution": "TestBy corpus, CC BY 3.0",
                         "license_evidence": {"scope": "record", "text": lic_text, "sha256": sha256_text(lic_text), "where": "encoding"}}
        d["provenance"].append({"field": "texts[0].encoding", "source": "ua:src:test-by", "retrieved": "2026-12-06", "sha256": enc["sha256"]})
        return d

    def rec(name, mutate, expect, registry_=None, positive=False):
        d = by_doc()
        mutate(d)
        errs = validate_doc(d, None, registry_ or reg)
        if positive:
            bad = [e for e in errs if e.split()[0] in {"R1", "R2", "R6", "SCHEMA"}]
            results.append((name, not bad, bad[:2]))
        else:
            hit = [e for e in errs if expect in e]
            results.append((name, bool(hit), errs[:2] if not hit else []))

    def evd(d): return d["texts"][0]["encoding"]["rights"]["license_evidence"]
    def encr(d): return d["texts"][0]["encoding"]["rights"]

    rec("0.2: CC BY + train with record-level evidence and approved source passes", lambda d: None, "", positive=True)
    rec("0.2: train on CC BY without license_evidence fails", lambda d: encr(d).pop("license_evidence"), "license_evidence")
    rec("0.2: dataset-scope evidence cannot unlock train when the source needs record scope",
        lambda d: evd(d).update(scope="dataset"), "record's own license field")
    rec("0.2: evidence text altered after hashing fails", lambda d: evd(d).update(text=lic_text + " (edited)"), "sha256 does not match")

    def swap(d):
        t = "Licensed under a Creative Commons Attribution 3.0 License, somewhere else."
        evd(d).update(text=t, sha256=sha256_text(t))
    rec("0.2: evidence not found verbatim in the stored encoding fails", swap, "not found verbatim")

    def wrong_lic(d):
        t = "all rights reserved"
        evd(d).update(text=t, sha256=sha256_text(t))
    rec("0.2: evidence that does not name the license fails", wrong_lic, "does not name license")
    rec("0.2: CC BY field without attribution fails", lambda d: encr(d).pop("attribution"), "attribution")
    rec("0.2: attribution missing the source's required string fails", lambda d: encr(d).update(attribution="somebody else"), "must still contain")
    reg_un = copy.deepcopy(reg); reg_un["ua:src:test-by"]["train_approved"] = False
    rec("0.2: train on an unapproved CC BY source fails", lambda d: None, "train_approved", reg_un)
    rec("0.2: CC BY-SA field without attribution fails",
        lambda d: (encr(d).update(license="CC-BY-SA-4.0"), encr(d).pop("attribution"), encr(d).pop("license_evidence")), "attribution")
    L0 = lambda d: d["texts"][0]["lines"][0]
    rec("0.2: reg span outside the line fails", lambda d: L0(d).update(reg=[{"span": [0, 9999], "kind": "orig", "reg": "x"}]), "R7")
    rec("0.2: reg.orig that differs from the line text fails", lambda d: L0(d).update(reg=[{"span": [0, 1], "kind": "orig", "orig": "ZZZ", "reg": "x"}]), "differs from translit")
    rec("0.2: apparatus on a missing line fails", lambda d: d["texts"][0].update(apparatus=[{"line": "l9999", "type": "footnote", "text": "x"}]), "not a line of this text")
    rec("0.2: line pointing at an unknown part fails", lambda d: L0(d).update(part="nope"), "not a part of this text")
    rec("0.2: line pointing at an unknown hand fails", lambda d: L0(d).update(hand="nope"), "not a hand of this text")
    rec("0.2: a gap span without quantity fails", lambda d: L0(d).update(damage=[{"span": [0, 1], "kind": "gap"}]), "gap needs quantity")
    rec("0.2: place on a non-addition span fails", lambda d: L0(d).update(damage=[{"span": [0, 1], "kind": "broken", "place": "above"}]), "place only applies")
    rec("0.2: pointer translation carrying lines fails",
        lambda d: d["texts"][0].setdefault("translations", []).append({"id": "ptr", "lang": "en", "kind": "human", "by": "x", "source": "ua:src:test-by", "status": "pointer", "pointer": "elsewhere",
                                                                       "rights": {"license": "CC-BY-3.0", "use": ["link"], "source": "ua:src:test-by", "attribution": "TestBy"},
                                                                       "lines": [{"refs": [L0(d)["id"]], "text": "x"}]}), "no lines")
    rec("0.2: translation derived_from an unknown translation fails",
        lambda d: d["texts"][0].setdefault("translations", []).append({"id": "dv", "lang": "en", "kind": "human", "by": "x", "source": "ua:src:test-by", "status": "complete", "derived_from": {"translation": "ghost"},
                                                                       "rights": {"license": "CC-BY-3.0", "use": ["link"], "source": "ua:src:test-by", "attribution": "TestBy"},
                                                                       "lines": [{"refs": [L0(d)["id"]], "text": "x"}]}), "not another translation")
    rec("0.2: an artifact joining itself fails", lambda d: d.update(joins=[{"kind": "direct", "artifact": d["id"]}]), "cannot join itself")
    rec("0.2: duplicate identifiers fail", lambda d: d["identifiers"].append(dict(d["identifiers"][0])), "duplicate")
    rec("0.2: line witness not listed on the text fails", lambda d: L0(d).update(witness=["ua:artifact:ghost"]), "not listed in text.witnesses")

    # Dual-licence / release_terms (record_must_carry), tested on a copy of the approved CC BY source.
    dual = {
        "license_statements": [
            {"id": "CC-BY-4.0", "where_must_contain": "zenodo", "text_must_contain": "cc-by-4.0"},
            {"id": "CC-BY-SA-4.0", "where_must_contain": "hethport.net", "text_must_contain": "Attribution-ShareAlike 4.0"},
        ],
        "release_terms": {"license": "CC-BY-SA-4.0", "share_alike": True, "attribution_required": True},
    }
    statements = [
        {"id": "CC-BY-4.0", "where": "https://zenodo.org/records/24373727", "text": "Zenodo record, license: cc-by-4.0", "role": "deposit", "url": "https://creativecommons.org/licenses/by/4.0/"},
        {"id": "CC-BY-SA-4.0", "where": "https://hethport.net/TLHdig/ (site footer)", "text": "This work is licensed under a Creative Commons Attribution-ShareAlike 4.0 International License", "role": "website", "url": "https://creativecommons.org/licenses/by-sa/4.0/"},
    ]
    rel_terms = {"license": "CC-BY-SA-4.0", "share_alike": True, "attribution_required": True, "attribution": "TestBy / TLHdig", "note": "stricter of the two"}
    reg_dual = copy.deepcopy(reg)
    reg_dual["ua:src:test-by"]["record_must_carry"] = dual
    reg_dual["ua:src:test-by"]["share_alike"] = True

    def with_dual(d):
        encr(d)["license_statements"] = copy.deepcopy(statements)
        encr(d)["release_terms"] = dict(rel_terms)

    def drop_stmts(d):
        with_dual(d); encr(d).pop("license_statements", None)
    def drop_one(d):
        with_dual(d); encr(d)["license_statements"] = [st for st in encr(d)["license_statements"] if st["id"] != "CC-BY-SA-4.0"]
    def bad_where(d):
        with_dual(d); encr(d)["license_statements"][0]["where"] = "https://example.com/deposit"
    def drop_rt(d):
        with_dual(d); encr(d).pop("release_terms", None)
    def weak_rt(d):
        with_dual(d); encr(d)["release_terms"] = {"license": "CC-BY-4.0", "share_alike": False, "attribution_required": True, "attribution": "TestBy"}

    rec("0.2: dual-licence source with both statements and BY-SA release_terms passes", with_dual, "", registry_=reg_dual, positive=True)
    rec("0.2: dual-licence source missing license_statements fails", drop_stmts, "dual-licence field missing", reg_dual)
    rec("0.2: dual-licence source missing the website BY-SA statement fails", drop_one, "CC-BY-SA-4.0", reg_dual)
    rec("0.2: dual-licence Zenodo statement with the wrong where fails", bad_where, "where containing", reg_dual)
    rec("0.2: dual-licence source missing release_terms fails", drop_rt, "requires release_terms", reg_dual)
    rec("0.2: release_terms weaker than the required BY-SA reading fail", weak_rt, "stricter reading", reg_dual)


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="artifact JSON files")
    ap.add_argument("--registry", type=Path, default=REGISTRY_PATH)
    ap.add_argument("--schema", type=Path, default=None, help="force one schema for every record (default: chosen from each record's 'schema' field)")
    ap.add_argument("--check-registry", action="store_true", help="validate the source registry itself")
    ap.add_argument("--selftest", type=Path, metavar="GOOD_FILE", help="mutate a good record and check each rule fires")
    args = ap.parse_args(argv)

    override = load_json(args.schema) if args.schema else None
    schema = override or load_schema()  # registry rows are checked against the newest schema
    if HAVE_JSONSCHEMA:
        for sch in ([override] if override else [load_json(pth) for pth in SCHEMA_PATHS.values()]):
            jsonschema.Draft202012Validator.check_schema(sch)
    else:
        print("note: jsonschema not installed; using the built-in minimal checker", file=sys.stderr)
    registry = load_registry(args.registry)
    rc = 0

    if args.check_registry:
        errs = registry_errors(args.registry, schema)
        print(f"registry {args.registry}: {len(registry)} sources, {'OK' if not errs else str(len(errs)) + ' error(s)'}")
        for e in errs:
            print("  " + e)
        rc |= 1 if errs else 0

    if args.selftest:
        rc |= selftest(args.selftest, override, registry)

    for f in args.files:
        try:
            doc = load_json(Path(f))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"FAIL {f}: cannot read JSON ({exc})")
            rc = 1
            continue
        errs = validate_doc(doc, override, registry)
        if errs:
            rc = 1
            print(f"FAIL {f}: {len(errs)} error(s)")
            for e in errs:
                print("  " + e)
        else:
            nt = len(doc.get("texts", []))
            nl = sum(len(t.get("lines", [])) for t in doc.get("texts", []))
            nm = sum(1 for t in doc.get("texts", []) for tr in t.get("translations", []) if tr.get("kind") == "machine")
            print(f"PASS {f}  ({nt} text, {nl} lines, {nm} machine translation(s))")
    if not (args.files or args.check_registry or args.selftest):
        ap.print_help()
    return rc


if __name__ == "__main__":
    sys.exit(main())
