-- Real products: every job belongs to a category and records the policy it used; uploads and saved policies.
ALTER TABLE jobs ADD COLUMN category TEXT NOT NULL DEFAULT 'synthetic-tray';
ALTER TABLE jobs ADD COLUMN policy TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(policy));
CREATE TABLE uploads (
  id TEXT PRIMARY KEY,
  owner TEXT NOT NULL,
  name TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  content BLOB NOT NULL,
  size INTEGER NOT NULL CHECK (size > 0),
  width INTEGER NOT NULL CHECK (width > 0),
  height INTEGER NOT NULL CHECK (height > 0),
  created_at TEXT NOT NULL
);
CREATE INDEX uploads_owner ON uploads(owner, created_at);
CREATE TABLE policies (
  owner TEXT NOT NULL,
  category TEXT NOT NULL,
  model TEXT NOT NULL,
  version INTEGER NOT NULL CHECK (version BETWEEN 2 AND 50),
  low REAL NOT NULL,
  high REAL NOT NULL,
  note TEXT NOT NULL,
  counts TEXT NOT NULL CHECK (json_valid(counts)),
  created_at TEXT NOT NULL,
  PRIMARY KEY (owner, category, model, version),
  CHECK (low >= 0 AND low <= high)
);
-- SQLite cannot change a CHECK constraint, so the annotations table is rebuilt to allow the "defect" label.
CREATE TABLE annotations_v2 (
  owner TEXT NOT NULL,
  asset_id TEXT NOT NULL,
  version INTEGER NOT NULL CHECK (version BETWEEN 1 AND 30),
  label TEXT NOT NULL CHECK (label IN ('roi','defect','missing_insert','surface_damage')),
  box TEXT NOT NULL CHECK (json_valid(box)),
  note TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (owner, asset_id, version)
);
INSERT INTO annotations_v2 SELECT owner, asset_id, version, label, box, note, created_at FROM annotations;
DROP TABLE annotations;
ALTER TABLE annotations_v2 RENAME TO annotations;
PRAGMA user_version = 2;
