# Atlas Encyclopedia

Encyclopedia section of Unread Atlas, served at `https://unreadatlas.com/atlas/`. The visible name is `brand` in `atlas.json`, and the nav label is `nav_label`.

## Layout

- `atlas.json` holds the data:
  - brand and nav label;
  - traditions and eras;
  - the type tree;
  - every article: slug, label, list kind, blurb, tradition, eras, type path, and optional `kind: topic` with `cultures`;
  - collections and extra search entries.
  - `_doc` explains each field and the slug rule.
- `content/articles/<slug>.html` holds the article bodies (plus `sources.html`). `content/root-template.html` is the root page (lede, search, Featured). `content/love-texts/` holds the Akkadian love texts collection. `content/assets/` holds `spedia.css`, `media.json` and the media viewer.
- `web/atlas/` is the built site. `media/` lives only there (and in `content/assets/media` on a staging copy).
- `build_atlas.py` writes:
  - one page per article at `<root><slug>/`;
  - listing pages for every type, tradition, tradition × type, era and era × type that has articles, with 20 articles per page and `page-N/` for the rest;
  - `collections/` and `sources/`;
  - the root page, which shows Featured plus Traditions, Eras, Types and Collections.
  It also rewrites every relative link to an absolute `<root>` URL and stops on any link it cannot map, a slug clash, or a leftover old name.
- `legacy-hash.js` sends old `#type-…` links on the root to the new listing pages.
- `check_links.py OUT ROOT [--live]` checks a build offline. `crawl.py START_PATH` crawls the deployed pages.
- `scripts/build_site.py` copies `web/atlas`. `scripts/build_seo_pages.py` writes `sitemap-atlas.xml`, leaving out the `page-N/` pages.

## Build

    python3 scripts/atlas/build_atlas.py --root /atlas/ --out web/atlas            # live tree (keeps web/atlas/media)
    python3 scripts/atlas/build_atlas.py --root /preview/atlas/ --out /tmp/atlas-preview --noindex
    python3 scripts/atlas/check_links.py web/atlas /atlas/

A preview build adds `noindex`. Its header keeps the static nav, pointing at the preview root.

## URLs

Type listings use the type's own id as one flat segment (`/atlas/gods/`, `/atlas/old-babylonian/gods/`), so type ids must be unique across the whole tree and distinct from article slugs, traditions and eras. The build fails on any clash. Slug rule: plain name, tradition suffix only on a clash (`hermes-greek`). Eras run oldest first, starting with `prehistoric`.

Directory URLs (`/atlas/enki-ea/`) are served by the CloudFront function. The form without the trailing slash (`/atlas/enki-ea`) is not handled.

## Content rules

- Credit and link every source. Mark uncertain readings: likely, debated, long shot.
- Quote only openly licensed text (CC BY-SA, public domain). Do not quote ETCSL, eBL, SEAL, AkkLove or Wasserman edition text.
- Tablet text comes only from sources the publish policy allows.

`one-off/` keeps the content pass made before launch, and the swap script that moved the live section from `/sumeripedia/` to `/atlas/`.
