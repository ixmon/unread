/* Image lightbox for generated encyclopedia figures. No dependencies. */
(() => {
  const MIN = 1;
  const MAX = 6;
  const STEP = 1.25;
  const DOUBLE_MS = 300;
  const SWIPE_X = 56;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let items = [];
  let index = 0;
  let open = false;
  let scale = 1;
  let tx = 0;
  let ty = 0;
  let dialog, stage, picture, sourceWebp, img, heading, creditEl, countEl;
  let kickerEl, aboutEl, notesEl;
  let prevBtn, nextBtn, closeBtn, zoomInBtn, zoomOutBtn, zoomResetBtn;
  const narrowMq = window.matchMedia("(max-width: 800px)");
  let lastFocus = null;
  let busy = false;
  let pointers = new Map();
  let pinch0 = null;
  let pan0 = null;
  let swipe0 = null;
  let lastTap = 0;
  let lastTapX = 0;
  let lastTapY = 0;
  let skipHash = false;

  const collect = () => {
    items = Array.from(document.querySelectorAll("[data-media-viewer]"));
  };

  const itemId = (el) => {
    const root = el.closest("[id^='img-']");
    if (root && root.id) return root.id;
    if (el.id && el.id.startsWith("img-")) return el.id;
    if (el.dataset.mediaId) return "img-" + el.dataset.mediaId;
    return "";
  };

  const itemIndexByHash = (hash) => {
    const raw = (hash || "").replace(/^#/, "");
    if (!raw.startsWith("img-")) return -1;
    const root = document.getElementById(raw);
    if (!root) return -1;
    const el = root.matches("[data-media-viewer]")
      ? root
      : root.querySelector("[data-media-viewer]");
    return el ? items.indexOf(el) : -1;
  };

  const metaFor = (el) => {
    const root = el.closest("figure, .image-credit") || el;
    const tpl = root.querySelector("template.media-lightbox-meta");
    let caption = "";
    let creditHTML = "";
    let notesHTML = "";
    let badge = "";
    if (tpl) {
      caption = (tpl.content.querySelector(".media-caption")?.textContent || "").trim();
      creditHTML = tpl.content.querySelector(".media-credit")?.innerHTML || "";
      notesHTML = tpl.content.querySelector(".media-notes")?.innerHTML || "";
      badge = (tpl.content.querySelector(".media-badge")?.textContent || "").trim();
    } else {
      caption = (root.querySelector(".media-caption, .image-credit-caption")?.textContent || "").trim();
      creditHTML = root.querySelector(".media-credit, .image-credit-by")?.innerHTML || "";
      notesHTML = root.querySelector(".media-notes, .media-about-card")?.innerHTML || "";
      badge = (root.querySelector(".media-badge")?.textContent || "").trim();
    }
    if (!caption) caption = (el.dataset.caption || "").trim();
    const imgEl = el.matches("img") ? el : el.querySelector("img");
    return {
      caption,
      creditHTML,
      notesHTML,
      badge,
      alt: (imgEl && imgEl.getAttribute("alt")) || el.getAttribute("alt") || caption || "Image",
      jpg: el.dataset.fullJpg,
      webp: el.dataset.fullWebp,
      width: el.dataset.fullWidth,
      height: el.dataset.fullHeight,
      thumb: imgEl,
    };
  };

  const focusables = () =>
    Array.from(
      dialog.querySelectorAll(
        "button:not([disabled]):not([hidden]), a[href], summary"
      )
    ).filter((el) => {
      if (el.closest("[hidden]")) return false;
      const details = el.closest("details");
      if (
        details &&
        !details.open &&
        el !== details.querySelector("summary") &&
        details.contains(el)
      ) {
        return false;
      }
      return true;
    });

  const applyTransform = (animate) => {
    img.style.transition = animate && !reduce ? "transform 160ms ease" : "none";
    img.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;
    dialog.classList.toggle("is-zoomed", scale > 1.01);
    zoomOutBtn.disabled = scale <= MIN;
    zoomInBtn.disabled = scale >= MAX;
  };

  const resetZoom = (animate = false) => {
    scale = 1;
    tx = 0;
    ty = 0;
    applyTransform(animate);
  };

  const zoomTo = (next, cx, cy, animate = true) => {
    const prev = scale;
    scale = Math.min(MAX, Math.max(MIN, next));
    if (scale === 1) {
      tx = 0;
      ty = 0;
    } else if (cx != null && cy != null && prev > 0) {
      const rect = stage.getBoundingClientRect();
      const px = cx - rect.left - rect.width / 2;
      const py = cy - rect.top - rect.height / 2;
      const ratio = scale / prev;
      tx = px - (px - tx) * ratio;
      ty = py - (py - ty) * ratio;
    }
    applyTransform(animate);
  };

  const setHash = (id, mode) => {
    const target = id ? "#" + id : location.pathname + location.search;
    const current = id ? location.hash : location.pathname + location.search;
    if (id && location.hash === "#" + id) return;
    if (!id && !location.hash) return;
    skipHash = true;
    if (mode === "push") history.pushState({ mv: true }, "", target);
    else history.replaceState({ mv: true }, "", target);
    queueMicrotask(() => {
      skipHash = false;
    });
    void current;
  };

  const atlasRootFrom = (src) => {
    if (!src) return "";
    try {
      const path = /^https?:/i.test(src) ? new URL(src, location.href).pathname : src;
      const m = path.match(/^(?:\/preview)?\/atlas\//);
      return m ? m[0] : "";
    } catch (_) {
      return "";
    }
  };

  const resolveMediaUrl = (url, thumb) => {
    if (!url || url.startsWith("/") || /^https?:/i.test(url)) return url;
    const src = (thumb && (thumb.currentSrc || thumb.getAttribute("src") || "")) || "";
    const root = atlasRootFrom(src) || "/atlas/";
    return root + url.replace(/^\/+/, "");
  };

  const loadLargest = (meta) => {
    busy = true;
    dialog.classList.add("is-busy");
    img.removeAttribute("src");
    sourceWebp.removeAttribute("srcset");
    img.alt = meta.alt;
    if (meta.width) img.width = Number(meta.width);
    if (meta.height) img.height = Number(meta.height);
    const done = () => {
      busy = false;
      dialog.classList.remove("is-busy");
    };
    img.onload = done;
    img.onerror = done;
    const webp = resolveMediaUrl(meta.webp, meta.thumb);
    const jpg = resolveMediaUrl(meta.jpg, meta.thumb);
    if (webp) sourceWebp.srcset = webp;
    img.src = jpg;
  };

  const render = () => {
    const el = items[index];
    if (!el) return;
    const meta = metaFor(el);
    heading.textContent = meta.caption || meta.alt;
    creditEl.innerHTML = meta.creditHTML;
    if (meta.badge) {
      kickerEl.innerHTML = `<span class="media-badge">${meta.badge}</span>`;
    } else {
      kickerEl.textContent = "";
    }
    const hasNotes = Boolean((meta.notesHTML || "").trim());
    aboutEl.hidden = !hasNotes;
    notesEl.innerHTML = hasNotes ? meta.notesHTML : "";
    if (hasNotes) {
      aboutEl.open = !narrowMq.matches;
    }
    countEl.textContent = items.length > 1 ? `${index + 1} / ${items.length}` : "";
    const many = items.length > 1;
    prevBtn.hidden = !many;
    nextBtn.hidden = !many;
    prevBtn.disabled = !many;
    nextBtn.disabled = !many;
    resetZoom(false);
    loadLargest(meta);
  };

  const show = (i, mode = "push") => {
    build();
    collect();
    if (!items.length) return;
    index = ((i % items.length) + items.length) % items.length;
    const wasOpen = open;
    open = true;
    dialog.hidden = false;
    document.documentElement.classList.add("media-viewer-open");
    document.body.classList.add("media-viewer-open");
    render();
    if (!wasOpen) {
      lastFocus = document.activeElement;
      closeBtn.focus();
    }
    const id = itemId(items[index]);
    if (id) setHash(id, wasOpen ? "replace" : mode);
  };

  const hide = (mode = "replace") => {
    if (!open) return;
    open = false;
    dialog.hidden = true;
    document.documentElement.classList.remove("media-viewer-open");
    document.body.classList.remove("media-viewer-open");
    img.removeAttribute("src");
    sourceWebp.removeAttribute("srcset");
    resetZoom(false);
    if (location.hash.startsWith("#img-")) setHash("", mode);
    if (lastFocus && typeof lastFocus.focus === "function") {
      try {
        lastFocus.focus();
      } catch (_) {
        /* ignore */
      }
    }
  };

  const go = (delta) => {
    if (items.length < 2) return;
    index = (index + delta + items.length) % items.length;
    render();
    const id = itemId(items[index]);
    if (id) setHash(id, "replace");
  };

  const build = () => {
    if (dialog) return;
    dialog = document.createElement("div");
    dialog.className = "media-viewer";
    dialog.hidden = true;
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-labelledby", "media-viewer-heading");
    dialog.innerHTML = `
      <div class="media-viewer-stage-wrap">
        <div class="media-viewer-tools">
          <button type="button" class="media-viewer-btn" data-act="close" aria-label="Close viewer">×</button>
          <button type="button" class="media-viewer-btn" data-act="zoom-out" aria-label="Zoom out">−</button>
          <button type="button" class="media-viewer-btn" data-act="zoom-reset" aria-label="Reset zoom">1×</button>
          <button type="button" class="media-viewer-btn" data-act="zoom-in" aria-label="Zoom in">+</button>
        </div>
        <div class="media-viewer-nav">
          <button type="button" class="media-viewer-btn" data-act="prev" aria-label="Previous image">‹</button>
          <button type="button" class="media-viewer-btn" data-act="next" aria-label="Next image">›</button>
        </div>
        <div class="media-viewer-stage">
          <picture class="media-viewer-picture">
            <source class="media-viewer-webp" type="image/webp">
            <img class="media-viewer-img" alt="">
          </picture>
        </div>
      </div>
      <aside class="media-viewer-panel" aria-label="About this image">
        <div class="media-viewer-card">
          <div class="media-viewer-kicker"></div>
          <h2 class="media-viewer-heading" id="media-viewer-heading"></h2>
          <div class="media-viewer-credit"></div>
          <details class="media-viewer-about">
            <summary>About this image</summary>
            <div class="media-viewer-notes"></div>
          </details>
          <div class="media-viewer-count"></div>
        </div>
      </aside>`;
    document.body.appendChild(dialog);
    stage = dialog.querySelector(".media-viewer-stage");
    picture = dialog.querySelector(".media-viewer-picture");
    sourceWebp = dialog.querySelector(".media-viewer-webp");
    img = dialog.querySelector(".media-viewer-img");
    heading = dialog.querySelector("#media-viewer-heading");
    creditEl = dialog.querySelector(".media-viewer-credit");
    countEl = dialog.querySelector(".media-viewer-count");
    kickerEl = dialog.querySelector(".media-viewer-kicker");
    aboutEl = dialog.querySelector(".media-viewer-about");
    notesEl = dialog.querySelector(".media-viewer-notes");
    closeBtn = dialog.querySelector('[data-act="close"]');
    zoomInBtn = dialog.querySelector('[data-act="zoom-in"]');
    zoomOutBtn = dialog.querySelector('[data-act="zoom-out"]');
    zoomResetBtn = dialog.querySelector('[data-act="zoom-reset"]');
    prevBtn = dialog.querySelector('[data-act="prev"]');
    nextBtn = dialog.querySelector('[data-act="next"]');

    dialog.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn || !dialog.contains(btn)) {
        if (e.target === stage || e.target === img || e.target === picture) return;
        return;
      }
      const act = btn.getAttribute("data-act");
      if (act === "close") hide();
      else if (act === "prev") go(-1);
      else if (act === "next") go(1);
      else if (act === "zoom-in") zoomTo(scale * STEP, undefined, undefined);
      else if (act === "zoom-out") zoomTo(scale / STEP, undefined, undefined);
      else if (act === "zoom-reset") resetZoom(true);
    });

    stage.addEventListener(
      "wheel",
      (e) => {
        if (!open) return;
        e.preventDefault();
        const delta = e.deltaY > 0 ? 1 / STEP : STEP;
        zoomTo(scale * delta, e.clientX, e.clientY, !reduce);
      },
      { passive: false }
    );

    stage.addEventListener("pointerdown", (e) => {
      if (!open) return;
      if (e.button && e.button !== 0) return;
      stage.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pointers.size === 2) {
        const [a, b] = Array.from(pointers.values());
        pinch0 = {
          dist: Math.hypot(a.x - b.x, a.y - b.y),
          scale,
          cx: (a.x + b.x) / 2,
          cy: (a.y + b.y) / 2,
        };
        swipe0 = null;
        pan0 = null;
      } else if (pointers.size === 1) {
        pinch0 = null;
        if (scale > 1.01) {
          pan0 = { x: e.clientX, y: e.clientY, tx, ty };
          dialog.classList.add("is-panning");
        } else {
          swipe0 = { x: e.clientX, y: e.clientY };
        }
      }
    });

    stage.addEventListener(
      "pointermove",
      (e) => {
        if (!open || !pointers.has(e.pointerId)) return;
        pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (pinch0 && pointers.size >= 2) {
          const [a, b] = Array.from(pointers.values());
          const dist = Math.hypot(a.x - b.x, a.y - b.y);
          if (pinch0.dist > 0) {
            zoomTo(
              pinch0.scale * (dist / pinch0.dist),
              (a.x + b.x) / 2,
              (a.y + b.y) / 2,
              false
            );
          }
          e.preventDefault();
        } else if (pan0 && pointers.size === 1 && scale > 1.01) {
          tx = pan0.tx + (e.clientX - pan0.x);
          ty = pan0.ty + (e.clientY - pan0.y);
          applyTransform(false);
          e.preventDefault();
        }
      },
      { passive: false }
    );

    const endPointer = (e) => {
      if (!pointers.has(e.pointerId)) return;
      pointers.delete(e.pointerId);
      if (pointers.size < 2) pinch0 = null;
      if (pointers.size === 0) {
        dialog.classList.remove("is-panning");
        if (swipe0 && scale <= 1.01 && items.length > 1) {
          const dx = e.clientX - swipe0.x;
          const dy = e.clientY - swipe0.y;
          if (Math.abs(dx) >= SWIPE_X && Math.abs(dx) > Math.abs(dy) * 1.2) {
            go(dx < 0 ? 1 : -1);
          }
        }
        swipe0 = null;
        pan0 = null;
      }
    };
    stage.addEventListener("pointerup", endPointer);
    stage.addEventListener("pointercancel", endPointer);

    stage.addEventListener("dblclick", (e) => {
      e.preventDefault();
      if (scale > 1.01) resetZoom(true);
      else zoomTo(2.5, e.clientX, e.clientY, true);
    });

    stage.addEventListener("click", (e) => {
      const now = Date.now();
      const dt = now - lastTap;
      const dist = Math.hypot(e.clientX - lastTapX, e.clientY - lastTapY);
      if (dt > 0 && dt < DOUBLE_MS && dist < 24) {
        // Touch browsers may not fire dblclick reliably; handle a second tap.
        if (e.detail === 1) {
          e.preventDefault();
          if (scale > 1.01) resetZoom(true);
          else zoomTo(2.5, e.clientX, e.clientY, true);
        }
        lastTap = 0;
      } else {
        lastTap = now;
        lastTapX = e.clientX;
        lastTapY = e.clientY;
      }
    });
  };

  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-media-viewer]");
    if (!a) return;
    if (e.defaultPrevented) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return;
    e.preventDefault();
    collect();
    const i = items.indexOf(a);
    if (i >= 0) show(i, "push");
  });

  document.addEventListener("keydown", (e) => {
    if (!open) return;
    if (e.key === "Escape") {
      e.preventDefault();
      hide();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      go(-1);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      go(1);
    } else if (e.key === "+" || e.key === "=") {
      e.preventDefault();
      zoomTo(scale * STEP);
    } else if (e.key === "-" || e.key === "_") {
      e.preventDefault();
      zoomTo(scale / STEP);
    } else if (e.key === "0") {
      e.preventDefault();
      resetZoom(true);
    } else if (e.key === "Tab") {
      const list = focusables();
      if (!list.length) return;
      const first = list[0];
      const last = list[list.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });

  const syncFromHash = (mode) => {
    collect();
    const i = itemIndexByHash(location.hash);
    if (i >= 0) show(i, mode);
    else if (open) hide("replace");
  };

  window.addEventListener("popstate", () => {
    if (skipHash) return;
    collect();
    const i = itemIndexByHash(location.hash);
    if (i >= 0) show(i, "replace");
    else if (open) {
      // Close without writing history; we are already on the popped entry.
      const prev = skipHash;
      skipHash = true;
      open = false;
      dialog && (dialog.hidden = true);
      document.documentElement.classList.remove("media-viewer-open");
    document.body.classList.remove("media-viewer-open");
      if (lastFocus && typeof lastFocus.focus === "function") {
        try {
          lastFocus.focus();
        } catch (_) {
          /* ignore */
        }
      }
      skipHash = prev;
    }
  });

  window.addEventListener("hashchange", () => {
    if (skipHash) return;
    syncFromHash("replace");
  });

  const start = () => {
    collect();
    document.querySelectorAll("[data-media-viewer]").forEach((el) => {
      el.setAttribute("aria-haspopup", "dialog");
    });
    if (location.hash.startsWith("#img-")) syncFromHash("replace");
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
