// Greek shard lookup: JS shardFor must match scripts/pipeline/import_papyri_mt.py shard_for.
// Run: node scripts/test_greek_shards.mjs
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
let ok = true;
function check(name, cond, detail = "") {
  console.log((cond ? "PASS " : "FAIL ") + name + (cond ? "" : "  -> " + detail));
  ok = ok && !!cond;
}

const ctx = { TextEncoder, console };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, "web/js/greek-corpus.js"), "utf8"), ctx);
const G = ctx.UnreadGreekCorpus;
check("greek-corpus exposes shardFor and ensureSearch", typeof G.shardFor === "function" && typeof G.ensureSearch === "function");

const ids = ["tm:1", "tm:3725", "tm:4562", "tm:10744", "tm:844356", "tm:957825", "dclp:123"];
const py = JSON.parse(execFileSync("python3", ["-c",
  "import sys, json; sys.path.insert(0, sys.argv[1]); import import_papyri_mt as imp; ids=json.loads(sys.argv[2]); print(json.dumps([[imp.shard_for(i), imp.shard_for(i, 16)] for i in ids]))",
  path.join(ROOT, "scripts/pipeline"), JSON.stringify(ids)]).toString());
const js = ids.map((i) => [G.shardFor(i, 64), G.shardFor(i, 16)]);
check("JS shard numbers equal the importer's shard numbers", JSON.stringify(js) === JSON.stringify(py), JSON.stringify({ js, py }));
check("shard numbers are in range", js.every(([a, b]) => a >= 0 && a < 64 && b >= 0 && b < 16));

// Full-set layout: index.json on load, shards only on search, record opened from the id.
const fetched = [];
const files = {
  "data/greek/index.json": { count: 2, format: "greek-index/1", search: { shards: 4, path: "search-shards" }, items: [{ id: "tm:3725", file: "tm-3725", designation: "P.Tebt. 1 89" }, { id: "tm:1", file: "tm-1" }] },
  "data/greek/texts/tm-3725.json": { id: "tm:3725", english: "Year 4" },
  "data/greek/texts/tm-999.json": { id: "tm:999", english: "direct" },
};
for (let n = 0; n < 4; n++) files["data/greek/search-shards/0" + n + ".json"] = { shard: n, items: [] };
files["data/greek/search-shards/0" + G.shardFor("tm:3725", 4) + ".json"].items.push({ id: "tm:3725", tm_id: "3725", designation: "P.Tebt. 1 89", greek: "ἔτους", english: "Year 4, from the village", tradition: "greece", language: "Greek" });
files["data/greek/search-shards/0" + G.shardFor("tm:1", 4) + ".json"].items.push({ id: "tm:1", tm_id: "1", designation: "P.Adler 2", greek: "ἀντίγραφον", english: "Copy of a contract", tradition: "greece", language: "Greek" });
ctx.fetch = async (url) => {
  fetched.push(url);
  if (url in files) return { ok: true, json: async () => files[url] };
  return { ok: false, json: async () => null };
};

const slice = await G.loadSlice("data");
check("index layout is detected", slice && slice.layout === "index" && slice.catalog.count === 2);
check("first load fetches index.json only", fetched.length === 1 && fetched[0] === "data/greek/index.json", JSON.stringify(fetched));
const rec = await G.loadText(slice, "tm:3725");
check("papyrus opens texts/<file>.json directly from the id", rec && rec.id === "tm:3725" && fetched.includes("data/greek/texts/tm-3725.json"));
const direct = await G.loadText(slice, "tm:999");
check("id missing from the index still opens its record directly", direct && direct.id === "tm:999");
check("non-Greek id not in the index is not fetched", (await G.loadText(slice, "P123")) === null);
check("no shard fetched before a search", !fetched.some((u) => u.includes("search-shards")));
await G.ensureSearch(slice);
const shardFetches = fetched.filter((u) => u.includes("search-shards"));
check("search loads every shard once", shardFetches.length === 4, JSON.stringify(shardFetches));
check("English word search finds the papyrus", G.searchSlice(slice, "village", {}).some((r) => r.id === "tm:3725"));
check("Greek word search finds the papyrus", G.searchSlice(slice, "ἀντίγραφον", {}).some((r) => r.id === "tm:1"));
// Accent-insensitive Greek search: NFD, strip marks, lowercase, final sigma -> sigma.
slice.search.items.push({ id: "tm:750", tm_id: "750", designation: "P.Cair. Zen. 1 59098", greek: "Ἱεροκλῆς Ζήνωνι χαίρειν", english: "Hierocles to Zenon, greeting.", tradition: "greece", language: "Greek" });
slice.search.items.push({ id: "tm:751", tm_id: "751", designation: "test", greek: "λόγος βασιλεύς", english: "A word", tradition: "greece", language: "Greek" });
const hitIds = (q) => G.searchSlice(slice, q, {}).map((r) => r.id).sort().join(",");
check("accented Greek query finds the accented text", hitIds("ζήνωνι") === "tm:750", hitIds("ζήνωνι"));
check("unaccented Greek query finds the accented text", hitIds("ζηνωνι") === "tm:750", hitIds("ζηνωνι"));
check("uppercase Greek query finds the accented text", hitIds("ΖΗΝΩΝΙ") === "tm:750", hitIds("ΖΗΝΩΝΙ"));
check("uppercase accented Greek query finds the accented text", hitIds("ΖΉΝΩΝΙ") === "tm:750", hitIds("ΖΉΝΩΝΙ"));
check("final sigma and medial sigma match each other", hitIds("βασιλευσ") === "tm:751" && hitIds("βασιλεύς") === "tm:751", hitIds("βασιλευσ"));
check("English search stays case-insensitive", hitIds("VILLAGE") === "tm:3725", hitIds("VILLAGE"));
check("norm folds accents, case and final sigma", G.norm("Ζήνωνι ς") === "ζηνωνι σ" && G.norm("Café") === "cafe", G.norm("Ζήνωνι ς"));
const sharedA = G.loadSlice("data");
const sharedB = G.loadSlice("data");
check("concurrent loadSlice calls share one slice object", (await sharedA) === (await sharedB));
await G.ensureSearch(await sharedA);
check("shared slice keeps its loaded search rows", (await sharedB).search.items.length >= 4, String((await sharedB).search.items.length));
check("TM id search finds the papyrus", G.searchSlice(slice, "tm:3725", {}).some((r) => r.id === "tm:3725"));
await G.ensureSearch(slice);
check("shards are cached after the first search", fetched.filter((u) => u.includes("search-shards")).length === 4);
check("legacy files are not fetched when index.json exists", !fetched.some((u) => /catalog\.json|search\.json|manifest\.json/.test(u)));

// Legacy layout fallback (144-papyrus sample without index.json).
const fetched2 = [];
const legacy = {
  "data/greek/catalog.json": { count: 1, items: [{ id: "tm:3579", file: "tm-3579" }] },
  "data/greek/search.json": { items: [{ id: "tm:3579", tm_id: "3579", english: "Horos, son of Horos" }] },
  "data/greek/texts/manifest.json": [{ id: "tm:3579", file: "tm-3579" }],
  "data/greek/texts/tm-3579.json": { id: "tm:3579" },
};
ctx.fetch = async (url) => {
  fetched2.push(url);
  if (url in legacy) return { ok: true, json: async () => legacy[url] };
  return { ok: false, json: async () => null };
};
const old = await G.loadSlice("data");
check("legacy layout still loads without index.json", old && old.layout === "legacy" && old.catalog.count === 1);
await G.ensureSearch(old);
check("legacy search still works", G.searchSlice(old, "Horos", {}).length === 1 && !fetched2.some((u) => u.includes("search-shards")));
check("legacy record lookup still works", (await G.loadText(old, "tm:3579")).id === "tm:3579");

// List search: no "Machine draft" label on Greek snippets; Greek-only list filters skip the cuneiform /api/search call.
const appSrc = fs.readFileSync(path.join(ROOT, "web/js/app.js"), "utf8");
const greekSnip = appSrc.match(/greekHits\.map\(\(h\) => \{[\s\S]*?\n\s*\}\)\.join/);
check("Greek list snippet markup found", !!greekSnip);
check("Greek search snippets carry no Machine draft label", greekSnip && !/Machine draft/i.test(greekSnip[0]) && /h\.snippet/.test(greekSnip[0]));
check("Greek snippet label removed everywhere in list hits", !/greek-list-hits[\s\S]{0,400}Machine draft/.test(appSrc));
check("Meta panel still carries the machine draft credit", /metaRow\("Machine draft"/.test(appSrc));
const listFn = appSrc.slice(appSrc.indexOf("async function UnreadHubListSearch"), appSrc.indexOf("function listPagerHtml"));
check("list search skips /api/search for Greek-only filters with empty q", /const skipApi = apiWouldReject && greekOnlyFilter;/.test(listFn) && /if \(skipApi\) \{/.test(listFn));
check("skip only when /api/search would reject (no q, period, genre or site)", /const apiWouldReject = !q && !\(genre \|\| \(period && period !== "__custom__"\) \|\| site\);/.test(listFn));
check("cuneiform list searches still call /api/search", /fetch\("\/api\/search\?"/.test(listFn));


// Period and site filters apply to Greek list results (period=Ur III must not list every papyrus).
{
  const items = [
    { id: "tm:1", file: "tm-1", period: "Ptolemaic", site: "Pathyris", provenience: "Pathyris" },
    { id: "tm:2", file: "tm-2", period: "Roman", site: "Oxyrhynchos", provenience: "Oxyrhynchos" },
    { id: "tm:3", file: "tm-3", period: "", site: "", provenience: "" },
  ];
  const pf = { "data/greek/index.json": { count: 3, format: "greek-index/1", search: { shards: 2, path: "search-shards" }, items } };
  for (let n = 0; n < 2; n++) pf["data/greek/search-shards/0" + n + ".json"] = { shard: n, items: [] };
  for (const it of items) pf["data/greek/search-shards/0" + G.shardFor(it.id, 2) + ".json"].items.push({ id: it.id, tm_id: it.id.slice(3), designation: it.id, greek: "", english: "papyrus text", tradition: "greece", language: "Greek" });
  ctx.fetch = async (url) => (url in pf ? { ok: true, json: async () => pf[url] } : { ok: false, json: async () => null });
  const ps = await G.loadSlice("data");
  await G.ensureSearch(ps);
  const ids = (f) => G.searchSlice(ps, "", f).map((r) => r.id).sort().join(",");
  check("period=Ur III returns no Greek rows", ids({ period: "Ur III" }) === "", ids({ period: "Ur III" }));
  check("period=Roman returns only Roman papyri", ids({ period: "Roman" }) === "tm:2", ids({ period: "Roman" }));
  check("period=Ptolemaic returns only Ptolemaic papyri", ids({ period: "Ptolemaic" }) === "tm:1", ids({ period: "Ptolemaic" }));
  check("no period filter keeps all Greek rows", ids({}) === "tm:1,tm:2,tm:3", ids({}));
  check("site filter applies to Greek rows", ids({ site: "Oxyrhynchos" }) === "tm:2", ids({ site: "Oxyrhynchos" }));
  check("list search passes period and site to the Greek search", /searchSlice\(state\.greekSlice, q, \{ language, genre, tradition, recordType, period, site \}\)/.test(appSrc));
  check("map filter compares period facet keys", /periodFacetKey\(item\.period\) !== period/.test(appSrc));
}

console.log("greek shard tests:", ok ? "OK" : "FAILED");
process.exit(ok ? 0 : 1);
