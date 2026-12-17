"""
Tests for FootballScraper source choice and database connection lifecycle.

The tests do not use the network, the browser or the database.
"""

import asyncio
from typing import Any

import pytest

from african_football.db.loader import LoadSummary
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.scraping import scraper as scraper_module
from african_football.scraping.scraper import FootballScraper
from african_football.utils.logger import PipelineLogger

SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url="https://www.rsssf.org/tablesn/nig2024.html",
)


def _scraper(league, tmp_path, source: str) -> FootballScraper:
    return FootballScraper(
        league,
        SEASON,
        PipelineLogger(log_dir=str(tmp_path / "logs")),
        raw_root=tmp_path,
        database_url="postgresql://unused",
        source=source,
    )


def test_unknown_source_stops(nigeria_npfl, tmp_path):
    with pytest.raises(ValueError, match="Unknown source"):
        _scraper(nigeria_npfl, tmp_path, "flashscore")


def test_rsssf_has_no_halftime_scores(nigeria_npfl, tmp_path):
    # The NPFL collects halftime scores from Soccerway; RSSSF pages have none.
    assert nigeria_npfl.fetch_halftime
    assert _scraper(nigeria_npfl, tmp_path, "soccerway").halftime
    assert not _scraper(nigeria_npfl, tmp_path, "rsssf").halftime


def _make_fake_db(monkeypatch):
    """Replace psycopg.connect and DB helpers with in-memory fakes."""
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

    def _connect(url: str, *, autocommit: bool = False) -> _FakeConn:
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

        def load(self, documents, matches, tables=(), *, conn=None) -> LoadSummary:
            assert conn is not None and not conn.closed
            assert conn is not self.start_conn
            self.load_conn = conn
            events.append(f"load:{conn.index}")
            return LoadSummary(
                pages_fetched=0,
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

    monkeypatch.setattr(scraper_module.psycopg, "connect", _connect)
    monkeypatch.setattr(scraper_module, "read_team_files", lambda leagues: {})
    monkeypatch.setattr(scraper_module, "sync_teams", lambda conn, files: None)
    monkeypatch.setattr(scraper_module.RunRecorder, "start", staticmethod(_start))
    monkeypatch.setattr(
        scraper_module, "read_season_matches", lambda conn, code, season, source: []
    )
    return events, open_conns, recorders


def test_scrape_closes_db_connection_during_fetch(ghana_pl, tmp_path, monkeypatch):
    events, open_conns, recorders = _make_fake_db(monkeypatch)
    seen_open: list[int] = []

    class _FakeAdapter:
        name = "soccerway"

        async def fetch(self, league, season, store):
            seen_open.append(len(open_conns))
            events.append("fetch")
            return []

        def parse(self, league, season, documents, store):
            return []

        def parse_tables(self, league, season, documents, store):
            return []

    scraper = _scraper(ghana_pl, tmp_path, "soccerway")
    scraper._adapter = _FakeAdapter()  # pyright: ignore[reportAttributeAccessIssue]

    asyncio.run(scraper.scrape())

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


def test_scrape_marks_failure_on_fresh_connection(ghana_pl, tmp_path, monkeypatch):
    events, open_conns, recorders = _make_fake_db(monkeypatch)
    seen_open: list[int] = []

    class _FailingAdapter:
        name = "soccerway"

        async def fetch(self, league, season, store):
            seen_open.append(len(open_conns))
            events.append("fetch")
            raise TimeoutError("page did not load")

        def parse(self, league, season, documents, store):
            return []

        def parse_tables(self, league, season, documents, store):
            return []

    scraper = _scraper(ghana_pl, tmp_path, "soccerway")
    scraper._adapter = _FailingAdapter()  # pyright: ignore[reportAttributeAccessIssue]

    with pytest.raises(TimeoutError):
        asyncio.run(scraper.scrape())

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


def test_read_back_error_does_not_mark_succeeded_run_failed(
    ghana_pl, tmp_path, monkeypatch
):
    events, open_conns, recorders = _make_fake_db(monkeypatch)

    def _broken_read(conn, code, season, source):
        raise ValueError("bad row in database")

    monkeypatch.setattr(scraper_module, "read_season_matches", _broken_read)

    class _FakeAdapter:
        name = "soccerway"

        async def fetch(self, league, season, store):
            return []

        def parse(self, league, season, documents, store):
            return []

        def parse_tables(self, league, season, documents, store):
            return []

    scraper = _scraper(ghana_pl, tmp_path, "soccerway")
    scraper._adapter = _FakeAdapter()  # pyright: ignore[reportAttributeAccessIssue]

    with pytest.raises(ValueError, match="bad row in database"):
        asyncio.run(scraper.scrape())

    assert open_conns == []
    assert recorders[0].load_conn is not None
    assert recorders[0].fail_conn is None
    assert "fail:2" not in events and "fail:3" not in events
