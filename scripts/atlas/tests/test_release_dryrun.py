#!/usr/bin/env python3
"""release_atlas.py must make 0 S3 puts and 0 invalidations on a v*-dryrun tag,
even when called without --dry-run. Uses a stand-in `aws` that records writes.
Run: python3 scripts/atlas/tests/test_release_dryrun.py"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "release_atlas.py"
SITE = "https://unreadatlas.com"

SHIM = r'''#!/usr/bin/env python3
import sys, os
S = os.environ["SHIM"]; a = sys.argv[1:]
with open(S + "/calls.log", "a") as f:
    f.write(" ".join(a[:2]) + "\n")
if a[:2] == ["s3api", "list-objects-v2"]:
    pre = a[a.index("--prefix") + 1]
    rows = [r for r in json.loads(open(S + "/live.json").read()) if r["Key"].startswith(pre)] if (json := __import__("json")) else []
    print(json.dumps(rows))
elif a[:2] == ["s3api", "get-object"]:
    open(a[-1], "w").write(open(S + "/live-sitemap.xml").read())
elif a[:2] in (["s3", "cp"], ["s3api", "put-object"]):
    import hashlib
    j = __import__("json")
    src, dst = a[2], a[3]; k = dst.split("/", 3)[3]; d = open(src, "rb").read()
    rows = j.loads(open(S + "/live.json").read())
    rows = [r for r in rows if r["Key"] != k] + [{"Key": k, "ETag": '"%s"' % hashlib.md5(d).hexdigest(), "Size": len(d)}]
    open(S + "/live.json", "w").write(j.dumps(rows))
    if k == "sitemap-atlas.xml":
        open(S + "/live-sitemap.xml", "wb").write(d)
    open(S + "/writes.log", "a").write("PUT " + k + "\n")
elif a[:2] == ["cloudfront", "create-invalidation"]:
    open(S + "/writes.log", "a").write("INVAL\n"); print("ITEST")
elif a[:2] == ["cloudfront", "get-invalidation"]:
    print("Completed")
else:
    sys.exit(2)
'''


def md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def setup(root: Path):
    shim = root / "shim"; shim.mkdir()
    (shim / "aws").write_text(SHIM); (shim / "aws").chmod(0o755)
    build = root / "build"; build.mkdir()
    (build / "index.html").write_text("<html>built root</html>")
    (build / "enki").mkdir()
    (build / "enki" / "index.html").write_text("<html>built enki, changed</html>")
    sm = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"  <url><loc>{SITE}/atlas/{p}</loc><lastmod>2026-12-09</lastmod></url>\n"
                    for p in ["", "enki/"] + [f"p{i}/" for i in range(60)])
          + "</urlset>\n")
    (root / "built-sitemap.xml").write_text(sm)
    live_sm = sm.replace("2026-12-09", "2026-12-04")
    (shim / "live-sitemap.xml").write_text(live_sm)
    old_enki = b"<html>live enki</html>"
    rows = [
        {"Key": "atlas/index.html", "ETag": f'"{md5((build / "index.html").read_bytes())}"',
         "Size": (build / "index.html").stat().st_size},
        {"Key": "atlas/enki/index.html", "ETag": f'"{md5(old_enki)}"', "Size": len(old_enki)},
        {"Key": "sitemap-atlas.xml", "ETag": f'"{md5(live_sm.encode())}"', "Size": len(live_sm)},
    ]
    (shim / "live.json").write_text(json.dumps(rows))
    for f in ("live.json", "live-sitemap.xml"):
        (shim / ("pristine-" + f)).write_bytes((shim / f).read_bytes())
    return shim, build


def run(root: Path, shim: Path, build: Path, ref_name: str, extra: list[str]):
    env = dict(os.environ, PATH=f"{shim}:{os.environ['PATH']}", SHIM=str(shim),
               GITHUB_REF_NAME=ref_name, GITHUB_REF=f"refs/tags/{ref_name}")
    for f in ("writes.log", "calls.log"):
        (shim / f).unlink(missing_ok=True)
    for f in ("live.json", "live-sitemap.xml"):
        (shim / f).write_bytes((shim / ("pristine-" + f)).read_bytes())
    p = subprocess.run([sys.executable, str(SCRIPT), "--build", str(build),
                        "--sitemap", str(root / "built-sitemap.xml"), "--bucket", "test-bucket",
                        "--summary", str(root / "summary.md"), *extra],
                       env=env, capture_output=True, text=True)
    writes = (shim / "writes.log").read_text().splitlines() if (shim / "writes.log").exists() else []
    puts = sum(w.startswith("PUT") for w in writes)
    invals = sum(w.startswith("INVAL") for w in writes)
    return p, puts, invals


def main() -> int:
    fails = 0
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        shim, build = setup(root)
        cases = [
            # (label, ref name, extra args, expect puts>0)
            ("dryrun tag, no --dry-run", "v0.1.0-dryrun", [], False),
            ("dryrun tag, --dry-run", "v0.1.0-dryrun", ["--dry-run"], False),
            ("release tag, no --dry-run (control)", "v0.1.0", [], True),
        ]
        for label, ref, extra, expect_writes in cases:
            p, puts, invals = run(root, shim, build, ref, extra)
            ok = (p.returncode == 0) and ((puts > 0 and invals > 0) if expect_writes else (puts == 0 and invals == 0))
            fails += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {label}: exit={p.returncode} puts={puts} invalidations={invals}")
            if not ok:
                print(p.stdout[-800:], p.stderr[-800:])
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
