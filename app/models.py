from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class LogEvent(BaseModel):
    ts: datetime
    ip: str
    action: str
    status_code: int
    endpoint: str
    source: str
    user_id: Optional[str] = None
    message: Optional[str] = None


class IngestResponse(BaseModel):
    received: int
    inserted: int
    deduped: int
    rejected: int
