/* Script / query detection for Unread Atlas search.
 * Cuneiform glyphs stay ATF; Unicode Greek is Greek; everything else keeps the
 * existing English vs ATF heuristics in the caller.
 * Classic script: window.UnreadQueryDetect. */
(function (root) {
  "use strict";

  const CUNEI = /[\u{12000}-\u{1254F}\u{100000}-\u{10FFFF}]/u;
  const GREEK = /[\u0370-\u03FF\u1F00-\u1FFF]/;
  const ID_RE = /^(?:P\d+|Q\d+|X\d+|BM\.?\s*\d+|K\.?\s*\d+|MLC\.?\s*\d+|VAT\s*\d+|AO\s*\d+|Sm\.?\s*\d+|TM[:\s]*\d+|tm:\d+|ISic\d+|urn:cts:[A-Za-z0-9:._-]+|tlg\d{4}(?:\.tlg\d{3})?(?:\.[A-Za-z0-9._-]+)?)$/i;

  function detectScript(text) {
    const s = String(text || "");
    if (CUNEI.test(s)) return "cuneiform";
    if (GREEK.test(s)) return "greek";
    return "latin";
  }

  function looksLikeId(text) {
    return ID_RE.test(String(text || "").trim());
  }

  /** Search scope for browse auto-detect. Greek uses "all" so a cuneiform-only API is not asked for in=en. */
  function searchScope(text, atfHint) {
    const script = detectScript(text);
    if (script === "cuneiform") return "atf";
    if (script === "greek") return "all";
    if (atfHint) return "atf";
    return "en";
  }

  root.UnreadQueryDetect = { CUNEI, GREEK, ID_RE, detectScript, looksLikeId, searchScope };
})(typeof window !== "undefined" ? window : globalThis);
