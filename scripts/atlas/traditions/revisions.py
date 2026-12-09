#!/usr/bin/env python3
"""Source-checked size figures and citations for the traditions survey.

Each entry replaces the size, corpus note and references of one row in data.ROWS.
Fields: lo/hi = count (a range when hi is set), unit = what is counted, est = estimate,
item = True when the unit is a physical item that can be ranked against other items
(False for words, sentences and glyphs), refs = source keys from NEW_SRC / SRC.
A row with lo=None has no confirmed count and sorts last.
"""
from __future__ import annotations

NEW_SRC = {
    "cigsae": ["CIGS-AE: a quantitative index of cuneiform inscriptions", "Cuneiform Digital Library Notes 2024:2", "https://cdli.mpiwg-berlin.mpg.de/articles/cdln/2024-2"],
    "unescoKul": ["The Old Assyrian Merchant Archives of Kültepe (Memory of the World nomination)", "UNESCO", "https://media.unesco.org/sites/default/files/webform/mow001/turkey_kultepe_eng.pdf"],
    "charpin": ["L'historien face aux archives paléo-babyloniennes (Mari archives)", "Dominique Charpin, via Digitorient", "http://digitorient.com/wp/wp-content/uploads/2009/10/Charpin-Archives-pale%CC%81o-babyloniennes.pdf"],
    "ebda": ["Ebla Digital Archives (EbDA v.2)", "Ca’ Foscari University of Venice", "https://ebda.cnr.it/index"],
    "unescoBog": ["The Hittite cuneiform tablets from Boğazköy", "UNESCO Memory of the World", "https://www.unesco.org/en/memory-world/hittite-cuneiform-tablets-bogazkoy"],
    "ediana": ["eDiAna: Digital Philological-Etymological Dictionary of the Minor Ancient Anatolian Corpus Languages", "LMU Munich", "https://www.ediana.gwi.uni-muenchen.de/"],
    "dssIAA": ["The Digital Library", "Leon Levy Dead Sea Scrolls Digital Library, Israel Antiquities Authority", "https://www.deadseascrolls.org.il/about-the-project/the-digital-library"],
    "camGeniza": ["Discarded history: treasures of the Cairo Genizah", "University of Cambridge", "https://www.cam.ac.uk/stories/discarded-history-treasures-of-the-cairo-genizah"],
    "ees": ["The Oxyrhynchus Papyri", "Egypt Exploration Society", "https://www.ees.ac.uk/papyri/"],
    "dbmnt": ["Database of Medieval Nubian Texts", "University of Warsaw", "https://dbmnt.uw.edu.pl/"],
    "damos": ["DĀMOS: Database of Mycenaean at Oslo", "University of Oslo", "https://damos.hf.uio.no/about/content/"],
    "damosPaper": ["Exporting Mycenaean: from a relational database to EpiDoc XML files", "Digital Humanities in the Nordic and Baltic Countries", "https://journals.uio.no/dhnbpub/article/download/12295/10165"],
    "sigla": ["SigLA: the Signs of Linear A", "SigLA project", "https://sigla.phis.me/about.html"],
    "lehmann": ["Etruscan literature: inscriptions", "Christian Lehmann, University of Erfurt", "https://christianlehmann.eu/ling/sprachen/languages_antiquity/etruscan/etr_literature_2.html"],
    "larth": ["Larth: dataset and machine translation for Etruscan", "arXiv", "https://arxiv.org/abs/2310.05688"],
    "lexlep": ["Lexicon Leponticum", "University of Vienna", "https://lexlep.univie.ac.at/"],
    "chinak": ["Jiaguwen: oracle bone inscriptions", "ChinaKnowledge.de", "http://www.chinaknowledge.de/Literature/Historiography/oracle.html"],
    "tib84": ["Facts and figures about the Kangyur and Tengyur", "84000", "https://84000.co/facts-and-figures-about-kangyur-and-tengyur"],
    "idpCave": ["What was stored in Cave 17?", "International Dunhuang Programme, British Library", "https://idp.bl.uk/discover/learning/dunhuang/dunhuang-articles/cave-17-the-library-cave/what-was-stored-in-cave-17/"],
    "mate": ["Depository of Manuscripts", "Matenadaran", "https://matenadaran.am/en/matenadaran/research-institute/scientific-and-technical-departments/depository-of-manuscripts/"],
    "bbcTimb": ["How Timbuktu’s manuscripts were smuggled to safety", "BBC News", "https://www.bbc.com/news/magazine-22704960"],
    "ispc": ["Recueil des Inscriptions en Linéaire A (RILA), supplement 1", "ISPC-CNR", "https://www.ispc.cnr.it/en/2025/05/23/recueil-des-inscriptions-en-lineaire-a/"],
    "oghamGla": ["OG(H)AM: digital corpus of ogham", "Dublin Institute for Advanced Studies and University of Glasgow", "https://ogham.celt.dias.ie/menu.php?lang=en&menuitem=10"],
    "ogham3d": ["Ogham in 3D", "Dublin Institute for Advanced Studies", "https://ogham.celt.dias.ie/version2013/menu.php?lang=en&menuitem=05"],
    "runtext": ["Scandinavian Runic-text Database (Samnordisk runtextdatabas)", "Uppsala University, via the Swedish National Data Service", "https://researchdata.se/en/catalogue/dataset/ext0079-1"],
    "handrit": ["Handrit.is: statistics", "Handrit.is joint manuscript catalogue", "https://handrit.is/statistics?lang=en"],
    "doec": ["Dictionary of Old English Electronic Corpus", "Dictionary of Old English, via the CoRD corpus register", "https://varieng.helsinki.fi/CoRD/corpora/DOEC/"],
    "baums": ["Project summary: Gāndhārī manuscripts and the Catalog of Gāndhārī Texts", "Stefan Baums and Andrew Glass", "https://lic.dila.edu.tw/assets/ckfinder/userfiles/files/aming_tu_baums_glass_project_summary.pdf"],
    "ihpBronze": ["An introduction to the Shang and Zhou Bronze Inscriptions and Bronze Artifacts Database", "Academia Sinica Institute of History and Philology, weekly newsletter no. 1232", "https://newsletter.sinica.edu.tw/reviews/knowledge/1232.pdf"],
    "unescoKor": ["Printing woodblocks of the Tripitaka Koreana and miscellaneous Buddhist scriptures", "UNESCO Memory of the World", "https://www.unesco.org/en/memory-world/printing-woodblocks-tripitaka-koreana-and-miscellaneous-buddhist-scriptures"],
    "angkorInv": ["2017 Inventory of Khmer Inscriptions", "Angkor Database", "https://angkordatabase.asia/publications/2017-inventory-of-khmer-inscriptions"],
    "csai": ["CSAI: Corpus of South Arabian Inscriptions", "DASI, Digital Archive for the Study of pre-Islamic Arabian Inscriptions", "https://dasi.cnr.it/project/1/"],
    "zamora": ["Phoenician Digital Epigraphy: CIP Project, the State of the Art", "J. Á. Zamora, De Gruyter", "https://www.degruyterbrill.com/document/doi/10.1515/9783110607208-008/html"],
    "syrHer": ["Syriac Manuscripts and Scribes", "Syriac Heritage Project", "https://www.syriacheritageproject.org/home/syriac-heritage/syriac-manuscripts-and-scribes"],
    "mom": ["Monasterium.net", "Monasterium.net virtual archive", "https://www.monasterium.net"],
    "kitab25": ["OpenITI release, version 2025.1.9 (subcorpus statistics)", "KITAB project", "https://kitab-project.org/OpenITI-Release-version-2025-1-9/"],
}

UNK = "Size not confirmed in the sources reviewed"


def R(idx, name, corpus, lo=None, hi=None, unit="", est=False, item=True, refs=(), untr=None):
    return (idx, name, dict(corpus=corpus, lo=lo, hi=hi, unit=unit, est=est, item=item, refs=(None if refs is None else list(refs)), untr=untr))


REVISE = [
    R(0, "Sumerian", "About 530,000 cuneiform inscriptions and fragments overall (Streck 2010, cited in CIGS-AE); CDLI holds records on about 390,000 artifacts", 530000, None, "artifacts", True, True, ["cigsae", "cdli", "oraccAbout", "oraccData"], "Very high (est.)"),
    R(1, "Proto-cuneiform", "About 8,000 tablets", 8000, None, "tablets", True, True, ["ns", "cdli"]),
    R(2, "Old Assyrian", "About 23,500 tablets and envelopes from the merchant houses", 23500, None, "tablets and envelopes", False, True, ["unescoKul", "cdli"]),
    R(3, "Mari", "About 20,000 inventory numbers (tablets and fragments), roughly 13,000 texts once joined; about 8,000 fully published by 2008", 20000, None, "tablets and fragments", True, True, ["charpin"]),
    R(4, "Ebla", "3,182 tablets in the Ebla Digital Archives (v.2); the total of inscribed objects is not confirmed", 3182, None, "tablets in the digital archive", False, True, ["ebda"]),
    R(5, "Hittite", "Nearly 25,000 tablets from Boğazköy; TLHdig transliterates more than 98% of the published Hittite cuneiform fragments", 25000, None, "tablets", True, True, ["unescoBog", "hpm", "tlhzenodo"]),
    R(6, "Luwian", "Size not confirmed for this script alone; eDiAna’s corpus module holds 942 texts (38,101 word tokens) across Luwian, Pisidian, Palaic, Milyan, Lydian and Lycian", None, None, "", False, True, ["ediana"]),
    R(7, "Hurrian", UNK, None, None, "", False, True, []),
    R(8, "Lycian", "Counted together with Luwian and other small Anatolian languages in eDiAna (942 texts); counts for each language are not confirmed", None, None, "", False, True, ["ediana"]),
    R(9, "Proto-Elamite", "About 1,700 tablets", 1700, None, "tablets", True, True, ["ns"]),
    R(10, "Linear Elamite", "About 40 short inscriptions", 40, None, "inscriptions", True, True, ["ns"]),
    R(11, "Elamite cuneiform", "15,000–18,000 Elamite documents; 2,284 published; OCHRE holds 7,500+ editions", 15000, 18000, "documents", True, True, ["pfa", "iranica", "ochre"]),
    R(12, "Old Persian", "Small royal-inscription corpus; size unknown", None, None, "", False, True, ["cdliHome"]),
    R(13, "Avestan", UNK, None, None, "", False, True, []),
    R(14, "Bactrian", UNK, None, None, "", False, True, []),
    R(15, "Ugaritic", "456 texts in the Copenhagen Ugaritic Corpus open dataset", 456, None, "texts in the dataset", False, True, ["utdb", "cuc"]),
    R(16, "Phoenician", "About 12,000 documents in the Phoenician-Punic corpus, spread across the Mediterranean (Zamora, CIP project)", 12000, None, "inscriptions", True, True, ["zamora"]),
    R(17, "Hebrew inscriptions", "About 930 Dead Sea Scrolls manuscripts, made up of thousands of fragments; the count of Palaeo-Hebrew inscriptions is not confirmed", 930, None, "manuscripts", False, True, ["dssIAA"]),
    R(18, "Cairo Geniza", "Over 200,000 fragments at Cambridge University Library alone; the total across all collections is not confirmed", 200000, None, "fragments (Cambridge only)", False, True, ["camGeniza"]),
    R(19, "Imperial", UNK, None, None, "", False, True, []),
    R(20, "Egyptian hieroglyphic", "TLA Earlier Egyptian corpus (version 18): 55,026 sentences, of which 12,773 are fully intact in the open dataset", 55026, None, "sentences", False, False, ["tla"]),
    R(21, "Demotic", "Size category on the TLA Demotic dataset card: 10,000–100,000 sentences", 10000, 100000, "sentences", True, False, ["tlaDem"]),
    R(22, "Coptic", "More than 2,380,000 words in the Coptic SCRIPTORIUM corpora", 2380000, None, "words", False, False, ["cop", "copBlog"]),
    R(23, "Greek and Latin papyri", "More than 500,000 fragments in the Oxyrhynchus collection; about 6,000 texts published", 500000, None, "fragments", False, True, ["ees", "idp", "ddbdp"]),
    R(24, "Meroitic", "1,278 numbered inscriptions in the REM catalogue", 1278, None, "inscriptions", False, True, ["rem"]),
    R(25, "Old Nubian", "DBMNT holds 4,518 records covering all written expression of medieval Nubia, in several languages; the Old Nubian share is not given", None, None, "", False, True, ["dbmnt"]),
    R(26, "Cretan", UNK, None, None, "", False, True, []),
    R(27, "Linear A", "1,534 documents and 7,574 signs after the first supplement to the Recueil des Inscriptions en Linéaire A; SigLA is the open database", 1534, None, "documents", False, True, ["ispc", "sigla"]),
    R(28, "Linear B", "About 6,000 published documents and about 100 unpublished", 6000, None, "documents", True, True, ["damos", "damosPaper"]),
    R(29, "Cypro-Minoan", UNK, None, None, "", False, True, []),
    R(30, "Cypriot", UNK, None, None, "", False, True, []),
    R(31, "Greek inscriptions", UNK, None, None, "", False, True, []),
    R(32, "Etruscan", "About 12,000–13,000 inscriptions, mostly short", 12000, 13000, "inscriptions", True, True, ["lehmann", "larth"]),
    R(33, "Minor Italic", "517 inscriptions in the Lexicon Leponticum, covering Lepontic and Cisalpine Gaulish; the other Italic and Alpine languages add to this", 517, None, "inscriptions (Lepontic and Cisalpine Gaulish only)", False, True, ["lexlep"]),
    R(34, "Latin inscriptions", "Size not confirmed in the sources reviewed; EDH publishes its data and API under CC BY-SA 4.0", None, None, "", False, True, ["edh"]),
    R(35, "Gaulish", UNK, None, None, "", False, True, []),
    R(36, "Ogham", "About 500 extant objects inscribed in ogham (OG(H)AM project, 2025); an earlier project page gives about 400 stone monuments", 500, None, "inscribed objects", True, True, ["oghamGla", "ogham3d"]),
    R(37, "Pictish", "Count unknown", None, None, "", False, True, []),
    R(38, "Runic", "About 6,500 inscriptions in the Scandinavian Runic-text Database (the Dala inscriptions are not yet included)", 6500, None, "inscriptions", True, True, ["runtext"]),
    R(39, "Old Norse", "17,948 manuscripts in the Handrit.is joint catalogue (Icelandic, Danish and other collections, all periods)", 17948, None, "manuscripts (Handrit.is catalogue, all periods)", False, True, ["handrit"]),
    R(40, "Old English", "3,060 Old English texts in the Dictionary of Old English Electronic Corpus; Gothic and Old Saxon add to this", 3060, None, "texts (Old English only)", False, True, ["doec"]),
    R(41, "Indus", "Mahadevan 1977 records 2,906 inscribed objects (3,548 lines of text); about 3,700 objects have been unearthed in all, published in the three CISI volumes. The standard catalogues are copyrighted", 2906, 3700, "inscribed objects", True, True, ["yadav"]),
    R(42, "Early Tamil", UNK, None, None, "", False, True, []),
    R(43, "Early Indian", UNK, None, None, "", False, True, ["dharma"]),
    R(44, "Gāndhārī", "About 150 substantial manuscripts (Baums and Glass); inscriptions add to this", 150, None, "manuscripts (inscriptions not counted)", True, True, ["baums"]),
    R(45, "Sanskrit", None, 10000000, None, "manuscripts, all languages", True, True, None),
    R(46, "Pali", "Size not counted in items", None, None, "", False, True, ["sutta"]),
    R(47, "Tibetan", "Kangyur: 1,169 texts; Tengyur: 4,093 texts (Peking editions)", 5262, None, "texts", False, True, ["tib84"]),
    R(48, "Dunhuang", "About 50,000 items found in the Library Cave (Cave 17) alone; the full count across Silk Road collections is not confirmed", 50000, None, "items (Library Cave only)", True, True, ["idpCave"]),
    R(49, "Tocharian", UNK, None, None, "", False, True, []),
    R(50, "Khotanese", UNK, None, None, "", False, True, []),
    R(51, "Tangut", UNK, None, None, "", False, True, []),
    R(52, "Khitan", UNK, None, None, "", False, True, []),
    R(53, "Oracle bone", "More than 150,000 pieces of oracle bone excavated", 150000, None, "pieces", False, True, ["chinak"]),
    R(54, "Chinese bronze", "About 12,000 inscribed bronzes in the Academia Sinica bronze database at its 2009 opening", 12000, None, "inscribed bronzes", True, True, ["ihpBronze"]),
    R(55, "Bamboo", UNK, None, None, "", False, True, []),
    R(56, "Chinese Buddhist", None, 4868, None, "texts", False, True, None),
    R(57, "Korea", "81,258 woodblocks carry the Goryeo Tripitaka and miscellaneous Buddhist scriptures, stored at Haeinsa", 81258, None, "printing woodblocks (Tripitaka Koreana set)", False, True, ["unescoKor"]),
    R(58, "Japan", UNK, None, None, "", False, True, []),
    R(59, "Old Khmer", "1,360 entries in the 2017 Inventory of Khmer Inscriptions (an update to 1,562 K. numbers is planned); Cham inscriptions add to this", 1360, None, "inscription entries (Khmer only)", False, True, ["angkorInv", "dharma"]),
    R(60, "Pyu", UNK, None, None, "", False, True, []),
    R(61, "Old Javanese", UNK, None, None, "", False, True, ["dharma"]),
    R(62, "Ge", None, 200000, None, "codices", True, True, None),
    R(63, "South Arabian", "Over 18,000 Ancient South Arabian texts (CSAI)", 18000, None, "texts", False, True, ["csai"]),
    R(64, "Desert inscriptions", UNK, None, None, "", False, True, []),
    R(65, "Maya", "Over 200,000 hieroglyphs from thousands of inscribed objects in the Maya Hieroglyphic Database", 200000, None, "hieroglyphs", False, False, ["mhd", "idiom"]),
    R(66, "Zapotec", UNK, None, None, "", False, True, []),
    R(67, "Mixtec", UNK, None, None, "", False, True, []),
    R(68, "Khipu", None, 1300, 1600, "khipus", True, True, None),
    R(69, "Medieval Latin", "More than 650,000 mostly medieval and early modern charters online in Monasterium.net; codices and other Latin manuscripts add to this", 650000, None, "charters online (Monasterium.net only)", False, True, ["mon", "mom"]),
    R(70, "Medieval vernaculars", UNK, None, None, "", False, True, []),
    R(71, "Old Church Slavonic", None, 1000, None, "documents", True, True, None),
    R(72, "Greek manuscripts", "Nearly 40,000 manuscripts in about 1,300 libraries when Pinakes went online in 2008; the database has grown since", 40000, None, "manuscripts (Pinakes, 2008 launch figure)", True, True, ["pinakes", "awol"]),
    R(73, "Syriac", "An estimated 20,000 Syriac manuscripts worldwide, in public and private collections", 20000, None, "manuscripts", True, True, ["syrHer"]),
    R(74, "Arabic manuscripts", "13,320 digital Arabic texts (8,755 unique titles) in OpenITI release 2025.1.9", 13320, None, "texts (OpenITI only)", False, True, ["openiti", "openitiC", "kitab25"]),
    R(75, "Early New Persian", "354 Persian texts (351 unique titles) in OpenITI release 2025.1.9, spanning all periods", 354, None, "texts (OpenITI, all periods)", False, True, ["openiti", "kitab25"]),
    R(76, "West African", "An estimated 285,000 manuscripts delivered to safety in Bamako in 2012–13", 285000, None, "manuscripts", True, True, ["bbcTimb"]),
    R(77, "Armenian", "About 23,000 manuscripts, fragments and talismans at the Matenadaran alone; the worldwide total is not confirmed", 23000, None, "manuscripts and fragments (Matenadaran only)", True, True, ["mate"]),
    R(78, "Georgian", UNK, None, None, "", False, True, []),
    R(79, "Voynich", "One codex", 1, None, "codex", False, True, []),
    R(80, "Rongorongo", UNK, None, None, "", False, True, []),
    R(81, "Iberian", UNK, None, None, "", False, True, []),
]


def apply(rows, src):
    src.update(NEW_SRC)
    assert len(REVISE) == len(rows), (len(REVISE), len(rows))
    for idx, name, f in REVISE:
        row = rows[idx]
        assert row["name"].startswith(name), (idx, name, row["name"])
        corpus, refs, untr = f.pop("corpus"), f.pop("refs"), f.pop("untr")
        if corpus is not None:
            row["corpus"] = corpus
        if refs is not None:
            row["refs"] = refs
        if untr:
            row["untr"] = untr
        lo, hi, item = f["lo"], f["hi"], f["item"]
        row["lo"], row["hi"], row["unit"], row["est"], row["item"] = lo, hi, f["unit"], f["est"], item
        key = 0
        if lo is not None and item:
            key = int(round((lo + hi) / 2)) if hi else lo
        row["n"] = key
    return rows
