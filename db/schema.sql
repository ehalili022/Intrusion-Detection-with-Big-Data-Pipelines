-- Log ingestion + anomaly detection schema
-- Run this before indexes.sql

CREATE TABLE IF NOT EXISTS raw_logs (
    id          BIGSERIAL PRIMARY KEY,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    source      TEXT NOT NULL,
    raw         JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    ts          TIMESTAMPTZ NOT NULL,
    source      TEXT NOT NULL,
    ip          INET NOT NULL,
    user_id     TEXT,
    action      TEXT NOT NULL,
    endpoint    TEXT NOT NULL,
    status_code INT NOT NULL,
    message     TEXT,
    event_hash  TEXT NOT NULL,
    inserted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (event_hash)
);

CREATE TABLE IF NOT EXISTS anomalies (
    id           BIGSERIAL PRIMARY KEY,
    ts_start     TIMESTAMPTZ NOT NULL,
    ts_end       TIMESTAMPTZ NOT NULL,
    anomaly_type TEXT NOT NULL,
    subject      TEXT NOT NULL,
    metric_value INT NOT NULL,
    details      JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (anomaly_type, subject, ts_start, ts_end)
);

COMMENT ON TABLE raw_logs IS 'Raw JSON payloads before normalization';
COMMENT ON TABLE events IS 'Normalized events with deterministic hash for dedup';
COMMENT ON TABLE anomalies IS 'Detected anomalies; unique per (type, subject, window)';
