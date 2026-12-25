-- Email preferences, per-run notification marker, and fixes.

ALTER TABLE accounts ADD COLUMN digest_emails INTEGER NOT NULL DEFAULT 1;
ALTER TABLE accounts ADD COLUMN alert_emails INTEGER NOT NULL DEFAULT 1;
ALTER TABLE runs ADD COLUMN notified_at TEXT;

-- A section rewrite for one prompt on one page of the project. Offered only when it
-- passes the fidelity gate (status 'rewritten'); 'withheld' keeps the violations.
CREATE TABLE fixes (
  id              TEXT PRIMARY KEY,
  project_id      TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  prompt_id       TEXT NOT NULL REFERENCES prompts (id) ON DELETE CASCADE,
  page_url        TEXT NOT NULL,
  sources         TEXT NOT NULL DEFAULT '[]',  -- JSON: cited URLs the rewrite is compared with
  status          TEXT NOT NULL,               -- queued | running | rewritten | withheld | no_fix | error
  outcome         TEXT,                        -- fix-gaps status, e.g. rejected_fidelity_rules
  section_heading TEXT,
  original_text   TEXT,
  rewritten_text  TEXT,
  attempts        INTEGER NOT NULL DEFAULT 0,
  violations      TEXT NOT NULL DEFAULT '[]',  -- JSON
  report          TEXT NOT NULL DEFAULT '{}',  -- JSON: diagnosis, verification, sources fetched
  cost_usd        REAL NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL,
  finished_at     TEXT,
  deployed_at     TEXT
);
CREATE INDEX fixes_project ON fixes (project_id, created_at);
CREATE INDEX fixes_status ON fixes (status, created_at);
