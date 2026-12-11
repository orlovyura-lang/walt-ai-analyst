-- Additive migration. Existing panel, inbox and paper-state are independent.
CREATE TABLE IF NOT EXISTS mini_sessions (
 token TEXT PRIMARY KEY, launch TEXT NOT NULL UNIQUE, owner TEXT NOT NULL,
 expires INTEGER NOT NULL, minute INTEGER NOT NULL DEFAULT 0, hits INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mini_expiry ON mini_sessions(expires);
CREATE TABLE IF NOT EXISTS mini_journal (
 owner TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, sealed TEXT,
 updated INTEGER NOT NULL, PRIMARY KEY(owner,id,revision)
);
CREATE TABLE IF NOT EXISTS mini_preferences (
 owner TEXT PRIMARY KEY, journal_alert INTEGER NOT NULL DEFAULT 0, silent INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS mini_alerts (owner TEXT PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mini_requests (
 session TEXT NOT NULL, nonce TEXT NOT NULL, expires INTEGER NOT NULL,
 PRIMARY KEY(session,nonce)
);
CREATE INDEX IF NOT EXISTS mini_request_expiry ON mini_requests(expires);
