"""
Integration tests for the removal of the old RSSSF labels (db/season_labels.py,
decision 54).

The tests use a new database with all the migrations (the pipeline_database
fixture). They write matches with RunRecorder, as the pipeline does.
"""

from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.loader import RunRecorder
from african_football.db.match_pairs import write_pairs
from african_football.db.season_labels import old_labels, remove_old_labels
from african_football.db.season_links import link_seasons
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch

pytestmark = pytest.mark.db


def _season(label: str, start: int, end: int) -> SeasonRecord:
    return SeasonRecord(
        season=label,
        start_year=start,
        end_year=end,
        status=SeasonStatus.COMPLETED,
        url="https://example.com/results/",
    )


def _match(
    source: str, match_id: str, season: str, match_date: date, home: bool = True
) -> SourceMatch:
    teams = ("Enyimba", "Kano Pillars") if home else ("Kano Pillars", "Enyimba")
    fields: dict[str, Any] = dict(
        source=source,
        source_match_id=match_id,
        league_code="npfl",
        season=season,
        timezone="Africa/Lagos",
        match_date=match_date,
        home_team_raw=teams[0],
        away_team_raw=teams[1],
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )
    return SourceMatch(**fields)


def _first_day(season: SeasonRecord) -> date:
    if season.start_year < season.end_year:
        return date(season.start_year, 9, 23)
    return date(season.start_year, 2, 3)


def _load(
    url: str, league, source: str, season: SeasonRecord, first: date | None = None
) -> None:
    matches = [
        # A season over two years starts in September, else in February.
        _match(
            source,
            f"{source}-{season.season}-1",
            season.season,
            first or _first_day(season),
        ),
        _match(
            source,
            f"{source}-{season.season}-2",
            season.season,
            date(season.end_year, 5, 23),
            False,
        ),
    ]
    with psycopg.connect(url, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, league, season, source, "test")
        recorder.load([], matches)


def _teams(url: str) -> None:
    """Write the two teams: the match pairs need their ids."""
    with psycopg.connect(url, autocommit=True) as conn:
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


def _labels(url: str) -> list[tuple[str, int]]:
    """Give each season label with its number of runs."""
    with psycopg.connect(url) as conn:
        return conn.execute(
            """
            SELECT s.label, count(r.run_id)
            FROM seasons AS s
            LEFT JOIN collection_runs AS r ON s.season_id = r.season_id
            GROUP BY s.label ORDER BY s.label
            """
        ).fetchall()


def _remove(url: str, discovered: set[str]) -> list[str]:
    with psycopg.connect(url, autocommit=True) as conn:
        with conn.transaction():
            return remove_old_labels(conn, "npfl", discovered)


@pytest.mark.parametrize(
    ("stored", "discovered", "expected"),
    [
        # The title changed '2018' to '2017/2018'.
        ({"2018", "2019"}, {"2017/2018", "2019"}, ["2018"]),
        # The discovery gives '2018' and '2017/2018': two seasons.
        ({"2018"}, {"2018", "2017/2018"}, []),
        # An empty or a short list removes nothing.
        ({"2018"}, set(), []),
        # Only the year before: '2018/2019' is not the season '2018'.
        ({"2018"}, {"2018/2019"}, []),
        ({"2017/2018"}, {"2017/2018"}, []),
    ],
)
def test_old_labels(stored, discovered, expected):
    assert old_labels(stored, discovered) == expected


def test_the_old_season_is_removed(pipeline_database, nigeria_npfl):
    _teams(pipeline_database)
    # The old '2018' is the season 2017/2018: the same matches as Soccerway.
    _load(
        pipeline_database,
        nigeria_npfl,
        "rsssf",
        _season("2018", 2018, 2018),
        first=date(2017, 9, 23),
    )
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("2019", 2019, 2019))
    _load(
        pipeline_database, nigeria_npfl, "soccerway", _season("2017/2018", 2017, 2018)
    )
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        # The old season has a link and pairs with the Soccerway season.
        link_seasons(conn, "npfl")
        assert write_pairs(conn, "npfl") > 0

    removed = _remove(pipeline_database, {"2017/2018", "2019"})

    assert removed == ["2018"]
    assert _labels(pipeline_database) == [("2017/2018", 1), ("2019", 1)]
    with psycopg.connect(pipeline_database) as conn:
        for table in ("match_pairs", "season_links"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)


def test_the_data_of_another_source_stays(pipeline_database, nigeria_npfl):
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("2018", 2018, 2018))
    _load(pipeline_database, nigeria_npfl, "soccerway", _season("2018", 2018, 2018))

    assert _remove(pipeline_database, {"2017/2018"}) == ["2018"]

    # The season keeps the Soccerway run. The next run writes its coverage.
    assert _labels(pipeline_database) == [("2018", 1)]
    with psycopg.connect(pipeline_database) as conn:
        sources = conn.execute("SELECT DISTINCT source FROM source_matches").fetchall()
    assert sources == [("soccerway",)]


def test_a_second_removal_removes_nothing(pipeline_database, nigeria_npfl):
    _load(pipeline_database, nigeria_npfl, "rsssf", _season("2018", 2018, 2018))
    assert _remove(pipeline_database, {"2017/2018"}) == ["2018"]

    assert _remove(pipeline_database, {"2017/2018"}) == []
