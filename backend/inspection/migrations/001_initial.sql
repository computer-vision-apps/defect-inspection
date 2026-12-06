CREATE TABLE jobs (
  id TEXT PRIMARY KEY,
  owner TEXT NOT NULL,
  request_key TEXT NOT NULL,
  assets TEXT NOT NULL CHECK (json_valid(assets)),
  model TEXT NOT NULL,
  model_hash TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued','running','completed','cancelled','failed')),
  attempt INTEGER NOT NULL CHECK (attempt BETWEEN 1 AND 5),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  error TEXT,
  UNIQUE (owner, request_key)
);
CREATE INDEX jobs_owner ON jobs(owner, created_at DESC);
CREATE INDEX jobs_queue ON jobs(status, updated_at);
CREATE TABLE findings (
  job_id TEXT NOT NULL REFERENCES jobs(id),
  asset_id TEXT NOT NULL,
  result TEXT NOT NULL CHECK (json_valid(result)),
  aligned BLOB NOT NULL,
  overlay BLOB NOT NULL,
  PRIMARY KEY (job_id, asset_id)
);
CREATE TABLE review_events (
  job_id TEXT NOT NULL,
  asset_id TEXT NOT NULL,
  version INTEGER NOT NULL CHECK (version BETWEEN 1 AND 20),
  disposition TEXT NOT NULL CHECK (disposition IN ('accept','reject','hold')),
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (job_id, asset_id, version),
  FOREIGN KEY (job_id, asset_id) REFERENCES findings(job_id, asset_id)
);
CREATE TABLE annotations (
  owner TEXT NOT NULL,
  asset_id TEXT NOT NULL,
  version INTEGER NOT NULL CHECK (version BETWEEN 1 AND 30),
  label TEXT NOT NULL CHECK (label IN ('roi','missing_insert','surface_damage')),
  box TEXT NOT NULL CHECK (json_valid(box)),
  note TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (owner, asset_id, version)
);
PRAGMA user_version = 1;
