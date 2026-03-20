-- D1 Database Schema for Emailess
-- Run this after creating the D1 database

CREATE TABLE IF NOT EXISTS emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    prefix TEXT NOT NULL,
    domain TEXT NOT NULL,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL,
    verification_code TEXT,
    raw_content TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMP
);

-- Indexes for faster queries
CREATE INDEX IF NOT EXISTS idx_email_prefix ON emails(prefix);
CREATE INDEX IF NOT EXISTS idx_email_full ON emails(email);
CREATE INDEX IF NOT EXISTS idx_created_at ON emails(created_at);
CREATE INDEX IF NOT EXISTS idx_prefix_domain ON emails(prefix, domain);
