import os
import psycopg2
from psycopg2 import pool
from contextlib import contextmanager

DB_HOST = os.environ.get("DB_HOST", "postgres")
DB_PORT = os.environ.get("DB_PORT", "5432")
DB_NAME = os.environ.get("DB_NAME", "logs")
DB_USER = os.environ.get("DB_USER", "logs")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "logs")

_connection_pool: pool.ThreadedConnectionPool | None = None


def get_pool() -> pool.ThreadedConnectionPool:
    global _connection_pool
    if _connection_pool is None:
        _connection_pool = pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
        )
    return _connection_pool


@contextmanager
def get_conn():
    p = get_pool()
    conn = p.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        p.putconn(conn)


def _db_dir() -> str:
    # In Docker we may have /db; otherwise repo root/db relative to app/
    if os.path.exists("/db/schema.sql"):
        return "/db"
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "db")


def init_db():
    """Run schema and indexes. Idempotent."""
    db_dir = _db_dir()
    with get_conn() as conn:
        with conn.cursor() as cur:
            for name in ("schema", "indexes"):
                path = os.path.join(db_dir, f"{name}.sql")
                with open(path) as f:
                    cur.execute(f.read())
