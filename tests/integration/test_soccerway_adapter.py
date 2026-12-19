"""
test_soccerway_adapter.py — Test the Soccerway adapter without the network.

Playwright stops each request of the browser and answers it with a
fixture page (page.route). Thus, the real fetch code runs: page loads,
the 'Show more' loop, the halftime wait and the raw store. No request
goes to Soccerway.

These tests need the Playwright Chromium installation.
"""

import asyncio
import time as clock
from datetime import time
from pathlib import Path
from typing import Any

import psycopg
import pytest

from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus
from african_football.pipeline.source_manager import PIPELINE_VERSION, collect_season
from african_football.sources.raw_store import RawStore
from african_football.sources.soccerway import adapter as adapter_module
from african_football.sources.soccerway.adapter import SoccerwayAdapter

FIXTURES = Path(__file__).parent.parent / "fixtures" / "soccerway"
RESULTS_URL = "https://ng.soccerway.com/nigeria/npfl-2023-2024/results/"
STANDINGS_URL = "https://ng.soccerway.com/nigeria/npfl-2023-2024/standings/"
STANDINGS_HTML = (
    "<html><body><div class='ui-table'><div class='ui-table__body'>"
    "<div class='ui-table__row'>Team A</div></div></div></body></html>"
)
TZ = "Africa/Lagos"

# The match IDs in league_results.html. The third row (Rangers Int'l vs
# Enyimba, ld5oPq3t) is awarded, thus it has no match page.
AKWA = "h4zYGtCC"
BENDEL = "QiqHKOCm"


class _RecordingLogger:
    """Keep the log messages in a list. Do not write to the console or a file."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    def log(self, message: str, level: str = "INFO", to_console: bool = True) -> None:
        self.messages.append(message)

    def log_section(self, title: str) -> None:
        self.messages.append(title)


@pytest.fixture
def league() -> LeagueConfig:
    return LeagueConfig(
        code="npfl",
        name="Nigeria Professional Football League",
        country="nigeria",
        slug="npfl",
        fetch_halftime=True,
        timezone=TZ,
    )


@pytest.fixture
def season() -> SeasonRecord:
    return SeasonRecord(
        season="2023/2024",
        start_year=2023,
        end_year=2024,
        status=SeasonStatus.COMPLETED,
        url=RESULTS_URL,
    )


@pytest.fixture
def store(tmp_path) -> RawStore:
    return RawStore(tmp_path, "soccerway", "npfl", "2023/2024")


class _FakeSite:
    """Answer the browser requests with fixture pages. Count the requests."""

    def __init__(
        self,
        no_halftime: str | None = None,
        has_standings: bool = True,
        empty: str | None = None,
    ) -> None:
        self.no_halftime = no_halftime
        self.has_standings = has_standings
        # A match ID whose page does not load: no halftime, no kick-off.
        self.empty = empty
        self.requests: list[str] = []
        self.results = (FIXTURES / "league_results.html").read_text()
        self.match_page = (FIXTURES / "match_page.html").read_text()
        # The same match page without the halftime block, but with the kick-off.
        self.match_page_without_halftime = self.match_page.replace(
            ">1st Half<", ">Summary<"
        )

    async def handle(self, route: Any) -> None:
        url = route.request.url
        if url == RESULTS_URL:
            self.requests.append(url)
            await route.fulfill(body=self.results, content_type="text/html")
        elif url == STANDINGS_URL:
            self.requests.append(url)
            # A page without table rows is a season without standings.
            body = STANDINGS_HTML if self.has_standings else "<html></html>"
            await route.fulfill(body=body, content_type="text/html")
        elif "/match/" in url:
            self.requests.append(url)
            body = self.match_page
            if self.no_halftime and self.no_halftime in url:
                body = self.match_page_without_halftime
            if self.empty and self.empty in url:
                body = "<html><body></body></html>"
            await route.fulfill(body=body, content_type="text/html")
        else:
            # Images, scripts, fonts: not necessary for the tests.
            await route.abort()


async def _fetch(
    league: LeagueConfig,
    season: SeasonRecord,
    store: RawStore,
    site: _FakeSite,
    logger: _RecordingLogger | None = None,
) -> SoccerwayAdapter:
    """Run adapter.fetch with all requests sent to the fake site."""
    adapter = SoccerwayAdapter(logger or _RecordingLogger(), delay=(0, 0))  # type: ignore[arg-type]
    async with adapter:
        assert adapter._browser is not None
        original = adapter._browser.new_page

        async def new_page(**kwargs: Any):
            page = await original(**kwargs)
            await page.route("**/*", site.handle)
            return page

        adapter._browser.new_page = new_page  # type: ignore[method-assign]
        await adapter.fetch(league, season, store)
    return adapter


def test_fetch_stores_results_and_match_pages(league, season, store):
    site = _FakeSite()
    asyncio.run(_fetch(league, season, store, site))

    paths = sorted(d.path for d in store.documents())
    assert paths == [
        f"matches/{BENDEL}.html.gz",
        f"matches/{AKWA}.html.gz",
        "results.html.gz",
        "standings.html.gz",
    ]
    assert all(d.timezone == TZ for d in store.documents())


def test_fetch_stores_the_standings_page_under_the_standings_url(league, season, store):
    adapter = asyncio.run(_fetch(league, season, store, _FakeSite()))

    document = store.get(STANDINGS_URL)
    assert document is not None
    assert document.path == "standings.html.gz"
    assert "ui-table__row" in store.load(document)
    assert adapter.missing_standings == []


def test_second_fetch_does_not_load_the_standings_page_again(league, season, store):
    asyncio.run(_fetch(league, season, store, _FakeSite()))

    site = _FakeSite()
    asyncio.run(_fetch(league, season, store, site))

    assert STANDINGS_URL not in site.requests


def test_season_without_standings_does_not_fail_the_run(
    league, season, store, monkeypatch
):
    monkeypatch.setattr(adapter_module, "STANDINGS_WAIT_MS", 300)
    logger = _RecordingLogger()

    adapter = asyncio.run(
        _fetch(league, season, store, _FakeSite(has_standings=False), logger)
    )

    assert store.get(STANDINGS_URL) is None
    assert adapter.missing_standings == [STANDINGS_URL]
    assert any("no table rows" in m for m in logger.messages)
    # The other pages are in the store.
    assert store.get(RESULTS_URL) is not None


def test_parse_makes_source_matches_from_stored_pages(league, season, store):
    asyncio.run(_fetch(league, season, store, _FakeSite()))
    adapter = SoccerwayAdapter(_RecordingLogger())  # type: ignore[arg-type]

    matches = adapter.parse(league, season, store.documents(), store)

    assert len(matches) == 3
    first = matches[0]
    assert first.source_match_id == AKWA
    assert (first.ht_home, first.ht_away) == (2, 1)
    assert first.kickoff_local == time(16, 0)
    assert len(first.raw_documents) == 2
    awarded = matches[2]
    assert awarded.status is MatchStatus.AWARDED
    assert len(awarded.raw_documents) == 1


def test_second_fetch_uses_the_raw_store(league, season, store):
    asyncio.run(_fetch(league, season, store, _FakeSite()))

    site = _FakeSite()
    asyncio.run(_fetch(league, season, store, site))

    assert site.requests == []


def test_loaded_match_page_without_halftime_is_kept_and_not_retried(
    league, season, store, monkeypatch
):
    monkeypatch.setattr(adapter_module, "HALFTIME_WAIT_MS", 300)
    site = _FakeSite(no_halftime=AKWA)

    adapter = asyncio.run(_fetch(league, season, store, site))

    # The page loaded (it has the kick-off time), thus one request is enough.
    akwa_requests = [u for u in site.requests if AKWA in u]
    assert len(akwa_requests) == 1
    akwa_url = akwa_requests[0]
    assert adapter.missing_halftime == [akwa_url]

    # The store keeps the page, because it has the kick-off time.
    matches = adapter.parse(league, season, store.documents(), store)
    assert matches[0].kickoff_local == time(16, 0)
    assert matches[0].ht_home is None

    # The next fetch does not get the page again.
    site_again = _FakeSite()
    asyncio.run(_fetch(league, season, store, site_again))
    assert site_again.requests == []


def test_match_page_that_did_not_load_is_retried(league, season, store, monkeypatch):
    monkeypatch.setattr(adapter_module, "HALFTIME_WAIT_MS", 300)
    logger = _RecordingLogger()
    site = _FakeSite(empty=AKWA)

    adapter = asyncio.run(_fetch(league, season, store, site, logger))

    # The page was tried in all three passes.
    akwa_requests = [u for u in site.requests if AKWA in u]
    assert len(akwa_requests) == 3
    assert any(m.startswith("Halftime pass 3") for m in logger.messages)
    akwa_url = akwa_requests[0]
    assert adapter.missing_halftime == [akwa_url]

    # The next fetch gets only this page again.
    site_again = _FakeSite()
    asyncio.run(_fetch(league, season, store, site_again))
    assert site_again.requests == [akwa_url]


def test_season_without_halftime_waits_only_for_the_kick_off(
    league, season, store, monkeypatch
):
    monkeypatch.setattr(adapter_module, "HALFTIME_AFTER_KICKOFF_MS", 3000)
    monkeypatch.setattr(adapter_module, "NO_HALFTIME_SAMPLE", 1)
    logger = _RecordingLogger()
    # No match page has a halftime score.
    site = _FakeSite(no_halftime="/match/")

    start = clock.monotonic()
    adapter = asyncio.run(_fetch(league, season, store, site, logger))
    elapsed = clock.monotonic() - start

    # The first page waits 3 seconds for the halftime score. The second page
    # waits only for the kick-off time, which is on the page at once.
    assert elapsed < 5.5
    assert sum("Wait only for the kick-off time" in m for m in logger.messages) == 1
    assert len(adapter.missing_halftime) == 2
    assert len([u for u in site.requests if "/match/" in u]) == 2


def test_page_without_halftime_waits_only_a_short_time_after_the_kick_off(
    league, season, store, monkeypatch
):
    # The long wait is 20 seconds. The test does not finish in time if the
    # adapter waits for the halftime score for this long.
    monkeypatch.setattr(adapter_module, "HALFTIME_WAIT_MS", 20000)
    monkeypatch.setattr(adapter_module, "HALFTIME_AFTER_KICKOFF_MS", 1000)
    # The sample is large, thus the season is never marked "no halftime".
    site = _FakeSite(no_halftime="/match/")

    start = clock.monotonic()
    adapter = asyncio.run(_fetch(league, season, store, site))
    elapsed = clock.monotonic() - start

    # Two pages wait 1 second each for the halftime score.
    assert elapsed < 8
    assert len(adapter.missing_halftime) == 2


def test_damaged_match_page_is_fetched_again(league, season, store):
    asyncio.run(_fetch(league, season, store, _FakeSite()))
    document = next(d for d in store.documents() if AKWA in d.url)
    (store.folder / document.path).write_bytes(b"not gzip")

    site = _FakeSite()
    asyncio.run(_fetch(league, season, store, site))

    assert [u for u in site.requests if AKWA in u] == [document.url]


@pytest.mark.db
def test_collect_season_uses_the_stored_pages(
    league, season, tmp_path, pipeline_database
):
    # Fill the raw store with complete pages. Then collect_season() does not
    # need the network and writes the parsed matches and table to PostgreSQL.
    raw_root = tmp_path / "sources"
    store = RawStore(raw_root, "soccerway", "npfl", "2023/2024")
    asyncio.run(_fetch(league, season, store, _FakeSite()))
    # Replace the small fake standings page with a real table page.
    store.save(
        STANDINGS_URL,
        "standings.html",
        (FIXTURES / "standings.html").read_text(encoding="utf-8"),
        TZ,
    )

    summary = asyncio.run(
        collect_season(
            league,
            season,
            "soccerway",
            _RecordingLogger(),  # type: ignore[arg-type]
            database_url=pipeline_database,
            raw_root=raw_root,
        )
    )

    assert summary.matches_parsed == 3
    assert summary.table_rows == 18

    with psycopg.connect(pipeline_database) as conn:
        run_version = conn.execute(
            "SELECT pipeline_version FROM collection_runs"
        ).fetchone()
        ht_count = conn.execute(
            "SELECT count(*) FROM source_matches"
            " WHERE ht_home IS NOT NULL AND ht_away IS NOT NULL"
        ).fetchone()
        first_match = conn.execute(
            "SELECT kickoff_local, ht_home, ht_away FROM source_matches"
            " WHERE source_match_id = %s",
            (AKWA,),
        ).fetchone()
        count, stages, sources = conn.execute(
            "SELECT count(*), array_agg(DISTINCT stage), array_agg(DISTINCT source)"
            " FROM source_tables"
        ).fetchone()  # type: ignore[misc]
    assert run_version == (PIPELINE_VERSION,)
    assert ht_count == (2,)
    assert first_match == (time(16, 0), 2, 1)
    assert count == 18
    assert stages == ["Nigeria Professional Football League"]
    assert sources == ["soccerway"]
