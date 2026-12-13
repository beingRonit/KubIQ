PRAGMA foreign_keys = ON;

CREATE TABLE profiles (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  source_type TEXT NOT NULL CHECK (source_type IN ('synthetic','sample','mbox','gmail')),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE consents (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  scope TEXT NOT NULL,
  granted_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE TABLE ingestion_runs (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  source_type TEXT NOT NULL,
  started_at TEXT NOT NULL DEFAULT (datetime('now')),
  finished_at TEXT,
  emails_seen INTEGER NOT NULL DEFAULT 0,
  emails_skipped_filter INTEGER NOT NULL DEFAULT 0,
  emails_skipped_otp INTEGER NOT NULL DEFAULT 0,
  transactions_created INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE emails (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  source_message_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  sender_domain TEXT NOT NULL,
  received_at TEXT NOT NULL,
  is_transaction INTEGER CHECK (is_transaction IN (0,1)),
  classifier_version TEXT,
  classifier_score REAL,
  body_text TEXT,
  processing_status TEXT NOT NULL DEFAULT 'PENDING'
    CHECK (processing_status IN ('PENDING','PROCESSING','COMPLETED','FAILED','SKIPPED','REJECTED','NEEDS_REVIEW')),
  attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
  last_error_code TEXT,
  processed_at TEXT,
  run_id INTEGER REFERENCES ingestion_runs(id) ON DELETE SET NULL,
  UNIQUE (profile_id, source_message_id)
);
CREATE TABLE dedup_groups (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE transactions (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  email_id INTEGER REFERENCES emails(id) ON DELETE SET NULL,
  dedup_group_id INTEGER REFERENCES dedup_groups(id) ON DELETE SET NULL,
  is_primary INTEGER NOT NULL DEFAULT 1 CHECK (is_primary IN (0,1)),
  direction TEXT NOT NULL CHECK (direction IN ('CREDIT','DEBIT')),
  amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
  currency TEXT NOT NULL DEFAULT 'INR',
  txn_date TEXT NOT NULL CHECK (
    length(txn_date)=10 AND txn_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    AND date(txn_date) IS NOT NULL AND date(txn_date)=txn_date
  ),
  merchant_raw TEXT,
  merchant_norm TEXT,
  reference_id TEXT,
  category TEXT NOT NULL CHECK (category IN ('Groceries','Food','Travel','Shopping','Utilities','Subscriptions','EMI_Loan','Health','Other','Transfer')),
  txn_type TEXT NOT NULL CHECK (txn_type IN ('SALARY','OTHER_INCOME','PURCHASE','BILL','SUBSCRIPTION','EMI','REFUND','P2P_TRANSFER','SELF_TRANSFER','OTHER')),
  linked_txn_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
  counts_in_totals INTEGER NOT NULL DEFAULT 1 CHECK (counts_in_totals IN (0,1)),
  extraction_confidence REAL,
  category_confidence REAL,
  user_corrected INTEGER NOT NULL DEFAULT 0 CHECK (user_corrected IN (0,1)),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE recurring_series (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  merchant_norm TEXT NOT NULL,
  period_type TEXT NOT NULL CHECK (period_type IN ('WEEKLY','MONTHLY','QUARTERLY','ANNUAL','OTHER')),
  typical_amount_paise INTEGER NOT NULL,
  last_amount_paise INTEGER,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  next_expected TEXT,
  occurrences INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','POSSIBLY_CANCELLED')),
  confidence REAL
);
CREATE TABLE recurring_members (
  series_id INTEGER NOT NULL REFERENCES recurring_series(id) ON DELETE CASCADE,
  transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
  PRIMARY KEY (series_id, transaction_id)
);
CREATE TABLE anomalies (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
  anomaly_type TEXT NOT NULL CHECK (anomaly_type IN ('AMOUNT_SPIKE','NEW_MERCHANT','UNUSUAL_FREQUENCY','BILL_INCREASE')),
  method TEXT NOT NULL,
  score REAL,
  reason TEXT NOT NULL
);
CREATE TABLE forecasts (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  target_month TEXT NOT NULL,
  metric TEXT NOT NULL CHECK (metric IN ('EXPENSE','NET')),
  model TEXT NOT NULL,
  predicted_paise INTEGER NOT NULL,
  generated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE insights (
  id INTEGER PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  text TEXT NOT NULL,
  evidence_transaction_ids TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_txn_profile_date ON transactions(profile_id, txn_date);
CREATE INDEX idx_txn_merchant ON transactions(profile_id, merchant_norm);
CREATE INDEX idx_emails_profile ON emails(profile_id, received_at);
CREATE INDEX idx_emails_status ON emails(profile_id, processing_status, received_at);
CREATE INDEX idx_runs_profile_started ON ingestion_runs(profile_id, started_at);
