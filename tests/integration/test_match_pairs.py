"""
Integration tests for the pairs of match rows (db/match_pairs.py, migration
006, decision 36).

The tests use a new database with all the migrations (the pipeline_database
fixture). They write the teams and their aliases first, then the matches
with RunRecorder, as the pipeline does. Thus the loader gives each match the
ids of its teams.
"""

from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.loader import RunRecorder
from african_football.db.match_pairs import fixture_rows, write_pairs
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

TEAMS = {"enyimba": "Enyimba", "kano-pillars": "Kano Pillars", "rangers": "Rangers"}


def _teams(url: str, league_code: str = "npfl") -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        for team_id, name in TEAMS.items():
            conn.execute(
                """
                INSERT INTO teams (team_id, canonical_name) VALUES (%s, %s)
                ON CONFLICT DO NOTHING
                """,
                (team_id, name),
            )
            conn.execute(
                """
                INSERT INTO team_aliases (league_code, alias, team_id)
                VALUES (%s, %s, %s)
                """,
                (league_code, name, team_id),
            )


def _match(
    source: str,
    match_id: str,
    match_date: date | None,
    *,
    season: str = "2023/2024",
    home: str = "Enyimba",
    away: str = "Kano Pillars",
    goals: tuple[int, int] | None = (1, 0),
    status: MatchStatus = MatchStatus.PLAYED,
) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source=source,
        source_match_id=match_id,
        league_code="npfl",
        season=season,
        timezone="Africa/Lagos",
        match_date=match_date,
        home_team_raw=home,
        away_team_raw=away,
        home_goals=goals[0] if goals else None,
        away_goals=goals[1] if goals else None,
        status=status,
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


def _write(url: str, league_code: str = "npfl") -> int:
    with psycopg.connect(url) as conn:
        return write_pairs(conn, league_code)


def _pairs(url: str) -> list[tuple]:
    """Give the pairs as (source_match_id a, source_match_id b, days_apart,
    same_status, same_score), in the order of the ids."""
    with psycopg.connect(url) as conn:
        return conn.execute(
            """
            SELECT a.source_match_id, b.source_match_id,
                   p.days_apart, p.same_status, p.same_score
            FROM match_pairs AS p
            JOIN source_matches AS a ON p.source_match_pk_a = a.source_match_pk
            JOIN source_matches AS b ON p.source_match_pk_b = b.source_match_pk
            ORDER BY a.source_match_id, b.source_match_id
            """
        ).fetchall()


def _link(url: str, label_a: str, label_b: str) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        ids = [
            conn.execute(
                "SELECT season_id FROM seasons WHERE label = %s", (label,)
            ).fetchone()[0]  # type: ignore[index]
            for label in (label_a, label_b)
        ]
        conn.execute(
            "INSERT INTO season_links (season_id_a, season_id_b, method) "
            "VALUES (%s, %s, 'override')",
            (min(ids), max(ids)),
        )


def test_one_season_row_with_two_sources(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )

    assert _write(pipeline_database) == 1
    assert _pairs(pipeline_database) == [("r1", "s1", 0, True, True)]


def test_the_source_first_in_alphabetical_order_is_a(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    # Soccerway is loaded first, thus its row has the smaller pk.
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 4))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3))],
    )

    _write(pipeline_database)
    # days_apart is the date of soccerway minus the date of rsssf.
    assert _pairs(pipeline_database) == [("r1", "s1", 1, True, True)]


def test_the_abandoned_match_stays_unpaired(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [
            _match(
                "rsssf",
                "r1",
                date(2023, 9, 3),
                goals=None,
                status=MatchStatus.ABANDONED,
            ),
            _match("rsssf", "r2", date(2023, 9, 4)),
        ],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 4))],
    )

    assert _write(pipeline_database) == 1
    assert _pairs(pipeline_database) == [("r2", "s1", 0, True, True)]


def test_differences_are_kept(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", None, goals=(1, 2))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [
            _match(
                "soccerway",
                "s1",
                date(2023, 9, 3),
                goals=(3, 0),
                status=MatchStatus.AWARDED,
            )
        ],
    )

    _write(pipeline_database)
    assert _pairs(pipeline_database) == [("r1", "s1", None, False, False)]


def test_other_fixtures_are_not_pairs(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3))],
    )
    # The same teams, but Kano Pillars is the home team: another fixture.
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [
            _match(
                "soccerway",
                "s1",
                date(2023, 9, 3),
                home="Kano Pillars",
                away="Enyimba",
            )
        ],
    )

    assert _write(pipeline_database) == 0


def test_linked_seasons_give_pairs(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3), season="2023")],
        season=SEASON_2023,
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )
    assert _write(pipeline_database) == 0

    _link(pipeline_database, "2023", "2023/2024")
    assert _write(pipeline_database) == 1
    assert _pairs(pipeline_database) == [("r1", "s1", 0, True, True)]


def test_two_linked_season_rows_have_one_season_key(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3), season="2023")],
        season=SEASON_2023,
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )
    _link(pipeline_database, "2023", "2023/2024")

    with psycopg.connect(pipeline_database) as conn:
        keys = {row[0] for row in fixture_rows(conn, "npfl")}
    assert len(keys) == 1


def test_matches_of_an_earlier_run_are_not_pairs(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )
    # A later run of soccerway without s1: s1 keeps the id of the first run.
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [
            _match(
                "soccerway",
                "s2",
                date(2023, 10, 1),
                home="Rangers",
                away="Kano Pillars",
            )
        ],
    )

    assert _write(pipeline_database) == 0


def test_matches_without_a_team_id_are_not_pairs(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3), home="Unknown FC")],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3), home="Unknown FC")],
    )

    with psycopg.connect(pipeline_database) as conn:
        assert fixture_rows(conn, "npfl") == []
    assert _write(pipeline_database) == 0


def test_a_second_run_writes_the_same_pairs(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )

    assert _write(pipeline_database) == 1
    assert _write(pipeline_database) == 1
    assert _pairs(pipeline_database) == [("r1", "s1", 0, True, True)]


def test_a_new_run_changes_the_pairs(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3))],
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )
    _write(pipeline_database)

    # The new run of soccerway gives a new score.
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3), goals=(2, 0))],
    )
    _write(pipeline_database)
    assert _pairs(pipeline_database) == [("r1", "s1", 0, True, False)]


def test_other_leagues_keep_their_pairs(pipeline_database, nigeria_npfl, ghana_pl):
    _teams(pipeline_database)
    _teams(pipeline_database, "gh_pl")
    for league in (nigeria_npfl, ghana_pl):
        for source, match_id in (("rsssf", "r"), ("soccerway", "s")):
            match = _match(source, match_id + league.code, date(2023, 9, 3))
            match = match.model_copy(update={"league_code": league.code})
            _load(pipeline_database, league, source, [match])

    _write(pipeline_database, "npfl")
    _write(pipeline_database, "gh_pl")
    assert len(_pairs(pipeline_database)) == 2

    # The npfl pairs are written again. The gh_pl pair stays.
    _write(pipeline_database, "npfl")
    assert len(_pairs(pipeline_database)) == 2


def test_multiple_season_links_sharing_target_or_chained_do_not_fan_out(
    pipeline_database, nigeria_npfl
):
    season_alt = SeasonRecord(
        season="2023-alt",
        start_year=2023,
        end_year=2023,
        status=SeasonStatus.COMPLETED,
        url="https://example.com/results/",
    )
    _teams(pipeline_database)
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [_match("rsssf", "r1", date(2023, 9, 3), season="2023")],
        season=SEASON_2023,
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        [],
        season=season_alt,
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        [_match("soccerway", "s1", date(2023, 9, 3))],
    )

    # Link both SEASON_2023 and season_alt to SEASON (shared season_id_b),
    # and chain SEASON_2023 -> season_alt -> SEASON.
    _link(pipeline_database, "2023", "2023-alt")
    _link(pipeline_database, "2023-alt", "2023/2024")
    _link(pipeline_database, "2023", "2023/2024")

    with psycopg.connect(pipeline_database) as conn:
        rows = fixture_rows(conn, "npfl")
    assert len(rows) == 2
    assert len({row[0] for row in rows}) == 1
    assert _write(pipeline_database) == 1
    assert _pairs(pipeline_database) == [("r1", "s1", 0, True, True)]
