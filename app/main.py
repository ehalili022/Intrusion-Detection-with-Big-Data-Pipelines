import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from database import get_conn, init_db
from hash_utils import event_hash
from models import IngestResponse, LogEvent

app = FastAPI(title="Log Ingestion + Anomaly Detection")

_templates_base = os.path.join(os.path.dirname(__file__), "templates")
if not os.path.exists(_templates_base):
    _templates_base = os.path.join(os.path.dirname(__file__), "..", "templates")
templates = Jinja2Templates(directory=_templates_base)


@app.on_event("startup")
def startup():
    init_db()


@app.get("/health")
def health():
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=503, detail=str(e))


def _normalize_event(e: dict) -> tuple[dict, str] | None:
    """Validate, normalize, compute hash. Returns (row_dict, event_hash) or None if invalid."""
    try:
        ev = LogEvent(
            ts=e["ts"] if isinstance(e["ts"], datetime) else datetime.fromisoformat(str(e["ts"]).replace("Z", "+00:00")),
            ip=str(e["ip"]).strip(),
            action=str(e["action"]).strip(),
            status_code=int(e["status_code"]),
            endpoint=str(e["endpoint"]).strip(),
            source=str(e["source"]).strip(),
            user_id=e.get("user_id") and str(e["user_id"]).strip() or None,
            message=e.get("message") and str(e["message"]) or None,
        )
    except Exception:
        return None
    h = event_hash(
        ev.ts, ev.source, ev.ip, ev.user_id, ev.action, ev.endpoint, ev.status_code, ev.message
    )
    row = {
        "ts": ev.ts,
        "source": ev.source,
        "ip": ev.ip,
        "user_id": ev.user_id,
        "action": ev.action,
        "endpoint": ev.endpoint,
        "status_code": ev.status_code,
        "message": ev.message,
        "event_hash": h,
    }
    return (row, h)


@app.post("/ingest", response_model=IngestResponse)
def ingest(events: list[dict[str, Any]]):
    received = len(events)
    inserted = 0
    deduped = 0
    rejected = 0
    rows: list[dict] = []
    raw_payload = json.dumps(events)

    for e in events:
        norm = _normalize_event(e)
        if norm is None:
            rejected += 1
            continue
        row, _ = norm
        rows.append(row)

    if not rows:
        return IngestResponse(received=received, inserted=0, deduped=0, rejected=rejected)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO raw_logs (source, raw) VALUES (%s, %s::jsonb)",
                ("api", raw_payload),
            )
            for row in rows:
                try:
                    cur.execute(
                        """
                        INSERT INTO events (ts, source, ip, user_id, action, endpoint, status_code, message, event_hash)
                        VALUES (%(ts)s, %(source)s, %(ip)s::inet, %(user_id)s, %(action)s, %(endpoint)s, %(status_code)s, %(message)s, %(event_hash)s)
                        ON CONFLICT (event_hash) DO NOTHING
                        """,
                        row,
                    )
                    if cur.rowcount > 0:
                        inserted += 1
                    else:
                        deduped += 1
                except Exception:
                    rejected += 1

    return IngestResponse(received=received, inserted=inserted, deduped=deduped, rejected=rejected)


def _failed_login_condition_sql() -> str:
    return """(
        (action = 'login' AND status_code IN (401, 403))
        OR action = 'auth_fail'
    )"""

# Updated this function
@app.post("/detect")
def detect(
    minutes: int = Query(10, ge=1, le=60),
    threshold: int = Query(20, ge=1, le=1000),
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            window_end = datetime.now(timezone.utc)
            window_start = window_end - timedelta(minutes=minutes)
            cond = _failed_login_condition_sql()
            cur.execute(
                f"""
                WITH burst AS (
                    SELECT ip::text AS subject, COUNT(*) AS cnt
                    FROM events
                    WHERE ts >= %s AND ts <= %s AND {cond}
                    GROUP BY ip
                    HAVING COUNT(*) > %s
                )
                INSERT INTO anomalies (ts_start, ts_end, anomaly_type, subject, metric_value, details)
                SELECT %s, %s, 'failed_login_burst', burst.subject, burst.cnt,
                       jsonb_build_object('threshold', %s, 'window_minutes', %s)
                FROM burst
                ON CONFLICT (anomaly_type, subject, ts_start, ts_end) DO UPDATE SET
                    metric_value = EXCLUDED.metric_value,
                    details = EXCLUDED.details
                """,
                (window_start, window_end, threshold, window_start, window_end, threshold, minutes),
            )
            return {"ok": True, "window_minutes": minutes, "threshold": threshold}


@app.get("/anomalies/recent")
def anomalies_recent(minutes: int = Query(60, ge=1, le=1440)):
    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, ts_start, ts_end, anomaly_type, subject, metric_value, details, created_at
                FROM anomalies WHERE created_at >= %s ORDER BY created_at DESC LIMIT 100
                """,
                (since,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": r[0],
            "ts_start": r[1].isoformat() if r[1] else None,
            "ts_end": r[2].isoformat() if r[2] else None,
            "anomaly_type": r[3],
            "subject": r[4],
            "metric_value": r[5],
            "details": r[6],
            "created_at": r[7].isoformat() if r[7] else None,
        }
        for r in rows
    ]


@app.get("/events/recent")
def events_recent(limit: int = Query(50, ge=1, le=200)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, ts, source, ip::text, user_id, action, endpoint, status_code, message, inserted_at
                FROM events ORDER BY inserted_at DESC LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": r[0],
            "ts": r[1].isoformat() if r[1] else None,
            "source": r[2],
            "ip": r[3],
            "user_id": r[4],
            "action": r[5],
            "endpoint": r[6],
            "status_code": r[7],
            "message": r[8],
            "inserted_at": r[9].isoformat() if r[9] else None,
        }
        for r in rows
    ]


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, ts, source, ip::text, user_id, action, endpoint, status_code, message, inserted_at
                FROM events ORDER BY inserted_at DESC LIMIT 50
                """
            )
            events = cur.fetchall()
            cur.execute(
                """
                SELECT id, ts_start, ts_end, anomaly_type, subject, metric_value, details, created_at
                FROM anomalies ORDER BY created_at DESC LIMIT 50
                """
            )
            anomalies = cur.fetchall()
    event_list = [
        {
            "id": r[0],
            "ts": r[1],
            "source": r[2],
            "ip": r[3],
            "user_id": r[4],
            "action": r[5],
            "endpoint": r[6],
            "status_code": r[7],
            "message": r[8],
            "inserted_at": r[9],
        }
        for r in events
    ]
    anomaly_list = [
        {
            "id": r[0],
            "ts_start": r[1],
            "ts_end": r[2],
            "anomaly_type": r[3],
            "subject": r[4],
            "metric_value": r[5],
            "details": r[6],
            "created_at": r[7],
        }
        for r in anomalies
    ]
    return templates.TemplateResponse(
        "dashboard.html",
        {"request": request, "events": event_list, "anomalies": anomaly_list},
    )


@app.get("/performance/explain_failed_burst")
def explain_failed_burst(
    minutes: int = Query(10, ge=1, le=60),
    threshold: int = Query(20, ge=1, le=1000),
):
    """Returns EXPLAIN (ANALYZE, BUFFERS) for the failed-login burst query. Local inspection only."""
    window_end = datetime.now(timezone.utc)
    window_start = window_end - timedelta(minutes=minutes)
    cond = _failed_login_condition_sql()
    sql = f"""
    SELECT ip::text, COUNT(*) AS cnt
    FROM events
    WHERE ts >= %s AND ts <= %s AND {cond}
    GROUP BY ip
    HAVING COUNT(*) > %s
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + sql,
                (window_start, window_end, threshold),
            )
            lines = [row[0] for row in cur.fetchall()]
    return "\n".join(lines)
