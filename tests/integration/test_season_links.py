"""
Integration tests for the date ranges of the seasons (db/season_links.py,
migration 005, decision 35).

The tests use a new database with all the migrations (the pipeline_database
fixture). They write matches with RunRecorder, as the pipeline does.
"""

from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.loader import RunRecorder
from african_football.db.season_links import (
    link_overrides,
    link_seasons,
    season_ranges,
)
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch

pytestmark = pytest.mark.db

SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url="https://example.com/results/",
)


SEASON_2023 = SeasonRecord(
    season="2023",
    start_year=2023,
    end_year=2023,
    status=SeasonStatus.COMPLETED,
    url="https://example.com/results/",
)


def _match(
    source: str, match_id: str, match_date: date | None, season: str = "2023/2024"
) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source=source,
        source_match_id=match_id,
        league_code="npfl",
        season=season,
        timezone="Africa/Lagos",
        match_date=match_date,
        home_team_raw="Enyimba",
        away_team_raw="Kano Pillars",
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )
    return SourceMatch(**fields)


def _load(
    url: str,
    league,
    source: str,
    matches: list[SourceMatch],
    season: SeasonRecord = SEASON,
) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, league, season, source, "test")
        recorder.load([], matches)


def _ranges(url: str, league_code: str = "npfl") -> list[tuple]:
    with psycopg.connect(url) as conn:
        return [row[1:] for row in season_ranges(conn, league_code)]


def test_each_source_has_its_range(pipeline_database, nigeria_npfl):
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [
            _match("rsssf", "r1", date(2023, 9, 15)),
            _match("rsssf", "r2", date(2024, 6, 16)),
        ],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 10, 1))],
    )
    assert _ranges(pipeline_database) == [
        ("rsssf", date(2023, 9, 15), date(2024, 6, 16)),
        ("soccerway", date(2023, 10, 1), date(2023, 10, 1)),
    ]


def test_matches_of_an_earlier_run_have_no_effect(pipeline_database, nigeria_npfl):
    # r1 is not on the page of the second run. It keeps the id of the first
    # run, and its wrong date must not make the range longer.
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [
            _match("rsssf", "r1", date(2020, 1, 1)),
            _match("rsssf", "r2", date(2024, 1, 7)),
        ],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r2", date(2024, 1, 7))],
    )
    assert _ranges(pipeline_database) == [
        ("rsssf", date(2024, 1, 7), date(2024, 1, 7)),
    ]


def test_a_failed_run_keeps_the_range_of_the_last_good_run(
    pipeline_database, nigeria_npfl
):
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2024, 1, 7))],
    )
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, nigeria_npfl, SEASON, "rsssf", "test")
        recorder.fail(RuntimeError("page not found"))
    assert _ranges(pipeline_database) == [
        ("rsssf", date(2024, 1, 7), date(2024, 1, 7)),
    ]


def test_matches_without_a_date_have_no_effect(pipeline_database, nigeria_npfl):
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [
            _match("rsssf", "r1", None),
            _match("rsssf", "r2", date(2024, 1, 7)),
        ],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", None)],
    )
    # The soccerway season has no dates, thus it has no range.
    assert _ranges(pipeline_database) == [
        ("rsssf", date(2024, 1, 7), date(2024, 1, 7)),
    ]


def test_other_leagues_are_not_in_the_result(pipeline_database, nigeria_npfl):
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2024, 1, 7))],
    )
    assert _ranges(pipeline_database, "gh_pl") == []


def _two_labels(url: str, league, rsssf_dates, soccerway_dates) -> None:
    # One season with two labels: RSSSF '2023' and Soccerway '2023/2024'.
    _load(
        url,
        league,
        "rsssf",
        [_match("rsssf", f"r{i}", d, "2023") for i, d in enumerate(rsssf_dates)],
        SEASON_2023,
    )
    _load(
        url,
        league,
        "soccerway",
        [_match("soccerway", f"s{i}", d) for i, d in enumerate(soccerway_dates)],
    )


def _links(url: str) -> list[tuple]:
    with psycopg.connect(url) as conn:
        return conn.execute(
            """
            SELECT a.label, b.label, l.method
            FROM season_links AS l
            JOIN seasons AS a ON l.season_id_a = a.season_id
            JOIN seasons AS b ON l.season_id_b = b.season_id
            ORDER BY a.label, b.label
            """
        ).fetchall()


def _link(url: str, league_code: str = "npfl") -> int:
    with psycopg.connect(url, autocommit=True) as conn:
        return link_seasons(conn, league_code)


OVERLAP = ([date(2023, 1, 8), date(2023, 7, 2)], [date(2023, 1, 15), date(2023, 7, 30)])


def test_two_labels_of_one_season_get_a_link(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *OVERLAP)
    assert _link(pipeline_database) == 1
    assert _links(pipeline_database) == [("2023", "2023/2024", "dates")]


def test_seasons_without_common_days_get_no_link(pipeline_database, nigeria_npfl):
    _two_labels(
        pipeline_database,
        nigeria_npfl,
        [date(2023, 1, 8), date(2023, 7, 2)],
        [date(2023, 9, 15), date(2024, 6, 16)],
    )
    assert _link(pipeline_database) == 0
    assert _links(pipeline_database) == []


def test_one_label_of_two_sources_needs_no_link(pipeline_database, nigeria_npfl):
    # Both sources use '2023/2024': they share one season row already.
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2024, 1, 7))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2024, 1, 7))],
    )
    assert _link(pipeline_database) == 0


def test_a_second_run_gives_the_same_links(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *OVERLAP)
    assert _link(pipeline_database) == 1
    assert _link(pipeline_database) == 1
    assert _links(pipeline_database) == [("2023", "2023/2024", "dates")]


def test_a_link_goes_when_the_dates_change(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *OVERLAP)
    assert _link(pipeline_database) == 1
    # A new Soccerway run moves the season to other dates.
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s9", date(2023, 11, 1))],
    )
    assert _link(pipeline_database) == 0
    assert _links(pipeline_database) == []


def test_an_override_is_kept(pipeline_database, nigeria_npfl):
    _two_labels(
        pipeline_database,
        nigeria_npfl,
        [date(2023, 1, 8)],
        [date(2023, 11, 1)],
    )
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        conn.execute(
            """
            INSERT INTO season_links (season_id_a, season_id_b, method)
            SELECT min(season_id), max(season_id), 'override' FROM seasons
            """
        )
    assert _link(pipeline_database) == 0
    assert _links(pipeline_database) == [("2023", "2023/2024", "override")]


def test_two_pairs_of_the_same_two_seasons_give_one_link(
    pipeline_database, nigeria_npfl
):
    # Both sources have both labels. The pairs (2023 rsssf, 2023/2024
    # soccerway) and (2023 soccerway, 2023/2024 rsssf) are for the same two
    # season rows.
    _two_labels(pipeline_database, nigeria_npfl, *OVERLAP)
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s7", date(2023, 3, 1), "2023")],
        SEASON_2023,
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r7", date(2023, 3, 1))],
    )
    assert _link(pipeline_database) == 1
    assert _links(pipeline_database) == [("2023", "2023/2024", "dates")]


def _override(url: str, pairs: tuple[tuple[str, str], ...]) -> int:
    with psycopg.connect(url, autocommit=True) as conn:
        return link_overrides(conn, "npfl", pairs)


# No days in common: the dates give no link, only an override can.
APART = ([date(2023, 1, 8)], [date(2023, 11, 1)])
PAIR = (("2023", "2023/2024"),)


def test_an_override_links_two_labels(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *APART)
    assert _override(pipeline_database, PAIR) == 1
    assert _links(pipeline_database) == [("2023", "2023/2024", "override")]


def test_the_order_of_the_labels_has_no_effect(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *APART)
    assert _override(pipeline_database, (("2023/2024", "2023"),)) == 1
    assert _links(pipeline_database) == [("2023", "2023/2024", "override")]


def test_a_label_without_a_season_gives_no_link(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *APART)
    assert _override(pipeline_database, (("2023", "2025/2026"),)) == 0
    assert _links(pipeline_database) == []


def test_a_pair_removed_from_the_file_loses_its_link(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *APART)
    assert _override(pipeline_database, PAIR) == 1
    assert _override(pipeline_database, ()) == 0
    assert _links(pipeline_database) == []


def test_an_override_changes_a_dates_link(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *OVERLAP)
    assert _link(pipeline_database) == 1
    assert _override(pipeline_database, PAIR) == 1
    assert _links(pipeline_database) == [("2023", "2023/2024", "override")]
    # The next run of the dates keeps the override.
    assert _link(pipeline_database) == 0
    assert _links(pipeline_database) == [("2023", "2023/2024", "override")]


def test_dates_after_an_override_keep_the_override(pipeline_database, nigeria_npfl):
    _two_labels(pipeline_database, nigeria_npfl, *OVERLAP)
    assert _override(pipeline_database, PAIR) == 1
    assert _link(pipeline_database) == 0
    assert _links(pipeline_database) == [("2023", "2023/2024", "override")]
