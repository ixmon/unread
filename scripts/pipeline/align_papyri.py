#!/usr/bin/env python3
"""Align Greek papyrus lines to machine-English sentences on CPU.

Chunk boundaries from `chunk_greek` are hard anchors. Inside a chunk the model
produced one English block, not a line-by-line translation, so the aligner
groups Greek lines with English sentences or clauses. Numbers, rough name
matches, and relative length guide the groups. A weak cue keeps a small group
together instead of forcing a single-line match.

Without `chunk_greek`, the same grouping runs on the whole document and is
marked as a fallback.
"""
from __future__ import annotations

import re
import unicodedata

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'“‘(\[]?[A-Z0-9…\.])")
_CLAUSE_SPLIT = re.compile(r"(?<=[;:])\s+")
_GAP_SPLIT = re.compile(r"\s*(?:\.\.\.|…)\s*")
_TOKEN = re.compile(r"[0-9]+|[A-Za-z]+|[Ͱ-Ͽἀ-῿]+", re.UNICODE)
_ARABIC = re.compile(r"\d+")

_GREEK_LETTER = {
    "α": "a", "β": "b", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "e",
    "θ": "th", "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x",
    "ο": "o", "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y",
    "φ": "ph", "χ": "ch", "ψ": "ps", "ω": "o",
}
_NUMERAL = {
    "α": 1, "β": 2, "γ": 3, "δ": 4, "ε": 5, "ϛ": 6, "ς": 6, "ζ": 7, "η": 8, "θ": 9,
    "ι": 10, "κ": 20, "λ": 30, "μ": 40, "ν": 50, "ξ": 60, "ο": 70, "π": 80, "ϟ": 90,
    "ρ": 100, "σ": 200, "τ": 300, "υ": 400, "φ": 500, "χ": 600, "ψ": 700, "ω": 800, "ϡ": 900,
}
_STOP_EN = {
    "the", "and", "that", "with", "from", "this", "have", "been", "were", "was",
    "for", "his", "her", "their", "which", "when", "then", "than", "into",
    "upon", "about", "after", "before", "shall", "will", "would", "could",
    "king", "year", "month", "drachmas", "drachmae", "talents",
}


def strip_marks(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text or "")
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


def greek_lines(text: str) -> list[str]:
    lines = [ln.rstrip() for ln in str(text or "").splitlines()]
    kept = [ln for ln in lines if ln.strip()]
    if kept:
        return kept
    raw = str(text or "").strip()
    return [raw] if raw else []


def english_units(text: str) -> list[str]:
    blob = re.sub(r"\s+", " ", str(text or "")).strip()
    if not blob:
        return []
    sentences = [p.strip() for p in _SENT_SPLIT.split(blob) if p.strip()]
    if not sentences:
        sentences = [blob]
    units: list[str] = []
    for sent in sentences:
        pieces = [sent]
        # Keep a fragmentary draft together unless a gap leaves a real clause
        # on both sides. Tiny leftovers such as "of the" are not alignment units.
        if sent.count("...") + sent.count("…") >= 2:
            raw = [p.strip(" .") for p in _GAP_SPLIT.split(sent) if p.strip(" .")]
            if raw and all(len(p) >= 28 for p in raw):
                pieces = raw
        for piece in pieces or [sent]:
            clauses = [c.strip() for c in _CLAUSE_SPLIT.split(piece) if c.strip()]
            if len(piece) > 140 and len(clauses) > 1:
                units.extend(clauses)
            else:
                units.append(piece)
    # A bare section number belongs with the sentence that follows it.
    merged: list[str] = []
    i = 0
    while i < len(units):
        cur = units[i]
        if i + 1 < len(units) and re.fullmatch(r"\d+(?:st|nd|rd|th)?\.?", cur.strip(), re.I):
            merged.append(cur + " " + units[i + 1])
            i += 2
            continue
        merged.append(cur)
        i += 1
    return merged or [blob]


def translit(token: str) -> str:
    bare = strip_marks(token)
    return "".join(_GREEK_LETTER.get(ch, "") for ch in bare)


def greek_numbers(text: str) -> set[int]:
    found = {int(n) for n in _ARABIC.findall(text or "")}
    for tok in _TOKEN.findall(text or ""):
        bare = strip_marks(tok)
        if not bare or any(ch not in _NUMERAL for ch in bare):
            continue
        # A lone letter is a weak numeral cue (ε = 5) and also a common word
        # ending. Keep values of 10 and above, and two-letter numerals.
        if len(bare) == 1 and _NUMERAL[bare] < 10:
            continue
        value = 0
        ok = True
        prev = 1000
        for ch in bare:
            n = _NUMERAL[ch]
            if n > prev:
                ok = False
                break
            value += n
            prev = n
        if ok and value:
            found.add(value)
    return found


def english_numbers(text: str) -> set[int]:
    found = {int(n) for n in _ARABIC.findall(text or "")}
    words = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twenty": 20,
        "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90,
    }
    for word, value in words.items():
        if re.search(rf"\b{word}\b", text or "", re.I):
            found.add(value)
    return found


def english_names(text: str) -> list[str]:
    names = []
    for tok in re.findall(r"\b[A-Z][a-z]{3,}\b", text or ""):
        if tok.lower() not in _STOP_EN:
            names.append(tok.lower())
    return names


def greek_name_keys(text: str) -> list[str]:
    keys = []
    for tok in _TOKEN.findall(text or ""):
        if not re.search(r"[Ͱ-Ͽἀ-῿]", tok):
            continue
        key = translit(tok)
        if len(key) >= 4:
            keys.append(key)
    return keys


def name_hit(greek: str, english: str) -> bool:
    names = english_names(english)
    if not names:
        return False
    keys = greek_name_keys(greek)
    for name in names:
        stem = name[:5]
        for key in keys:
            if len(stem) < 5 or len(key) < 5:
                continue
            if key.startswith(stem) or name.startswith(key[:5]):
                return True
    return False


def cue_score(greek: str, english: str) -> int:
    score = 0
    if greek_numbers(greek) & english_numbers(english):
        score += 3
    if name_hit(greek, english):
        score += 2
    return score


def _span_text(items: list[str], start: int, end: int) -> str:
    return " ".join(items[start:end])


def _best_cut(greek: list[str], english: list[str], g0: int, g1: int, e0: int, e1: int) -> tuple[int, int] | None:
    """Pick one interior cut. Prefer a cut supported by a cue, else a length cut."""
    g_n = g1 - g0
    e_n = e1 - e0
    if g_n < 2 and e_n < 2:
        return None
    g_lens = [max(1, len(strip_marks(x))) for x in greek[g0:g1]]
    e_lens = [max(1, len(english[j])) for j in range(e0, e1)]
    g_total = sum(g_lens) or 1
    e_total = sum(e_lens) or 1

    best = None
    # Candidate cuts leave at least one item on each side of the side being split.
    # Split both sides. A cut that leaves Greek with no English, or English
    # with no Greek, is not a usable hover group.
    if g_n < 2 or e_n < 2:
        return None
    # Try English boundaries, and only Greek cuts near the matching length.
    # A full pair of nested cuts is unnecessary and slow on long chunks.
    e_cuts = range(e0 + 1, e1)
    for ec in e_cuts:
        e_frac = sum(e_lens[: ec - e0]) / e_total
        target = g0 + max(1, min(g_n - 1, round(e_frac * g_n)))
        g_cuts = range(max(g0 + 1, target - 2), min(g1, target + 3))
        for gc in g_cuts:
            left_g = _span_text(greek, g0, gc)
            right_g = _span_text(greek, gc, g1)
            g_frac = sum(g_lens[: gc - g0]) / g_total
            left_e = _span_text(english, e0, ec)
            right_e = _span_text(english, ec, e1)
            length_gap = abs(g_frac - e_frac)
            cue = cue_score(left_g, left_e) + cue_score(right_g, right_e)
            cross = cue_score(left_g, right_e) + cue_score(right_g, left_e)
            # A cut that puts a cue on the wrong side is worse than no cut.
            if cross > cue and cue == 0:
                continue
            # Without a cue, only accept a cut close to the length proportion.
            if cue == 0 and length_gap > 0.22:
                continue
            rank = (cue - cross, -length_gap, -(gc - g0) - (ec - e0))
            if best is None or rank > best[0]:
                best = (rank, gc, ec)
    if best is None:
        return None
    return best[1], best[2]


def _partition(greek: list[str], english: list[str]) -> list[tuple[int, int, int, int]]:
    """Return monotonic groups as (g_start, g_end, e_start, e_end), end exclusive."""
    if not greek:
        return []
    if not english:
        return [(0, len(greek), 0, 0)]

    groups = [(0, len(greek), 0, len(english))]
    changed = True
    # Split while a supported cut exists. Cap the passes so a long chunk stays cheap.
    for _ in range(len(greek) + len(english)):
        if not changed:
            break
        changed = False
        nxt = []
        for g0, g1, e0, e1 in groups:
            cut = _best_cut(greek, english, g0, g1, e0, e1)
            if not cut:
                nxt.append((g0, g1, e0, e1))
                continue
            gc, ec = cut
            # Refuse a single-line / single-unit split unless a cue supports it.
            left_cue = cue_score(_span_text(greek, g0, gc), _span_text(english, e0, ec))
            right_cue = cue_score(_span_text(greek, gc, g1), _span_text(english, ec, e1))
            fine = (gc - g0 == 1 or ec - e0 == 1) and (g1 - gc == 1 or e1 - ec == 1)
            if fine and left_cue == 0 and right_cue == 0:
                nxt.append((g0, g1, e0, e1))
                continue
            nxt.append((g0, gc, e0, ec))
            nxt.append((gc, g1, ec, e1))
            changed = True
        groups = nxt
    return groups


def align_spans(greek: list[str], english_text: str) -> list[dict]:
    units = english_units(english_text)
    parts = _partition(greek, units)
    groups = []
    for gi, (g0, g1, e0, e1) in enumerate(parts):
        gtxt = _span_text(greek, g0, g1)
        etxt = _span_text(units, e0, e1) if e1 > e0 else ""
        cue = cue_score(gtxt, etxt) if etxt else 0
        groups.append({
            "greek_from": g0,
            "greek_to": g1,
            "english": etxt,
            "cue": cue,
            "greek_lines": g1 - g0,
        })
    return groups


def _norm_line(line: str) -> str:
    return re.sub(r"\s+", " ", str(line or "")).strip()


def locate_chunk_lines(source_lines: list[str], chunk_greek: str, cursor: int) -> tuple[int, int] | None:
    want = [_norm_line(ln) for ln in greek_lines(chunk_greek)]
    if not want:
        return None
    # Search forward from the cursor so repeated short lines stay in order.
    limit = len(source_lines) - len(want) + 1
    for start in range(cursor, max(cursor, 0), -1) if False else range(cursor, limit):
        got = [_norm_line(source_lines[start + i]) for i in range(len(want))]
        if got == want:
            return start, start + len(want)
    return None


def align_record(source_greek: str, chunks: list[dict], english_for_chunk) -> dict:
    """Align one papyrus.

    `english_for_chunk(chunk)` returns the display English for that chunk.
    Returns line group ids, English segments, and a small quality summary.
    """
    source_lines = greek_lines(source_greek)
    line_align = [None] * len(source_lines)
    segments = []
    used_chunk_greek = bool(chunks) and all(str(c.get("chunk_greek") or "").strip() for c in chunks)
    method = "chunk" if used_chunk_greek else "document-fallback"
    cursor = 0
    anchored = 0

    if used_chunk_greek:
        ranges = []
        for chunk in chunks:
            loc = locate_chunk_lines(source_lines, chunk.get("chunk_greek") or "", cursor)
            if not loc:
                used_chunk_greek = False
                method = "document-fallback"
                break
            ranges.append(loc)
            cursor = loc[1]
            anchored += 1
        if used_chunk_greek and cursor != len(source_lines):
            # Trailing source lines outside the chunks: keep chunk anchors and
            # attach leftovers to the last chunk rather than dropping them.
            if ranges:
                ranges[-1] = (ranges[-1][0], len(source_lines))

    if used_chunk_greek:
        gid = 0
        cue_groups = 0
        grouped_lines = 0
        for chunk, (a, b) in zip(chunks, ranges):
            local = align_spans(source_lines[a:b], english_for_chunk(chunk))
            for group in local:
                g0 = a + group["greek_from"]
                g1 = a + group["greek_to"]
                if not group["english"] or g1 <= g0:
                    continue
                for i in range(g0, g1):
                    line_align[i] = gid
                segments.append({
                    "align": gid,
                    "text": group["english"],
                    "lines": list(range(g0 + 1, g1 + 1)),
                    "cue": group["cue"],
                })
                if group["cue"]:
                    cue_groups += 1
                grouped_lines += g1 - g0
                gid += 1
        _fill_line_align(line_align, segments)
        quality = _quality(method, anchored, len(chunks), line_align, segments, cue_groups)
        return {"method": method, "line_align": line_align, "segments": segments, "quality": quality}

    # Fallback: no usable chunk_greek. Align the whole document to the joined English.
    joined = " ".join(english_for_chunk(c) for c in chunks if english_for_chunk(c))
    local = align_spans(source_lines, joined)
    cue_groups = 0
    gid = 0
    for group in local:
        if not group["english"] or group["greek_to"] <= group["greek_from"]:
            continue
        for i in range(group["greek_from"], group["greek_to"]):
            line_align[i] = gid
        segments.append({
            "align": gid,
            "text": group["english"],
            "lines": list(range(group["greek_from"] + 1, group["greek_to"] + 1)),
            "cue": group["cue"],
        })
        if group["cue"]:
            cue_groups += 1
        gid += 1
    _fill_line_align(line_align, segments)
    quality = _quality(method, 0, len(chunks), line_align, segments, cue_groups)
    return {"method": method, "line_align": line_align, "segments": segments, "quality": quality}


def _fill_line_align(line_align: list, segments: list[dict]) -> None:
    """Give any line left without a group the nearest segment in the same stretch."""
    if not segments:
        return
    owner = {}
    for seg in segments:
        for n in seg["lines"]:
            owner[n - 1] = seg["align"]
    last = segments[0]["align"]
    for i in range(len(line_align)):
        if i in owner:
            last = owner[i]
            line_align[i] = last
        elif line_align[i] is None:
            line_align[i] = last
    # Lines before the first owned line still point at that first group.
    first = segments[0]["align"]
    for i in range(len(line_align)):
        if i in owner:
            break
        line_align[i] = first
    by_align = {seg["align"]: seg for seg in segments}
    for seg in segments:
        seg["lines"] = []
    for i, gid in enumerate(line_align):
        if gid in by_align:
            by_align[gid]["lines"].append(i + 1)


def _quality(method, anchored, chunk_count, line_align, segments, cue_groups) -> dict:
    groups = len(segments)
    sizes = [max(1, len(seg.get("lines") or [])) for seg in segments] or [0]
    return {
        "method": method,
        "chunks_anchored": anchored,
        "chunk_count": chunk_count,
        "groups": groups,
        "cue_groups": cue_groups,
        "mean_greek_lines_per_group": round(sum(sizes) / len(sizes), 2) if groups else 0,
        "lines_aligned": sum(1 for x in line_align if x is not None),
        "line_count": len(line_align),
    }
