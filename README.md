# Log ingestion + anomaly detection (DB optimized)

Local demo project: ingest JSON log events into Postgres, deduplicate by hash, run a failed-login burst detection query, and show index usage via EXPLAIN ANALYZE. Not for production.

## Architecture

```
  [Generator]  -->  POST /ingest  -->  [FastAPI]  -->  [Postgres]
                      |                    |
                      v                    v
                 raw_logs + events     anomalies
                 (hash dedup)          (burst detection)
```

- **raw_logs**: raw JSON per batch.
- **events**: normalized rows with `event_hash` (SHA256); `INSERT ... ON CONFLICT (event_hash) DO NOTHING` for dedup.
- **anomalies**: one row per (anomaly_type, subject, ts_start, ts_end); failed-login burst = IP with count of failed logins above threshold in a time window.

## How to run

1. From the project root:
   ```bash
   docker compose up --build
   ```
2. Wait until Postgres is healthy and the app starts (logs show "Uvicorn running").
3. Open http://localhost:8000/dashboard in a browser.

## Generator

From the host (with app already running):

```bash
python3 scripts/generator.py --url http://localhost:8000/ingest --duration 60 --rate 2 --batch-size 10
```

To trigger a burst from a single IP so detection finds something:

```bash
python3 scripts/generator.py --url http://localhost:8000/ingest --duration 90 --burst-ip 192.168.1.100 --burst-per-batch 25
```

Or run the generator inside Docker (one-off, 120 seconds, with burst):

```bash
docker compose --profile with-generator run --rm generator
```

## Trigger detection

- In the dashboard click "Run detection", or
- `curl -X POST "http://localhost:8000/detect?minutes=10&threshold=20"`

Detection writes into `anomalies` for IPs that have more than 20 failed logins in the last 10 minutes (failed = `action=login` and `status_code` 401/403, or `action=auth_fail`).

## Demo script (what to show)

1. Start stack: `docker compose up --build`, open http://localhost:8000/dashboard.
2. Run generator with burst: `python3 scripts/generator.py --duration 90 --burst-ip 192.168.1.100 --burst-per-batch 25`.
3. Wait 10–20 seconds, refresh dashboard: events table fills.
4. Click "Run detection". Refresh: anomalies table shows the burst IP.
5. Show EXPLAIN: open http://localhost:8000/performance/explain_failed_burst?minutes=10&threshold=20 and point out index usage (e.g. Index Scan on idx_events_action_status_ts or similar).

## Troubleshooting

- **Port in use**: change `8000:8000` or `5432:5432` in `docker-compose.yml` if something else uses them.
- **App won't start**: wait for Postgres healthcheck to pass. If the app still fails, check logs with `docker compose logs app` and ensure DB_HOST=postgres and credentials match (logs/logs/logs).
- **DB init**: schema and indexes run on first request (startup). If you need to reset DB, remove the volume and bring the stack down then up: `docker compose down -v && docker compose up --build`.
- **Generator connection refused**: ensure the app is up and you use the right URL (localhost:8000 from host, or http://app:8000 from another container).
