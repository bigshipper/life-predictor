CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT    NOT NULL,            -- 'imessage', 'email', 'slack'
    source_id   TEXT    NOT NULL,            -- original row id from source
    ts          REAL    NOT NULL,            -- unix timestamp
    direction   TEXT    NOT NULL,            -- 'inbound' or 'outbound'
    counterparty_id TEXT NOT NULL,           -- handle / email / slack user id
    display_name    TEXT,                    -- human-readable name (optional)
    thread_id       TEXT,                    -- chat/thread identifier
    is_group        INTEGER NOT NULL DEFAULT 0,
    text_hash       TEXT,                    -- SHA-256 of message text
    text            TEXT,                    -- full text (only if opt-in)
    UNIQUE(source, source_id)
);

CREATE INDEX IF NOT EXISTS idx_events_counterparty_ts
    ON events (counterparty_id, ts);

CREATE INDEX IF NOT EXISTS idx_events_thread_ts
    ON events (thread_id, ts);

CREATE INDEX IF NOT EXISTS idx_events_ts
    ON events (ts);
