/* Reader helpers for Greek Leiden sigla, non-CDLI identifiers, and licence badges.
 * Safe to load on the cuneiform reader: nothing runs until a caller asks. */
(function (root) {
  "use strict";

  const ID_PATTERNS = [
    { scheme: "cdli", re: /^P\d+$/i },
    { scheme: "museum", re: /^(?:K|BM|MLC|VAT|AO|Sm)\.?\s*\d+/i },
    { scheme: "tm", re: /^TM[:\s]*\d+$/i },
    { scheme: "cts-urn", re: /^urn:cts:/i },
    { scheme: "tlg", re: /^tlg\d{4}(?:\.tlg\d{3})?/i },
    { scheme: "isicily", re: /^ISic\d+$/i },
    { scheme: "ldab", re: /^LDAB\s*\d+$/i },
    { scheme: "dclp", re: /^DCLP\s*\d+$/i },
    { scheme: "edr", re: /^EDR\d+$/i },
    { scheme: "edh", re: /^EDH[:\s]?\w+/i },
  ];

  function parseIdentifier(raw) {
    const value = String(raw || "").trim();
    for (const p of ID_PATTERNS) {
      if (p.re.test(value)) return { scheme: p.scheme, value };
    }
    return value ? { scheme: "unknown", value } : null;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }

  /** Render a Leiden-style line to HTML. Does not invent restorations. */
  function renderLeiden(line) {
    let s = escapeHtml(line);
    s = s.replace(/\[([^\]]*)\]/g, '<span class="leiden-restored" title="restoration">[$1]</span>');
    s = s.replace(/⟨([^⟩]*)⟩/g, '<span class="leiden-added" title="addition">⟨$1⟩</span>');
    s = s.replace(/\{([^}]*)\}/g, '<span class="leiden-deleted" title="deletion">{$1}</span>');
    s = s.replace(/\(([^)]+)\)/g, '<span class="leiden-expanded" title="expansion">($1)</span>');
    // Combining underdot already in the text; wrap dotted letters for CSS.
    s = s.replace(/(\S)\u0323/g, '<span class="leiden-underdot">$1\u0323</span>');
    s = s.replace(/\b(sic|corr|orig|reg)\b/gi, '<span class="leiden-ed">$1</span>');
    return s;
  }

  function licenseClass(license) {
    const lic = String(license || "").toUpperCase();
    if (!lic || lic === "UNKNOWN") return "unknown";
    if (lic.includes("NC")) return "nc";
    if (lic.includes("ND")) return "nd";
    if (lic.includes("SA")) return "by-sa";
    if (lic.startsWith("CC-BY") || lic.startsWith("CC BY")) return "by";
    if (lic.includes("CC0") || lic.includes("PUBLIC")) return "pd";
    return "custom";
  }

  function canDisplay(rights) {
    const use = (rights && rights.use) || [];
    const cls = licenseClass(rights && rights.license);
    if (cls === "nc" || cls === "nd" || cls === "unknown") return use.includes("display") && cls !== "nc";
    return use.includes("display");
  }

  function evalOnly(rights) {
    const use = (rights && rights.use) || [];
    return use.includes("eval") && !use.includes("display") && !use.includes("train");
  }

  function licenseBadge(rights) {
    const lic = (rights && rights.license) || "unknown";
    const cls = licenseClass(lic);
    const evalMark = evalOnly(rights) ? " · eval only" : "";
    const display = canDisplay(rights) ? "" : " · not for display";
    return `<span class="lic-badge lic-${cls}" title="${escapeHtml(lic)}">${escapeHtml(lic)}${evalMark}${display}</span>`;
  }

  root.UnreadGreekReader = {
    parseIdentifier,
    renderLeiden,
    licenseClass,
    canDisplay,
    evalOnly,
    licenseBadge,
  };
})(typeof window !== "undefined" ? window : globalThis);
