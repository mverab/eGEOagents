-- Page audits from the dashboard: the URL audit's checks and feature scores, plus
-- JSON-LD suggestions built from the page (openspec add-hosted-app, tasks 5.1 and 5.4).
CREATE TABLE audits (
  id          TEXT PRIMARY KEY,
  project_id  TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  page_url    TEXT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('ok', 'error')),
  report      TEXT,             -- JSON: url_audit.audit_url without the rewrite
  schema      TEXT,             -- JSON: list of {type, why, json}
  error       TEXT,
  created_at  TEXT NOT NULL
);
CREATE INDEX audits_project ON audits (project_id, created_at);
