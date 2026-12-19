"""Unit tests for league-scoped Playwright browser sharing and cache bounds."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from african_football.db.loader import LoadSummary
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.pipeline import run as run_module, source_manager
from african_football.pipeline.run import run_league
from african_football.pipeline.source_manager import (
    Attempt,
    AttemptStatus,
    collect_season,
    scrape_season,
)
from african_football.scraping import season_discoverer as discoverer_module
from african_football.scraping.season_discoverer import SeasonDiscoverer
from african_football.sources.raw_store import RawStore
from african_football.sources.soccerway import adapter as adapter_module
from african_football.sources.soccerway.adapter import SoccerwayAdapter
from african_football.sources.soccerway.parser import MatchPage
from african_football.utils.logger import PipelineLogger


class _FakeBrowser:
    def __init__(self, connected: bool = True) -> None:
        self.connected = connected
        self.closed = False

    def is_connected(self) -> bool:
        return self.connected and not self.closed

    async def close(self) -> None:
        self.closed = True


class _FakeChromium:
    def __init__(self, browsers: list[_FakeBrowser]) -> None:
        self._browsers = browsers

    async def launch(self, headless: bool = True) -> _FakeBrowser:
        browser = _FakeBrowser()
        self._browsers.append(browser)
        return browser


class _FakePlaywright:
    def __init__(self, browsers: list[_FakeBrowser]) -> None:
        self.chromium = _FakeChromium(browsers)
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


class _FakePlaywrightStarter:
    def __init__(self, browsers: list[_FakeBrowser]) -> None:
        self.browsers = browsers
        self.instances: list[_FakePlaywright] = []

    async def start(self) -> _FakePlaywright:
        pw = _FakePlaywright(self.browsers)
        self.instances.append(pw)
        return pw


def _season(label: str, year: int) -> SeasonRecord:
    return SeasonRecord(
        season=label,
        start_year=year,
        end_year=year,
        status=SeasonStatus.COMPLETED,
        url=f"https://example.com/{year}/results/",
    )


def test_season_discoverer_reuses_shared_browser_without_closing(
    monkeypatch, ghana_pl: LeagueConfig, tmp_path: Path
) -> None:
    def _forbid() -> Any:
        raise AssertionError("async_playwright should not start for shared browser")

    monkeypatch.setattr(discoverer_module, "async_playwright", _forbid)
    shared = _FakeBrowser()
    logger = PipelineLogger(tmp_path / "logs")

    async def _run() -> None:
        async with SeasonDiscoverer(
            ghana_pl,
            logger,
            browser=shared,  # type: ignore[arg-type]
        ) as discoverer:
            assert discoverer._browser is shared

    asyncio.run(_run())
    assert shared.closed is False


def test_soccerway_adapter_reuses_browser_for_discovery_and_clears_cache(
    monkeypatch, ghana_pl: LeagueConfig, tmp_path: Path
) -> None:
    def _forbid() -> Any:
        raise AssertionError("async_playwright should not start for shared browser")

    monkeypatch.setattr(adapter_module, "async_playwright", _forbid)
    seen_browsers: list[Any] = []

    class _RecordingDiscoverer:
        def __init__(
            self,
            league: LeagueConfig,
            logger: PipelineLogger,
            headless: bool = True,
            browser: Any = None,
        ) -> None:
            seen_browsers.append(browser)

        async def __aenter__(self) -> "_RecordingDiscoverer":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def discover(self) -> list[SeasonRecord]:
            return [_season("2017", 2017)]

    monkeypatch.setattr(adapter_module, "SeasonDiscoverer", _RecordingDiscoverer)
    shared = _FakeBrowser()
    logger = PipelineLogger(tmp_path / "logs")

    async def _run() -> None:
        async with SoccerwayAdapter(
            logger,
            browser=shared,  # type: ignore[arg-type]
        ) as adapter:
            seasons = await adapter.discover_seasons(ghana_pl)
            assert len(seasons) == 1
            # Populate cache and verify parse() clears it even when raising.
            adapter._match_pages["abc"] = MatchPage(halftime=None, kickoff=None)
            store = RawStore(tmp_path / "raw", "soccerway", ghana_pl.code, "2017")
            with pytest.raises(ValueError, match="No stored results page"):
                adapter.parse(ghana_pl, _season("2017", 2017), [], store)
            assert adapter._match_pages == {}

    asyncio.run(_run())
    assert seen_browsers == [shared]
    assert shared.closed is False


def test_collect_season_passes_shared_browser_to_soccerway_adapter(
    monkeypatch, ghana_pl: LeagueConfig, tmp_path: Path
) -> None:
    seen_browsers: list[Any] = []

    class _FakeConn:
        def __enter__(self) -> "_FakeConn":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    class _FakeRecorder:
        run_id = 1

        def load(self, *args: Any, **kwargs: Any) -> LoadSummary:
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

    class _RecordingAdapter:
        name = "soccerway"

        def __init__(
            self,
            logger: PipelineLogger,
            headless: bool = True,
            browser: Any = None,
        ) -> None:
            seen_browsers.append(browser)

        async def __aenter__(self) -> "_RecordingAdapter":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def fetch(self, league, season, store):
            return []

        def parse(self, league, season, documents, store):
            return []

        def parse_tables(self, league, season, documents, store):
            return []

    monkeypatch.setattr(source_manager, "SoccerwayAdapter", _RecordingAdapter)
    monkeypatch.setattr(
        source_manager, "connect_db", lambda *args, **kwargs: _FakeConn()
    )
    monkeypatch.setattr(
        source_manager.RunRecorder,
        "start",
        staticmethod(lambda *args, **kwargs: _FakeRecorder()),
    )
    shared = _FakeBrowser()
    logger = PipelineLogger(tmp_path / "logs")

    asyncio.run(
        collect_season(
            ghana_pl,
            _season("2017", 2017),
            "soccerway",
            logger,
            raw_root=tmp_path / "raw",
            database_url="postgresql://example",
            browser=shared,  # type: ignore[arg-type]
        )
    )
    assert seen_browsers == [shared]
    assert shared.closed is False


def test_scrape_season_falls_back_when_shared_browser_disconnected(
    monkeypatch, ghana_pl: LeagueConfig, tmp_path: Path
) -> None:
    received: list[Any] = []

    async def _fake_collect(
        league: LeagueConfig,
        season: SeasonRecord,
        source: str,
        logger: PipelineLogger,
        *,
        database_url: str,
        raw_root: Path,
        headless: bool = True,
        browser: Any = None,
    ) -> LoadSummary:
        received.append(browser)
        return LoadSummary(
            pages_fetched=1,
            documents_new=1,
            matches_parsed=2,
            matches_new=2,
            matches_changed=0,
            matches_not_seen=0,
            expected_matches=2,
            coverage_status="complete_single_source",
            run_id=1,
            run_teams=2,
            run_found=2,
        )

    monkeypatch.setattr(source_manager, "collect_season", _fake_collect)
    logger = PipelineLogger(tmp_path / "logs")
    season = _season("2017", 2017)

    connected = _FakeBrowser(connected=True)
    disconnected = _FakeBrowser(connected=False)

    asyncio.run(
        scrape_season(
            ghana_pl,
            season,
            "soccerway",
            logger,
            database_url="postgresql://example",
            retry_delays=(0,),
            browser=connected,  # type: ignore[arg-type]
        )
    )
    asyncio.run(
        scrape_season(
            ghana_pl,
            season,
            "soccerway",
            logger,
            database_url="postgresql://example",
            retry_delays=(0,),
            browser=disconnected,  # type: ignore[arg-type]
        )
    )

    assert received == [connected, None]


def test_run_league_shares_one_browser_across_discovery_and_seasons(
    monkeypatch, ghana_pl: LeagueConfig, tmp_path: Path
) -> None:
    browsers: list[_FakeBrowser] = []
    starter = _FakePlaywrightStarter(browsers)
    monkeypatch.setattr(run_module, "async_playwright", lambda: starter)

    discovery_browsers: list[Any] = []
    scrape_browsers: list[Any] = []

    async def fake_discover(
        league: LeagueConfig,
        logger: PipelineLogger,
        headless: bool = True,
        raw_root: Path = Path("data/sources"),
        browser: Any = None,
        **_kwargs: Any,
    ) -> tuple[dict[str, list[SeasonRecord]], dict[str, str]]:
        discovery_browsers.append(browser)
        return {
            "soccerway": [_season("2016", 2016), _season("2017", 2017)],
        }, {}

    async def fake_scrape(
        league: LeagueConfig,
        season: SeasonRecord,
        source: str,
        logger: PipelineLogger,
        *,
        database_url: str,
        raw_root: Path,
        headless: bool = True,
        browser: Any = None,
    ) -> Attempt:
        scrape_browsers.append(browser)
        assert browser is not None and not browser.closed
        return Attempt(source, season, AttemptStatus.COMPLETE, found=240, expected=240)

    monkeypatch.setattr(run_module, "discover_all", fake_discover)
    monkeypatch.setattr(run_module, "scrape_season", fake_scrape)
    monkeypatch.setattr(run_module, "sync_league_teams", lambda url, league: None)
    monkeypatch.setattr(run_module, "load_done_labels", lambda url, league: set())
    monkeypatch.setattr(
        run_module,
        "run_checks",
        lambda url, league: {"links": 0, "pairs": 0, "verified": 0},
    )

    logger = PipelineLogger(tmp_path / "logs")
    asyncio.run(
        run_league(
            ghana_pl,
            database_url="postgresql://example",
            logger=logger,
            export=False,
        )
    )

    assert len(browsers) == 1
    assert discovery_browsers == [browsers[0]]
    assert scrape_browsers == [browsers[0], browsers[0]]
    assert browsers[0].closed is True
    assert starter.instances[0].stopped is True


def test_run_league_does_not_launch_browser_for_rsssf_only_league(
    monkeypatch, ghana_pl: LeagueConfig, tmp_path: Path
) -> None:
    def _forbid() -> Any:
        raise AssertionError("Playwright must not start without a Soccerway slug")

    monkeypatch.setattr(run_module, "async_playwright", _forbid)

    async def fake_discover(
        league: LeagueConfig,
        logger: PipelineLogger,
        headless: bool = True,
        raw_root: Path = Path("data/sources"),
    ) -> tuple[dict[str, list[SeasonRecord]], dict[str, str]]:
        return {}, {}

    monkeypatch.setattr(run_module, "discover_all", fake_discover)
    monkeypatch.setattr(run_module, "sync_league_teams", lambda url, league: None)
    monkeypatch.setattr(run_module, "load_done_labels", lambda url, league: set())

    rsssf_only = replace(ghana_pl, slug=None)
    logger = PipelineLogger(tmp_path / "logs")
    asyncio.run(
        run_league(
            rsssf_only,
            database_url="postgresql://example",
            logger=logger,
            export=False,
        )
    )
