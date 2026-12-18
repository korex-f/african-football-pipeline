"""
Integration tests for the canonical teams in the database (db/teams.py,
migrations 003 and 004, decisions 31 and 34).

The tests use a new database with all the migrations (the pipeline_database
fixture). They write matches with RunRecorder, as the pipeline does.
"""

from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.coverage import refresh_coverage
from african_football.db.loader import RunRecorder
from african_football.db.teams import (
    Alias,
    Team,
    TeamsError,
    resolve_team_ids,
    sync_teams,
    unmatched_names,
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

TEAMS = {
    "npfl": [
        Team("enyimba", "Enyimba FC", ("Enyimba", "Enyimba International FC")),
        Team("kano-pillars", "Kano Pillars FC", ("Kano Pillars", "Pillars")),
        Team("rivers-united", "Rivers United FC", ("Rivers United",)),
    ]
}


def _match(match_id: str, home: str, away: str, **changes: Any) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source="rsssf",
        source_match_id=match_id,
        league_code="npfl",
        season="2023/2024",
        timezone="Africa/Lagos",
        match_date=date(2024, 1, 7),
        home_team_raw=home,
        away_team_raw=away,
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )
    fields.update(changes)
    return SourceMatch(**fields)


def _load(url: str, league, matches: list[SourceMatch]) -> RunRecorder:
    with psycopg.connect(url, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, league, SEASON, "rsssf", "test")
        recorder.load([], matches)
        return recorder


def _ids(url: str) -> dict[str, tuple]:
    with psycopg.connect(url) as conn:
        rows = conn.execute(
            "SELECT source_match_id, home_team_id, away_team_id FROM source_matches"
        ).fetchall()
    return {row[0]: (row[1], row[2]) for row in rows}


def _sync(url: str, files) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        sync_teams(conn, files)


def test_sync_writes_the_teams_and_the_aliases(pipeline_database):
    _sync(pipeline_database, TEAMS)
    with psycopg.connect(pipeline_database) as conn:
        teams = conn.execute("SELECT count(*) FROM teams").fetchone()
        aliases = conn.execute(
            "SELECT alias_key, team_id FROM team_aliases WHERE alias = 'Enyimba International FC'"
        ).fetchone()
    assert teams == (3,)
    assert aliases == ("enyimba international fc", "enyimba")


def test_loader_gives_the_team_ids(pipeline_database, nigeria_npfl):
    _sync(pipeline_database, TEAMS)
    _load(
        pipeline_database,
        nigeria_npfl,
        [
            _match("m1", "Enyimba", "Rivers United"),
            # Upper and lower case and extra spaces do not change the name.
            _match("m2", "  ENYIMBA   international FC ", "pillars"),
            # A similar name is not a match.
            _match("m3", "Enyimba Intl", "Lobi Stars"),
            # The canonical name is also a name of its team.
            _match("m4", "Enyimba FC", "Kano Pillars FC"),
        ],
    )
    assert _ids(pipeline_database) == {
        "m1": ("enyimba", "rivers-united"),
        "m2": ("enyimba", "kano-pillars"),
        "m3": (None, None),
        "m4": ("enyimba", "kano-pillars"),
    }


def test_coverage_counts_two_aliases_as_one_team(pipeline_database, nigeria_npfl):
    # 'Pillars' and 'Kano Pillars' are one team: 3 teams, not 4.
    _sync(pipeline_database, TEAMS)
    recorder = _load(
        pipeline_database,
        nigeria_npfl,
        [
            _match("m1", "Pillars", "Enyimba"),
            _match("m2", "Kano Pillars", "Rivers United"),
        ],
    )
    with psycopg.connect(pipeline_database) as conn:
        expected = conn.execute(
            "SELECT expected_matches FROM season_coverage WHERE season_id = %s",
            (recorder.season_id,),
        ).fetchone()
    assert expected == (3 * 2,)


def test_names_without_a_team_count_as_their_names(pipeline_database, nigeria_npfl):
    # A league without a file of canonical teams: 4 names, 4 teams.
    recorder = _load(
        pipeline_database,
        nigeria_npfl,
        [_match("m1", "Pillars", "Enyimba"), _match("m2", "Kano Pillars", "Rivers")],
    )
    with psycopg.connect(pipeline_database) as conn:
        expected = conn.execute(
            "SELECT expected_matches FROM season_coverage WHERE season_id = %s",
            (recorder.season_id,),
        ).fetchone()
    assert expected == (4 * 3,)


def test_sync_gives_the_old_matches_their_teams(pipeline_database, nigeria_npfl):
    # The matches are in the database before the file has their aliases.
    _load(pipeline_database, nigeria_npfl, [_match("m1", "Pillars", "Enyimba")])
    assert _ids(pipeline_database) == {"m1": (None, None)}
    _sync(pipeline_database, TEAMS)
    assert _ids(pipeline_database) == {"m1": ("kano-pillars", "enyimba")}


def test_removed_alias_removes_the_team(pipeline_database, nigeria_npfl):
    _sync(pipeline_database, TEAMS)
    _load(pipeline_database, nigeria_npfl, [_match("m1", "Pillars", "Enyimba")])
    without_pillars = {
        "npfl": [
            TEAMS["npfl"][0],
            Team("kano-pillars", "Kano Pillars FC", ("Kano Pillars",)),
        ]
    }
    _sync(pipeline_database, without_pillars)
    assert _ids(pipeline_database) == {"m1": (None, "enyimba")}


def test_one_alias_for_two_teams_writes_nothing(pipeline_database):
    bad = {
        "npfl": [
            Team("enyimba", "Enyimba FC", ("Enyimba",)),
            Team("enugu-rangers", "Rangers International FC", (" enyimba ",)),
        ]
    }
    with pytest.raises(TeamsError, match="enyimba"):
        _sync(pipeline_database, bad)
    with psycopg.connect(pipeline_database) as conn:
        assert conn.execute("SELECT count(*) FROM teams").fetchone() == (0,)


def test_one_slug_with_another_name_in_the_database(pipeline_database):
    _sync(pipeline_database, TEAMS)
    renamed = {"nnl": [Team("enyimba", "Enyimba of Aba", ())]}
    with pytest.raises(TeamsError, match="enyimba"):
        _sync(pipeline_database, renamed)


def test_single_league_can_rename_its_own_canonical_name(pipeline_database):
    _sync(pipeline_database, TEAMS)
    renamed = {
        "npfl": [
            Team("enyimba", "Enyimba International FC", ("Enyimba",)),
            TEAMS["npfl"][1],
        ]
    }
    _sync(pipeline_database, renamed)
    with psycopg.connect(pipeline_database) as conn:
        row = conn.execute(
            "SELECT canonical_name FROM teams WHERE team_id = 'enyimba'"
        ).fetchone()
    assert row == ("Enyimba International FC",)


def test_coordinated_sync_can_rename_a_shared_slug(pipeline_database):
    shared = {
        "npfl": [Team("enyimba", "Enyimba FC", ("Enyimba",))],
        "nnl": [Team("enyimba", "Enyimba FC", ("Enyimba",))],
    }
    _sync(pipeline_database, shared)
    renamed = {
        "npfl": [Team("enyimba", "Enyimba International FC", ("Enyimba",))],
        "nnl": [Team("enyimba", "Enyimba International FC", ("Enyimba",))],
    }
    _sync(pipeline_database, renamed)
    with psycopg.connect(pipeline_database) as conn:
        row = conn.execute(
            "SELECT canonical_name FROM teams WHERE team_id = 'enyimba'"
        ).fetchone()
    assert row == ("Enyimba International FC",)


def test_conflicting_canonical_names_in_one_sync_writes_nothing(pipeline_database):
    bad = {
        "npfl": [Team("enyimba", "Enyimba FC", ())],
        "nnl": [Team("enyimba", "Enyimba of Aba", ())],
    }
    with pytest.raises(TeamsError, match="enyimba"):
        _sync(pipeline_database, bad)
    with psycopg.connect(pipeline_database) as conn:
        assert conn.execute("SELECT count(*) FROM teams").fetchone() == (0,)


def test_review_lists_the_names_without_a_team(pipeline_database, nigeria_npfl):
    _sync(pipeline_database, TEAMS)
    _load(
        pipeline_database,
        nigeria_npfl,
        [
            _match("m1", "Enyimba Intl", "Lobi Stars"),
            _match("m2", "Lobi Stars", "Enyimba"),
        ],
    )
    with psycopg.connect(pipeline_database) as conn:
        names = unmatched_names(conn, "npfl")
    assert [(n.name, n.matches, n.seasons) for n in names] == [
        ("Lobi Stars", 2, ("2023/2024", "2023/2024")),
        ("Enyimba Intl", 1, ("2023/2024", "2023/2024")),
    ]
    # Only a suggestion: the match keeps no team.
    assert names[1].suggestion == ("enyimba", "Enyimba")


def test_resolve_needs_one_filter(pipeline_database):
    with psycopg.connect(pipeline_database) as conn, pytest.raises(ValueError):
        resolve_team_ids(conn)


def _coverage(url: str, season_id: int) -> tuple:
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "SELECT expected_matches, status FROM season_coverage WHERE season_id = %s",
            (season_id,),
        ).fetchone()
    assert row is not None
    return row


def test_sync_writes_the_coverage_again(pipeline_database, nigeria_npfl):
    # Before the sync, 'Pillars' and 'Kano Pillars' are two teams: 4 teams.
    # After the sync, they are aliases of one team: 3 teams.
    recorder = _load(
        pipeline_database,
        nigeria_npfl,
        [
            _match("m1", "Pillars", "Enyimba"),
            _match("m2", "Kano Pillars", "Rivers United"),
        ],
    )
    assert _coverage(pipeline_database, recorder.season_id)[0] == 4 * 3

    _sync(pipeline_database, TEAMS)

    assert _coverage(pipeline_database, recorder.season_id)[0] == 3 * 2


def test_refresh_counts_the_changed_seasons(pipeline_database, nigeria_npfl):
    _load(pipeline_database, nigeria_npfl, [_match("m1", "Enyimba", "Pillars")])
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        assert refresh_coverage(conn, "npfl") == 1
        # A league without coverage rows: nothing to write, and no error.
        assert refresh_coverage(conn, "gh_pl") == 0


def test_refresh_keeps_a_verified_season(pipeline_database, nigeria_npfl):
    recorder = _load(
        pipeline_database, nigeria_npfl, [_match("m1", "Pillars", "Enyimba")]
    )
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        conn.execute(
            "UPDATE season_coverage SET expected_matches = 99, status = 'verified'"
            " WHERE season_id = %s",
            (recorder.season_id,),
        )
        assert refresh_coverage(conn, "npfl") == 0
    assert _coverage(pipeline_database, recorder.season_id) == (99, "verified")


def test_refresh_keeps_a_failed_season(pipeline_database, nigeria_npfl):
    # A failed run writes a 'failed' coverage row with the id of the run.
    # The run has no matches, so a refresh must not change the row.
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, nigeria_npfl, SEASON, "rsssf", "test")
        recorder.fail(RuntimeError("no page"))
        assert refresh_coverage(conn, "npfl") == 0
    assert _coverage(pipeline_database, recorder.season_id) == (None, "failed")


# Two clubs that used one name in different years (decision 34).
TWO_CLUBS = {
    "npfl": [
        Team(
            "old-spurs",
            "Cape Town Spurs",
            ("Spurs",),
            canonical_to="1998/1999",
        ),
        Team(
            "ajax",
            "Ajax Cape Town",
            (Alias("Cape Town Spurs", from_season="2020/2021"),),
        ),
    ]
}


def _load_season(url: str, league, label: str, matches: list[SourceMatch]) -> None:
    start = int(label[:4])
    season = SeasonRecord(
        season=label,
        start_year=start,
        end_year=start + 1 if "/" in label else start,
        status=SeasonStatus.COMPLETED,
        url="https://example.com/results/",
    )
    with psycopg.connect(url, autocommit=True) as conn:
        recorder = RunRecorder.start(conn, league, season, "rsssf", "test")
        recorder.load([], matches)


def test_a_name_of_two_clubs_gives_a_team_by_season(pipeline_database, nigeria_npfl):
    _sync(pipeline_database, TWO_CLUBS)
    _load_season(
        pipeline_database,
        nigeria_npfl,
        "1996/1997",
        [_match("old", "Cape Town Spurs", "Spurs", season="1996/1997")],
    )
    _load_season(
        pipeline_database,
        nigeria_npfl,
        "2022/2023",
        [_match("new", "Cape Town Spurs", "Spurs", season="2022/2023")],
    )
    assert _ids(pipeline_database) == {
        "old": ("old-spurs", "old-spurs"),
        # 'Spurs' is for all seasons, so it is the old club also in 2022/2023.
        "new": ("ajax", "old-spurs"),
    }


def test_the_seasons_include_both_ends(pipeline_database, nigeria_npfl):
    _sync(pipeline_database, TWO_CLUBS)
    for label in ("1998/1999", "1999/2000", "2019/2020", "2020/2021"):
        _load_season(
            pipeline_database,
            nigeria_npfl,
            label,
            [_match(label, "Cape Town Spurs", "Enyimba", season=label)],
        )
    # No range has the seasons from 1999/2000 to 2019/2020: no team.
    assert _ids(pipeline_database) == {
        "1998/1999": ("old-spurs", None),
        "1999/2000": (None, None),
        "2019/2020": (None, None),
        "2020/2021": ("ajax", None),
    }


def test_a_plain_alias_is_for_all_seasons(pipeline_database, nigeria_npfl):
    _sync(pipeline_database, TEAMS)
    for label in ("1990/1991", "2023/2024"):
        _load_season(
            pipeline_database,
            nigeria_npfl,
            label,
            [_match(label, "Enyimba", "Pillars", season=label)],
        )
    assert _ids(pipeline_database) == {
        "1990/1991": ("enyimba", "kano-pillars"),
        "2023/2024": ("enyimba", "kano-pillars"),
    }


def test_a_change_of_the_seasons_gives_the_matches_again(
    pipeline_database, nigeria_npfl
):
    _sync(pipeline_database, TWO_CLUBS)
    _load_season(
        pipeline_database,
        nigeria_npfl,
        "2022/2023",
        [_match("new", "Cape Town Spurs", "Ajax Cape Town", season="2022/2023")],
    )
    assert _ids(pipeline_database)["new"] == ("ajax", "ajax")
    # The file now has the name for the old club only: the match loses it.
    old_only = {"npfl": [TWO_CLUBS["npfl"][0], Team("ajax", "Ajax Cape Town", ())]}
    _sync(pipeline_database, old_only)
    assert _ids(pipeline_database)["new"] == (None, "ajax")


def test_two_teams_with_one_name_in_the_same_season_write_nothing(pipeline_database):
    overlap = {
        "npfl": [
            Team("old-spurs", "Cape Town Spurs", (), canonical_to="2021/2022"),
            Team(
                "ajax",
                "Ajax Cape Town",
                (Alias("Cape Town Spurs", from_season="2020/2021"),),
            ),
        ]
    }
    with pytest.raises(TeamsError, match="Cape Town Spurs"):
        _sync(pipeline_database, overlap)
    with psycopg.connect(pipeline_database) as conn:
        assert conn.execute("SELECT count(*) FROM teams").fetchone() == (0,)


def test_the_database_refuses_aliases_that_overlap(pipeline_database):
    # The check of the database, if a writer does not use sync_teams.
    _sync(pipeline_database, TWO_CLUBS)
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.ExclusionViolation):
            conn.execute(
                "INSERT INTO team_aliases (league_code, alias, team_id, from_start_year)"
                " VALUES ('npfl', ' CAPE town  spurs', 'ajax', 1990)"
            )
        # The same name with the seasons apart is correct.
        conn.execute(
            "INSERT INTO team_aliases (league_code, alias, team_id, from_start_year,"
            " to_start_year) VALUES ('npfl', 'Cape Town Spurs', 'ajax', 2000, 2010)"
        )
