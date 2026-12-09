(function () {
  var page = document.querySelector(".traditions-page");
  if (!page) return;
  var table = page.querySelector("#trad-table");
  var tbody = table && table.querySelector("tbody");
  var regionSel = page.querySelector("#trad-region");
  var countEl = page.querySelector(".traditions-count");
  if (!tbody) return;

  var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr"));
  var view = page.getAttribute("data-view") || "overview";
  var sort = "rating";
  var sizeDir = "desc";

  function scoreOf(tr) {
    return parseInt(tr.getAttribute("data-score"), 10) || 0;
  }
  // Numeric size key: midpoint of a range, markers ignored. NaN means no comparable count.
  function sizeKey(tr) {
    var raw = tr.getAttribute("data-size");
    if (raw === null || raw === "") return NaN;
    var n = parseFloat(raw);
    return isFinite(n) && n > 0 ? n : NaN;
  }
  function regionOf(tr) {
    return tr.getAttribute("data-region") || "";
  }
  function regionIndex(tr) {
    return parseInt(tr.getAttribute("data-g"), 10) || 0;
  }
  function nameOf(tr) {
    return tr.cells[0] ? tr.cells[0].textContent : "";
  }

  // Rows without a size key always come last, in both directions.
  function bySize(dir) {
    return function (a, b) {
      var ka = sizeKey(a), kb = sizeKey(b);
      var ua = isNaN(ka), ub = isNaN(kb);
      if (ua !== ub) return ua ? 1 : -1;
      if (!ua && ka !== kb) return dir === "asc" ? ka - kb : kb - ka;
      return scoreOf(b) - scoreOf(a) || regionIndex(a) - regionIndex(b) || nameOf(a).localeCompare(nameOf(b));
    };
  }

  function apply() {
    var region = regionSel ? regionSel.value : "all";
    var shown = rows.filter(function (tr) {
      return region === "all" || regionOf(tr) === region;
    });
    if (sort === "rating") {
      shown.sort(function (a, b) { return scoreOf(b) - scoreOf(a) || regionIndex(a) - regionIndex(b); });
    } else if (sort === "size") {
      shown.sort(bySize(sizeDir));
    } else {
      shown.sort(function (a, b) { return regionIndex(a) - regionIndex(b); });
    }
    rows.forEach(function (tr) { tr.hidden = true; });
    shown.forEach(function (tr) {
      tr.hidden = false;
      tbody.appendChild(tr);
    });
    if (countEl) {
      countEl.textContent = shown.length === 1 ? "1 tradition shown." : shown.length + " traditions shown.";
    }
    var sizeTh = table.querySelector("th.size");
    if (sizeTh) sizeTh.setAttribute("aria-sort", sort === "size" ? (sizeDir === "asc" ? "ascending" : "descending") : "none");
    page.querySelectorAll("[data-set-sort]").forEach(function (b) {
      var on = b.getAttribute("data-set-sort") === sort;
      if (b.closest("th")) return;
      b.setAttribute("aria-pressed", String(on));
      if (b.getAttribute("data-set-sort") === "size") b.setAttribute("data-dir", sizeDir === "asc" ? "asc" : "desc");
    });
  }

  page.querySelectorAll("[data-set-view]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      view = btn.getAttribute("data-set-view");
      page.setAttribute("data-view", view);
      page.querySelectorAll("[data-set-view]").forEach(function (b) {
        b.setAttribute("aria-pressed", String(b === btn));
      });
    });
  });

  page.querySelectorAll("[data-set-sort]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var next = btn.getAttribute("data-set-sort");
      if (next === "size") {
        // A second click on Size reverses the direction; the first click starts largest first.
        sizeDir = sort === "size" ? (sizeDir === "desc" ? "asc" : "desc") : "desc";
      }
      sort = next;
      apply();
    });
  });

  if (regionSel) regionSel.addEventListener("change", apply);
  apply();
})();
