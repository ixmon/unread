#!/usr/bin/env python3
"""crawl.py START_PATH  — BFS over unreadatlas.com pages under START_PATH; every internal href/src/srcset is fetched once."""
import re, sys, html, urllib.request, urllib.parse, concurrent.futures as cf
BASE = "https://unreadatlas.com"; start = sys.argv[1]
def norm(u, page):
    u = html.unescape(u)
    if u.startswith(("#", "mailto:", "data:", "javascript:")) or "${" in u: return None
    a = urllib.parse.urljoin(BASE + page, u).split("#")[0]
    if not a.startswith(BASE + "/"): return None
    return urllib.parse.quote(a[len(BASE):], safe="/?=&%+:~")
def get(p, body):
    try:
        r = urllib.request.urlopen(urllib.request.Request(BASE + p, method="GET" if body else "HEAD",
                                   headers={"User-Agent": "Mozilla/5.0 atlas-crawl"}), timeout=30)
        return p, r.status, (r.read().decode("utf-8", "replace") if body else "")
    except urllib.error.HTTPError as e: return p, e.code, ""
    except Exception as e: return p, str(e), ""
seen, status, queue = set(), {}, [start]
seen.add(start)
while queue:
    with cf.ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda p: get(p, p.startswith(start) and not re.search(r"\.(jpg|webp|png|css|js|json|svg|ico|woff2)$", p)), queue))
    queue = []
    for p, st, body in res:
        status[p] = st
        if not body: continue
        t = re.sub(r"<script>.*?</script>", "", body, flags=re.S)
        refs = re.findall(r'\s(?:href|src)="([^"]+)"', t)
        for ss in re.findall(r'\ssrcset="([^"]+)"', t):
            refs += [x.strip().split()[0] for x in ss.split(",") if x.strip()]
        for u in refs:
            n = norm(u, p)
            if n and n not in seen:
                seen.add(n); queue.append(n)
bad = {p: s for p, s in status.items() if s != 200}
inside = sum(1 for p in status if p.startswith(start))
print(f"fetched {len(status)} URLs ({inside} under {start}) · non-200: {len(bad)}")
for p, s in sorted(bad.items()): print("  ", s, p)
if "--dump" in sys.argv: open("crawl-seen.txt","w").write("\n".join(sorted(status)))
