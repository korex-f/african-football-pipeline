"""
Tests for collect_season() source validation and database connection lifecycle.

The tests do not use the network, the browser or the database.
"""

import asyncio
from typing import Any

import psycopg
import pytest

from african_football.db.loader import LoadSummary
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.pipeline import source_manager
from african_football.pipeline.source_manager import collect_season
from african_football.utils.logger import PipelineLogger

SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url="https://www.rsssf.org/tablesn/nig2024.html",
)


def test_unknown_source_stops(nigeria_npfl, tmp_path):
    logger = PipelineLogger(log_dir=str(tmp_path / "logs"))
    with pytest.raises(ValueError, match="Unknown source"):
        asyncio.run(
            collect_season(
                nigeria_npfl,
                SEASON,
                "flashscore",
                logger,
                raw_root=tmp_path,
                database_url="postgresql://unused",
            )
        )


def _make_fake_db(monkeypatch):
    """Replace psycopg.connect and RunRecorder.start with in-memory fakes."""
    events: list[str] = []
    open_conns: list[object] = []
    connections: list[object] = []

    class _FakeConn:
        def __init__(self, index: int) -> None:
            self.index = index
            self.closed = False

        def __enter__(self) -> "_FakeConn":
            open_conns.append(self)
            events.append(f"open:{self.index}")
            return self

        def __exit__(self, *args: Any) -> None:
            self.closed = True
            open_conns.remove(self)
            events.append(f"close:{self.index}")

    def _connect(url: str, *, autocommit: bool = False, **_kwargs: Any) -> _FakeConn:
        assert autocommit is True
        conn = _FakeConn(len(connections) + 1)
        connections.append(conn)
        return conn

    class _FakeRecorder:
        def __init__(self, start_conn: _FakeConn) -> None:
            self.run_id = 1
            self.start_conn = start_conn
            self.load_conn: _FakeConn | None = None
            self.fail_conn: _FakeConn | None = None

        def load(
            self, documents, matches, tables=(), *, conn=None, pages_fetched=None
        ) -> LoadSummary:
            assert conn is not None and not conn.closed
            assert conn is not self.start_conn
            self.load_conn = conn
            events.append(f"load:{conn.index}")
            return LoadSummary(
                pages_fetched=pages_fetched or 0,
                documents_new=0,
                matches_parsed=0,
                matches_new=0,
                matches_changed=0,
                matches_not_seen=0,
                expected_matches=0,
                coverage_status="incomplete",
                run_id=1,
                run_teams=0,
                run_found=0,
            )

        def fail(self, error: BaseException, *, conn=None) -> None:
            assert conn is not None and not conn.closed
            assert conn is not self.start_conn
            self.fail_conn = conn
            events.append(f"fail:{conn.index}")

    recorders: list[_FakeRecorder] = []

    def _start(conn, league, season, source, version) -> _FakeRecorder:
        assert not conn.closed
        recorder = _FakeRecorder(conn)
        recorders.append(recorder)
        events.append(f"start:{conn.index}")
        return recorder

    monkeypatch.setattr(psycopg, "connect", _connect)
    monkeypatch.setattr(source_manager.RunRecorder, "start", staticmethod(_start))
    return events, open_conns, recorders


def test_collect_closes_db_connection_during_fetch(ghana_pl, tmp_path, monkeypatch):
    events, open_conns, recorders = _make_fake_db(monkeypatch)
    seen_open: list[int] = []

    class _FakeAdapter:
        name = "soccerway"

        async def discover_seasons(self, league):
            return []

        async def fetch(self, league, season, store):
            seen_open.append(len(open_conns))
            events.append("fetch")
            return []

        def parse(self, league, season, documents, store):
            return []

        def parse_tables(self, league, season, documents, store):
            return []

    logger = PipelineLogger(log_dir=str(tmp_path / "logs"))
    asyncio.run(
        collect_season(
            ghana_pl,
            SEASON,
            "soccerway",
            logger,
            raw_root=tmp_path,
            database_url="postgresql://unused",
            adapter=_FakeAdapter(),
        )
    )

    assert seen_open == [0]
    assert open_conns == []
    assert events == [
        "open:1",
        "start:1",
        "close:1",
        "fetch",
        "open:2",
        "load:2",
        "close:2",
    ]
    assert recorders[0].fail_conn is None


def test_collect_marks_failure_on_fresh_connection(ghana_pl, tmp_path, monkeypatch):
    events, open_conns, recorders = _make_fake_db(monkeypatch)
    seen_open: list[int] = []

    class _FailingAdapter:
        name = "soccerway"

        async def discover_seasons(self, league):
            return []

        async def fetch(self, league, season, store):
            seen_open.append(len(open_conns))
            events.append("fetch")
            raise TimeoutError("page did not load")

        def parse(self, league, season, documents, store):
            return []

        def parse_tables(self, league, season, documents, store):
            return []

    logger = PipelineLogger(log_dir=str(tmp_path / "logs"))
    with pytest.raises(TimeoutError):
        asyncio.run(
            collect_season(
                ghana_pl,
                SEASON,
                "soccerway",
                logger,
                raw_root=tmp_path,
                database_url="postgresql://unused",
                adapter=_FailingAdapter(),
            )
        )

    assert seen_open == [0]
    assert open_conns == []
    assert events == [
        "open:1",
        "start:1",
        "close:1",
        "fetch",
        "open:2",
        "fail:2",
        "close:2",
    ]
    assert recorders[0].fail_conn is not None


def test_collect_season_constructs_gsa_adapter(ghana_pl, tmp_path, monkeypatch):
    _make_fake_db(monkeypatch)
    events: list[str] = []

    class _FakeGsaAdapter:
        name = "gsa"

        def __init__(self, logger) -> None:
            events.append("init")

        async def discover_seasons(self, league):
            return []

        async def fetch(self, league, season, store):
            events.append("fetch")
            return []

        def parse(self, league, season, documents, store):
            events.append("parse")
            return []

        def parse_tables(self, league, season, documents, store):
            events.append("parse_tables")
            return []

    monkeypatch.setattr(source_manager, "GsaAdapter", _FakeGsaAdapter)
    logger = PipelineLogger(log_dir=str(tmp_path / "logs"))
    asyncio.run(
        collect_season(
            ghana_pl,
            SEASON,
            "gsa",
            logger,
            raw_root=tmp_path,
            database_url="postgresql://unused",
        )
    )

    assert events == ["init", "fetch", "parse", "parse_tables"]
