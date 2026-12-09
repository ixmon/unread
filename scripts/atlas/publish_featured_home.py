#!/usr/bin/env python3
"""Rebuild only the Atlas home page from a clean source and publish it.

Featured picks are date-seeded in build_atlas.py (--featured-date, default today
in America/New_York). This script assembles a clean content/config tree from git HEAD (which
matches the live /atlas/ site; uncommitted drafts never leak in), rebuilds
only index.html, and uploads that one file (never --delete). After a
successful --promote-live it writes the promoted picks into atlas.json
("featured" -> "slugs"), so a plain full build reproduces the live root.

Must run on Spark, in ~/cursor/new-cuneiform-translations, with the
unread-atlas AWS profile.

Commands for a daily routine (preview only):

    python3 scripts/atlas/publish_featured_home.py --preview
    python3 scripts/atlas/publish_featured_home.py --preview --featured-date YYYY-MM-DD

Promote to live (do not run from the routine; needs an explicit go-ahead):

    python3 scripts/atlas/publish_featured_home.py --promote-live
    python3 scripts/atlas/publish_featured_home.py --promote-live --featured-date YYYY-MM-DD

--dry-run builds and prints the picks and destination, but does not upload
or invalidate.
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ET = ZoneInfo("America/New_York")
BUCKET = "unread-atlas-site-474665692465"
DIST_ID = "E1KPD0GVW3J49N"
AWS_PROFILE = "unread-atlas"
AWS_REGION = "us-east-2"
CACHE_CONTROL = "public, max-age=300"
CONTENT_TYPE = "text/html; charset=utf-8"
PREVIEW_KEY = "preview/atlas/index.html"
LIVE_KEY = "atlas/index.html"
PREVIEW_URL = "https://unreadatlas.com/preview/atlas/"
LIVE_URL = "https://unreadatlas.com/atlas/"
PREVIEW_INVALIDATION = ["/preview/atlas/", "/preview/atlas/index.html"]
LIVE_INVALIDATION = ["/atlas/", "/atlas/index.html"]

# Working-tree articles that are live but not yet committed; used instead of
# HEAD. Empty while HEAD matches live. Never list unpublished drafts here.
LIVE_SOURCE_OVERLAYS: tuple[str, ...] = ()
NEVER_OVERLAY: set[str] = set()


def today_et() -> datetime.date:
    return datetime.datetime.now(ET).date()


def fail(msg: str, code: int = 1) -> None:
    print(f"publish_featured_home: ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def git_show(rel: str) -> bytes:
    return subprocess.check_output(["git", "show", f"HEAD:{rel}"], cwd=REPO)


def git_ls(rel: str) -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", rel], cwd=REPO, text=True
    )
    return [ln for ln in out.splitlines() if ln]


def assemble_clean(dest: Path) -> tuple[Path, Path]:
    """Write clean atlas.json + content/ into dest. Returns (config, content)."""
    config = dest / "atlas.json"
    content = dest / "content"
    config.write_bytes(git_show("scripts/atlas/atlas.json"))
    for rel in git_ls("scripts/atlas/content"):
        assert rel.startswith("scripts/atlas/content/")
        target = content / rel[len("scripts/atlas/content/"):]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git_show(rel))
    arts = content / "articles"
    for name in LIVE_SOURCE_OVERLAYS:
        if name in NEVER_OVERLAY:
            fail(f"overlay {name} is on the never-overlay list")
        src = HERE / "content" / "articles" / name
        if not src.is_file():
            fail(f"live overlay missing in the working tree: {src}")
        shutil.copy2(src, arts / name)
        print(f"overlay {name} (already live, not in HEAD)")
    blocked = [p.name for p in (HERE / "content" / "articles").glob("*.html") if p.name in NEVER_OVERLAY]
    if blocked:
        print("skipped unpublished: " + ", ".join(sorted(blocked)))
    slugs = {a["slug"] for a in json.loads(config.read_text(encoding="utf-8"))["articles"]}
    missing = sorted(s for s in slugs if not (arts / f"{s}.html").is_file())
    if missing:
        fail("clean atlas.json lists articles with no committed body: " + ", ".join(missing))
    return config, content


def record_live_picks(picks: list[str], dry: bool) -> None:
    """Pin the promoted picks in the working-tree atlas.json (commit it afterwards)."""
    cfg_path = HERE / "atlas.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    feat = cfg.setdefault("featured", {})
    feat["slugs"] = list(picks)
    feat.pop("blurbs", None)
    if dry:
        print(f"DRY: would pin featured.slugs = {picks} in {cfg_path}")
        return
    cfg_path.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"pinned featured.slugs = {picks} in {cfg_path} (commit it)")


def build_index(out: Path, config: Path, content: Path, featured_date: datetime.date,
                noindex: bool) -> tuple[list[str], Path]:
    out.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(HERE / "build_atlas.py"),
        "--root", "/atlas/",
        "--out", str(out),
        "--content", str(content),
        "--config", str(config),
        "--featured-date", featured_date.isoformat(),
        "--only-root",
    ]
    if noindex:
        cmd.append("--noindex")
    proc = subprocess.run(cmd, cwd=REPO, check=True, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    picks = []
    for line in proc.stdout.splitlines():
        if line.startswith("featured "):
            _, rest = line.split(" ", 1)
            _, slugs = rest.split(": ", 1)
            picks = [s.strip() for s in slugs.split(",") if s.strip()]
    index = out / "index.html"
    if not index.is_file():
        fail("build wrote no index.html")
    if not picks:
        fail("build did not print featured picks")
    return picks, index


def aws_env() -> dict:
    import os
    env = os.environ.copy()
    env["AWS_PROFILE"] = env.get("AWS_PROFILE") or AWS_PROFILE
    env["AWS_REGION"] = env.get("AWS_REGION") or AWS_REGION
    env["AWS_DEFAULT_REGION"] = env.get("AWS_DEFAULT_REGION") or env["AWS_REGION"]
    return env


def aws(args: list[str], **kw) -> subprocess.CompletedProcess:
    return run(["aws"] + args, env=aws_env(), **kw)


def upload(local: Path, key: str, dry: bool) -> None:
    dest = f"s3://{BUCKET}/{key}"
    cmd = [
        "s3", "cp", str(local), dest,
        "--content-type", CONTENT_TYPE,
        "--cache-control", CACHE_CONTROL,
        "--only-show-errors",
    ]
    print(f"upload {local} -> {dest}")
    if dry:
        print("DRY: aws " + " ".join(cmd))
        return
    aws(cmd)


def invalidate(paths: list[str], dry: bool) -> str | None:
    print("invalidate " + " ".join(paths))
    if dry:
        print("DRY: cloudfront create-invalidation " + " ".join(paths))
        return None
    proc = aws(
        [
            "cloudfront", "create-invalidation",
            "--distribution-id", DIST_ID,
            "--paths", *paths,
            "--query", "Invalidation.[Id,Status]",
            "--output", "text",
        ],
        capture_output=True, text=True,
    )
    print(proc.stdout.strip())
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    return proc.stdout.split()[0] if proc.stdout.strip() else None


def copy_into_repo(live_index: Path, featured_date: datetime.date, promote: bool) -> None:
    work = REPO / "work" / "featured-home" / featured_date.isoformat()
    work.mkdir(parents=True, exist_ok=True)
    dest_work = work / "index.html"
    shutil.copy2(live_index, dest_work)
    print(f"wrote {dest_work}")
    if promote:
        # web/atlas/ mirrors live; only a promotion changes the live root
        dest_web = REPO / "web" / "atlas" / "index.html"
        shutil.copy2(live_index, dest_web)
        print(f"wrote {dest_web}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help="upload index.html to the preview prefix only")
    mode.add_argument("--promote-live", action="store_true", help="upload index.html to live /atlas/ (do not run from the daily routine)")
    ap.add_argument("--featured-date", default=today_et().isoformat(),
                    help="YYYY-MM-DD in America/New_York (default: today)")
    ap.add_argument("--dry-run", action="store_true", help="build and report, but do not upload or invalidate")
    args = ap.parse_args()
    try:
        featured_date = datetime.date.fromisoformat(args.featured_date)
    except ValueError:
        fail(f"bad --featured-date {args.featured_date!r}")

    if not (HERE / "build_atlas.py").is_file():
        fail("run this from the new-cuneiform-translations repo on Spark")

    staging = Path(tempfile.mkdtemp(prefix="atlas-featured-clean-"))
    built = Path(tempfile.mkdtemp(prefix="atlas-featured-build-"))
    try:
        config, content = assemble_clean(staging)
        live_out = built / "live"
        preview_out = built / "preview"
        live_picks, live_index = build_index(live_out, config, content, featured_date, noindex=False)
        preview_picks, preview_index = build_index(preview_out, config, content, featured_date, noindex=True)
        if live_picks != preview_picks:
            fail(f"preview/live picks differ: {preview_picks} vs {live_picks}")
        copy_into_repo(live_index, featured_date, promote=args.promote_live and not args.dry_run)
        work_preview = REPO / "work" / "featured-home" / featured_date.isoformat() / "preview-index.html"
        shutil.copy2(preview_index, work_preview)
        print(f"wrote {work_preview}")

        print("picks " + featured_date.isoformat() + ": " + ", ".join(live_picks))
        for slug in live_picks:
            print(f"  https://unreadatlas.com/atlas/{slug}/")

        if args.preview:
            upload(preview_index, PREVIEW_KEY, args.dry_run)
            invalidate(PREVIEW_INVALIDATION, args.dry_run)
            print(f"preview URL: {PREVIEW_URL}")
        else:
            upload(live_index, LIVE_KEY, args.dry_run)
            invalidate(LIVE_INVALIDATION, args.dry_run)
            record_live_picks(live_picks, args.dry_run)
            print(f"live URL: {LIVE_URL}")
        if args.dry_run:
            print("dry-run: nothing uploaded")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(built, ignore_errors=True)


if __name__ == "__main__":
    main()
