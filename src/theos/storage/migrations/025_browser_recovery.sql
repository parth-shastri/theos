CREATE TABLE browser_recovery_phrases (
 owner TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 salt BLOB NOT NULL,
 digest BLOB NOT NULL,
 configured_token_hash TEXT
);
