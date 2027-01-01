/* Local Greek papyrus slice: catalog, reader texts, and search.
 * Cuneiform catalog and /api/search stay on their existing paths.
 *
 * Full-set layout (greek-index/1):
 *   data/greek/index.json          slim metadata list, loaded on first load
 *   data/greek/search-shards/NN.json  search rows, loaded only when someone searches
 *   data/greek/texts/<file>.json   one reader record per papyrus
 * Older layout (144-papyrus sample): catalog.json + search.json + texts/manifest.json.
 * The reader uses index.json when it exists and falls back to the older layout. */
(function (root) {
  "use strict";

  const LABEL =
    "Machine draft: Unread Atlas Greek LoRA v1 (Qwen3-4B-Base, step 4000), not reviewed by a specialist";
  const LOOP_NOTE = "Machine output was cut at a repetition.";

  function fileFor(id, item) {
    if (item && item.file) return item.file;
    return String(id || "").replace(/[^A-Za-z0-9._-]+/g, "-");
  }

  async function loadJson(url) {
    const res = await fetch(url);
    if (!res.ok) return null;
    return res.json();
  }

  /* Same as shard_for() in scripts/pipeline/import_papyri_mt.py: FNV-1a 32-bit mod shards. */
  function shardFor(id, shards) {
    const bytes = new TextEncoder().encode(String(id || ""));
    let h = 0x811c9dc5;
    for (let i = 0; i < bytes.length; i++) {
      h ^= bytes[i];
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h % shards;
  }

  /* Share one slice per data base. The catalogue load and the list search can both
   * ask for the slice while the first request is still in flight; without sharing,
   * each got its own object, the search shards were loaded into one of them, and
   * the list search then read the other one, whose search rows were still empty. */
  const sliceLoads = new Map();
  function loadSlice(dataBase) {
    const key = String(dataBase || "data");
    const cached = sliceLoads.get(key);
    if (cached && cached.fetchRef !== root.fetch) sliceLoads.delete(key);
    if (!sliceLoads.has(key)) {
      const realFetch = root.fetch;
      const p = loadSliceUncached(key);
      p.fetchRef = realFetch;
      sliceLoads.set(key, p);
      const drop = () => { if (sliceLoads.get(key) === p) sliceLoads.delete(key); };
      p.then((v) => { if (!v) drop(); }, drop);
    }
    return sliceLoads.get(key);
  }

  async function loadSliceUncached(dataBase) {
    const base = (dataBase || "data") + "/greek";
    const index = await loadJson(base + "/index.json");
    if (index && Array.isArray(index.items)) {
      const cfg = index.search || {};
      return {
        base,
        layout: "index",
        catalog: index,
        search: { items: [] },
        manifest: [],
        shards: Number(cfg.shards) || 64,
        shardPath: cfg.path || "search-shards",
        _shardCache: new Map(),
        _byId: null,
      };
    }
    const catalog = await loadJson(base + "/catalog.json");
    if (!catalog || !Array.isArray(catalog.items)) return null;
    const search = (await loadJson(base + "/search.json")) || { items: [] };
    const manifest = (await loadJson(base + "/texts/manifest.json")) || [];
    return { base, layout: "legacy", catalog, search, manifest };
  }

  function byId(slice) {
    if (!slice._byId) {
      slice._byId = new Map();
      for (const it of slice.catalog.items || []) slice._byId.set(it.id, it);
    }
    return slice._byId;
  }

  async function loadText(slice, id) {
    if (!slice) return null;
    if (slice.layout === "index") {
      // Open the record directly from the id; the file name follows from the id.
      if (!/^tm:/i.test(String(id || "")) && !byId(slice).has(id)) return null;
      const item = byId(slice).get(id);
      const file = fileFor(id, item);
      return loadJson(slice.base + "/texts/" + encodeURIComponent(file) + ".json");
    }
    const item = (slice.catalog.items || []).find((x) => x.id === id);
    const man = (slice.manifest || []).find((x) => x.id === id);
    if (!item && !man) return null;
    const file = fileFor(id, item || man);
    return loadJson(slice.base + "/texts/" + encodeURIComponent(file) + ".json");
  }

  async function loadShard(slice, n) {
    if (slice._shardCache.has(n)) return slice._shardCache.get(n);
    const name = String(n).padStart(2, "0") + ".json";
    const p = loadJson(slice.base + "/" + slice.shardPath + "/" + name).then((d) => (d && d.items) || []);
    slice._shardCache.set(n, p);
    return p;
  }

  /* Load search rows on demand. With an id, only that id's shard is fetched. */
  async function ensureSearch(slice, id) {
    if (!slice || slice.layout !== "index") return slice;
    if (id) {
      await loadShard(slice, shardFor(id, slice.shards));
      return slice;
    }
    if (!slice._allSearch) {
      slice._allSearch = Promise.all(
        Array.from({ length: slice.shards }, (_, n) => loadShard(slice, n))
      ).then((parts) => {
        slice.search = { items: [].concat(...parts) };
        return slice.search;
      });
    }
    await slice._allSearch;
    return slice;
  }

  /* Search normalization: NFD, drop combining marks (Greek accents, breathings,
   * iota subscript; Latin accents too), lowercase, fold final sigma to sigma. */
  function norm(s) {
    return String(s || "")
      .normalize("NFD")
      .replace(/\p{M}+/gu, "")
      .toLowerCase()
      .replace(/\u03c2/g, "\u03c3");
  }

  /* Period facet key, same folding as periodFacetKey() in app.js for plain labels. */
  function periodKey(p) {
    if (!p) return "";
    return String(p)
      .replace(/\s*\((?:ca\.|c\.)?[^)]*\d[^)]*\)\s*/g, " ")
      .replace(/\s+/g, " ")
      .replace(/\?+\s*$/, "")
      .replace(/\.$/, "")
      .trim();
  }

  function searchSlice(slice, query, filters) {
    if (!slice) return [];
    const q = norm(query).trim();
    const f = filters || {};
    const rows = slice.search.items || [];
    return rows.filter((row) => {
      if (f.tradition && row.tradition !== f.tradition) return false;
      if (f.recordType && (row.record_type || "artifact") !== f.recordType) return false;
      if (f.language && row.language !== f.language && f.language !== "grc") return false;
      if (f.genre && row.genre !== f.genre) return false;
      // Period and site live on the slim index item, not on the search row.
      if ((f.period && f.period !== "__custom__") || f.site) {
        const item = byId(slice).get(row.id) || {};
        if (f.period && f.period !== "__custom__" && periodKey(item.period) !== f.period) return false;
        if (f.site && item.site !== f.site && item.provenience !== f.site) return false;
      }
      if (!q) return true;
      const hay = norm([row.id, row.designation, "tm " + (row.tm_id || ""), row.greek, row.english].join(" "));
      const tm = String(query || "").trim().match(/^(?:tm[:\s]*)(\d+)$/i);
      if (tm && String(row.tm_id) === tm[1]) return true;
      return hay.includes(q);
    });
  }

  function englishHtml(text, escapeHtml) {
    const segments = Array.isArray(text && text.english_segments) ? text.english_segments : [];
    if (segments.length) {
      const body = segments
        .filter((seg) => seg && seg.text)
        .map((seg) => '<div class="greek-en-seg" data-g="' + escapeHtml(String(seg.align)) + '"><span class="greek-en-text">' + escapeHtml(seg.text) + "</span></div>")
        .join("");
      return '<div class="english-prose greek-text greek-parallel">' + body + "</div>";
    }
    const plain = String((text && text.english) || "").trim();
    if (!plain) return "";
    return '<div class="english-prose greek-text"><p class="en-text">' + escapeHtml(plain) + "</p></div>";
  }

  root.UnreadGreekCorpus = {
    LABEL,
    LOOP_NOTE,
    loadSlice,
    loadText,
    ensureSearch,
    searchSlice,
    periodKey,
    englishHtml,
    fileFor,
    shardFor,
    norm,
  };
})(typeof window !== "undefined" ? window : globalThis);
