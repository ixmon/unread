#!/usr/bin/env python3
"""Generate scripts/atlas/content/articles/traditions.html from data.py."""
from __future__ import annotations

import html
from pathlib import Path

from data import G, ROWS, SRC

OUT = Path(__file__).resolve().parents[1] / "content" / "articles" / "traditions.html"

# Numbered by first use in the table (region order).
USED: list[str] = []
for row in ROWS:
    for k in row["refs"]:
        if k not in USED:
            USED.append(k)


def e(s) -> str:
    return html.escape(str(s), quote=True)


def fmt(n: int) -> str:
    return f"{n:,}"


def score(row: dict) -> int:
    return row["b"] + row["o"] + row["s"]


def refs_html(row: dict) -> str:
    if not row["refs"]:
        return "—"
    bits = []
    for k in row["refs"]:
        n = USED.index(k) + 1
        bits.append(f'<a href="#src-{n}">{n}</a>')
    return '<span class="src-refs">' + ", ".join(bits) + "</span>"


def size_label(row: dict) -> str:
    """Display text for the Size column; the sort key is row["n"] (midpoint of a range)."""
    if row["lo"] is None:
        return "Unknown"
    num = fmt(row["lo"]) if not row["hi"] else f"{fmt(row['lo'])}–{fmt(row['hi'])}"
    if row["est"]:
        num = "about " + num
    return f"{num} {row['unit']}".strip()


def td(text: str, view: str, cls: str = "") -> str:
    attr = f' data-view="{view}"'
    if cls:
        attr += f' class="{cls}"'
    return f"<td{attr}>{text}</td>"


COUNTED = [x for x in ROWS if not x["ov"] and not x["big"] and x["n"] > 0]
ITEMS = sum(x["n"] for x in COUNTED)
BIG = sum(x["n"] for x in ROWS if x["big"])
TRACK_N = {t: sum(1 for x in ROWS if x["track"] == t) for t in ("Translation", "Both", "Analysis")}
TRACK_ITEMS = {
    t: sum(x["n"] for x in COUNTED if x["track"] == t) for t in ("Translation", "Both", "Analysis")
}
NO_COUNT = sum(1 for x in ROWS if x["lo"] is None)
NON_ITEM = sum(1 for x in ROWS if x["lo"] is not None and not x["item"])
OV_N = sum(1 for x in ROWS if x["ov"])
TIERS = [
    ("Under 1,000", lambda n: 0 < n < 1000),
    ("1,000–9,999", lambda n: 1000 <= n < 10000),
    ("10,000–99,999", lambda n: 10000 <= n < 100000),
    ("100,000–999,999", lambda n: 100000 <= n < 1000000),
    ("1,000,000 and up", lambda n: n >= 1000000),
]
# Count traditions by size band, excluding overlap rows and the all-India manuscript estimate.
TIER_COUNTS = [
    (label, sum(1 for x in ROWS if (not x["ov"]) and (not x["big"]) and test(x["n"])))
    for label, test in TIERS
]
TOP = sorted(ROWS, key=lambda x: (-score(x), x["g"], x["name"]))[:12]

FIRST = [
    (
        "Greek and Latin papyri from Egypt",
        "About 6,000 texts have been published from more than 500,000 fragments, roughly 1% (Egypt Exploration Society). Papyri.info hosts a large open corpus of documentary papyri under CC BY 3.0.",
    ),
    (
        "Egyptian and Demotic",
        "The Thesaurus Linguae Aegyptiae holds a large open corpus (CC BY-SA 4.0) with hieroglyphs, transliteration, and German translations.",
    ),
    (
        "Hittite",
        "A large cuneiform corpus from Hattusa, with digital transliterations in TLHdig. The portal footer and the dataset record state different Creative Commons licenses; see the sources.",
    ),
    (
        "Proto-cuneiform and Proto-Elamite",
        "Early Near Eastern scripts that are only partly read or still undeciphered, with thousands of tablets suited to the study of signs and accounts.",
    ),
    (
        "Persepolis Fortification Archive",
        "Some 15,000–18,000 Elamite administrative documents from the Achaemenid court, most still without a full edition.",
    ),
    (
        "Ge'ez",
        "An estimated 200,000 codices in Ethiopia and Eritrea, with an open digital catalogue of many manuscripts.",
    ),
    (
        "Indus (Harappan)",
        "Short, still unread inscriptions. Mahadevan’s 1977 concordance lists 2,906 objects with legible or partly legible texts; the standard catalogues are copyrighted.",
    ),
    (
        "Coptic",
        "The late written form of Egyptian, with more than 2,380,000 words in an open digital corpus.",
    ),
]

DEBATED = [
    ("Linear Elamite decipherment proposed in 2020–2022", "Debated", "A proposed reading exists; the sign values are not settled in the field."),
    ("Indus signs record a spoken language", "Debated", "Views split between writing and non-linguistic sign systems."),
    ("Classic Maya script is almost fully readable", "Likely", "Most texts read with reasonable accuracy; some glyphs and grammar remain open."),
    ("Khipu knots carry non-numerical information", "Debated", "Numbers are read; whether other features encode words is open."),
    ("Pictish symbols are writing", "Debated", "The symbol stones may record names or titles; no reading is established."),
    ("Voynich manuscript can be deciphered by statistical methods", "Long shot", "The text is a single codex with no known key or parallel."),
    ("Rongorongo can be deciphered from the few surviving texts", "Long shot", "Few texts, no bilingual, and a broken tradition."),
]

CONF_CLASS = {"Likely": "likely", "Debated": "debated", "Long shot": "long-shot"}

CHROME_HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Written traditions from Sumer to Gutenberg · Sumeripedia preview · Unread Atlas</title>
<meta name="robots" content="noindex, nofollow">
<meta http-equiv="x-robots-tag" content="noindex, nofollow">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#0f1114">
<link rel="stylesheet" href="/css/ui-fonts.css">
<link rel="stylesheet" href="/css/styles.css">
<link rel="stylesheet" href="/css/static.css">
<link rel="stylesheet" href="spedia.css">
<link rel="stylesheet" href="traditions.css">

</head>
<body class="static-page">
<div class="preview-banner">Preview only — Sumeripedia demo article. Not linked from the live site. Tablet links go to the live unreadatlas.com pages.</div>
<header class="static-header has-nav-toggle">
<a class="brand" href="/index.html" title="Unread Atlas home"><img class="brand-mark" src="/assets/logo/logo.svg" width="58" height="28" alt="" /><h1><!--site:name-->Unread Atlas<!--/site:name--> <span class="sub"><!--site:tagline-->first readings · open corpus<!--/site:tagline--></span></h1></a>
<button type="button" class="nav-toggle" aria-controls="header-nav" aria-expanded="false" aria-label="Menu"><span class="nav-toggle-bars" aria-hidden="true"></span><span class="nav-toggle-label">Menu</span></button>
<nav id="header-nav" aria-label="Main" data-ua-nav data-ua-nav-active="research" data-ua-nav-depth="/">
<a class="nav-link" href="/map.html">Search</a>
<a class="nav-link" href="/signs.html">Signs</a>
<a class="nav-link active" href="/t/index.html" aria-current="page">Research</a>
<a class="nav-link" href="/translate.html">Translator</a>
<a class="nav-link" href="/map.html?view=stats">Stats</a>
<a class="nav-link" href="/credits.html">Credits</a>
<a class="nav-link" href="/map.html?view=about">About</a>
</nav>
</header>
"""

CHROME_FOOT = """
<footer class="static-footer"><div class="footer-links"><a class="social-link" href="https://x.com/roguesamurai" target="_blank" rel="me noopener" title="@roguesamurai on X"><svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" fill="currentColor"><path d="M18.9 2H22l-6.8 7.8L23 22h-6.2l-4.9-6.4L6.3 22H3.2l7.3-8.3L1 2h6.3l4.4 5.8L18.9 2zm-1.1 18h1.7L6.3 3.9H4.5L17.8 20z"/></svg><span>@roguesamurai</span></a><a class="social-link" href="https://github.com/ixmon/unread" target="_blank" rel="me noopener" title="Source on GitHub"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="currentColor"><path d="M8 0C3.58 0 0 3.58 0 8a8 8 0 0 0 5.47 7.59c.4.07.55-.17.55-.38v-1.33c-2.23.48-2.7-1.07-2.7-1.07-.36-.92-.89-1.17-.89-1.17-.73-.5.06-.49.06-.49.8.06 1.23.83 1.23.83.72 1.23 1.88.87 2.34.67.07-.52.28-.87.5-1.07-1.78-.2-3.65-.89-3.65-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.66 3.95.29.25.54.73.54 1.48v2.2c0 .21.15.46.55.38A8 8 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg><span>GitHub</span></a></div><a href="/credits.html">Credits &amp; thanks</a> · <a href="sources.html">Sources &amp; licensing</a> · Sumeripedia preview · not linked from the live site.</footer>
<script src="traditions.js" defer></script>
</body>
</html>
"""


def body() -> str:
    items_m = f"{ITEMS / 1_000_000:.1f} million"
    region_opts = "\n".join(
        f'<option value="{e(name)}">{e(name)}</option>' for name in G
    )
    tier_html = "".join(
        f"<div><b>{n}</b><span>{e(label)}</span></div>" for label, n in TIER_COUNTS
    )
    region_rows = []
    for i, name in enumerate(G):
        rows = [x for x in ROWS if x["g"] == i]
        items = sum(x["n"] for x in rows if not x["ov"] and not x["big"] and x["n"] > 0)
        best = max(score(x) for x in rows)
        analysis = sum(1 for x in rows if x["track"] != "Translation")
        region_rows.append(
            "<tr>"
            f"<td>{e(name)}</td>"
            f'<td class="num">{len(rows)}</td>'
            f'<td class="num">{"—" if items == 0 else fmt(items)}</td>'
            f'<td class="num">{analysis}</td>'
            f'<td class="num">{best}/15</td>'
            "</tr>"
        )
    bars = []
    for x in TOP:
        sc = score(x)
        bars.append(
            "<li>"
            f'<span class="lbl">{e(x["name"])}<span class="meta">{e(G[x["g"]])}</span></span>'
            f'<span class="track" aria-hidden="true"><span style="width:{sc / 15 * 100:.1f}%"></span></span>'
            f'<span class="val">{sc}/15</span>'
            "</li>"
        )
    first_html = "".join(
        f"<li><h3>{e(title)}</h3><p>{e(detail)}</p></li>" for title, detail in FIRST
    )
    debated_rows = []
    for q, label, note in DEBATED:
        cls = CONF_CLASS[label]
        debated_rows.append(
            "<tr>"
            f"<td>{e(q)}</td>"
            f'<td><span class="confidence {cls}">{e(label)}</span></td>'
            f"<td>{e(note)}</td>"
            "</tr>"
        )
    table_rows = []
    for x in ROWS:
        sc = score(x)
        table_rows.append(
            "<tr "
            f'data-region="{e(G[x["g"]])}" data-g="{x["g"]}" data-n="{x["n"]}" data-size="{x["n"] if x["n"] > 0 else ""}" data-score="{sc}">'
            f"<td>{e(x['name'])}</td>"
            + td(e(x["dates"]), "overview")
            + td(e(x["status"]), "overview")
            + td(e(size_label(x)), "overview", "size")
            + td(e(x["corpus"]), "overview")
            + td(e(x["untr"]), "overview")
            + td(e(x["track"]), "overview")
            + td(f"{sc}/15", "overview", "num")
            + td(e(x["sc"]), "data")
            + td(e(x["corpora"]), "data")
            + td(e(x["lic"]), "data")
            + td(refs_html(x), "data")
            + td(str(x["b"]), "ratings", "num")
            + td(str(x["o"]), "ratings", "num")
            + td(str(x["s"]), "ratings", "num")
            + td(f"{sc}/15", "ratings", "num")
            + "</tr>"
        )
    src_items = []
    for i, k in enumerate(USED, start=1):
        title, site, href = SRC[k]
        if href:
            link = f'<a href="{e(href)}">{e(title)}</a>'
        else:
            link = e(title)
        src_items.append(
            f'<li id="src-{i}"><span class="n">{i}.</span> {link}'
            f' <span class="site">— {e(site)}</span></li>'
        )

    lede = (
        "A survey of writing traditions from the first cities of Sumer to around 1450, "
        f"when printing with movable type took hold in Europe. It covers {len(ROWS)} traditions "
        f"in {len(G)} regions, with estimates of how much survives, how much remains unedited, "
        "and how freely the texts can be read today."
    )
    items_sentence = (
        f"Holdings counted in the table come to about {items_m} items, mixing tablets, fragments, "
        "inscriptions and manuscripts (estimate). A separate estimate of ten million manuscripts "
        "in India, of all languages and periods, sits outside that total: it is a count of physical "
        "copies, not of untranslated works."
    )
    return f"""<main class="static-main wide art-wrap">
  <div class="crumbs"><a href="/t/index.html">Research</a> › <a href="index.html">Sumeripedia</a> › <strong>Written traditions from Sumer to Gutenberg</strong></div>
  <article class="article traditions-page" data-view="overview">
    <h1>Written traditions from Sumer to Gutenberg</h1>
    <p class="lede">{e(lede)}</p>

    <ul class="traditions-toc">
      <li><a href="#summary">Summary</a></li>
      <li><a href="#first-look">A first look</a></li>
      <li><a href="#size">How big it is</a></li>
      <li><a href="#ratings">Highest ratings</a></li>
      <li><a href="#table">Full breakdown</a></li>
      <li><a href="#debated">Where scholars differ</a></li>
      <li><a href="#method">How the ratings work</a></li>
      <li><a href="#limits">Limits of the figures</a></li>
      <li><a href="#sources">Sources</a></li>
    </ul>

    <h2 id="summary">Summary</h2>
    <div class="traditions-stats">
      <div><b>{len(ROWS)}</b><span>Traditions · {len(G)} regions</span></div>
      <div><b>{items_m}</b><span>Sourced items, mixed units (est.)</span></div>
      <div><b>10 million</b><span>Manuscripts in India, all periods (est.)</span></div>
      <div><b>{TRACK_N['Translation']} / {TRACK_N['Both']} / {TRACK_N['Analysis']}</b><span>Translation / both / analysis</span></div>
    </div>
    <p>{e(items_sentence)}</p>
    <p class="traditions-note"><strong>Where the unread material is richest.</strong> Readable scripts with large unpublished holdings and open digital corpora stand out: Greek papyri, Egyptian and Demotic, Hittite, and Ge'ez. Undeciphered scripts often survive in the hundreds or thousands of texts, enough for the study of signs and sequences, but not for translation.</p>

    <h2 id="first-look">A first look</h2>
    <ol class="traditions-first">
      {first_html}
    </ol>
    <p>Sanskrit manuscripts, Arabic texts, medieval Greek and Latin manuscripts, and the Cairo Geniza are among the largest holdings. They appear in the table below.</p>

    <h2 id="size">How big it is</h2>
    <div class="traditions-tiers">{tier_html}</div>
    <p>Traditions by sourced item count. {NO_COUNT} traditions have no count in the sources reviewed, {NON_ITEM} are counted in words, sentences or glyphs and left out of the bands, and {OV_N} sit inside larger holdings counted once elsewhere. The ten-million Indian manuscript estimate is listed separately and is not included in these bands.</p>
    <div class="traditions-table-wrap">
    <table class="traditions-table" style="min-width:32rem">
      <thead>
        <tr>
          <th>Region</th>
          <th class="num">Traditions</th>
          <th class="num">Sourced items</th>
          <th class="num">Analysis or both</th>
          <th class="num">Best rating</th>
        </tr>
      </thead>
      <tbody>
        {''.join(region_rows)}
      </tbody>
    </table>
    </div>
    <div class="traditions-props">
      <div><span class="k">Translation track</span><span class="v">{TRACK_N['Translation']} traditions, {fmt(TRACK_ITEMS['Translation'])} sourced items</span></div>
      <div><span class="k">Both tracks</span><span class="v">{TRACK_N['Both']} traditions, {fmt(TRACK_ITEMS['Both'])} sourced items</span></div>
      <div><span class="k">Analysis track</span><span class="v">{TRACK_N['Analysis']} traditions, {fmt(TRACK_ITEMS['Analysis'])} sourced items</span></div>
    </div>

    <h2 id="ratings">Highest Unread Atlas ratings</h2>
    <p>These are editorial ratings by Unread Atlas, out of 15, combining backlog, open access and story. They are judgments, not measurements.</p>
    <ul class="traditions-bars">
      {''.join(bars)}
    </ul>

    <h2 id="table">Full breakdown</h2>
    <p>Filter by region, change the column group, or re-sort. Each source number matches the Sources list.</p>
    <div class="traditions-controls">
      <label>Region
        <select id="trad-region">
          <option value="all" selected>All regions</option>
          {region_opts}
        </select>
      </label>
      <div>
        <span class="k" style="display:block;font-size:.75rem;letter-spacing:.04em;text-transform:uppercase;color:var(--text-faint);margin-bottom:.25rem">Columns</span>
        <div class="traditions-seg" role="group" aria-label="Column group">
          <button type="button" data-set-view="overview" aria-pressed="true">Overview</button>
          <button type="button" data-set-view="data" aria-pressed="false">Data and licenses</button>
          <button type="button" data-set-view="ratings" aria-pressed="false">Ratings</button>
        </div>
      </div>
      <div>
        <span class="k" style="display:block;font-size:.75rem;letter-spacing:.04em;text-transform:uppercase;color:var(--text-faint);margin-bottom:.25rem">Sort</span>
        <div class="traditions-seg" role="group" aria-label="Sort order">
          <button type="button" data-set-sort="rating" aria-pressed="true">Rating</button>
          <button type="button" data-set-sort="region" aria-pressed="false">Region order</button>
          <button type="button" data-set-sort="size" aria-pressed="false">Size</button>
        </div>
      </div>
    </div>
    <p class="traditions-count">{len(ROWS)} traditions shown.</p>
    <p class="traditions-sortnote">The Size column sorts by item count, using the midpoint of a range. Rows with no count, and rows counted in words, sentences or glyphs, stay at the end in either direction. The unit is shown in each cell.</p>
    <div class="traditions-table-wrap">
    <table class="traditions-table" id="trad-table">
      <thead>
        <tr>
          <th>Tradition</th>
          <th data-view="overview">Dates</th>
          <th data-view="overview">Status</th>
          <th data-view="overview" class="size" aria-sort="none"><button type="button" class="th-sort" data-set-sort="size">Size</button></th>
          <th data-view="overview">Corpus notes</th>
          <th data-view="overview">Untranslated or unedited</th>
          <th data-view="overview">Track</th>
          <th data-view="overview" class="num">Rating</th>
          <th data-view="data">Scripts and languages</th>
          <th data-view="data">Digital corpora and formats</th>
          <th data-view="data">License</th>
          <th data-view="data">Sources</th>
          <th data-view="ratings" class="num">Backlog</th>
          <th data-view="ratings" class="num">Open access</th>
          <th data-view="ratings" class="num">Story</th>
          <th data-view="ratings" class="num">Rating</th>
        </tr>
      </thead>
      <tbody>
        {''.join(table_rows)}
      </tbody>
    </table>
    </div>

    <h2 id="debated">Where scholars differ</h2>
    <div class="traditions-table-wrap">
    <table class="traditions-table" style="min-width:28rem">
      <thead>
        <tr><th>Question</th><th>Label</th><th>Note</th></tr>
      </thead>
      <tbody>
        {''.join(debated_rows)}
      </tbody>
    </table>
    </div>

    <h2 id="method">How the ratings work</h2>
    <p>Each tradition receives three Unread Atlas editorial ratings, from 0 to 5. The overall rating is their sum, out of 15.</p>
    <div class="traditions-props">
      <div><span class="k">Backlog (0–5)</span><span class="v">The size of the untranslated or unedited material. For undeciphered scripts, the amount of data still unexamined.</span></div>
      <div><span class="k">Open access (0–5)</span><span class="v">5 is a confirmed Creative Commons license with downloadable structured data. 3 is freely viewable, with a license not yet confirmed. 2 is unknown. 1 is copyrighted or restricted.</span></div>
      <div><span class="k">Story (0–5)</span><span class="v">How strong the human story is, and how well the tradition connects to existing Atlas articles.</span></div>
      <div><span class="k">Overall rating</span><span class="v">Backlog plus open access plus story, out of 15. The scores are editorial judgments, not measurements.</span></div>
      <div><span class="k">Translation track</span><span class="v">Scripts that can be read, so editions and translations are possible.</span></div>
      <div><span class="k">Analysis track</span><span class="v">Undeciphered scripts, studied through sign statistics, sequence patterns and comparison with known systems.</span></div>
      <div><span class="k">Both</span><span class="v">Partly read scripts: translate the secure passages, and analyse the rest.</span></div>
    </div>

    <h2 id="limits">Limits of the figures</h2>
    <ul class="limits">
      <li>Items are tablets, fragments, inscriptions, manuscripts and codices counted together, so totals show order of magnitude only.</li>
      <li>Rows marked unknown had no size in the sources reviewed. Rows marked “about” are estimates. Where a count covers only part of a tradition, such as one library or one archive, the Size cell says so. Licenses marked unknown were not confirmed in the sources reviewed.</li>
      <li>Size sorts by item count, using the midpoint of a range. Counts in words, sentences or glyphs are shown but not ranked against items.</li>
      <li>The ten million figure for India is the National Mission for Manuscripts estimate for all manuscripts in the country, across all languages and periods. Most are copies, and most have not been catalogued or digitized.</li>
      <li>Several rows run past 1450: Timbuktu, Aztec codices, Sanskrit copies, Ge'ez manuscripts and Rongorongo.</li>
      <li>Not yet listed: Old Turkic runiform inscriptions, Samaritan texts and Caucasian Albanian.</li>
      <li>Estimates are marked est. Everything else is the figure stated in the linked source. Figures were checked in December 2026.</li>
    </ul>

    <h2 id="sources">Sources</h2>
    <ul class="traditions-sources">
      {''.join(src_items)}
    </ul>
  </article>
</main>
"""


def main() -> None:
    html_out = CHROME_HEAD + body() + CHROME_FOOT
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html_out, encoding="utf-8")
    print(f"wrote {OUT} ({len(html_out):,} bytes, {len(ROWS)} traditions, {len(USED)} sources)")


if __name__ == "__main__":
    main()
