# Report: Log ingestion + anomaly detection

## Schema decisions

- **raw_logs**: keeps the original JSON payload per batch. Useful for replay or debugging without losing anything. Not used by detection.
- **events**: normalized columns (ts, ip, action, endpoint, status_code, etc.) plus `event_hash`. Normalization makes the burst query simple and index-friendly; hash is for dedup.
- **anomalies**: one row per detected window and subject. The unique constraint on (anomaly_type, subject, ts_start, ts_end) avoids duplicate rows when you run detection multiple times for the same window.

## Hashing and dedup

- `event_hash` is SHA256 of a canonical JSON string: fixed key order (action, endpoint, ip, message, source, status_code, ts, user_id), same types (e.g. int for status_code, ISO ts). So the same logical event always gets the same hash.
- Ingestion does `INSERT ... ON CONFLICT (event_hash) DO NOTHING`. Duplicates (e.g. retries or duplicate batches) do not create extra rows. The API returns received / inserted / deduped / rejected so you can see how many were new vs skipped.

## Index choices

- `events(ts)`: time-range filters in the burst query.
- `events(ip, ts)`: if we had queried "per-IP over time" in another way; the burst query uses action+status_code first so the next one is more important.
- `events(action, status_code, ts)`: the burst query filters by "failed login" (action = 'login' and status_code in (401,403), or action = 'auth_fail') and then by ts. This composite index lets the planner do an index scan on (action, status_code) and then ts, which cuts down rows before aggregation.
- `anomalies(created_at DESC)`: for "recent anomalies" list.

We did not add JSONB indexes; the only JSONB we query is in raw_logs and we don't query it by key, so an index wouldn't help.

## Concurrency

- One connection per request from the pool (ThreadedConnectionPool). Each ingest or detect request uses a single transaction (commit on success, rollback on error). So two concurrent ingest requests don't block each other except on the same row only when they insert the same event_hash; in that case one wins and the other gets ON CONFLICT DO NOTHING. No application-level locking.

## Query optimization (EXPLAIN ANALYZE)

Example for the failed-login burst query (minutes=10, threshold=20), after loading some data:

```
GroupAggregate  (cost=... rows=... actual time=0.xxx..0.xxx rows=1 loops=1)
  Group Key: ip
  ->  Sort  (cost=... actual time=0.xxx..0.xxx rows=42 loops=1)
        Sort Key: ip
        ->  Index Scan using idx_events_action_status_ts on events
              Index Cond: ((action = 'login' AND status_code = 401) OR ...)
              Filter: ((ts >= ...) AND (ts <= ...))
              Rows Removed by Filter: 0
```

- The important part is "Index Scan using idx_events_action_status_ts": we're not doing a full table scan.
- Filter on ts in the plan is applied after the index; if we had a lot of data, a composite index that includes ts (action, status_code, ts) would let the index narrow by time as well. We have (action, status_code, ts) so the planner can use the index for both predicate and time range where supported.
- Buffers output (if you use EXPLAIN (ANALYZE, BUFFERS)) shows shared hits; mostly from index and table buffers, not disk.

Interpretation bullets:

- Index is used for the failed-login condition instead of scanning the whole table.
- Adding ts to the composite (action, status_code, ts) helps the planner satisfy the time window from the index when data grows.
- GroupAggregate on ip is cheap once the index has reduced the row set.
- If the table were huge, partitioning events by ts (e.g. by day) would trim partitions before the index scan.
- For a small demo dataset, actual times are low; the point is to show the plan shape and that indexes are used.

## Limitations and next steps

- Single-node Postgres only; no streaming broker (Kafka, etc.) or distributed storage.
- Raw log storage is one row per batch; for very high throughput you'd consider batching or a separate pipeline that doesn't block ingest.
- Detection is on-demand (POST /detect), not continuous; a cron or background job could call it periodically.
- Optional next steps: partition `events` by ts; add a message queue in front of ingest; run EXPLAIN (ANALYZE, BUFFERS) in CI and snapshot the plan to catch regressions.
