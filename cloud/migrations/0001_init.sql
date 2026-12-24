-- Accounts, sign-in, projects, billing state, API tokens and tracking data.

CREATE TABLE accounts (
  id            TEXT PRIMARY KEY,
  email         TEXT NOT NULL UNIQUE,
  created_at    TEXT NOT NULL,
  last_login_at TEXT
);

-- Single-use sign-in links. Only the SHA-256 of the token is stored.
CREATE TABLE login_tokens (
  token_hash TEXT PRIMARY KEY,
  email      TEXT NOT NULL,
  next_path  TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at    TEXT
);
CREATE INDEX login_tokens_email ON login_tokens (email, created_at);

CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX sessions_account ON sessions (account_id);

CREATE TABLE projects (
  id          TEXT PRIMARY KEY,
  account_id  TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  name        TEXT NOT NULL,
  domain      TEXT NOT NULL,
  brand_terms TEXT NOT NULL DEFAULT '[]',  -- JSON array of strings
  created_at  TEXT NOT NULL
);
CREATE INDEX projects_account ON projects (account_id);

CREATE TABLE competitors (
  id         TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  domain     TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (project_id, domain)
);

CREATE TABLE prompts (
  id         TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  text       TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (project_id, text)
);

-- Stripe subscription state; written only from verified webhooks.
CREATE TABLE subscriptions (
  account_id         TEXT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
  customer_id        TEXT NOT NULL,
  subscription_id    TEXT NOT NULL,
  status             TEXT NOT NULL,
  current_period_end TEXT,
  past_due_since     TEXT,
  updated_at         TEXT NOT NULL
);

-- Processed Stripe event ids, so a repeated delivery changes nothing.
CREATE TABLE webhook_events (
  event_id    TEXT PRIMARY KEY,
  type        TEXT NOT NULL,
  received_at TEXT NOT NULL
);

CREATE TABLE api_tokens (
  id           TEXT PRIMARY KEY,
  account_id   TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  token_hash   TEXT NOT NULL UNIQUE,
  created_at   TEXT NOT NULL,
  last_used_at TEXT,
  revoked_at   TEXT
);

CREATE TABLE runs (
  id          TEXT PRIMARY KEY,
  project_id  TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  kind        TEXT NOT NULL,  -- 'scheduled' | 'manual'
  status      TEXT NOT NULL,  -- 'queued' | 'running' | 'done' | 'skipped' | 'failed'
  skip_reason TEXT,
  created_at  TEXT NOT NULL,
  started_at  TEXT,
  finished_at TEXT
);
CREATE INDEX runs_project ON runs (project_id, created_at);

-- One engine answer to one prompt in one run. status 'missing' = failed call, never "not cited".
CREATE TABLE answers (
  id         TEXT PRIMARY KEY,
  run_id     TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
  prompt_id  TEXT NOT NULL REFERENCES prompts (id) ON DELETE CASCADE,
  engine     TEXT NOT NULL,
  status     TEXT NOT NULL,  -- 'ok' | 'missing'
  text       TEXT NOT NULL DEFAULT '',
  cited_urls TEXT NOT NULL DEFAULT '[]',  -- JSON array, engine order
  error      TEXT,
  cost_usd   REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX answers_run ON answers (run_id);
CREATE INDEX answers_prompt ON answers (prompt_id, engine, created_at);

-- Whether each tracked domain (project or competitor) is cited or mentioned in an answer.
CREATE TABLE answer_domains (
  answer_id      TEXT NOT NULL REFERENCES answers (id) ON DELETE CASCADE,
  domain         TEXT NOT NULL,
  is_project     INTEGER NOT NULL,
  cited          INTEGER NOT NULL,
  first_position INTEGER,
  mentioned      INTEGER NOT NULL,
  PRIMARY KEY (answer_id, domain)
);

-- Cost ledger for quotas and the service-wide daily budget. Rows outlive a deleted
-- account without identifying it.
CREATE TABLE usage (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id TEXT REFERENCES accounts (id) ON DELETE SET NULL,
  kind       TEXT NOT NULL,  -- 'engine' | 'manual_run' | 'fix'
  engine     TEXT,
  cost_usd   REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX usage_account ON usage (account_id, kind, created_at);
CREATE INDEX usage_created ON usage (created_at);
