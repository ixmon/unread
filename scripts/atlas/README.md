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

    python3 scripts/atlas/build_atlas.py --root /atlas/ --out web/atlas --sitemap /tmp/sitemap-atlas.xml   # live tree (keeps web/atlas/media)
    python3 scripts/atlas/build_atlas.py --root /preview/atlas/ --out /tmp/atlas-preview --noindex
    python3 scripts/atlas/build_atlas.py --root /atlas/ --out web/atlas --only-root --featured-date YYYY-MM-DD
    python3 scripts/atlas/check_links.py web/atlas /atlas/

Daily Featured rotation (rebuilds only the home page from a clean source, preview prefix by default). Run on Spark:

    python3 scripts/atlas/publish_featured_home.py --preview
    python3 scripts/atlas/publish_featured_home.py --promote-live   # live /atlas/; do not run without an explicit OK

Featured: a build without `--featured-date` shows the live picks pinned in `atlas.json` (`featured.slugs`, optional `featured.blurbs` card text), so a full build reproduces the live root. `--featured-date` gives the date-seeded picks. `--promote-live` writes the promoted picks back into `featured.slugs`; commit that change. Preview runs write only under `work/featured-home/`, never `web/atlas/`.

The Traditions section of the root leads with a tile for the written-traditions survey (`/atlas/traditions/`, count from `traditions/data.py`).

A preview build adds `noindex`. Its header keeps the static nav, pointing at the preview root.

## URLs

Type listings use the type's own id as one flat segment (`/atlas/gods/`, `/atlas/old-babylonian/gods/`), so type ids must be unique across the whole tree and distinct from article slugs, traditions and eras. The build fails on any clash. Slug rule: plain name, tradition suffix only on a clash (`hermes-greek`). Eras run oldest first, starting with `prehistoric`.

Directory URLs (`/atlas/enki-ea/`) are served by the CloudFront function. The form without the trailing slash (`/atlas/enki-ea`) is not handled.

## Content rules

- Credit and link every source. Mark uncertain readings: likely, debated, long shot.
- Whenever an article quotes or paraphrases Unread Atlas machine English, label that use every time as a machine draft, kept visually and textually separate from human translation credits. Use this wording, with the model version looked up from that tablet’s model rows in `corpus.sqlite` (the October 2026 pass is `d871547`): “Machine draft: Unread Atlas ATF-to-English model (version <ver>), not reviewed by a specialist,” linked to [the model card](https://huggingface.co/montycrypto/atf-to-english) and to the tablet’s Atlas page. Human translations keep their own credits (for example ORACC CC BY-SA). Markup:

      <span class="machine-draft">Machine draft: Unread Atlas ATF-to-English model (version d871547), not reviewed by a specialist. <a href="https://huggingface.co/montycrypto/atf-to-english">Model card</a> · <a href="/t/P000000.html">P000000</a></span>
- Quote only openly licensed text (CC BY-SA, public domain). Do not quote ETCSL, eBL, SEAL, AkkLove or Wasserman edition text.
- Tablet text comes only from sources the publish policy allows.

`one-off/` keeps the content pass made before launch, and the swap script that moved the live section from `/sumeripedia/` to `/atlas/`.

## Release on a tag

`.github/workflows/release-atlas.yml` runs when a `v*` tag is pushed. It builds from the committed repo (`web/atlas/media` is copied into the build dir first), fails on any missing link (`check_links.py` exits 1), then `release_atlas.py` compares the build with the live bucket by MD5/ETag and uploads only new or changed files under `atlas/` plus `sitemap-atlas.xml`, with the live Content-Type and Cache-Control. It never deletes and never touches `preview/`. Sitemap dates: each URL keeps its live `<lastmod>` unless its page is new or changed in the release, so an unchanged site uploads nothing. Invalidations are explicit paths (`/dir/` and `/dir/index.html`), 500 per request, no wildcards.

- **Release:** `git tag vX.Y.Z && git push origin vX.Y.Z`
- **Dry run:** `git tag vX.Y.Z-dryrun && git push origin vX.Y.Z-dryrun`. A `v*` tag ending in `-dryrun` signs in, builds, link-checks and prints the plan, but uploads and invalidates nothing.
- **Manual run** (Actions > Release Atlas > Run workflow): builds and link-checks only. The AWS role trusts tag runs only (`repo:ixmon@6829763/unread@1404964917:ref:refs/tags/v*`), so the AWS steps are skipped.
- **Dry run enforced twice:** the workflow's release step (upload and invalidate) is skipped when `github.ref_name` ends in `-dryrun`, and a separate plan-only step (`--dry-run`) runs instead. `release_atlas.py` also forces `--dry-run` when `GITHUB_REF_NAME` ends in `-dryrun` and refuses any S3 put or invalidation on such a ref. Test: `python3 scripts/atlas/tests/test_release_dryrun.py`.
- **Tag must be on main:** every tag, dry-run tags included, must point at a commit on main. The workflow file that runs comes from the tagged commit, so a tag off main could carry an edited workflow; requiring main keeps that from happening.

The role is `arn:aws:iam::474665692465:role/unread-atlas-github-release` (us-east-2).
