-- Phase 8: Read-only Gmail OAuth connections, one-time OAuth state, and sync cursors.
-- Stores only encrypted OAuth tokens and Gmail cursors; never raw email bodies.

ALTER TABLE ingestion_runs ADD COLUMN emails_rejected INTEGER NOT NULL DEFAULT 0;

CREATE TABLE gmail_connections (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL UNIQUE REFERENCES profiles(id) ON DELETE CASCADE,
  account_email TEXT,
  encrypted_refresh_token TEXT,
  encrypted_access_token TEXT,
  access_token_expires_at TEXT,
  scopes TEXT NOT NULL DEFAULT '',
  history_id TEXT,
  status TEXT NOT NULL DEFAULT 'CONNECTED'
    CHECK (status IN ('CONNECTED','REVOKED','ERROR')),
  last_sync_at TEXT,
  last_sync_status TEXT,
  last_sync_error_code TEXT,
  connected_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE gmail_oauth_states (
  state TEXT PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  code_verifier TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  expires_at TEXT NOT NULL,
  used_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_gmail_states_profile ON gmail_oauth_states(profile_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_gmail_connections_status ON gmail_connections(status);
