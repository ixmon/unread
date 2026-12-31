// Greek Unicode detection, identifier hooks, Leiden rendering, licence guardrails.
// Run: node scripts/test_greek_query_detect.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createContext, runInContext } from "node:vm";
import { fileURLToPath } from "node:url";

function load(rel) {
  const src = readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");
  const sandbox = createContext({ window: {}, globalThis: {} });
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  runInContext(src, sandbox);
  return sandbox;
}

const detect = load("../web/js/query-detect.js").UnreadQueryDetect;
assert.equal(detect.detectScript("barley"), "latin");
assert.equal(detect.detectScript("kasz"), "latin");
assert.equal(detect.detectScript("𒁉"), "cuneiform");
assert.equal(detect.detectScript("μῆνιν ἄειδε θεά"), "greek");
assert.equal(detect.detectScript("ἀγαθός"), "greek");
assert.equal(detect.searchScope("μῆνιν"), "all");
assert.equal(detect.searchScope("𒁉"), "atf");
assert.equal(detect.searchScope("barley"), "en");
assert.equal(detect.looksLikeId("P262784"), true);
assert.equal(detect.looksLikeId("K.3375"), true);
assert.equal(detect.looksLikeId("BM 12345"), true);
assert.equal(detect.looksLikeId("TM 12345"), true);
assert.equal(detect.looksLikeId("tm:3579"), true);
assert.equal(detect.looksLikeId("ISic0001"), true);
assert.equal(detect.looksLikeId("urn:cts:greekLit:tlg0012.tlg001"), true);
assert.equal(detect.looksLikeId("tlg0012.tlg001"), true);
assert.equal(detect.looksLikeId("barley"), false);

const reader = load("../web/js/greek-reader.js").UnreadGreekReader;
assert.equal(reader.parseIdentifier("P262784").scheme, "cdli");
assert.equal(reader.parseIdentifier("TM 99").scheme, "tm");
assert.equal(reader.parseIdentifier("tm:3579").scheme, "tm");
assert.equal(reader.parseIdentifier("urn:cts:greekLit:tlg0012.tlg001").scheme, "cts-urn");
assert.equal(reader.parseIdentifier("ISic0001").scheme, "isicily");
const html = reader.renderLeiden("αβ̣[γ]⟨δ⟩{ε}(ζ) sic");
assert.match(html, /leiden-underdot/);
assert.match(html, /leiden-restored/);
assert.match(html, /leiden-added/);
assert.match(html, /leiden-deleted/);
assert.match(html, /leiden-expanded/);
assert.match(html, /leiden-ed/);
assert.equal(reader.canDisplay({ license: "CC-BY-NC-4.0", use: ["eval", "link"] }), false);
assert.equal(reader.canDisplay({ license: "CC-BY-4.0", use: ["display"] }), true);
assert.equal(reader.evalOnly({ license: "unknown", use: ["eval"] }), true);
assert.match(reader.licenseBadge({ license: "CC-BY-SA-4.0", use: ["display"] }), /CC-BY-SA-4.0/);

const corpus = load("../web/js/greek-corpus.js").UnreadGreekCorpus;
const rendered = corpus.englishHtml({
  english: "Horos, son of Horos",
  english_segments: [{ align: 0, text: "Horos, son of Horos" }],
  machine_label: corpus.LABEL,
}, (s) => String(s));
assert.match(rendered, /Horos, son of Horos/);
assert.match(rendered, /data-g="0"/);
assert.doesNotMatch(rendered, /Machine draft/);
assert.doesNotMatch(rendered, /Chunk /);
assert.doesNotMatch(rendered, /cut at a repetition/);

console.log("PASS greek query detection, identifiers, Leiden, licence guardrails");
