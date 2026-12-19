"""
queries.py — Shared PostgreSQL SQL fragments and CLI environment helpers.

Keeps common SQL CTEs and DATABASE_URL checks in one place so database modules
and CLI entrypoints stay consistent.
"""

import os
from typing import LiteralString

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


def require_database_url(message: str = _DEFAULT_MISSING_URL_MSG) -> str:
    """Return DATABASE_URL from the environment or exit with a clear message."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit(message)
    return url
