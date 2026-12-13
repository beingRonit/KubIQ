-- Phase 6: Durable synchronization, retry, lease/claim, and analytics-recovery state.

ALTER TABLE ingestion_runs ADD COLUMN status TEXT NOT NULL DEFAULT 'RUNNING'
  CHECK (status IN ('PENDING','RUNNING','COMPLETED','PARTIAL','RETRYABLE','FAILED'));
ALTER TABLE ingestion_runs ADD COLUMN analytics_status TEXT NOT NULL DEFAULT 'NOT_NEEDED'
  CHECK (analytics_status IN ('NOT_NEEDED','PENDING','COMPLETED','FAILED'));
ALTER TABLE ingestion_runs ADD COLUMN analytics_error_code TEXT;
ALTER TABLE ingestion_runs ADD COLUMN emails_skipped_duplicate INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ingestion_runs ADD COLUMN emails_retryable INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ingestion_runs ADD COLUMN emails_failed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ingestion_runs ADD COLUMN emails_needs_replay INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ingestion_runs ADD COLUMN last_error_code TEXT;

ALTER TABLE emails ADD COLUMN last_attempt_at TEXT;
ALTER TABLE emails ADD COLUMN next_retry_at TEXT;
ALTER TABLE emails ADD COLUMN claim_expires_at TEXT;
ALTER TABLE emails ADD COLUMN claimed_by TEXT;
ALTER TABLE emails ADD COLUMN retryable INTEGER NOT NULL DEFAULT 0 CHECK (retryable IN (0,1));
ALTER TABLE emails ADD COLUMN needs_source_replay INTEGER NOT NULL DEFAULT 0 CHECK (needs_source_replay IN (0,1));

CREATE INDEX IF NOT EXISTS idx_emails_claim ON emails(profile_id, processing_status, claim_expires_at);
CREATE INDEX IF NOT EXISTS idx_runs_profile_status ON ingestion_runs(profile_id, status, started_at);
