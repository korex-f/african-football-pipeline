"""
Integration tests for the verified seasons (db/verification.py, decision 37).

The tests use a new database with all the migrations (the pipeline_database
fixture). A season has 2 teams, thus the expected number of matches is
2 * 1 = 2: Enyimba 1-0 Kano Pillars and Kano Pillars 2-1 Enyimba, 4 goals.
"""

from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.loader import RunRecorder
from african_football.db.match_pairs import write_pairs
from african_football.db.verification import source_facts, verify_league
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.models.source_table import SourceTableRow

pytestmark = pytest.mark.db

SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url="https://example.com/results/",
)

TEAMS = {"enyimba": "Enyimba", "kano-pillars": "Kano Pillars"}


def _teams(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        for team_id, name in TEAMS.items():
            conn.execute(
                "INSERT INTO teams (team_id, canonical_name) VALUES (%s, %s)",
                (team_id, name),
            )
            conn.execute(
                "INSERT INTO team_aliases (league_code, alias, team_id) "
                "VALUES ('npfl', %s, %s)",
                (name, team_id),
            )


def _match(
    source: str,
    match_id: str,
    home: str,
    away: str,
    goals: tuple[int, int],
    status: MatchStatus = MatchStatus.PLAYED,
) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source=source,
        source_match_id=match_id,
        league_code="npfl",
        season="2023/2024",
        timezone="Africa/Lagos",
        match_date=date(2023, 9, int(match_id[-1])),
        home_team_raw=home,
        away_team_raw=away,
        home_goals=goals[0],
        away_goals=goals[1],
        status=status,
    )
    return SourceMatch(**fields)


def _season(source: str, second_score: tuple[int, int] = (2, 1)) -> list[SourceMatch]:
    return [
        _match(source, f"{source}1", "Enyimba", "Kano Pillars", (1, 0)),
        _match(source, f"{source}2", "Kano Pillars", "Enyimba", second_score),
    ]


def _table(goals_for: int = 2) -> list[SourceTableRow]:
    def row(position: int, team: str, gf: int) -> SourceTableRow:
        return SourceTableRow(
            source="rsssf",
            league_code="npfl",
            season="2023/2024",
            stage="NPFL",
            row_number=position,
            position=position,
            team_raw=team,
            played=2,
            won=1,
            drawn=0,
            lost=1,
            goals_for=gf,
            goals_against=2,
            points=3,
        )

    return [row(1, "Enyimba", goals_for), row(2, "Kano Pillars", 2)]


def _load(
    url: str,
    league,
    source: str,
    matches: list[SourceMatch],
    tables: list[SourceTableRow] | None = None,
) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, league, SEASON, source, "test")
        recorder.load([], matches, tables or [])


def _verify(url: str, overrides: dict[str, int] | None = None) -> int:
    with psycopg.connect(url) as conn:
        return verify_league(conn, "npfl", overrides or {})


def _pairs(url: str) -> None:
    with psycopg.connect(url) as conn:
        write_pairs(conn, "npfl")


def _status(url: str) -> tuple:
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "SELECT status, expected_matches, found_matches FROM season_coverage"
        ).fetchone()
        assert row is not None
        return row


def test_a_table_that_agrees_verifies_the_season(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table())
    assert _status(pipeline_database)[0] == "complete_single_source"

    assert _verify(pipeline_database) == 1
    assert _status(pipeline_database) == ("verified", 2, 2)


def test_a_table_with_other_goals_is_no_proof(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table(3))

    assert _verify(pipeline_database) == 0
    assert _status(pipeline_database)[0] == "complete_single_source"


def test_one_source_without_a_table_is_no_proof(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"))

    assert _verify(pipeline_database) == 0
    assert _status(pipeline_database)[0] == "complete_single_source"


def test_a_second_source_that_agrees_verifies_the_season(
    pipeline_database, nigeria_npfl
):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"))
    _load(pipeline_database, nigeria_npfl, "soccerway", _season("soccerway"))

    # The pairs are not written yet: no proof.
    assert _verify(pipeline_database) == 0

    _pairs(pipeline_database)
    assert _verify(pipeline_database) == 1
    assert _status(pipeline_database) == ("verified", 2, 2)


def test_a_second_source_with_a_different_score_is_no_proof(
    pipeline_database, nigeria_npfl
):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"))
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        _season("soccerway", second_score=(2, 2)),
    )
    _pairs(pipeline_database)

    assert _verify(pipeline_database) == 0


def test_a_missing_match_is_not_verified(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    # 1 match of 2, with a table whose goals are the goals of the match.
    matches = _season("rsssf")[:1]
    table = _table()
    table = [
        table[0].model_copy(update={"goals_for": 1, "goals_against": 0}),
        table[1].model_copy(update={"goals_for": 0, "goals_against": 1}),
    ]
    _load(pipeline_database, nigeria_npfl, "rsssf", matches, table)

    assert _verify(pipeline_database) == 0
    # leagues.yaml says that the season has 1 match.
    assert _verify(pipeline_database, {"2023/2024": 1}) == 1
    assert _status(pipeline_database) == ("verified", 1, 1)


def test_source_facts_count_only_the_last_run(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table())
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf")[:1])

    with psycopg.connect(pipeline_database) as conn:
        (facts,) = source_facts(conn, "npfl")
    assert (facts.found, facts.goals, facts.table_stages) == (1, 1, 0)


def test_a_verified_season_stays_verified(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table())
    assert _verify(pipeline_database) == 1

    # A second verification changes nothing.
    assert _verify(pipeline_database) == 0

    # A later run with fewer matches does not remove the proof.
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf")[:1])
    assert _verify(pipeline_database) == 0
    assert _status(pipeline_database) == ("verified", 2, 2)


def test_other_leagues_do_not_change(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table())

    with psycopg.connect(pipeline_database) as conn:
        assert verify_league(conn, "gh_pl", {}) == 0
    assert _status(pipeline_database)[0] == "complete_single_source"


def test_multiple_pairs_for_one_match_do_not_double_count_goals(
    pipeline_database, nigeria_npfl
):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table())
    _load(
        pipeline_database,
        nigeria_npfl,
        "soccerway",
        _season("soccerway", second_score=(2, 2)),
    )
    _load(
        pipeline_database,
        nigeria_npfl,
        "third",
        _season("third", second_score=(2, 2)),
    )
    _pairs(pipeline_database)

    with psycopg.connect(pipeline_database) as conn:
        facts_by_source = {f.source: f for f in source_facts(conn, "npfl")}
    rsssf = facts_by_source["rsssf"]
    # Each rsssf match has two pairs (soccerway and third), yet goals stay 4.
    assert (rsssf.found, rsssf.goals, rsssf.equal_pairs, rsssf.unequal_pairs) == (
        2,
        4,
        1,
        1,
    )
    # The final table (4 goals) still verifies the season despite the two pairs.
    assert _verify(pipeline_database) == 1
    assert _status(pipeline_database) == ("verified", 2, 2)


def test_verify_league_inserts_when_season_coverage_row_is_missing(
    pipeline_database, nigeria_npfl
):
    _teams(pipeline_database)
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("rsssf"), _table())
    # Simulate season_labels.py removing season_coverage while another source stays.
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        conn.execute("DELETE FROM season_coverage")

    assert _verify(pipeline_database) == 1
    assert _status(pipeline_database) == ("verified", 2, 2)
    assert _verify(pipeline_database) == 0
