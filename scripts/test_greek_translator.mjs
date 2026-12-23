// Translator tradition switch: Greek stays unconfigured; cuneiform remains default; tokfix is bypassed for Greek.
// Run: node scripts/test_greek_translator.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { GREEK_MODEL, GREEK_UNCONFIGURED, greekModelReady, greekModelStatus } from "../web/js/greek-model-config.js";

assert.equal(GREEK_MODEL.configured, false);
assert.equal(GREEK_MODEL.kind, null);
assert.equal(GREEK_MODEL.apiUrl, null);
assert.equal(GREEK_MODEL.onnx, null);
assert.equal(greekModelReady(), false);
assert.equal(greekModelStatus().message, GREEK_UNCONFIGURED);
assert.equal(GREEK_UNCONFIGURED, "Greek translation model not configured yet");
assert.equal(greekModelReady({ configured: true, kind: "api", apiUrl: "https://example.invalid/greek" }), true);
assert.equal(greekModelReady({ configured: true, kind: "onnx", onnx: { model: "local-greek" } }), true);
assert.equal(greekModelReady({ configured: true, kind: "onnx", onnx: {} }), false);

const html = readFileSync(fileURLToPath(new URL("../web/translate.html", import.meta.url)), "utf8");
assert.match(html, /value="cuneiform"[^>]*checked/);
assert.match(html, /value="greek"/);
assert.match(html, /Greek translation model not configured yet/);

const ui = readFileSync(fileURLToPath(new URL("../web/js/translator.js", import.meta.url)), "utf8");
assert.match(ui, /tradition === "greek"/);
assert.match(ui, /GREEK_UNCONFIGURED/);
assert.doesNotMatch(ui, /huggingface\.co\/[^"' ]*greek/i);

const worker = readFileSync(fileURLToPath(new URL("../web/js/translator-worker.js", import.meta.url)), "utf8");
const greekBlock = worker.split('cfgSeen.tradition === "greek"')[1].split("const v4e")[0];
assert.match(greekBlock, /pipe\(m\.text/);
assert.doesNotMatch(greekBlock, /modelInput\(|applyBackstop\(|decode\(|PREFIX/);
assert.match(worker, /modelInput\(m\.text\)/);
assert.match(worker, /applyBackstop/);

const choice = readFileSync(fileURLToPath(new URL("../web/js/model-choice.js", import.meta.url)), "utf8");
assert.match(choice, /montycrypto\/atf-to-english-onnx/);

console.log("PASS translator Greek mode stays unconfigured and skips tokfix");
