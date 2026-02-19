-- Indexes for log ingestion and anomaly detection
-- Run after schema.sql

-- Time-range and burst query
CREATE INDEX IF NOT EXISTS idx_events_ts ON events (ts);

-- Burst per IP in time window
CREATE INDEX IF NOT EXISTS idx_events_ip_ts ON events (ip, ts);

-- Failed-login burst: filter by action + status_code then time
CREATE INDEX IF NOT EXISTS idx_events_action_status_ts ON events (action, status_code, ts);

-- Anomalies: recent lookup by time
CREATE INDEX IF NOT EXISTS idx_anomalies_created_at ON anomalies (created_at DESC);
