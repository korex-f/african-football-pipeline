"""
Tests for sources/gsa/adapter.py.

A fake HTTP client serves HTML fixtures and records requests. RawStore
writes to pytest's tmp_path. No network calls occur.
"""

import asyncio
from datetime import date
from pathlib import Path

import pytest

from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus
from african_football.sources.base import SourceAdapter
from african_football.sources.gsa.adapter import (
    GAMEWEEK_ENDPOINT,
    GsaAdapter,
    GsaConfigError,
)
from african_football.sources.gsa.http import GsaPageNotFound
from african_football.sources.raw_store import RawStore
from african_football.utils.logger import PipelineLogger

COMP_URL = "https://globalsportsarchive.com/competition/soccer/botola-pro-inwi-1-2026-2027/regular-season/163774/"
MATCH_1_URL = "https://globalsportsarchive.com/en/soccer/match/2026-09-24/us-amal-tiznit-vs-ir-tanger/4509762"
MATCH_2_URL = (
    "https://globalsportsarchive.com/en/soccer/match/2026-10-01/wydad-vs-raja/4509763"
)
MATCH_SCHED_URL = "https://globalsportsarchive.com/en/soccer/match/2026-12-24/as-far-vs-rs-berkane/4614506"

COMP_HTML = """
<html>
<head>
  <title>Morocco - Botola Pro Inwi 1 2026/2027 - Global Sports Archive</title>
</head>
<body>
  <div class="gsa-comp-dropdown__list-item" data-value="77373">
    <a href="https://globalsportsarchive.com/en/soccer/competition/botola-pro-inwi-1-2025-2026/77373">2025/2026</a>
  </div>
  <div class="gsa-comp-dropdown__list-item" data-value="73486">
    <a href="https://globalsportsarchive.com/en/soccer/competition/botola-pro-inwi-1-2024-2025/73486">2024/2025</a>
  </div>
  <div class="gsa-widget-match-competition-list__rounds-item__title"
       data-sport="soccer" data-round_key="163774" data-competition_id="81599">
    Regular Season
  </div>
  <div class="gsa-comp-calendar"
       data-sport="soccer" data-competition_id="81599"
       data-weeks='{"163774_1":1,"163774_2":2}'>
  </div>
  <div class="gsa-comp-table">
    <div class="gsa-comp-table__row">
      <div class="gsa-comp-table__row-ranking">1</div>
      <a class="gsa-comp-table__row-team"><div class="gsa-d-sm-md-none">IR Tanger</div></a>
      <div class="gsa-comp-table__stat-matches_total">1</div>
      <div class="gsa-comp-table__stat-matches_won">1</div>
      <div class="gsa-comp-table__stat-matches_draw">0</div>
      <div class="gsa-comp-table__stat-matches_lost">0</div>
      <div class="gsa-comp-table__stat-score_for">3</div>
      <div class="gsa-comp-table__stat-score_against">1</div>
      <div class="gsa-comp-table__stat-points">3</div>
    </div>
  </div>
</body>
</html>
"""

GW1_HTML = f"""
<div>
  <a href="{MATCH_1_URL}" class="gsa-match-row" data-match_id="4509762">
    <p class="gsa-match-row__date">24.09.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">US Amal Tiznit</span>
    </div>
    <div class="gsa-match-row__score">
      <div class="gsa-match-played"><div>1</div><div>&nbsp;:&nbsp;</div><div>3</div></div>
    </div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">IR Tanger</span>
    </div>
  </a>
  <a href="{MATCH_SCHED_URL}" class="gsa-match-row" data-match_id="4614506">
    <p class="gsa-match-row__date">24.12.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">AS FAR</span>
    </div>
    <div class="gsa-match-row__score"><p>19:00</p></div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">RS Berkane</span>
    </div>
  </a>
</div>
"""

GW2_HTML = f"""
<div>
  <a href="{MATCH_1_URL}" class="gsa-match-row" data-match_id="4509762">
    <p class="gsa-match-row__date">24.09.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">US Amal Tiznit</span>
    </div>
    <div class="gsa-match-row__score">
      <div class="gsa-match-played"><div>1</div><div>&nbsp;:&nbsp;</div><div>3</div></div>
    </div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">IR Tanger</span>
    </div>
  </a>
  <a href="{MATCH_2_URL}" class="gsa-match-row" data-match_id="4509763">
    <p class="gsa-match-row__date">01.10.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">Wydad AC</span>
    </div>
    <div class="gsa-match-row__score">
      <div class="gsa-match-played"><div>2</div><div>&nbsp;:&nbsp;</div><div>1</div></div>
    </div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">Raja CA</span>
    </div>
  </a>
</div>
"""

MATCH_1_HTML = """
<div class="gsa-match-timeline">
  <div class="gsa-match-timeline__content-period__label">1st Half 0 - 2</div>
</div>
"""


class FakeGsaHttp:
    def __init__(
        self,
        get_pages: dict[str, str],
        post_pages: dict[str, str],
        missing: set[str] | None = None,
    ) -> None:
        self.get_pages = get_pages
        self.post_pages = post_pages
        self.missing = missing or set()
        self.get_calls: list[str] = []
        self.post_calls: list[tuple[str, dict[str, str] | None]] = []

    def get(self, url: str) -> str:
        self.get_calls.append(url)
        if url in self.missing:
            raise GsaPageNotFound(f"{url}: 404")
        return self.get_pages[url]

    def post(self, url: str, data: dict[str, str] | None = None) -> str:
        self.post_calls.append((url, data))
        assert data is not None
        return self.post_pages[data["activeSubRoundKey"]]


def _league(
    *, fetch_halftime: bool = False, gsa_url: str | None = COMP_URL
) -> LeagueConfig:
    return LeagueConfig(
        code="ma_botola",
        name="Botola Pro Inwi 1",
        country="morocco",
        slug="botola-pro",
        fetch_halftime=fetch_halftime,
        timezone="Africa/Casablanca",
        gsa_url=gsa_url,
    )


def _season(*, url: str | None = COMP_URL) -> SeasonRecord:
    return SeasonRecord(
        season="2026/2027",
        start_year=2026,
        end_year=2027,
        status=SeasonStatus.COMPLETED,
        url=url,
    )


def _adapter(http: FakeGsaHttp, tmp_path: Path) -> GsaAdapter:
    logger = PipelineLogger(tmp_path / "pipeline.log")
    return GsaAdapter(
        logger=logger,
        http=http,  # pyright: ignore[reportArgumentType]
        today=date(2026, 12, 24),
    )


def test_adapter_satisfies_source_adapter_protocol(tmp_path: Path):
    adapter = _adapter(FakeGsaHttp({}, {}), tmp_path)
    protocol_ref: SourceAdapter = adapter
    assert protocol_ref.name == "gsa"


def test_discover_seasons_returns_empty_when_gsa_url_is_none(tmp_path: Path):
    http = FakeGsaHttp({}, {})
    adapter = _adapter(http, tmp_path)

    result = asyncio.run(adapter.discover_seasons(_league(gsa_url=None)))

    assert result == []
    assert http.get_calls == []


def test_discover_seasons_returns_sorted_current_and_dropdown_seasons(tmp_path: Path):
    http = FakeGsaHttp({COMP_URL: COMP_HTML}, {})
    adapter = _adapter(http, tmp_path)

    seasons = asyncio.run(adapter.discover_seasons(_league()))

    assert [s.season for s in seasons] == ["2024/2025", "2025/2026", "2026/2027"]
    assert seasons[0].status is SeasonStatus.COMPLETED
    assert seasons[1].status is SeasonStatus.COMPLETED
    assert seasons[2].status is SeasonStatus.ONGOING
    assert seasons[2].url == COMP_URL


def test_fetch_parse_and_tables_without_halftime_uses_cache(tmp_path: Path):
    http = FakeGsaHttp(
        get_pages={COMP_URL: COMP_HTML},
        post_pages={"163774_1": GW1_HTML, "163774_2": GW2_HTML},
    )
    adapter = _adapter(http, tmp_path)
    league = _league(fetch_halftime=False)
    season = _season()
    store = RawStore(tmp_path, "gsa", league.code, season.season)

    docs = asyncio.run(adapter.fetch(league, season, store))
    assert len(docs) == 3
    assert http.get_calls == [COMP_URL]
    assert [call[0] for call in http.post_calls] == [
        GAMEWEEK_ENDPOINT,
        GAMEWEEK_ENDPOINT,
    ]
    assert http.post_calls[0][1] == {
        "sport": "soccer",
        "roundKey": "163774",
        "activeSubRoundKey": "163774_1",
        "competitionId": "81599",
        "user_timezone": "Africa/Casablanca",
    }

    matches = adapter.parse(league, season, docs, store)
    by_id = {m.source_match_id: m for m in matches}
    assert set(by_id) == {"gsa:4509762", "gsa:4614506", "gsa:4509763"}
    assert by_id["gsa:4509762"].round_number == 1
    assert by_id["gsa:4509762"].ht_home is None
    assert by_id["gsa:4509763"].round_number == 2
    assert by_id["gsa:4614506"].status is MatchStatus.UNKNOWN

    tables = adapter.parse_tables(league, season, docs, store)
    assert len(tables) == 1
    assert tables[0].team_raw == "IR Tanger"
    assert tables[0].source == "gsa"

    # Second fetch reuses RawStore without network calls.
    docs_cached = asyncio.run(adapter.fetch(league, season, store))
    assert len(docs_cached) == 3
    assert http.get_calls == [COMP_URL]
    assert len(http.post_calls) == 2


def test_fetch_and_parse_with_halftime_enriches_played_matches(tmp_path: Path):
    http = FakeGsaHttp(
        get_pages={COMP_URL: COMP_HTML, MATCH_1_URL: MATCH_1_HTML},
        post_pages={"163774_1": GW1_HTML, "163774_2": GW2_HTML},
        missing={MATCH_2_URL},
    )
    adapter = _adapter(http, tmp_path)
    league = _league(fetch_halftime=True)
    season = _season()
    store = RawStore(tmp_path, "gsa", league.code, season.season)

    docs = asyncio.run(adapter.fetch(league, season, store))
    assert MATCH_1_URL in http.get_calls
    assert MATCH_2_URL in http.get_calls
    assert MATCH_SCHED_URL not in http.get_calls
    assert http.get_calls.count(MATCH_1_URL) == 1

    matches = adapter.parse(league, season, docs, store)
    by_id = {m.source_match_id: m for m in matches}
    assert (by_id["gsa:4509762"].ht_home, by_id["gsa:4509762"].ht_away) == (0, 2)
    assert len(by_id["gsa:4509762"].raw_documents) == 2
    assert by_id["gsa:4509763"].ht_home is None


def test_fetch_and_parse_raise_on_missing_config(tmp_path: Path):
    adapter = _adapter(FakeGsaHttp({}, {}), tmp_path)
    league = _league()
    season = _season(url=None)
    store = RawStore(tmp_path, "gsa", league.code, season.season)

    with pytest.raises(GsaConfigError, match="no GSA URL"):
        asyncio.run(adapter.fetch(league, season, store))

    with pytest.raises(GsaConfigError, match="no stored page"):
        adapter.parse(league, season, [], store)
