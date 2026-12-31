// Ancient Greek translation source. Fill this in when a hosted API or in-browser
// ONNX build exists. Until then the translator shows an honest unconfigured state
// and never invents a Hub repo, endpoint or scores.
export const GREEK_UNCONFIGURED = "Greek translation model not configured yet";

export const GREEK_MODEL = {
  configured: false,
  /** @type {'api'|'onnx'|null} */
  kind: null,
  apiUrl: null,
  onnx: null, // future: { model, revision, dtype }
};

export function greekModelReady(cfg = GREEK_MODEL) {
  if (!cfg || cfg.configured !== true) return false;
  if (cfg.kind === "api") return typeof cfg.apiUrl === "string" && cfg.apiUrl.trim().length > 0;
  if (cfg.kind === "onnx") {
    return !!(cfg.onnx && typeof cfg.onnx.model === "string" && cfg.onnx.model.trim());
  }
  return false;
}

export function greekModelStatus(cfg = GREEK_MODEL) {
  if (greekModelReady(cfg)) {
    return { ready: true, message: cfg.kind === "api" ? "Greek translation API" : "Greek in-browser model" };
  }
  return { ready: false, message: GREEK_UNCONFIGURED };
}
