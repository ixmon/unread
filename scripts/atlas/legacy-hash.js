/* Old #type-… links on the encyclopedia root go to the matching listing page. */
(function () {
  var MAP = @@MAP@@;
  var ALIASES = {
    "type-people/kings": "type-rulers",
    "type-people/rulers": "type-rulers",
    "type-gods": "type-deities",
    "read-the-tablets": "type-compositions"
  };
  var raw = (location.hash || "").replace(/^#/, "");
  if (!raw || raw === "all-articles") return;
  if (ALIASES[raw]) raw = ALIASES[raw];
  if (raw.indexOf("type/") === 0) raw = "type-" + raw.slice(5);
  var dest = MAP[raw];
  if (!dest && raw.indexOf("type-") === 0) dest = MAP[raw.split("/")[0]];
  if (dest) location.replace(dest);
})();
