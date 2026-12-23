#!/usr/bin/env python3
"""Build the Atlas Encyclopedia (static pages) from atlas.json and content/.

  build_atlas.py --root /preview/atlas/ --out OUT --noindex     (preview)
  build_atlas.py --root /atlas/ --out OUT --sitemap SITEMAP.xml (live)

Writes:
  <root>index.html                      Featured (date-seeded) + Traditions, Eras, Types, Collections
  <root><slug>/index.html               one page per article (canonical <root><slug>/)
  <root><type...>/  <root><tradition>/[<type...>/]  <root><era>/[<type...>/]
                                        listing pages (cards for subcategories, 20 articles per page,
                                        page-N/ for the rest); only combinations that have articles
  <root>sources/  <root>traditions/  <root>collections/  <root>collections/<id>/ (local collections)
  spedia.css, media-viewer.*, media.json; media/ is copied when content/assets/media exists,
  otherwise it must already be in OUT.
Every relative link in the content is rewritten to an absolute <root> URL; an unknown one stops the build.
"""
from __future__ import annotations

import argparse
import datetime
from zoneinfo import ZoneInfo
import hashlib
import html as htmllib
import json
import re
import shutil
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = "https://unreadatlas.com"
PAGE_SIZE = 20
OG_W, OG_H = 1200, 630
FEATURED_COUNT = 3
FEATURED_LOOKBACK_DAYS = 7
FEATURED_TZ = ZoneInfo("America/New_York")
FEATURED_EPOCH = datetime.date(2026, 1, 1)
FEATURED_SALT = "unread-atlas-featured-v1"
RESERVED = {"collections", "sources", "traditions", "media", "index.html", "spedia.css", "media.json",
            "media-viewer.css", "media-viewer.js"}
ASSET_FILES = ["spedia.css", "media.json", "media-viewer.css", "media-viewer.js", "traditions.css", "traditions.js"]
LEGACY_TOP = {"deities": "gods-and-demons", "compositions": "works"}

NAV_TOGGLE_JS = """<script src="/js/site-nav.js" defer></script>
<script>
(function () {
  var btn = document.querySelector(".static-header .nav-toggle");
  var nav = document.getElementById("header-nav") || document.querySelector(".static-header nav[data-ua-nav]");
  if (!btn || !nav || btn.getAttribute("data-ua-bound") === "1") return;
  function ready() {
    if (btn.getAttribute("data-ua-bound") === "1") return;
    btn.setAttribute("data-ua-bound", "1");
    var set = function (open) {
      btn.setAttribute("aria-expanded", String(open));
      nav.classList.toggle("open", open);
    };
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      set(btn.getAttribute("aria-expanded") !== "true");
    });
    nav.addEventListener("click", function (e) {
      if (e.target.closest(".nav-link")) set(false);
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && btn.getAttribute("aria-expanded") === "true") set(false);
    });
    document.addEventListener("click", function (e) {
      if (btn.getAttribute("aria-expanded") === "true" && !nav.contains(e.target) && e.target !== btn) set(false);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { setTimeout(ready, 0); });
  else setTimeout(ready, 0);
})();
</script>
"""

SEARCH_JS = r"""
const SPEDIA_IDX=@@IDX@@;
const fold=s=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/[šŠ]/g,"s").replace(/[ḫḪ]/g,"h").replace(/[ṣṢ]/g,"s").replace(/[ṭṬ]/g,"t").toLowerCase();
const qEl=document.getElementById("spedia-q"),res=document.getElementById("spedia-res"),corp=document.getElementById("spedia-corpus");
function render(q){
  const f=fold(q.trim());
  corp.href="/map.html"+(q.trim()?"?q="+encodeURIComponent(q.trim()):"");
  if(!f){res.classList.remove("open");res.innerHTML="";return [];}
  const hits=SPEDIA_IDX.filter(([t,k])=>fold(t).includes(f)||fold(k).includes(f));
  res.innerHTML=hits.length?hits.map(([t,k,h])=>h?`<li><a href="${h}">${t}</a><span class="t">${k}</span></li>`:`<li><span class="planned">${t}</span><span class="t">${k} · planned</span></li>`).join(""):`<li><span class="planned">No article yet.</span><a class="t" href="${corp.href}">Search tablets for “${q.trim()}” →</a></li>`;
  res.classList.add("open");return hits;
}
if(qEl) qEl.addEventListener("input",()=>render(qEl.value));
function spediaGo(e){e.preventDefault();const h=render(qEl.value);const w=h.find(x=>x[2]);if(h.length===1&&w)location.href=w[2];return false;}
"""

PREVIEW_NAV_JS = """<script>
document.addEventListener("DOMContentLoaded", function () { setTimeout(function () {
  var N = window.UA_SITE_NAV, root = @@ROOT@@, label = @@LABEL@@;
  if (!N) return;
  var items = N.ITEMS, it = null, i;
  for (i = 0; i < items.length; i++) if (items[i].keys.indexOf("atlas") >= 0 || items[i].keys.indexOf("sumeripedia") >= 0) it = items[i];
  if (!it) { it = {}; for (i = 0; i < items.length; i++) if (items[i].keys.indexOf("research") >= 0) break; items.splice(i + 1, 0, it); }
  it.href = root.replace(/^\\//, ""); it.label = label; it.keys = ["atlas"];
  document.querySelectorAll("nav[data-ua-nav]").forEach(N.fill);
}, 0); });
</script>
"""

EXTRA_CSS = """
/* atlas: listings, found-in line, root sections */
.found-in{font-size:.86rem;color:var(--muted, #9aa3ad);margin:.35rem 0 1.1rem;line-height:1.55}
.found-in .lbl{text-transform:uppercase;letter-spacing:.06em;font-size:.72rem;margin-right:.4rem;color:var(--muted, #9aa3ad)}
.found-in a{color:var(--accent-strong, #e0a34a)}
.topic-backlink{margin:.2rem 0 1.2rem;font-size:.92rem}
.topic-backlink a{color:var(--accent-strong, #e0a34a)}
.spedia-browse .atlas-section{margin-top:2.4rem}
.spedia-browse .atlas-section:first-child{margin-top:0}
"""


def fail(msg: str) -> None:
    print(f"build_atlas: ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


class Atlas:
    def __init__(self, cfg: dict, root: str, noindex: bool, content: Path):
        self.cfg, self.R, self.noindex, self.content = cfg, root, noindex, content
        self.brand = cfg["brand"]
        self.nav_label = cfg.get("nav_label") or self.brand
        self.trads = {t["id"]: t for t in cfg["traditions"]}
        self.eras = {e["id"]: e for e in cfg["eras"]}
        self.era_order = [e["id"] for e in cfg["eras"]]
        self.types: dict[str, dict] = {}
        self.top_types = cfg["types"]
        for t in self.top_types:
            self._index_type(t, [], None)
        self.arts = cfg["articles"]
        self.deity_links = self._load_deity_links(content)
        self.by_slug = {a["slug"]: a for a in self.arts}
        self.collections = cfg.get("collections", [])
        self.unknown: list[str] = []
        self.pages: list[str] = []          # canonical URLs written (for the sitemap)
        self.media_root = next((c for c in (self.content / "assets" / "media",
                                            HERE.parents[1] / "web" / "atlas" / "media")
                                if c.is_dir()), HERE.parents[1] / "web" / "atlas" / "media")
        self.default_og_url = self._default_og_url()
        self.validate()

    def _default_og_url(self) -> str:
        p = HERE.parents[1] / "web" / "og.jpg"
        if p.is_file():
            return f"{SITE}/og/default.jpg?v={short_hash(p.read_bytes())}"
        return f"{SITE}/og.jpg"

    def og_image_url(self, html: str) -> str:
        # Social card for an article: first figure, else the default card.
        mid = first_figure_media_id(html)
        if mid:
            src = pick_og_source(self.media_root / mid)
            if src:
                key = f"atlas/media/{mid}/{src.name}"
                return f"{SITE}/og/{key}?v={short_hash(src.read_bytes())}"
        return self.default_og_url

    # ---------------------------------------------------------------- data
    def _index_type(self, node, parent_path, parent):
        node["path"] = parent_path + [node["id"]]
        node["parent"] = parent
        node.setdefault("children", [])
        key = "/".join(node["path"])
        if key in self.types:
            fail(f"duplicate type {key}")
        self.types[key] = node
        for ch in node["children"]:
            if not ch.get("glyph"):
                ch["glyph"] = node.get("glyph", "")
            self._index_type(ch, node["path"], node)

    def validate(self):
        seen = set()
        for a in self.arts:
            s = a["slug"]
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", s):
                fail(f"bad slug {s!r}")
            if s in seen:
                fail(f"duplicate slug {s}")
            seen.add(s)
            if a.get("type") not in self.types:
                fail(f"{s}: unknown type {a.get('type')!r}")
            a["tpath"] = a["type"].split("/")
            if a.get("kind") == "topic":
                for c in a.get("cultures", []):
                    if c not in self.trads:
                        fail(f"{s}: unknown culture {c}")
            elif a.get("tradition") not in self.trads:
                fail(f"{s}: unknown tradition {a.get('tradition')!r}")
            for e in a.get("eras", []):
                if e not in self.eras:
                    fail(f"{s}: unknown era {e}")
            fet = a.get("found_in_era_type")
            if fet is not None and (fet not in self.types or fet not in [n["id"] for n in self._chain(self.types[a["type"]])]):
                fail(f"{s}: found_in_era_type {fet!r} must be the article's type or one of its parent types")
            a["eras"] = [e for e in self.era_order if e in a.get("eras", [])]
        first = {}
        for kind, ids in (("slug", seen), ("tradition", self.trads), ("era", self.eras),
                          ("type", [n["id"] for n in self.types.values()]), ("collection id", [])):
            for i in ids:
                if i in RESERVED or re.fullmatch(r"page-\d+", i):
                    fail(f"{kind} {i!r} is a reserved name")
                if i in first:
                    fail(f"URL clash at {self.R}{i}/: {first[i]} and {kind} (see _doc.slug_rule)")
                first[i] = kind

    @staticmethod
    def _load_deity_links(content: Path) -> list[dict]:
        path = content / "deity-links.json"
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("links") if isinstance(data, dict) else data
        return [r for r in (rows or []) if isinstance(r, dict)]

    def deity_links_html(self, slug: str) -> str:
        """Structured cross-culture table. Empty when no row names this slug or the other article is missing."""
        known = {a["slug"] for a in self.arts}
        rows = []
        for link in self.deity_links:
            src, dst = link.get("from"), link.get("to")
            if slug not in (src, dst):
                continue
            other = dst if src == slug else src
            if other not in known or src not in known or dst not in known:
                continue
            rel = escape(str(link.get("relation") or "related"))
            note = escape(str(link.get("note") or ""))
            rows.append(
                f'<tr><td><a href="{self.url(other)}">{escape(other)}</a></td>'
                f"<td>{rel}</td><td>{note}</td></tr>"
            )
        if not rows:
            return ""
        return (
            '<section class="deity-links" aria-labelledby="deity-links-h">'
            '<h2 id="deity-links-h">Cross-culture links</h2>'
            "<table><thead><tr><th>Article</th><th>Relation</th><th>Note</th></tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table></section>"
        )

    def url(self, *segs: str) -> str:
        segs = [s for s in segs if s]
        return self.R + ("/".join(segs) + "/" if segs else "")

    def abs_url(self, u: str) -> str:
        return SITE + u

    def leaf_type_label(self, a):
        return self.types[a["type"]]["label"]

    def matches(self, a, f):
        if f is None:
            return True
        kind, fid = f
        if kind == "tradition":
            return a.get("kind") != "topic" and a.get("tradition") == fid
        return fid in a["eras"]

    def under(self, a, node):
        return node is None or a["tpath"][: len(node["path"])] == node["path"]

    def flabel(self, f):
        if f is None:
            return None
        return (self.trads if f[0] == "tradition" else self.eras)[f[1]]["label"]

    # ---------------------------------------------------------------- links
    def legacy_type_url(self, legacy: str) -> str:
        """Old #type-a/b hash (old ids, old top-level names) -> flat listing URL; falls back to the nearest parent."""
        segs = [s for s in legacy.split("/") if s]
        if segs:
            segs[0] = LEGACY_TOP.get(segs[0], segs[0])
        best = None
        for n in self.types.values():
            old = [m.get("old_id", m["id"]) for m in self._chain(n)]
            old[0] = LEGACY_TOP.get(old[0], old[0]) if old[0] in LEGACY_TOP else old[0]
            if old == segs[: len(old)] and (best is None or len(old) > best[0]):
                best = (len(old), n)
        return self.url(best[1]["id"]) if best else self.R

    @staticmethod
    def _chain(n):
        out = []
        while n:
            out.insert(0, n); n = n["parent"]
        return out

    def map_url(self, u: str, where: str) -> str:
        if (not u or u.startswith(("/", "#", "http:", "https:", "mailto:", "data:", "javascript:"))
                or "${" in u):
            return u
        path, _, frag = u.partition("#")
        frag = "#" + frag if frag else ""
        if path in ("", "index.html"):
            if frag.startswith("#type-"):
                return self.legacy_type_url(frag[6:])
            return self.R + frag
        m = re.fullmatch(r"type/(.+)/index\.html", path)
        if m:
            return self.legacy_type_url(m.group(1)) + frag
        if path.endswith(".html") and path[:-5] in self.by_slug:
            return self.url(path[:-5]) + frag
        if path in ("sources.html", "traditions.html"):
            return self.url(path[:-5]) + frag
        if path.startswith("media/") or path in ASSET_FILES:
            return self.R + path + frag
        self.unknown.append(f"{where}: {u}")
        return u

    def rewrite_links(self, t: str, where: str) -> str:
        t = re.sub(r'(\s(?:href|src|data-full-jpg|data-full-webp))="([^"]*)"',
                   lambda m: f'{m.group(1)}="{self.map_url(m.group(2), where)}"', t)

        def srcset(m):
            parts = []
            for p in m.group(2).split(","):
                bits = p.strip().split(None, 1)
                if bits:
                    bits[0] = self.map_url(bits[0], where)
                    parts.append(" ".join(bits))
            return f'{m.group(1)}="{", ".join(parts)}"'
        return re.sub(r'(\ssrcset)="([^"]*)"', srcset, t)

    # ---------------------------------------------------------------- chrome
    def head_meta(self, title, desc, url, kind="website", image_url=None):
        og_title = title.replace(" · Unread Atlas", "")
        img = image_url or self.default_og_url
        lines = [f"<title>{escape(title)}</title>",
                 f'<meta name="description" content="{escape(desc)}">',
                 f'<link rel="canonical" href="{self.abs_url(url)}">']
        if self.noindex:
            lines.append('<meta name="robots" content="noindex, nofollow">')
        lines += [f'<meta property="og:type" content="{kind}">',
                  '<meta property="og:site_name" content="Unread Atlas">',
                  f'<meta property="og:title" content="{escape(og_title)}">',
                  f'<meta property="og:description" content="{escape(desc)}">',
                  f'<meta property="og:url" content="{self.abs_url(url)}">',
                  f'<meta property="og:image" content="{escape(img)}">',
                  f'<meta property="og:image:width" content="{OG_W}">',
                  f'<meta property="og:image:height" content="{OG_H}">',
                  '<meta name="twitter:card" content="summary_large_image">',
                  '<meta name="twitter:creator" content="@roguesamurai">',
                  f'<meta name="twitter:image" content="{escape(img)}">']
        return "\n".join(lines)

    def fix_chrome(self, t: str, where: str, title: str, desc: str, url: str, kind="website", image_url=None) -> str:
        """Shared changes for pages that come from the review copies (articles, sources, root)."""
        t, n = re.subn(r'<div class="preview-banner">.*?</div>\n?', "", t, flags=re.S)
        t = re.sub(r'<meta name="robots"[^>]*>\n?|<meta http-equiv="x-robots-tag"[^>]*>\n?', "", t)
        t, n = re.subn(r"<title>.*?</title>", lambda m: self.head_meta(title, desc, url, kind, image_url), t, count=1, flags=re.S)
        if n != 1:
            fail(f"{where}: no <title>")
        t = self.fix_nav(t, where)
        t = re.sub(r" · Sumeripedia preview · not linked from the live site\.", "", t)
        return t

    def fix_nav(self, t, where):
        new = f'<a class="nav-link active" href="{self.R}" aria-current="page">{escape(self.nav_label)}</a>'
        t, n = re.subn(r'<a class="nav-link active" href="/t/index\.html" aria-current="page">Research</a>', new, t)
        if n != 1:
            fail(f"{where}: header nav not found")
        t = t.replace('data-ua-nav-active="research"', 'data-ua-nav-active="atlas"')
        return t

    def search_script(self, idx):
        return "<script>\n" + SEARCH_JS.replace("@@IDX@@", json.dumps(idx, ensure_ascii=False, separators=(",", ":"))).strip() + "\n</script>\n"

    def search_hero(self):
        n = len(self.arts)
        return f"""<section class="spedia-hero" aria-labelledby="spedia-h">
<h2 id="spedia-h"><span class="cun" aria-hidden="true">𒀭𒌜</span>{escape(self.brand)}</h2>
<p>Look up a god, a king, a city or a word.</p>
<form class="spedia-search" role="search" onsubmit="return spediaGo(event)">
<input id="spedia-q" type="search" placeholder="Try udug, Enlil, Nippur, kingship…" autocomplete="off" aria-label="Search the encyclopedia" aria-controls="spedia-res">
<button type="submit">Search</button>
</form>
<ul id="spedia-res" class="spedia-results" aria-live="polite"></ul>
<div class="spedia-hint">{n} articles. No match? <a id="spedia-corpus" href="/map.html">Search all tablets</a> instead.</div>
</section>
"""

    # ---------------------------------------------------------------- html bits
    @staticmethod
    def n_articles(n):
        return "1 article" if n == 1 else f"{n} articles"

    def card(self, label, href, count="", blurb="", glyph="", extra=""):
        c = escape(count) + (f"<em> · {escape(extra)}</em>" if extra else "")
        return (f'<li class="type-tile"><a href="{escape(href)}">'
                + (f'<span class="glyph" aria-hidden="true">{escape(glyph)}</span>' if glyph else "")
                + f"<span><h3>{escape(label)}</h3>"
                + (f'<div class="count">{c}</div>' if c else "")
                + (f"<p>{escape(blurb)}</p>" if blurb else "")
                + "</span></a></li>")

    def crumbs(self, items):
        lis = []
        for i, (label, href) in enumerate(items):
            if href is None:
                lis.append(f'<li aria-current="location"><span>{escape(label)}</span></li>')
            else:
                lis.append(f'<li><a href="{escape(href)}">{escape(label)}</a></li>')
        return ('<nav class="type-crumbs" aria-label="Browse path">\n<ol>\n' + "\n".join(lis) + "\n</ol>\n</nav>")

    def item(self, a):
        blurb = f'<p class="browse-item-blurb">{escape(a["blurb"])}</p>' if a.get("blurb") else ""
        return (f'<li><a href="{self.url(a["slug"])}">{escape(a["label"])}</a>'
                f'<span class="t">{escape(a.get("kind_label", ""))}</span>{blurb}</li>')


def short_hash(data: bytes, n: int = 12) -> str:
    return hashlib.sha256(data).hexdigest()[:n]


def first_figure_media_id(html: str) -> str | None:
    m = re.search(r"<figure\b[^>]*>.*?</figure>", html, flags=re.S | re.I)
    if not m:
        return None
    block = m.group(0)
    mid = re.search(r'\bdata-media-id="([a-z0-9][a-z0-9._-]*)"', block, re.I)
    if mid:
        return mid.group(1)
    mid = re.search(r"media/([a-z0-9][a-z0-9._-]*)/", block)
    return mid.group(1) if mid else None


def pick_og_source(media_dir: Path) -> Path | None:
    # Smallest JPEG whose width is at least 1200, else the largest available.
    if not media_dir.is_dir():
        return None
    jpgs = []
    for f in media_dir.iterdir():
        if f.suffix.lower() in {".jpg", ".jpeg"} and f.stem.isdigit():
            jpgs.append((int(f.stem), f))
    if not jpgs:
        return None
    jpgs.sort()
    for w, f in jpgs:
        if w >= OG_W:
            return f
    return jpgs[-1][1]


def traditions_count() -> int:
    """Number of rows in the written-traditions survey (traditions/data.py)."""
    import importlib.util
    import sys
    tdir = str(HERE / "traditions")
    sys.path.insert(0, tdir)  # data.py imports revisions.py from its own folder
    try:
        spec = importlib.util.spec_from_file_location("atlas_traditions_data", HERE / "traditions" / "data.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(tdir)
    return len(mod.ROWS)


def today_et() -> datetime.date:
    return datetime.datetime.now(FEATURED_TZ).date()


def featured_score(day: datetime.date, slug: str) -> bytes:
    payload = f"{FEATURED_SALT}:{day.isoformat()}:{slug}".encode()
    return hashlib.sha256(payload).digest()


def pick_featured_for_day(day: datetime.date, illustrated: list[str], plain: list[str],
                          recent: set[str], n: int) -> list[str]:
    picked: list[str] = []
    used: set[str] = set()
    bands = (
        [s for s in illustrated if s not in recent],
        [s for s in plain if s not in recent],
        [s for s in illustrated if s in recent],
        [s for s in plain if s in recent],
    )
    for band in bands:
        for slug in sorted(band, key=lambda s: (featured_score(day, s), s)):
            if slug in used:
                continue
            picked.append(slug)
            used.add(slug)
            if len(picked) == n:
                return picked
    return picked


def select_featured(illustrated: list[str], plain: list[str], day: datetime.date,
                    n: int = FEATURED_COUNT, lookback: int = FEATURED_LOOKBACK_DAYS,
                    epoch: datetime.date = FEATURED_EPOCH) -> list[str]:
    """Deterministic picks for `day`, avoiding the previous `lookback` days when possible.

    Walks from `epoch` to `day` so a given date always yields the same slugs.
    Illustrated articles are preferred. `illustrated` and `plain` must be disjoint.
    """
    if day < epoch:
        return pick_featured_for_day(day, illustrated, plain, set(), n)
    history: dict[datetime.date, list[str]] = {}
    d = epoch
    one = datetime.timedelta(days=1)
    while d <= day:
        recent: set[str] = set()
        for i in range(1, lookback + 1):
            prev = d - datetime.timedelta(days=i)
            recent.update(history.get(prev, ()))
        history[d] = pick_featured_for_day(d, illustrated, plain, recent, n)
        d += one
    return history[day]


def article_cover_figure(html: str, href: str) -> str | None:
    """Turn the article's first media figure into a featured cover, or None."""
    m = re.search(r"<figure\b[^>]*>.*?</figure>", html, flags=re.S | re.I)
    if not m:
        return None
    fig = m.group(0)
    if not (re.search(r'\bdata-media-id="', fig) or re.search(r"media/", fig)):
        return None
    fig = re.sub(r"<figcaption\b[^>]*>.*?</figcaption>", "", fig, flags=re.S | re.I)
    fig = re.sub(r"\bmedia--hero\b", "media--cover", fig)
    if "media--cover" not in fig:
        fig = re.sub(r'\bclass="media\b', 'class="media media--cover', fig, count=1)
    def retarget(mm):
        return f'{mm.group(1)}{escape(href)}">'
    fig, n = re.subn(r'(<a class="media-link" href=")[^"]*"[^>]*>', retarget, fig, count=1)
    if n != 1:
        # wrap the picture (or the frame contents) in a link to the article
        fig = re.sub(r"(<div class=\"media-frame\">)(.*?)(</div>)",
                     lambda mm: f'{mm.group(1)}<a class="media-link" href="{href}">{mm.group(2)}</a>{mm.group(3)}',
                     fig, count=1, flags=re.S)
    fig = re.sub(r'\bsizes="[^"]*"', 'sizes="(max-width: 860px) 100vw, 720px"', fig)
    fig = re.sub(r'\bloading="lazy"', 'loading="eager"', fig)
    return fig


def type_glyph(A: "Atlas", a: dict) -> str:
    node = A.types.get(a.get("type", ""))
    while node:
        if node.get("glyph"):
            return node["glyph"]
        node = node.get("parent")
    return ""


def top_type_label(A: "Atlas", a: dict) -> str:
    top = (a.get("tpath") or [None])[0]
    if top and top in A.types:
        return A.types[top]["label"]
    return a.get("kind_label") or ""


def featured_blurb(a: dict, html: str) -> str:
    if a.get("blurb"):
        return a["blurb"]
    lede = re.search(r'<p class="lede">(.*?)</p>', html, flags=re.S)
    return short(lede.group(1), 240) if lede else ""


def featured_card_html(A: "Atlas", a: dict, html: str) -> str:
    href = f'{a["slug"]}.html'
    label = a["label"]
    kind = top_type_label(A, a)
    blurb = featured_blurb(a, html)
    body = (f'<div class="body"><span class="kind">{escape(kind)} <span class="pill live">Article</span></span>'
            f'<h3><a href="{escape(href)}">{escape(label)}</a></h3>'
            + (f"<p>{escape(blurb)}</p>" if blurb else "")
            + f'<a class="more" href="{escape(href)}">Read the article →</a></div>')
    cover = article_cover_figure(html, href)
    if cover:
        return f'<li class="feat">{cover}{body}</li>'
    glyph = type_glyph(A, a)
    g = f'<div class="glyphbig" aria-hidden="true">{escape(glyph)}</div>' if glyph else '<div class="glyphbig" aria-hidden="true"></div>'
    return f'<li class="feat"><a class="cover glyph-link" href="{escape(href)}">{g}</a>{body}</li>'


def load_article_html(content: Path, slug: str) -> str:
    p = content / "articles" / f"{slug}.html"
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def classify_articles(A: "Atlas", content: Path) -> tuple[list[str], list[str], dict[str, str]]:
    illustrated, plain, bodies = [], [], {}
    for a in A.arts:
        html = load_article_html(content, a["slug"])
        bodies[a["slug"]] = html
        if article_cover_figure(html, f'{a["slug"]}.html'):
            illustrated.append(a["slug"])
        else:
            plain.append(a["slug"])
    return illustrated, plain, bodies


def render_featured(A: "Atlas", content: Path, day: datetime.date | None,
                    n: int = FEATURED_COUNT) -> tuple[list[str], str]:
    """Featured cards: date-seeded picks for `day`, or the pinned live picks
    (atlas.json "featured" -> "slugs") when `day` is None."""
    illustrated, plain, bodies = classify_articles(A, content)
    if day is None:
        slugs = list(A.cfg.get("featured", {}).get("slugs") or [])
        unknown = [s for s in slugs if s not in bodies]
        if unknown:
            fail(f"featured.slugs: unknown article(s) {unknown}")
        if not slugs:
            slugs = select_featured(illustrated, plain, today_et(), n=n)
    else:
        slugs = select_featured(illustrated, plain, day, n=n)
    by_slug = {a["slug"]: a for a in A.arts}
    blurbs = (A.cfg.get("featured", {}).get("blurbs") or {}) if day is None else {}
    cards = [featured_card_html(A, dict(by_slug[s], blurb=blurbs[s]) if s in blurbs else by_slug[s], bodies[s])
             for s in slugs]
    return slugs, "".join(cards)  # one line, as on the live root


def replace_featured_grid(html: str, cards_html: str) -> str:
    new = f'<h2 class="sec">Featured</h2>\n<ul class="feat-grid">\n{cards_html}\n</ul>'
    t, n = re.subn(
        r'<h2 class="sec">Featured</h2>\s*<ul class="feat-grid">.*?</ul>',
        lambda _: new,
        html,
        count=1,
        flags=re.S,
    )
    if n != 1:
        fail("root featured grid not found")
    return t


def short(s, n=158):
    s = htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s))).strip()
    if len(s) <= n:
        return s
    m = re.match(r"(.{60,%d}?[.!?])(?:\s|$)" % n, s)
    if m:
        return m.group(1)
    return s[:n].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"


def write(out: Path, url_path: str, root: str, text: str, A: Atlas, sitemap=True):
    rel = url_path[len(root):]
    p = out / rel / "index.html" if rel else out / "index.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    if sitemap:
        A.pages.append(url_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/atlas/")
    ap.add_argument("--out", required=True)
    ap.add_argument("--noindex", action="store_true", help="preview build: robots noindex, static nav")
    ap.add_argument("--content", default=str(HERE / "content"))
    ap.add_argument("--config", default=str(HERE / "atlas.json"))
    ap.add_argument("--sitemap", help="write a sitemap of every page (not page-N) here")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--featured-date", default=None,
                    help="YYYY-MM-DD in America/New_York; seeds Featured picks "
                         "(default: the pinned live picks in atlas.json featured.slugs, else today)")
    ap.add_argument("--only-root", action="store_true",
                    help="write only index.html; do not wipe OUT or rebuild other pages")
    a = ap.parse_args()
    root = a.root if a.root.endswith("/") else a.root + "/"
    if not root.startswith("/"):
        fail("--root must start with /")
    featured_date = None
    if a.featured_date is not None:
        try:
            featured_date = datetime.date.fromisoformat(a.featured_date)
        except ValueError:
            fail(f"bad --featured-date {a.featured_date!r}")
    content, out = Path(a.content), Path(a.out)
    A = Atlas(json.loads(Path(a.config).read_text(encoding="utf-8")), root, a.noindex, content)
    R = root

    # ---- clean OUT (keep media/: in the repo it lives only there)
    out.mkdir(parents=True, exist_ok=True)
    if not a.only_root:
        for p in out.iterdir():
            if p.name == "media":
                continue
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        assets = content / "assets"
        if (assets / "media").is_dir():
            if (out / "media").exists():
                shutil.rmtree(out / "media")
            shutil.copytree(assets / "media", out / "media")
        elif not (out / "media").is_dir():
            fail("no media/: put it in content/assets/media or OUT/media")
        for f in ASSET_FILES:
            if f == "spedia.css":
                css = (assets / f).read_text(encoding="utf-8")
                css = re.sub(r"\.preview-banner\{[^}]*\}\n?", "", css)
                css = css.replace("/* Sumeripedia preview components", "/* encyclopedia components").replace("/* Preview header: keep", "/* Header: keep")
                if "atlas: listings" not in css:
                    css = css.rstrip() + "\n" + EXTRA_CSS
                (out / f).write_text(css, encoding="utf-8")
            else:
                shutil.copy2(assets / f, out / f)

    tmpl = (content / "root-template.html").read_text(encoding="utf-8")
    footer = re.search(r'<footer class="static-footer">.*?</footer>', tmpl, re.S).group(0)
    footer = re.sub(r" · Sumeripedia preview · not linked from the live site\.", "", footer)
    footer = footer.replace('href="sources.html"', f'href="{A.url("sources")}"')
    header_src = tmpl[: tmpl.index("</header>") + len("</header>")]
    header_src = re.sub(r'\n<link rel="stylesheet" href="media-viewer.css">', "", header_src)
    header_src = header_src.replace('href="spedia.css"', f'href="{R}spedia.css"')

    # ---- search index
    m = re.search(r"const SPEDIA_IDX=(\[.*?\]);", tmpl, re.S)
    idx = []
    for row in json.loads(m.group(1)):
        if len(row) > 2 and row[2]:
            row = [row[0], f"{row[1]} · article", A.map_url(row[2], "search index")]
        idx.append(row)
    for c in A.collections:
        href = A.url("collections", c["id"]) if c.get("local") else c["href"]
        idx.append([c["label"], "Tablet collection", href])
    for e in A.cfg.get("extra_search", []):
        idx.append([e["label"], e.get("kind", "Tablet"), e["href"]])
    idx.append(["Collections", "Tablet collections", A.url("collections")])
    idx.append(["Written traditions from Sumer to Gutenberg", "Survey", A.url("traditions")])
    for tid, tr in A.trads.items():
        n = sum(1 for x in A.arts if A.matches(x, ("tradition", tid)))
        kind = A.n_articles(n) if n else "Tradition · articles not published yet"
        idx.append([tr["label"], kind, A.url(tid)])

    def page_shell(title, desc, url, body, kind="website"):
        h = header_src
        h = re.sub(r'<div class="preview-banner">.*?</div>\n?', "", h, flags=re.S)
        h = re.sub(r'<meta name="robots"[^>]*>\n?|<meta http-equiv="x-robots-tag"[^>]*>\n?', "", h)
        h = re.sub(r"<title>.*?</title>", lambda _: A.head_meta(title, desc, url, kind), h, count=1, flags=re.S)
        h = A.fix_nav(h, url)
        return (f"{h}\n<main class=\"static-main wide\">\n{A.search_hero()}<div class=\"spedia-browse\">\n{body}\n</div>\n</main>\n"
                f"{footer}\n{A.search_script(idx)}{NAV_TOGGLE_JS}</body>\n</html>\n")

    written = 0
    if not a.only_root:
        # ---- listing pages
        filters = [None] + [("tradition", t) for t in A.trads] + [("era", e) for e in A.era_order]
        nodes = [None] + list(A.types.values())
        for f in filters:
            for node in nodes:
                if f is None and node is None:
                    continue  # the root page
                arts = [x for x in A.arts if A.matches(x, f) and A.under(x, node)]
                if not arts:
                    if f and f[0] == "tradition" and node is None:
                        tr = A.trads[f[1]]
                        url = A.url(f[1])
                        body = (
                            f'<div class="section-kicker">{escape(A.brand)}</div>\n'
                            f'<h1 class="sec" id="browse-h">{escape(tr["label"])}</h1>\n'
                            f'{A.crumbs([(A.brand, R), (tr["label"], None)])}\n'
                            f'<p class="browse-intro">{escape(tr.get("blurb") or "")}</p>\n'
                            f'<p class="browse-intro">No encyclopedia articles for this tradition are published on this site yet.</p>'
                        )
                        write(out, url, R, page_shell(
                            f'{tr["label"]} · {A.brand} · Unread Atlas',
                            tr.get("blurb") or f'{tr["label"]} in the {A.brand}.',
                            url, body), A)
                        written += 1
                    continue
                base = ([f[1]] if f else []) + ([node["id"]] if node else [])
                children = node["children"] if node else A.top_types
                cards = []
                for ch in children:
                    n = sum(1 for x in arts if A.under(x, ch))
                    if n:
                        cards.append(A.card(ch["label"], A.url(*([f[1]] if f else []), ch["id"]), A.n_articles(n),
                                            ch.get("blurb", ""), ch.get("glyph", "")))
                fl = A.flabel(f)
                label = node["label"] if node else fl
                kicker = A.brand
                if f:
                    kicker = fl + (f" · {A.eras[f[1]]['dates']}" if f[0] == "era" else "")
                trail = [(A.brand, R)]
                if f and node:
                    trail.append((fl, A.url(f[1])))
                if node:
                    chain = []
                    n_ = node
                    while n_:
                        chain.insert(0, n_)
                        n_ = n_["parent"]
                    for c in chain[:-1]:
                        trail.append((c["label"], A.url(*([f[1]] if f else []), c["id"])))
                backlink = ""
                if f and f[0] == "tradition" and node:
                    tops = [x for x in A.arts if x.get("kind") == "topic" and f[1] in x.get("cultures", [])
                            and x["tpath"] == node["path"]]
                    if tops:
                        backlink = "".join(f'<p class="topic-backlink"><a href="{A.url(t["slug"])}">See the cross-cultural overview: {escape(t["label"])}</a></p>' for t in tops)
                pages = max(1, -(-len(arts) // PAGE_SIZE))
                for pg in range(1, pages + 1):
                    url = A.url(*base) + (f"page-{pg}/" if pg > 1 else "")
                    tr = trail + ([(label, A.url(*base)), (f"Page {pg}", None)] if pg > 1 else [(label, None)])
                    chunk = arts[(pg - 1) * PAGE_SIZE: pg * PAGE_SIZE]
                    pager = ""
                    if pages > 1:
                        prev = (f'<a href="{A.url(*base) + (f"page-{pg-1}/" if pg > 2 else "")}" rel="prev">Previous</a>'
                                if pg > 1 else '<span class="browse-pager-off">Previous</span>')
                        nxt = (f'<a href="{A.url(*base)}page-{pg+1}/" rel="next">Next</a>'
                               if pg < pages else '<span class="browse-pager-off">Next</span>')
                        pager = (f'<nav class="browse-pager" aria-label="Article list pages">{prev}'
                                 f'<span class="browse-pager-status">Page {pg} of {pages}</span>{nxt}</nav>')
                    grid = ('<ul class="type-grid" id="browse-cards">\n' + "\n".join(cards) + "\n</ul>\n") if (cards and pg == 1 and node is None or (cards and pg == 1 and node and node["children"])) else ""
                    in_what = f"{fl} {label.lower()}" if (f and node and f[0] == "era") else label
                    heading = f"{A.n_articles(len(arts))} in {label}" if not (f and node) else f"{A.n_articles(len(arts))} · {fl} › {label}"
                    body = (f'<div class="section-kicker">{escape(kicker)}</div>\n<h1 class="sec" id="browse-h">{escape(label)}</h1>\n'
                            f"{A.crumbs(tr)}\n{backlink}{grid}"
                            f'<section class="browse-items" aria-labelledby="browse-items-h">\n<h2 id="browse-items-h">{escape(heading)}</h2>\n'
                            f'<ul class="browse-item-list">\n' + "\n".join(A.item(x) for x in chunk) + f"\n</ul>\n{pager}\n</section>")
                    title_bits = [label] + ([fl] if (f and node) else []) + ([f"page {pg}"] if pg > 1 else [])
                    title = " · ".join(title_bits) + f" · {A.brand} · Unread Atlas"
                    desc = (f"{label}: {A.n_articles(len(arts))} in the {A.brand}"
                            + (f", filtered to {fl}" if f and node else "") + ", with links to the cuneiform tablets behind them.")
                    write(out, url, R, page_shell(title, desc, url, body), A, sitemap=(pg == 1))
                    written += 1

    # ---- collections
    col_cards = []
    for c in A.collections:
        href = A.url("collections", c["id"]) if c.get("local") else c["href"]
        col_cards.append(A.card(c["label"], href, c.get("count", ""), c.get("blurb", ""), "𒁾"))
    if not a.only_root:
        body = (f'<div class="section-kicker">{escape(A.brand)}</div>\n<h1 class="sec" id="browse-h">Collections</h1>\n'
                f'{A.crumbs([(A.brand, R), ("Collections", None)])}\n'
                f'<p class="browse-intro">Curated sets of tablets, each with transliteration and translation.</p>\n'
                f'<ul class="type-grid" id="browse-cards">\n' + "\n".join(col_cards) + "\n</ul>")
        write(out, A.url("collections"), R, page_shell(f"Collections · {A.brand} · Unread Atlas",
              "Curated sets of cuneiform tablets: love texts, remedies, omens, the Epic Hunt, mathematics and music.",
              A.url("collections"), body), A)
        for c in A.collections:
            if c.get("local"):
                build_collection(A, c, content / c["id"], out)

    if not a.only_root:
        # ---- articles + sources
        for x in A.arts + [{"slug": "sources"}, {"slug": "traditions"}]:
            slug = x["slug"]
            src = (content / "articles" / f"{slug}.html").read_text(encoding="utf-8")
            url = A.url(slug)
            t0 = re.search(r"<title>(.*?)</title>", src, re.S).group(1)
            label = htmllib.unescape(t0.split(" · ")[0])
            lede = re.search(r'<p class="lede">(.*?)</p>', src, re.S)
            if slug == "sources":
                desc = f"Image credits, quotation policy and licensing notes for the {A.brand}."
            elif slug == "traditions":
                desc = ("A survey of 82 writing traditions up to about 1450, with corpus sizes, "
                        "how much remains unedited, and Unread Atlas editorial ratings.")
            else:
                desc = short(lede.group(1)) if lede else f"{label} in the {A.brand}."
            t = A.fix_chrome(src, slug, f"{label} · {A.brand} · Unread Atlas", desc, url,
                             "website" if slug in {"sources", "traditions"} else "article",
                             image_url=A.og_image_url(src))
            crumbs = [f'<a href="{R}">{escape(A.brand)}</a>']
            found = ""
            if slug == "sources":
                crumbs.append("<strong>Sources &amp; licensing</strong>")
            elif slug == "traditions":
                crumbs.append("<strong>Written traditions from Sumer to Gutenberg</strong>")
            else:
                topic = x.get("kind") == "topic"
                pre = [] if topic else [x["tradition"]]
                if not topic:
                    crumbs.append(f'<a href="{A.url(x["tradition"])}">{escape(A.trads[x["tradition"]]["label"])}</a>')
                for i in range(1, len(x["tpath"]) + 1):
                    tn = A.types["/".join(x["tpath"][:i])]
                    crumbs.append(f'<a href="{A.url(*pre, tn["id"])}">{escape(tn["label"])}</a>')
                crumbs.append(f"<strong>{escape(x['label'])}</strong>")
                leaf = A.types[x["type"]]
                bits = []
                if not topic:
                    bits.append(f'<a href="{A.url(x["tpath"][-1])}">{escape(leaf["label"])}, all traditions</a>')
                # found_in_era_type (optional): era links point at this ancestor type's era listing instead of the leaf's
                era_type = x.get("found_in_era_type") or x["tpath"][-1]
                eras = [f'<a href="{A.url(e, era_type)}">{escape(A.eras[e]["label"])}</a>' for e in x["eras"]]
                found = f'<p class="found-in"><span class="lbl">Found in</span>' + " · ".join(bits + eras) + "</p>"
                if topic and x.get("cultures"):
                    found += ('<p class="found-in"><span class="lbl">Cultures</span>'
                              + " · ".join(f'<a href="{A.url(c)}">{escape(A.trads[c]["label"])}</a>' for c in x["cultures"]) + "</p>")
            new_crumbs = f'<div class="crumbs">{" › ".join(crumbs)}</div>\n  {found}'
            t, n = re.subn(r'<div class="crumbs">.*?</div>', lambda _: new_crumbs, t, count=1, flags=re.S)
            if n != 1:
                fail(f"{slug}: no crumbs")
            t = A.rewrite_links(t, slug)
            t = t.replace("Sumeripedia", A.brand)
            extra = A.deity_links_html(slug) if slug not in {"sources", "traditions"} else ""
            if extra:
                t, n_ins = re.subn(r"</article>", extra + "\n    </article>", t, count=1)
                if n_ins != 1:
                    fail(f"{slug}: no article close for deity links")
            write(out, url, R, t, A)

    # ---- root
    t = A.fix_chrome(tmpl, "index", f"{A.brand} · Unread Atlas",
                     f"The {A.brand} of Unread Atlas: gods, rulers, places, works, ideas and things, by tradition, era and type, each linked to the cuneiform tablets behind it.",
                     R)
    t, n = re.subn(r"<h1>Research</h1>", f"<h1>{escape(A.brand)}</h1>", t, count=1)
    if n != 1:
        fail("root h1")
    secs = []
    trad_cards = [A.card(tr["label"], A.url(tid), A.n_articles(sum(1 for x in A.arts if A.matches(x, ("tradition", tid)))), tr.get("blurb", ""), tr.get("glyph", "")) for tid, tr in A.trads.items()]
    if (content / "articles" / "traditions.html").is_file():
        # the survey page (traditions/data.py) leads the Traditions section
        trad_cards.insert(0, A.card("Written traditions from Sumer to Gutenberg", A.url("traditions"),
                                    f"{traditions_count()} traditions",
                                    "A survey of writing traditions from the first cities of Sumer to around 1450."))
    secs.append(("traditions", "Traditions", trad_cards))
    secs.append(("eras", "Eras", [A.card(e["label"], A.url(e["id"]), f"{A.n_articles(k)} · {e['dates']}") for e in A.cfg["eras"] if (k := sum(1 for x in A.arts if e["id"] in x["eras"]))]))
    secs.append(("types", "Types", [A.card(tp["label"], A.url(tp["id"]), A.n_articles(sum(1 for x in A.arts if A.under(x, tp))), tp.get("blurb", ""), tp.get("glyph", ""), tp.get("count_extra") or "") for tp in A.top_types]))
    secs.append(("collections", "Collections", col_cards))
    root_body = '<div class="spedia-browse">\n' + "\n".join(
        f'<section class="atlas-section" aria-labelledby="{sid}">\n<div class="section-kicker">{escape(A.brand)}</div>\n<h2 class="sec" id="{sid}">{escape(h)}</h2>\n'
        + ('<span id="all-articles"></span>\n' if sid == "types" else "")
        + f'<ul class="type-grid">\n' + "\n".join(cs) + "\n</ul>\n</section>" for sid, h, cs in secs) + "\n</div>\n"
    i0, i1 = t.index('<div class="spedia-browse">'), t.index("</main>")
    t = t[:i0] + root_body + "\n" + t[i1:]
    legacy = {}
    for n_ in A.types.values():
        old = [m.get("old_id", m["id"]) for m in A._chain(n_)]
        if old[0] in {v for v in LEGACY_TOP.values()}:
            old[0] = {v: k for k, v in LEGACY_TOP.items()}[old[0]]
        legacy["type-" + "/".join(old)] = A.url(n_["id"])
    js = (HERE / "legacy-hash.js").read_text(encoding="utf-8").replace("@@MAP@@", json.dumps(legacy, separators=(",", ":")))
    t, n = re.subn(r"<script>\s*const SPEDIA_IDX=.*?</script>\n", lambda _: A.search_script(idx).replace("</script>", js + "</script>"), t, count=1, flags=re.S)
    if n != 1:
        fail("root search script")
    t = re.sub(r'<div class="spedia-hint">\d+ articles\.', f'<div class="spedia-hint">{len(A.arts)} articles.', t)
    featured_slugs, featured_html = render_featured(A, content, featured_date)
    t = replace_featured_grid(t, featured_html)
    t = A.rewrite_links(t, "index")
    t = t.replace("Sumeripedia", A.brand)
    write(out, R, R, t, A)
    print("featured " + (featured_date.isoformat() if featured_date else "pinned") + ": " + ", ".join(featured_slugs))

    check_pages = [out / "index.html"] if a.only_root else list(out.rglob("*.html"))
    if a.noindex:
        # Preview only: the live js/site-nav.js redraws data-ua-nav headers with the live items.
        # Point its encyclopedia entry at this build's root after it has run.
        js = PREVIEW_NAV_JS.replace("@@ROOT@@", json.dumps(R)).replace("@@LABEL@@", json.dumps(A.nav_label))
        for p in check_pages:
            s = p.read_text(encoding="utf-8")
            if "data-ua-nav" in s:
                p.write_text(s.replace("</body>", js + "</body>", 1), encoding="utf-8")
    if A.unknown:
        fail("unmapped relative links:\n  " + "\n  ".join(A.unknown))
    for p in check_pages:
        s = p.read_text(encoding="utf-8")
        for bad in ("Sumeripedia", "preview-banner", "/preview/sumeripedia", "/preview/love-texts"):
            if bad in s:
                fail(f"{p}: leftover {bad!r}")
        if not a.noindex and "noindex" in s:
            fail(f"{p}: noindex in a live build")
    if a.sitemap:
        urls = sorted(set(A.pages), key=lambda u: (u != R, u.count("/"), u))
        Path(a.sitemap).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                   + "".join(f"  <url><loc>{SITE}{u}</loc><lastmod>{a.date}</lastmod></url>\n" for u in urls)
                                   + "</urlset>\n", encoding="utf-8")
    n_html = 1 if a.only_root else sum(1 for _ in out.rglob("*.html"))
    print(f"build_atlas: root {R} · {len(A.arts)} articles · {written} listing pages · "
          f"{n_html} html files · noindex={a.noindex}" + (" · only-root" if a.only_root else ""))


def build_collection(A: Atlas, c: dict, src: Path, out: Path):
    """Collections built from the tablet-page generator's output (index.html + P*.html)."""
    R = A.R
    base = A.url("collections", c["id"])
    old_abs = re.compile(r"https://unreadatlas\.com/preview/" + re.escape(c["id"]) + r"/(P\d+)?(?:\.html)?")
    for f in sorted(src.glob("*.html")):
        t = f.read_text(encoding="utf-8")
        pid = None if f.stem == "index" else f.stem
        url = base + (f"{pid}/" if pid else "")
        t = old_abs.sub(lambda m: SITE + base + (f"{m.group(1)}/" if m.group(1) else ""), t)
        t = re.sub(r'href="(P\d+)\.html"', lambda m: f'href="{base}{m.group(1)}/"', t)
        if not A.noindex:
            t = re.sub(r'<meta name="robots"[^>]*>\n?', "", t)
        else:
            t = re.sub(r'<meta name="robots"[^>]*>', '<meta name="robots" content="noindex, nofollow">', t)
        t = t.replace('<p class="crumbs"><a href="/">Home</a> › ',
                      f'<p class="crumbs"><a href="/">Home</a> › <a href="{R}">{escape(A.brand)}</a> › <a href="{R}collections/">Collections</a> › ', 1)
        t, n = re.subn(r'<a class="nav-link" href="/t/index\.html">Research</a>',
                       f'<a class="nav-link active" href="{R}" aria-current="page">{escape(A.nav_label)}</a>', t, count=1)
        if n != 1:
            A.unknown.append(f"collection {c['id']}/{f.name}: nav Research link not found")
        t = t.replace(' · <a href="/t/index.html">Research</a> · ',
                      f' · <a href="{R}">{escape(A.nav_label)}</a> · ')
        if re.search(r'href="(?!https?:|/|#|mailto:)[^"]+"', t):
            A.unknown.append(f"collection {c['id']}/{f.name}: relative link left")
        write(out, url, R, t, A)


if __name__ == "__main__":
    main()
