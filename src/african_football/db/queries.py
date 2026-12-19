"""
queries.py — Shared PostgreSQL SQL fragments, connection helper, and CLI env checks.

Keeps common SQL CTEs, Neon-resilient connections, and DATABASE_URL checks in
one place so database modules and CLI entrypoints stay consistent.
"""

import os
import time
from typing import Any, LiteralString

import psycopg

# Latest succeeded collection run per (season_id, source).
LATEST_SUCCEEDED_RUNS_CTE: LiteralString = """
    latest AS (
        SELECT season_id, source, max(run_id) AS run_id
        FROM collection_runs
        WHERE status = 'succeeded'
        GROUP BY season_id, source
    )
"""

_DEFAULT_MISSING_URL_MSG = (
    "DATABASE_URL is not set. Run: uv run --env-file .env python -m ..."
)

_DEFAULT_CONNECT_RETRIES: tuple[float, ...] = (0.0, 2.0, 5.0)


def require_database_url(message: str = _DEFAULT_MISSING_URL_MSG) -> str:
    """Return DATABASE_URL from the environment or exit with a clear message."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit(message)
    return url


def connect_db(
    database_url: str,
    *,
    autocommit: bool = False,
    connect_timeout: int = 10,
    retry_waits: tuple[float, ...] = _DEFAULT_CONNECT_RETRIES,
) -> psycopg.Connection[Any]:
    """Open a PostgreSQL connection with TCP keepalives and transient retry.

    Retries on ``psycopg.OperationalError`` so Neon scale-to-zero cold starts
    and brief network blips do not abort a job.
    """
    last_error: psycopg.OperationalError | None = None
    for delay in retry_waits:
        if delay > 0:
            time.sleep(delay)
        try:
            return psycopg.connect(
                database_url,
                autocommit=autocommit,
                connect_timeout=connect_timeout,
                keepalives=1,
                keepalives_idle=30,
                keepalives_interval=10,
                keepalives_count=5,
            )
        except psycopg.OperationalError as err:
            last_error = err
    if last_error is None:
        raise ValueError("retry_waits must contain at least one attempt")
    raise last_error
