-- Phase 10.1: server-side sessions with absolute expiry and explicit revocation.
-- Only the SHA-256 hash of a session token is stored; the bearer value is returned
-- once at login and never persisted in plaintext.

CREATE TABLE auth_sessions (
  id INTEGER PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  profile_id INTEGER REFERENCES profiles(id) ON DELETE CASCADE,
  is_admin INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0,1)),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  last_seen_at TEXT,
  revoked_at TEXT,
  CHECK (is_admin = 1 OR profile_id IS NOT NULL)
);

CREATE INDEX idx_auth_sessions_profile ON auth_sessions(profile_id, expires_at);
CREATE INDEX idx_auth_sessions_expiry ON auth_sessions(expires_at);
