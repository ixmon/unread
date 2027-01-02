// Package schema is the unread.sqlite DDL.
//
// held_out and heldout_sets are internal. Tool queries must not select them.
// human_ok and machine_ok are importer decisions used as a second check at read time.
package schema

const DDL = `
CREATE TABLE meta(
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE source(
  id TEXT PRIMARY KEY,
  name TEXT,
  url TEXT,
  license TEXT,
  citation TEXT,
  can_republish_atf INTEGER,
  can_republish_translation INTEGER
);

CREATE TABLE licence_registry(
  project TEXT,
  source_id TEXT,
  status TEXT,
  can_republish INTEGER,
  flags TEXT,
  PRIMARY KEY (source_id, project)
);

CREATE TABLE author_rule(
  mode TEXT NOT NULL,
  pattern TEXT NOT NULL,
  PRIMARY KEY (mode, pattern)
);

CREATE TABLE tablet(
  rid INTEGER PRIMARY KEY,
  src TEXT NOT NULL,
  id TEXT NOT NULL,
  canonical_id TEXT,
  designation TEXT,
  language TEXT,
  period TEXT,
  genre TEXT,
  provenience TEXT,
  museum_no TEXT,
  collection TEXT,
  object_type TEXT,
  lat REAL,
  lon REAL,
  project TEXT,
  licence_status TEXT,
  blocklist INTEGER NOT NULL DEFAULT 0,
  etcsl_composite INTEGER NOT NULL DEFAULT 0,
  eval_only INTEGER NOT NULL DEFAULT 0,
  restricted INTEGER NOT NULL DEFAULT 0,
  atf_allowed INTEGER NOT NULL DEFAULT 0,
  human_ok INTEGER NOT NULL DEFAULT 0,
  machine_ok INTEGER NOT NULL DEFAULT 0,
  is_ebl INTEGER NOT NULL DEFAULT 0,
  held_out INTEGER NOT NULL DEFAULT 0,
  heldout_sets TEXT,
  text_withheld TEXT,
  n_lines INTEGER,
  UNIQUE (src, id)
);

-- edition is one ORACC project of a tablet. Tools must not select it.
-- The tablet row is the catalogue project. English from other projects is
-- stored on that tablet, and edition says whether each project may contribute.
-- author_only marks a project that exists only because a translation is
-- credited to "ORACC project …", with no text tag and no pair tag.
CREATE TABLE edition(
  src TEXT NOT NULL,
  id TEXT NOT NULL,
  project TEXT NOT NULL DEFAULT '',
  catalogue INTEGER NOT NULL DEFAULT 0,
  human_ok INTEGER NOT NULL DEFAULT 0,
  machine_ok INTEGER NOT NULL DEFAULT 0,
  blocklist INTEGER NOT NULL DEFAULT 0,
  eval_only INTEGER NOT NULL DEFAULT 0,
  etcsl INTEGER NOT NULL DEFAULT 0,
  licence_status TEXT,
  author_only INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (src, id, project)
);

CREATE TABLE line(
  lid INTEGER PRIMARY KEY,
  rid INTEGER NOT NULL,
  seq INTEGER,
  line_no TEXT,
  surface TEXT,
  lang TEXT,
  atf TEXT,
  atf_ascii TEXT
);

CREATE TABLE english(
  eid INTEGER PRIMARY KEY,
  rid INTEGER NOT NULL,
  lid INTEGER,
  line_ref TEXT,
  content TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('human', 'machine')),
  model TEXT,
  model_version TEXT,
  label TEXT,
  author TEXT,
  license TEXT,
  project TEXT,
  eval_only INTEGER NOT NULL DEFAULT 0,
  damage_class TEXT
);

CREATE TABLE heldout_ids(
  tablet_id TEXT NOT NULL,
  set_name TEXT NOT NULL,
  PRIMARY KEY (tablet_id, set_name)
);

CREATE TABLE article(
  slug TEXT PRIMARY KEY,
  label TEXT,
  kind_label TEXT,
  blurb TEXT,
  tradition TEXT,
  eras TEXT,
  type TEXT,
  body_text TEXT,
  url TEXT
);

CREATE TABLE article_tablet(
  slug TEXT NOT NULL,
  tablet_id TEXT NOT NULL,
  PRIMARY KEY (slug, tablet_id)
);

CREATE TABLE name(
  name_id TEXT PRIMARY KEY,
  headword TEXT,
  citation_form TEXT,
  pos TEXT,
  project TEXT,
  spellings TEXT,
  license TEXT
);

CREATE TABLE god_link(
  link_id TEXT PRIMARY KEY,
  mesopotamian TEXT,
  other_tradition TEXT,
  other_name TEXT,
  link_type TEXT,
  equation_made_by TEXT,
  date_of_equation TEXT,
  where_ TEXT,
  source_kind TEXT,
  confidence TEXT,
  in_staged_corpus TEXT,
  note TEXT
);

CREATE VIRTUAL TABLE fts_meta USING fts5(
  ids, place, period, genre, coll,
  content='',
  tokenize='unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE fts_atf USING fts5(
  atf,
  content='',
  tokenize='unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE fts_en USING fts5(
  en,
  content='',
  tokenize='porter unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE fts_article USING fts5(
  slug, label, blurb, body_text,
  tokenize='porter unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE fts_name USING fts5(
  headword, citation_form, spellings,
  tokenize='unicode61 remove_diacritics 2'
);
`

// Indexes are created after the bulk load.
const Indexes = `
CREATE INDEX idx_line_rid ON line(rid);
CREATE INDEX idx_english_rid ON english(rid);
CREATE INDEX idx_english_lid ON english(lid);
CREATE INDEX idx_tablet_id ON tablet(id);
CREATE INDEX idx_tablet_canonical ON tablet(canonical_id);
CREATE INDEX idx_tablet_museum ON tablet(museum_no);
CREATE INDEX idx_article_tablet ON article_tablet(tablet_id);
`
