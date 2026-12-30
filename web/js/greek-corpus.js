/* Local Greek papyrus slice: catalog, reader texts, and search.
 * Cuneiform catalog and /api/search stay on their existing paths. */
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

  async function loadSlice(dataBase) {
    const base = (dataBase || "data") + "/greek";
    const catalog = await loadJson(base + "/catalog.json");
    if (!catalog || !Array.isArray(catalog.items)) return null;
    const search = (await loadJson(base + "/search.json")) || { items: [] };
    const manifest = (await loadJson(base + "/texts/manifest.json")) || [];
    return { base, catalog, search, manifest };
  }

  async function loadText(slice, id) {
    if (!slice) return null;
    const item = (slice.catalog.items || []).find((x) => x.id === id);
    const man = (slice.manifest || []).find((x) => x.id === id);
    if (!item && !man) return null;
    const file = fileFor(id, item || man);
    return loadJson(slice.base + "/texts/" + encodeURIComponent(file) + ".json");
  }

  function norm(s) {
    return String(s || "").toLowerCase();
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
      if (!q) return true;
      const hay = norm([row.id, row.designation, "tm " + (row.tm_id || ""), row.greek, row.english].join(" "));
      const tm = String(query || "").trim().match(/^(?:tm[:\s]*)(\d+)$/i);
      if (tm && String(row.tm_id) === tm[1]) return true;
      return hay.includes(q);
    });
  }

  function chunkHtml(chunk, escapeHtml) {
    const label = escapeHtml(chunk.label || LABEL);
    const note = chunk.loop_flag
      ? `<p class="greek-loop-note">${escapeHtml(chunk.note || LOOP_NOTE)}</p>`
      : "";
    const body = chunk.hidden || !chunk.text
      ? `<p class="greek-chunk-hidden">${escapeHtml(chunk.note || "Machine English for this chunk is hidden.")}</p>`
      : `<p class="en-text greek-chunk-text">${escapeHtml(chunk.text)}</p>`;
    const idx = Number(chunk.chunk_idx);
    const count = Number(chunk.chunk_count);
    const where =
      Number.isFinite(idx) && Number.isFinite(count) && count > 1
        ? `<span class="greek-chunk-idx">Chunk ${idx + 1} of ${count}</span>`
        : "";
    return `<section class="greek-mt-chunk">${where}<p class="greek-mt-label">${label}</p>${note}${body}</section>`;
  }

  root.UnreadGreekCorpus = {
    LABEL,
    LOOP_NOTE,
    loadSlice,
    loadText,
    searchSlice,
    chunkHtml,
    fileFor,
  };
})(typeof window !== "undefined" ? window : globalThis);
