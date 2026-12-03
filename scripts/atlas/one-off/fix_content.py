#!/usr/bin/env python3
"""Reader-facing copy fixes for the Sumeripedia articles (run on a copy of the preview tree).
Every rule must match at least once; the script exits non-zero otherwise."""
import re, sys, glob, os
ROOT = sys.argv[1]
changes = []

def sub(pattern, repl, files=None, flags=re.S, count_min=1, literal=False):
    n_total = 0
    for f in (files or sorted(glob.glob(ROOT + '/**/*.html', recursive=True))):
        p = f if os.path.isabs(f) or f.startswith(ROOT) else os.path.join(ROOT, f)
        t = open(p, encoding='utf-8').read()
        if literal:
            n = t.count(pattern); t2 = t.replace(pattern, repl)
        else:
            t2, n = re.subn(pattern, repl, t, flags=flags)
        if n:
            open(p, 'w', encoding='utf-8').write(t2); n_total += n
    changes.append((pattern[:70].replace('\n', ' '), n_total))
    if n_total < count_min:
        sys.exit(f'FIX RULE DID NOT MATCH: {pattern[:80]!r}')

# 1. doubled article "the The X" produced by auto-linked titles
sub(r'(\b[Tt]he\s+<a [^>]*>)The ', r'\1')

# 2. writer-side "launch notes" wording
sub(r'spelling matches and genre figures from the launch notes \(', 'spelling matches and genre figures in the Unread Atlas corpus (', ['astrology.html'])
sub(r'a figure the launch notes flag as inflated by ration lists\.', 'a figure inflated by ration lists.', ['beer.html'])
sub(r'is only 31 lines in 22 texts and is described in\s+the launch notes as weak\.', 'is only 31 lines in 22 texts, too few to carry weight.', ['beer.html'])
sub(r'is flagged as unverified, following the launch notes\.', 'is unverified.', ['beer.html'])
sub(r'The launch notes flag <em>lullû</em> as rare in the CC0 glossary set\.', '<em>lullû</em> is rare in the CC0 glossary set.', ['creation-of-humankind.html'])
sub(r'The launch notes flag this as a broad figure\.', 'This is a broad figure.', ['guardian-dogs.html'])
sub(r', flagged as broad in the launch notes\.', ', a broad figure.', ['guardian-dogs.html'])
sub(r'in the broader set \(launch notes\)\.', 'in the broader set.', ['hand-of-a-god.html'])
sub(r'medical-genre texts\) from the launch notes\.', 'medical-genre texts).', ['hand-of-a-god.html'])
sub(r'comes from the CC0 ORACC set used in the launch notes\.', 'comes from the CC0 ORACC glossary set.', ['me.html'])
sub(r'ORACC CC0 glossary totals from the launch notes \(', 'ORACC CC0 glossary totals (', ['nibiru.html'])
sub(r'The launch notes record 2,384 mathematical texts in the Unread Atlas\s+corpus\.', 'The Unread Atlas corpus holds 2,384 mathematical texts.', ['numbering-system.html'])
sub(r'The count of 2,384 mathematical texts comes from the launch notes\.', 'The count of 2,384 mathematical texts is a genre count in the Unread Atlas corpus.', ['numbering-system.html'])
sub(r'The launch notes flag this as mostly administrative\s+\(including seal legends\)\.', 'Most of these are administrative (including seal legends).', ['scribes.html'])
sub(r'for the terms listed in the launch notes, not a manuscript census', 'for the King List vocabulary, not a manuscript census', ['sumerian-king-list.html'])

# 3. internal field and dataset names
sub(r'distinct (?:<em>)?canonical_id(?:</em>)? values', 'distinct text identifiers')
sub(r' \(names-v1, entry dn:kalkal\)', '', ['kalkal.html'])
sub(r' \(names-v1\)', '', ['mami-nintu.html', 'nusku.html'])

# 4. preview wording inside articles
sub(r' \(none was added to the media registry for this preview\)', '', ['lamashtu.html'])
sub(r'Tablets and objects that can be opened from this preview include', 'Tablets and objects on Unread Atlas that mention him include', ['pazuzu.html'])
sub(r'Every image is recorded in the media registry and credited here automatically\. Article figures pull their short caption, longer ‘About this image’ note, credit, and license from the same list, so a credit or path change does not require editing each page\.',
    'Every image used in an article is credited here with its creator, license and source link, together with its caption and a note on what it shows.', ['sources.html'])

# 5. tablet pages that do not exist as static /t/ pages: open them in the reader
for pid in ['P285809', 'P285811', 'P350093', 'P365306', 'P478941']:
    sub(f'href="/t/{pid}.html"', f'href="/map.html?id={pid}"', literal=True)

# 6. moved host
sub('https://cdli.ucla.edu/P384786', 'https://cdli.earth/P384786', literal=True)

# 7. udug: paraphrase translations taken from copyrighted editions
sub(r'<p>\s*No securely identified ancient picture of an udug survives\. The texts themselves\s+stress absence of identity\. In Udug-hul Tablet VI the evil udug is:\s*</p>\s*<blockquote class="quote">.*?</blockquote>',
    '<p>\n        No securely identified ancient picture of an udug survives. The texts themselves\n'
    '        stress absence of identity. Udug-hul Tablet VI (lines 184–185) describes the evil udug as one\n'
    '        who from the beginning was never called by name and never appeared in bodily form\n'
    '        (after Geller, <em>Evil Demons</em>, and Konstantopoulos 2015).\n      </p>', ['udug.html'])
sub(r'<blockquote class="quote">\s*“My father, the evil udug — its appearance.*?</blockquote>\s*<p>\s*Scholars stress that this lists effects',
    '<p>\n        In that report (Udug-hul XII 14–20) the evil udug is malignant in appearance and towering in\n'
    '        stature. It is not a god, yet its voice and radiance are great; it is gloomy, with a very dark\n'
    '        shadow and no brightness in its body, its claws drip bile and its step leaves poison\n'
    '        (after Konstantopoulos 2015 and Geller).\n      </p>\n      <p>\n        Scholars stress that this lists effects', ['udug.html'])
sub(r'gives a\s+Mischwesen with “head of a lion, hands and feet of an Anzû-bird”; Geller finds\s+that griffon-like hybrid “hardly sufficiently distinctive” for a standard look\.',
    'gives a\n        Mischwesen with a lion’s head and the hands and feet of an Anzû-bird; Geller finds\n        that griffon-like hybrid too indistinct to count as a standard look.', ['udug.html'])
sub(r'<strong>Quoted English</strong> from Udug-hul VI and XII is G\. Konstantopoulos’s translation \(2015\), after Geller\. It is quoted briefly for commentary\.',
    '<strong>Udug-hul VI and XII</strong> are described after G. Konstantopoulos (2015) and Geller, in paraphrase.', ['udug.html'])

for c in changes:
    print(f'{c[1]:4d}  {c[0]}')
