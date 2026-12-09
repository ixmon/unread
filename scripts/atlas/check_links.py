#!/usr/bin/env python3
"""check_links.py OUT ROOT [--live]  — every href/src/srcset under ROOT must exist in OUT; ids in #fragments must exist.
Other site-absolute paths are listed (and fetched from unreadatlas.com with --live)."""
import re, sys, html, subprocess, concurrent.futures as cf
from pathlib import Path
from urllib.parse import quote
out, R = Path(sys.argv[1]), sys.argv[2]
missing, badfrag, other = [], [], set()
ids = {}
def file_for(path):
    rel = path[len(R):]
    p = out / rel
    if rel == "" or rel.endswith("/"):
        p = p / "index.html"
    return p
def page_ids(p):
    if p not in ids:
        ids[p] = set(re.findall(r'\sid="([^"]+)"', p.read_text(encoding="utf-8"))) if p.exists() else set()
    return ids[p]
n = 0
for f in out.rglob("*.html"):
    t = f.read_text(encoding="utf-8")
    t = re.sub(r"<script>.*?</script>", "", t, flags=re.S)
    refs = re.findall(r'\s(?:href|src)="([^"]+)"', t)
    for ss in re.findall(r'\ssrcset="([^"]+)"', t):
        refs += [x.strip().split()[0] for x in ss.split(",") if x.strip()]
    for u in refs:
        u = html.unescape(u); n += 1
        if u.startswith("https://unreadatlas.com/"):
            u2 = u[len("https://unreadatlas.com"):]
            if not u2.startswith(R):
                other.add(u2.split("#")[0]); continue
            u = u2
        if not u.startswith("/") or u.startswith("//"):
            continue
        path, _, frag = u.partition("#")
        path = path.split("?")[0] if path.startswith(R) else path
        if path.startswith(R):
            p = file_for(path)
            if not p.exists():
                missing.append(f"{f.relative_to(out)} -> {u}")
            elif frag and frag not in page_ids(p) and not frag.startswith(("type-", ":~:")):
                badfrag.append(f"{f.relative_to(out)} -> {u}")
        else:
            other.add(path if "?" not in u else u.split("#")[0])
print(f"refs {n} · missing {len(missing)} · bad fragments {len(badfrag)} · other site paths {len(other)}")
for x in missing[:40] + badfrag[:40]:
    print("  ", x)
if "--live" in sys.argv:
    def chk(p):
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-m", "20", "-w", "%{http_code}",
                            "https://unreadatlas.com" + quote(p, safe="/?=&%+:")], capture_output=True, text=True)
        return p, r.stdout
    with cf.ThreadPoolExecutor(12) as ex:
        bad = [x for x in ex.map(chk, sorted(other)) if x[1] != "200"]
    print("other site paths non-200:", bad)
sys.exit(1 if missing or badfrag else 0)  # CI: any missing link or bad fragment fails the build
