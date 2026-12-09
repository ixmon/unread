# Written traditions survey

Source for the Atlas page at `/atlas/traditions/` (preview: `/preview/atlas/traditions/`).

- `data.py` holds the tradition rows and numbered sources.
- `build_article.py` writes `content/articles/traditions.html`.
- Page-local assets: `content/assets/traditions.css` and `traditions.js`.
- `build_atlas.py` treats `traditions` as a special page, like `sources`.

Regenerate the article body after editing the data:

    python3 scripts/atlas/traditions/build_article.py

Preview builds should use `--root /preview/atlas/ --noindex` and must not write into the dirty `web/atlas/` tree.
