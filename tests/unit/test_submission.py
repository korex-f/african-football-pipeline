"""
Tests for the source rule of the submission files (pipeline/submission.py,
decision 42). The database test is in tests/integration/test_submission.py.
"""

from african_football.pipeline.submission import SubmissionSeason, choose_sources


def test_the_first_complete_source_in_the_order_is_chosen() -> None:
    runs = [
        ("2017", 2017, 2017, "rsssf", (16, 240)),
        ("2017", 2017, 2017, "soccerway", (16, 240)),
    ]
    assert choose_sources(runs, {}) == [
        SubmissionSeason("2017", 2017, 2017, "soccerway", 240, 240)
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
