"""
Tests for the source rule of the submission files (pipeline/submission.py,
decision 42). The database test is in tests/integration/test_submission.py.
"""

from datetime import date

from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.submission import (
    SubmissionSeason,
    choose_sources,
    hold_back,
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
