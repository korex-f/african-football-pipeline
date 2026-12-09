"""
Integration tests for the checks of a pipeline run (pipeline/run.py,
decision 40).

Two sources give the same 2 matches of a league with 2 teams. The checks
then write 2 pairs, and the season becomes verified (decision 37).
"""

from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.loader import RunRecorder
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.run import load_done_labels, run_checks

pytestmark = pytest.mark.db

SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url="https://example.com/results/",
)


def _match(source: str, match_id: str, home: str, away: str) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source=source,
        source_match_id=match_id,
        league_code="npfl",
        season="2023/2024",
        timezone="Africa/Lagos",
        match_date=date(2023, 9, int(match_id[-1])),
        home_team_raw=home,
        away_team_raw=away,
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )
    return SourceMatch(**fields)


def test_run_checks_writes_pairs_and_verifies(pipeline_database, nigeria_npfl):
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        for team_id, name in (("enyimba", "Enyimba"), ("kano-pillars", "Kano Pillars")):
            conn.execute(
                "INSERT INTO teams (team_id, canonical_name) VALUES (%s, %s)",
                (team_id, name),
            )
            conn.execute(
                "INSERT INTO team_aliases (league_code, alias, team_id) "
                "VALUES ('npfl', %s, %s)",
                (name, team_id),
            )
        for source in ("rsssf", "soccerway"):
            recorder = RunRecorder.start(conn, nigeria_npfl, SEASON, source, "test")
            recorder.load(
                [],
                [
                    _match(source, f"{source}1", "Enyimba", "Kano Pillars"),
                    _match(source, f"{source}2", "Kano Pillars", "Enyimba"),
                ],
            )

    assert run_checks(pipeline_database, nigeria_npfl) == {
        "links": 0,
        "pairs": 2,
        "verified": 1,
    }
    # Decision 41: the verified season is done; a second run skips it.
    assert load_done_labels(pipeline_database, nigeria_npfl) == {"2023/2024"}

    # A second run finds the same pairs, and no new verified season.
    assert run_checks(pipeline_database, nigeria_npfl) == {
        "links": 0,
        "pairs": 2,
        "verified": 0,
    }
