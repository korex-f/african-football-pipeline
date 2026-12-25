"""
Tests for the source rule of the submission files (pipeline/submission.py,
decision 42). The database test is in tests/integration/test_submission.py.
"""

from datetime import date
from typing import Any

import pytest
import yaml

from african_football.models.league_model import LeagueConfig
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.submission import (
    SubmissionSeason,
    backfill_missing_dates,
    canonical_matches,
    choose_sources,
    hold_back,
    season_text,
    split_matches,
)


def test_the_first_complete_source_in_the_order_is_chosen() -> None:
    runs = [
        ("2017", 2017, 2017, "rsssf", (16, 240)),
        ("2017", 2017, 2017, "soccerway", (16, 240)),
    ]
    assert choose_sources(runs, {}) == [
        SubmissionSeason("2017", 2017, 2017, "soccerway", 240, 240, 16)
    ]


def test_a_short_first_source_gives_the_next_source() -> None:
    runs = [
        ("2017", 2017, 2017, "soccerway", (16, 200)),
        ("2017", 2017, 2017, "rsssf", (16, 240)),
    ]
    (season,) = choose_sources(runs, {})
    assert season.source == "rsssf"


def test_gsa_beats_rsssf_when_soccerway_is_missing_or_short() -> None:
    missing_sw = [
        ("2017", 2017, 2017, "rsssf", (16, 240)),
        ("2017", 2017, 2017, "gsa", (16, 240)),
    ]
    (season_missing,) = choose_sources(missing_sw, {})
    assert season_missing.source == "gsa"

    short_sw = [
        ("2017", 2017, 2017, "soccerway", (16, 200)),
        ("2017", 2017, 2017, "rsssf", (16, 240)),
        ("2017", 2017, 2017, "gsa", (16, 240)),
    ]
    (season_short,) = choose_sources(short_sw, {})
    assert season_short.source == "gsa"


def test_a_season_without_a_complete_source_gets_no_file() -> None:
    runs = [
        ("2018", 2018, 2018, "soccerway", (16, 116)),
        ("2018", 2018, 2018, "rsssf", (16, 0)),
    ]
    assert choose_sources(runs, {}) == []


def test_the_override_decides() -> None:
    # npfl 2019: 24 teams, 279 matches with the groups and the Super Six.
    runs = [("2019", 2019, 2019, "rsssf", (24, 279))]
    assert choose_sources(runs, {}) == []
    (season,) = choose_sources(runs, {"2019": 279})
    assert (season.found, season.expected) == (279, 279)


def test_the_seasons_are_oldest_first() -> None:
    runs = [
        ("2023/2024", 2023, 2024, "soccerway", (2, 2)),
        ("1999", 1999, 1999, "rsssf", (2, 2)),
    ]
    assert [s.label for s in choose_sources(runs, {})] == ["1999", "2023/2024"]


def _season(label: str, teams: int) -> SubmissionSeason:
    year = int(label[:4])
    return SubmissionSeason(label, year, year, "rsssf", teams * (teams - 1), 0, teams)


def test_a_season_with_few_teams_is_held_back() -> None:
    # gh_pl 1958: RSSSF has only the known results (2 teams, 2 matches).
    seasons = [_season("1958", 2), _season("1959", 16), _season("1960", 18)]
    kept, held = hold_back(seasons, {}, {})
    assert [s.label for s in kept] == ["1959", "1960"]
    assert held == {
        "1958": "2 teams; a full season of the league has at least 8 (the median is 16)"
    }


def test_a_league_of_small_seasons_has_a_minimum_of_teams() -> None:
    # Sao Tome: each season page has only the national final (2 teams).
    seasons = [_season(str(year), 2) for year in (2013, 2014, 2015)]
    kept, held = hold_back(seasons, {}, {})
    assert kept == []
    assert set(held) == {"2013", "2014", "2015"}


def test_an_override_is_not_held_back_by_the_team_rule() -> None:
    seasons = [_season("1958", 2), _season("1959", 16), _season("1960", 18)]
    kept, held = hold_back(seasons, {"1958": 2}, {})
    assert [s.label for s in kept] == ["1958", "1959", "1960"]
    assert held == {}


def test_a_listed_incomplete_season_is_held_back_with_its_reason() -> None:
    seasons = [_season("1971", 16), _season("1972", 16)]
    kept, held = hold_back(seasons, {}, {"1971": "only the known results"})
    assert [s.label for s in kept] == ["1972"]
    assert held == {"1971": "only the known results"}


def test_only_played_and_awarded_matches_are_in_the_file() -> None:
    def match(n: int, status: MatchStatus, goals: int | None) -> SourceMatch:
        return SourceMatch(
            source="rsssf",
            source_match_id=f"m{n}",
            league_code="npfl",
            season="2007/2008",
            stage="",
            round_name="Round 1",
            round_number=1,
            timezone="Africa/Lagos",
            match_date=date(2007, 10, n),
            home_team_raw=f"Home {n}",
            away_team_raw=f"Away {n}",
            home_goals=goals,
            away_goals=goals,
            status=status,
        )

    matches = [
        match(1, MatchStatus.PLAYED, 1),
        match(2, MatchStatus.AWARDED, 3),
        match(3, MatchStatus.CANCELLED, None),
        match(4, MatchStatus.ABANDONED, None),
    ]
    kept, left_out = split_matches(matches)
    assert [m.source_match_id for m in kept] == ["m1", "m2"]
    assert [(m.home_team_raw, m.status) for m in left_out] == [
        ("Home 3", MatchStatus.CANCELLED),
        ("Home 4", MatchStatus.ABANDONED),
    ]


def _source_match(match_id: str, home: str, away: str) -> SourceMatch:
    return SourceMatch(
        source="rsssf",
        source_match_id=match_id,
        league_code="npfl",
        season="2020/2021",
        stage="",
        round_name="Round 1",
        round_number=1,
        timezone="Africa/Lagos",
        match_date=date(2020, 11, 1),
        home_team_raw=home,
        away_team_raw=away,
        home_goals=2,
        away_goals=1,
        status=MatchStatus.PLAYED,
    )


def _write_canonical(canonical_dir, teams: list[dict]) -> None:
    canonical_dir.mkdir(parents=True, exist_ok=True)
    path = canonical_dir / "nigeria_npfl.yaml"
    path.write_text(yaml.safe_dump({"teams": teams}), encoding="utf-8")


def test_canonical_matches_exact_only_and_keeps_unmatched_similar_names(
    tmp_path, nigeria_npfl
) -> None:
    canonical_dir = tmp_path / "canonical"
    review_dir = tmp_path / "review"
    _write_canonical(
        canonical_dir,
        [
            {"slug": "enyimba", "canonical": "Enyimba FC", "aliases": ["Enyimba"]},
            {"slug": "giwa", "canonical": "Giwa FC", "aliases": ["Giwa"]},
        ],
    )
    season = SubmissionSeason("2020/2021", 2020, 2021, "rsssf", 2, 2, 2)
    matches = [_source_match("m1", "  Enyimba  ", "Giwa F.C.")]

    result = canonical_matches(
        matches,
        nigeria_npfl,
        season,
        canonical_dir=canonical_dir,
        review_dir=review_dir,
    )

    assert result[0].home_team_raw == "Enyimba FC"
    assert result[0].away_team_raw == "Giwa F.C."
    review_file = review_dir / "nigeria_npfl_2020-21.txt"
    assert "[NO MATCH] 'Giwa F.C.' -> Giwa FC" in review_file.read_text(
        encoding="utf-8"
    )


def test_canonical_matches_raises_when_home_and_away_resolve_to_same_team(
    tmp_path, nigeria_npfl
) -> None:
    canonical_dir = tmp_path / "canonical"
    review_dir = tmp_path / "review"
    _write_canonical(
        canonical_dir,
        [
            {
                "slug": "enyimba",
                "canonical": "Enyimba FC",
                "aliases": ["Enyimba", "Enyimba International"],
            }
        ],
    )
    season = SubmissionSeason("2020/2021", 2020, 2021, "rsssf", 1, 1, 2)
    matches = [_source_match("m1", "Enyimba", "Enyimba International")]

    with pytest.raises(ValueError, match="resolved both"):
        canonical_matches(
            matches,
            nigeria_npfl,
            season,
            canonical_dir=canonical_dir,
            review_dir=review_dir,
        )


class _FakeResult:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


class _FakeConn:
    def __init__(self, responses: list[list[tuple[Any, ...]]]) -> None:
        self._responses = list(responses)
        self.queries: list[tuple[str, tuple[Any, ...]]] = []

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        self.queries.append((sql, params))
        return _FakeResult(self._responses.pop(0) if self._responses else [])


def _gm_league() -> LeagueConfig:
    return LeagueConfig(
        country="gambia",
        code="gm_gfa",
        name="GFA League First Division",
        slug="gfa-league",
        fetch_halftime=False,
        timezone="Africa/Banjul",
    )


def _gm_match(
    match_id: str,
    round_number: int,
    match_date: date | None,
    *,
    source: str = "rsssf",
    source_url: str | None = "https://www.rsssf.org/tablesg/gamb2014.html",
    home: str = "Bakau United",
    away: str = "Banjul United",
) -> SourceMatch:
    return SourceMatch(
        source=source,
        source_match_id=match_id,
        source_url=source_url,
        league_code="gm_gfa",
        season="2014",
        stage="GFA League First Division",
        round_name=f"Round {round_number}",
        round_number=round_number,
        timezone="Africa/Banjul",
        match_date=match_date,
        home_team_raw=home,
        away_team_raw=away,
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )


def test_backfill_missing_dates_fast_path_skips_query() -> None:
    conn = _FakeConn([])
    season = SubmissionSeason("2014", 2014, 2014, "rsssf", 2, 2, 2)
    matches = [
        _gm_match("r1", 1, date(2014, 1, 10)),
        _gm_match("r2", 2, date(2014, 1, 17)),
    ]
    updated, extra = backfill_missing_dates(conn, _gm_league(), season, matches)  # type: ignore[arg-type]
    assert updated == matches
    assert extra == []
    assert conn.queries == []


def test_backfill_missing_dates_fills_missing_by_source_priority() -> None:
    sw_url = "https://ng.soccerway.com/gambia/gfa-league-2014/results/"
    gsa_url = "https://globalsportsarchive.com/competition/gambia/2014/"
    conn = _FakeConn(
        [
            [
                ("r2", date(2014, 1, 18), "gsa", gsa_url),
                ("r2", date(2014, 1, 17), "soccerway", sw_url),
            ]
        ]
    )
    season = SubmissionSeason("2014", 2014, 2014, "rsssf", 2, 2, 2)
    matches = [
        _gm_match("r1", 1, date(2014, 1, 10)),
        _gm_match("r2", 2, None),
    ]
    updated, extra = backfill_missing_dates(conn, _gm_league(), season, matches)  # type: ignore[arg-type]
    assert updated[1].match_date == date(2014, 1, 17)
    assert extra == [sw_url]


def test_backfill_missing_dates_repairs_anomalous_backward_typo_from_higher_priority() -> (
    None
):
    # Bug D (gm_gfa 2014): RSSSF wrote Jan 25/28 instead of Jun 25/28 on Rounds 21-22
    # right after Round 20 (Jun 21). Soccerway (higher priority) repairs both.
    sw_url = "https://ng.soccerway.com/gambia/gfa-league-2014/results/"
    conn = _FakeConn(
        [
            [
                ("r21", date(2014, 6, 25), "soccerway", sw_url),
                ("r22", date(2014, 6, 28), "soccerway", sw_url),
            ]
        ]
    )
    season = SubmissionSeason("2014", 2014, 2014, "rsssf", 3, 3, 2)
    matches = [
        _gm_match("r20", 20, date(2014, 6, 21)),
        _gm_match("r21", 21, date(2014, 1, 25)),
        _gm_match("r22", 22, date(2014, 1, 28)),
    ]
    updated, extra = backfill_missing_dates(conn, _gm_league(), season, matches)  # type: ignore[arg-type]
    assert [m.match_date for m in updated] == [
        date(2014, 6, 21),
        date(2014, 6, 25),
        date(2014, 6, 28),
    ]
    assert extra == [sw_url]


def test_backfill_missing_dates_does_not_overwrite_with_lower_priority_source() -> None:
    rsssf_url = "https://www.rsssf.org/tablesg/gamb2014.html"
    conn = _FakeConn([[("r21", date(2014, 6, 25), "rsssf", rsssf_url)]])
    season = SubmissionSeason("2014", 2014, 2014, "soccerway", 2, 2, 2)
    matches = [
        _gm_match("r20", 20, date(2014, 6, 21), source="soccerway"),
        _gm_match("r21", 21, date(2014, 1, 25), source="soccerway"),
    ]
    updated, extra = backfill_missing_dates(conn, _gm_league(), season, matches)  # type: ignore[arg-type]
    assert updated[1].match_date == date(2014, 1, 25)
    assert extra == []


def test_backfill_missing_dates_does_not_touch_postponed_or_non_backward_matches() -> (
    None
):
    conn = _FakeConn(
        [
            [
                ("r21", date(2014, 1, 20), "soccerway", "https://sw.example/1"),
                ("r3_postp", date(2014, 9, 10), "soccerway", "https://sw.example/2"),
            ]
        ]
    )
    season = SubmissionSeason("2014", 2014, 2014, "rsssf", 3, 3, 2)
    matches = [
        _gm_match("r20", 20, date(2014, 6, 21)),
        # Paired source is also backward > 60d before Round 20 median -> do not replace.
        _gm_match("r21", 21, date(2014, 1, 25)),
        # Postponed match jumps forward, never backward -> do not replace.
        _gm_match("r3_postp", 3, date(2014, 12, 1)),
    ]
    updated, extra = backfill_missing_dates(conn, _gm_league(), season, matches)  # type: ignore[arg-type]
    assert [m.match_date for m in updated] == [
        date(2014, 6, 21),
        date(2014, 1, 25),
        date(2014, 12, 1),
    ]
    assert extra == []


def test_season_text_falls_back_to_match_source_urls_when_source_pages_empty(
    tmp_path, monkeypatch
) -> None:
    # Bug C (mu_sl 2000/2001): raw_documents has no non-match rows, so SOURCE_PAGES is empty.
    rsssf_url = "https://www.rsssf.org/tablesm/mauri01.html"
    matches = [
        _gm_match("m1", 1, date(2014, 2, 1), source_url=rsssf_url),
        _gm_match("m2", 2, date(2014, 2, 8), source_url=rsssf_url),
    ]
    monkeypatch.setattr(
        "african_football.pipeline.submission.read_season_matches",
        lambda conn, league_code, label, source: matches,
    )
    conn = _FakeConn([[]])  # SOURCE_PAGES returns []
    season = SubmissionSeason("2014", 2014, 2014, "rsssf", 2, 2, 2)
    text = season_text(conn, _gm_league(), season, canonical_dir=tmp_path / "none")  # type: ignore[arg-type]
    assert f"# Source     {rsssf_url}" in text


def test_season_text_keeps_source_pages_when_present(tmp_path, monkeypatch) -> None:
    page_url = "https://www.rsssf.org/tablesg/gamb2014.html"
    match_url = "https://www.rsssf.org/tablesg/gamb2014-other.html"
    matches = [
        _gm_match("m1", 1, date(2014, 2, 1), source_url=match_url),
    ]
    monkeypatch.setattr(
        "african_football.pipeline.submission.read_season_matches",
        lambda conn, league_code, label, source: matches,
    )
    conn = _FakeConn([[(page_url,)]])  # SOURCE_PAGES returns one page
    season = SubmissionSeason("2014", 2014, 2014, "rsssf", 1, 1, 2)
    text = season_text(conn, _gm_league(), season, canonical_dir=tmp_path / "none")  # type: ignore[arg-type]
    assert f"# Source     {page_url}" in text
    assert match_url not in text
