#!/usr/bin/env python3
"""Release the built Atlas to the live S3 prefixes: changed or new files only.

    release_atlas.py --build DIR --sitemap built-sitemap.xml [--dry-run]

What it does
  1. Lists the live objects under atlas/ and sitemap-atlas.xml (needs s3:ListBucket).
  2. Compares every built file with its live object (MD5 against the ETag; for
     a multipart ETag, size plus a recomputed 8 MiB-part ETag).
  3. Merges the sitemap: every URL keeps its live <lastmod> unless its page
     is new or changed in this release, which gets today's date. URLs that are
     live but not in the build are kept. The merged sitemap is uploaded only
     if it differs from the live one, so an unchanged site re-uploads nothing.
  4. Uploads changed and new files with the same Content-Type and
     Cache-Control the manual uploads use (s3:PutObject). Nothing is deleted.
  5. Invalidates the changed paths in batches of explicit paths (no wildcards):
     /dir/ and /dir/index.html for pages, the exact path for everything else.
  6. Writes a Markdown summary ($GITHUB_STEP_SUMMARY, or --summary).

--dry-run does steps 1 to 3, prints the plan, and writes nothing to AWS.
Only keys under atlas/ and sitemap-atlas.xml can ever be written; preview/
is refused. Needs the aws CLI (preinstalled on GitHub's ubuntu runners).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

SITE = "https://unreadatlas.com"
LIVE_PREFIX = "atlas/"
SITEMAP_KEY = "sitemap-atlas.xml"
SITEMAP_PATH = "/" + SITEMAP_KEY
HTML_CT = "text/html; charset=utf-8"
FIVE_MIN = "public, max-age=300"
ONE_DAY = "public, max-age=86400"
# extension -> (Content-Type, Cache-Control), copied from the live objects
HEADERS = {
    ".html": (HTML_CT, FIVE_MIN),
    ".css": ("text/css", FIVE_MIN),
    ".js": ("application/javascript", FIVE_MIN),
    ".json": ("application/json", FIVE_MIN),
    ".xml": ("application/xml", FIVE_MIN),
    ".jpg": ("image/jpeg", ONE_DAY),
    ".webp": ("image/webp", ONE_DAY),
}
PART = 8 * 1024 * 1024
BATCH = 500             # explicit paths per invalidation request
MAX_PATHS = 3000        # CloudFront's cap on paths in progress
URL_RE = re.compile(r"<url><loc>([^<]+)</loc><lastmod>([^<]+)</lastmod></url>")


def die(msg: str) -> None:
    print(f"release_atlas: {msg}", file=sys.stderr)
    sys.exit(1)


DRYRUN_SUFFIX = "-dryrun"
# aws calls that write: S3 puts and CloudFront invalidation creation
WRITE_CALLS = {("s3", "cp"), ("s3api", "put-object"), ("s3", "sync"), ("s3", "mv"),
               ("cloudfront", "create-invalidation")}


def dryrun_ref() -> str | None:
    """The tag name if this run is on a v*-dryrun tag (GITHUB_REF_NAME, or GITHUB_REF)."""
    name = os.environ.get("GITHUB_REF_NAME", "")
    ref = os.environ.get("GITHUB_REF", "")
    if ref.startswith("refs/tags/") and not name:
        name = ref[len("refs/tags/"):]
    return name if name.endswith(DRYRUN_SUFFIX) else None


def aws(args: list[str], **kw) -> str:
    if tuple(args[:2]) in WRITE_CALLS and dryrun_ref():
        die(f"refusing 'aws {' '.join(args[:2])}': {dryrun_ref()} is a dry-run tag")
    p = subprocess.run(["aws", *args], capture_output=True, text=True, **kw)
    if p.returncode:
        die(f"aws {' '.join(args[:2])} failed: {p.stderr.strip()[:500]}")
    return p.stdout


def allowed_key(key: str) -> bool:
    return (key.startswith(LIVE_PREFIX) or key == SITEMAP_KEY) and not key.startswith("preview/") and ".." not in key


def headers_for(key: str) -> tuple[str, str]:
    ext = os.path.splitext(key)[1].lower()
    if ext not in HEADERS:
        die(f"no Content-Type/Cache-Control rule for {key!r}")
    return HEADERS[ext]


def md5_file(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def multipart_etag(p: Path, parts: int) -> str:
    digs = []
    with p.open("rb") as f:
        while chunk := f.read(PART):
            digs.append(hashlib.md5(chunk).digest())
    return f"{hashlib.md5(b''.join(digs)).hexdigest()}-{len(digs)}" if len(digs) == parts else ""


def same(local: Path, live: dict) -> bool:
    etag = live["ETag"].strip('"')
    if "-" not in etag:
        return local.stat().st_size == live["Size"] and md5_file(local) == etag
    if local.stat().st_size != live["Size"]:
        return False
    # multipart upload: match if we can recompute it, else trust the equal size
    return multipart_etag(local, int(etag.rsplit("-", 1)[1])) in ("", etag)


def list_live(bucket: str, prefix: str) -> dict[str, dict]:
    out = aws(["s3api", "list-objects-v2", "--bucket", bucket, "--prefix", prefix, "--output", "json",
               "--query", "Contents[].{Key:Key,ETag:ETag,Size:Size}"])
    rows = json.loads(out) or []
    return {r["Key"]: r for r in rows}


def page_key(loc: str) -> str:
    path = loc[len(SITE):]
    return LIVE_PREFIX + path[len("/atlas/"):] + "index.html" if path.endswith("/") else path.lstrip("/")


def merge_sitemap(bucket: str, built: Path, changed_keys: set[str], today: str, tmp: Path):
    """Return (merged text, stats). Live lastmods win unless the page changed."""
    live_p = tmp / "live-sitemap.xml"
    live_rows: list[tuple[str, str]] = []
    live_text = ""
    if SITEMAP_KEY in list_live(bucket, SITEMAP_KEY):
        aws(["s3api", "get-object", "--bucket", bucket, "--key", SITEMAP_KEY, str(live_p)])
        live_text = live_p.read_text(encoding="utf-8")
        live_rows = URL_RE.findall(live_text)
    built_urls = [u for u, _ in URL_RE.findall(built.read_text(encoding="utf-8"))]
    built_set = set(built_urls)
    if len(built_urls) < 50:
        die(f"built sitemap has only {len(built_urls)} URLs; refusing")
    live_map = dict(live_rows)
    bumped = kept_missing = 0
    rows: list[tuple[str, str]] = []
    for loc, mod in live_rows:  # live order
        if loc not in built_set:
            kept_missing += 1
        elif page_key(loc) in changed_keys:
            mod, bumped = today, bumped + 1
        rows.append((loc, mod))
    added = [u for u in built_urls if u not in live_map]
    rows += [(u, today) for u in added]
    text = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{u}</loc><lastmod>{m}</lastmod></url>\n" for u, m in rows) + "</urlset>\n")
    stats = {"urls": len(rows), "lastmod_bumped": bumped, "added": len(added), "live_only_kept": kept_missing}
    return text, live_text, stats


def inval_paths(keys: list[str]) -> list[str]:
    paths: list[str] = []
    for k in keys:
        if k == SITEMAP_KEY:
            paths.append(SITEMAP_PATH)
        elif k.endswith("/index.html"):
            paths += ["/" + k[: -len("index.html")], "/" + k]
        else:
            paths.append("/" + k)
    return sorted(set(paths))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", required=True, help="build output dir (the contents of /atlas/)")
    ap.add_argument("--sitemap", required=True, help="sitemap written by build_atlas.py --sitemap")
    ap.add_argument("--bucket", default=os.environ.get("BUCKET", "unread-atlas-site-474665692465"))
    ap.add_argument("--distribution", default=os.environ.get("DIST_ID", "E1KPD0GVW3J49N"))
    ap.add_argument("--date", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                    help="lastmod for new or changed pages (default: today, UTC)")
    ap.add_argument("--dry-run", action="store_true", help="plan only; upload and invalidate nothing")
    ap.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"), help="Markdown summary file")
    ap.add_argument("--plan-json", help="write the plan here")
    a = ap.parse_args()
    tag = dryrun_ref()
    if tag and not a.dry_run:
        print(f"{tag} is a dry-run tag: forcing --dry-run (no uploads, no invalidations)")
        a.dry_run = True
    build, built_sitemap = Path(a.build), Path(a.sitemap)
    if not (build / "index.html").is_file() or not built_sitemap.is_file():
        die("build dir has no index.html, or the sitemap is missing")

    local = {LIVE_PREFIX + p.relative_to(build).as_posix(): p for p in sorted(build.rglob("*")) if p.is_file()}
    for k in local:
        if not allowed_key(k):
            die(f"refusing key {k!r}")
        headers_for(k)
    live = list_live(a.bucket, LIVE_PREFIX)
    if len(local) < 0.9 * len(live):
        die(f"build has {len(local)} files but live has {len(live)}; refusing (partial build?)")

    new, changed, unchanged = [], [], 0
    with cf.ThreadPoolExecutor(8) as ex:
        cmp = list(ex.map(lambda k: (k, k in live and same(local[k], live[k])), sorted(local)))
    for k, eq in cmp:
        if eq:
            unchanged += 1
        elif k in live:
            changed.append(k)
        else:
            new.append(k)
    live_only = sorted(set(live) - set(local))

    with tempfile.TemporaryDirectory() as td:
        sm_text, sm_live_text, sm_stats = merge_sitemap(a.bucket, built_sitemap, set(new) | set(changed), a.date, Path(td))
    sitemap_changed = sm_text != sm_live_text
    to_upload = sorted(new + changed)
    if sitemap_changed:
        to_upload.append(SITEMAP_KEY)
    paths = inval_paths(to_upload)
    if len(paths) > MAX_PATHS:
        die(f"{len(paths)} invalidation paths exceeds CloudFront's {MAX_PATHS} in-progress limit; "
            "split the release or ask for a manual invalidation")
    batches = [paths[i:i + BATCH] for i in range(0, len(paths), BATCH)]

    def kind(k: str) -> str:
        return ("sitemap" if k == SITEMAP_KEY else "media" if k.startswith("atlas/media/")
                else "pages" if k.endswith(".html") else "assets")
    counts: dict[str, int] = {}
    for k in to_upload:
        counts[kind(k)] = counts.get(kind(k), 0) + 1

    mode = "DRY RUN (nothing uploaded)" if a.dry_run else "RELEASE"
    print(f"{mode}: {len(new)} new, {len(changed)} changed, {unchanged} unchanged, "
          f"sitemap {'changed' if sitemap_changed else 'unchanged'}, {len(live_only)} live-only left alone")
    print(f"planned uploads: {len(to_upload)} " + str(counts))
    for k in to_upload[:60]:
        print(f"  {'new    ' if k in new else 'changed'} {k}")
    if len(to_upload) > 60:
        print(f"  ... and {len(to_upload) - 60} more")
    print(f"invalidation: {len(paths)} paths in {len(batches)} request(s), no wildcards")
    print(f"sitemap: {sm_stats}")

    inval_ids: list[str] = []
    if not a.dry_run and to_upload:
        def up(k: str) -> None:
            ct, cc = headers_for(k)
            src = Path(td_sitemap) if k == SITEMAP_KEY else local[k]
            aws(["s3", "cp", str(src), f"s3://{a.bucket}/{k}", "--content-type", ct,
                 "--cache-control", cc, "--only-show-errors"])
        with tempfile.TemporaryDirectory() as td2:
            td_sitemap = str(Path(td2) / "sitemap-atlas.xml")
            Path(td_sitemap).write_text(sm_text, encoding="utf-8")
            # media and assets first, then pages, then the sitemap
            order = sorted(to_upload, key=lambda k: {"media": 0, "assets": 1, "pages": 2, "sitemap": 3}[kind(k)])
            with cf.ThreadPoolExecutor(8) as ex:
                list(ex.map(up, order))
        after = list_live(a.bucket, LIVE_PREFIX)
        bad = [k for k in to_upload if k != SITEMAP_KEY and not same(local[k], after.get(k, {"ETag": '"x"', "Size": -1}))]
        if bad:
            die(f"post-upload check failed for {len(bad)} files, e.g. {bad[:3]}")
        print(f"uploaded {len(to_upload)} files; verified against the bucket listing")
        for b in batches:
            batch = {"Paths": {"Quantity": len(b), "Items": b}, "CallerReference": f"atlas-{uuid.uuid4()}"}
            with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
                json.dump(batch, f); f.flush()
                inval_ids.append(aws(["cloudfront", "create-invalidation", "--distribution-id", a.distribution,
                                      "--invalidation-batch", f"file://{f.name}",
                                      "--query", "Invalidation.Id", "--output", "text"]).strip())
        print("invalidation ids: " + ", ".join(inval_ids))
        deadline = time.time() + 600
        status = {}
        while time.time() < deadline:
            status = {i: aws(["cloudfront", "get-invalidation", "--distribution-id", a.distribution, "--id", i,
                              "--query", "Invalidation.Status", "--output", "text"]).strip() for i in inval_ids}
            if all(s == "Completed" for s in status.values()):
                break
            time.sleep(20)
        print("invalidation status: " + ", ".join(f"{i}={s}" for i, s in status.items()))

    plan = {"dry_run": a.dry_run, "new": new, "changed": changed, "unchanged": unchanged, "sitemap_changed": sitemap_changed,
            "sitemap": sm_stats, "live_only": live_only, "invalidation_paths": paths, "invalidation_ids": inval_ids}
    if a.plan_json:
        Path(a.plan_json).write_text(json.dumps(plan, indent=1), encoding="utf-8")
    if a.summary:
        L = [f"## Atlas release: {mode}", "",
             f"- Built files: {len(local)} (live objects under `atlas/`: {len(live)})",
             f"- New: **{len(new)}** · Changed: **{len(changed)}** · Unchanged: {unchanged}",
             f"- Upload list: {len(to_upload)} " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items())),
             f"- Sitemap: {'changed' if sitemap_changed else 'unchanged'} (live dates kept; "
             f"{sm_stats['lastmod_bumped']} bumped, {sm_stats['added']} added, {sm_stats['live_only_kept']} live-only kept)",
             f"- Live-only objects left untouched: {len(live_only)}",
             f"- Invalidation: {len(paths)} paths in {len(batches)} request(s)"
             + (f" · id(s): {', '.join(f'`{i}`' for i in inval_ids)}" if inval_ids else " (not sent)"),
             "- Deleted: 0 (this job has no delete step)", ""]
        if to_upload:
            L += ["<details><summary>Files</summary>", ""]
            L += [f"- {'new' if k in new else 'changed'} `{k}`" for k in to_upload[:300]]
            if len(to_upload) > 300:
                L.append(f"- ... and {len(to_upload) - 300} more")
            L += ["", "</details>", ""]
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
