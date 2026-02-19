import hashlib
import json
from datetime import datetime
from typing import Any, Optional


def _serialize_ts(ts: datetime) -> str:
    return ts.isoformat() if ts.tzinfo else ts.replace(tzinfo=None).isoformat() + "Z"


def event_canonical_dict(
    ts: datetime,
    source: str,
    ip: str,
    user_id: Optional[str],
    action: str,
    endpoint: str,
    status_code: int,
    message: Optional[str],
) -> dict[str, Any]:
    """Stable key order and types for hashing."""
    return {
        "action": str(action),
        "endpoint": str(endpoint),
        "ip": str(ip).strip(),
        "message": (message or ""),
        "source": str(source),
        "status_code": int(status_code),
        "ts": _serialize_ts(ts),
        "user_id": (user_id or ""),
    }


def event_hash(
    ts: datetime,
    source: str,
    ip: str,
    user_id: Optional[str],
    action: str,
    endpoint: str,
    status_code: int,
    message: Optional[str],
) -> str:
    canonical = event_canonical_dict(
        ts, source, ip, user_id, action, endpoint, status_code, message
    )
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
