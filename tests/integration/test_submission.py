"""
Integration tests for the submission files (pipeline/submission.py,
decision 42).
"""

from dataclasses import replace
from datetime import date
from typing import Any

import psycopg
import pytest

from african_football.db.loader import RunRecorder
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.submission import submission_seasons, write_submission

pytestmark = pytest.mark.db


def _season(label: str, start: int, end: int) -> SeasonRecord:
    return SeasonRecord(
        season=label,
        start_year=start,
        end_year=end,
        status=SeasonStatus.COMPLETED,
        url="https://example.com/results/",
    )


def _match(source: str, label: str, n: int, home: str, away: str) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source=source,
        source_match_id=f"{source}-{label}-{n}",
        league_code="gh_pl",
        season=label,
        stage="Premier League",
        round_name=f"Round {n}",
        round_number=n,
        timezone="Africa/Accra",
        match_date=date(2017, 3, n),
        home_team_raw=home,
        away_team_raw=away,
        home_goals=n,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )
    return SourceMatch(**fields)


def _load(conn, league, season, source, matches) -> None:
    RunRecorder.start(conn, league, season, source, "test").load([], matches)


def test_write_submission_writes_each_complete_season(
    pipeline_database, ghana_pl, tmp_path
):
    s2016, s2017 = _season("2016", 2016, 2016), _season("2017", 2017, 2017)
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        # 2016: only RSSSF, complete (2 teams, 2 matches).
        _load(
            conn,
            ghana_pl,
            s2016,
            "rsssf",
            [
                _match("rsssf", "2016", 1, "Hearts", "Kotoko"),
                _match("rsssf", "2016", 2, "Kotoko", "Hearts"),
            ],
        )
        # 2017: Soccerway short (1 of 2), RSSSF complete.
        _load(
            conn,
            ghana_pl,
            s2017,
            "soccerway",
            [_match("soccerway", "2017", 1, "Aduana", "Olympics")],
        )
        _load(
            conn,
            ghana_pl,
            s2017,
            "rsssf",
            [
                _match("rsssf", "2017", 1, "Aduana", "Olympics"),
                _match("rsssf", "2017", 2, "Olympics", "Aduana"),
            ],
        )
        # 2018: Soccerway short, no other source: no file.
        _load(
            conn,
            ghana_pl,
            _season("2018", 2018, 2018),
            "soccerway",
            [_match("soccerway", "2018", 1, "Aduana", "Olympics")],
        )

    # The test seasons have 2 teams. The overrides say that 2 matches are a
    # full season, thus the team rule (decision 44) does not hold them back.
    # 2015 is in incomplete_seasons: it is held back with its reason.
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        _load(
            conn,
            ghana_pl,
            _season("2015", 2015, 2015),
            "rsssf",
            [
                _match("rsssf", "2015", 1, "Hearts", "Kotoko"),
                _match("rsssf", "2015", 2, "Kotoko", "Hearts"),
            ],
        )
    league = replace(
        ghana_pl,
        expected_matches={"2016": 2, "2017": 2},
        incomplete_seasons={"2015": "only the known results"},
    )

    result = write_submission(
        pipeline_database, league, tmp_path, canonical_dir=tmp_path / "none"
    )
    files = result.files
    folder = tmp_path / ghana_pl.country / ghana_pl.code
    assert files == [folder / "2016_gh1.txt", folder / "2017_gh1.txt"]
    assert result.held_back == {"2015": "only the known results"}

    text = files[1].read_text(encoding="utf-8")
    assert text.startswith("= Ghana | Premier League 2017\n")
    assert "# Matches    2\n" in text
    assert "Olympics" in text and "2-0" in text

    # A second export writes the same text.
    again = write_submission(
        pipeline_database, league, tmp_path, canonical_dir=tmp_path / "none"
    )
    assert again.files == files
    assert files[1].read_text(encoding="utf-8") == text


def test_submission_seasons_collapses_team_ids_and_ignores_empty_runs(
    pipeline_database, ghana_pl
):
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        for team_id, name in [("hearts", "Hearts of Oak"), ("kotoko", "Asante Kotoko")]:
            conn.execute(
                "INSERT INTO teams (team_id, canonical_name) VALUES (%s, %s)",
                (team_id, name),
            )
        for alias, team_id in [
            ("Hearts", "hearts"),
            ("Hearts of Oak", "hearts"),
            ("Kotoko", "kotoko"),
        ]:
            conn.execute(
                "INSERT INTO team_aliases (league_code, alias, team_id) "
                "VALUES ('gh_pl', %s, %s)",
                (alias, team_id),
            )

        # Two raw names for one club collapse to 2 teams and 2 matches.
        _load(
            conn,
            ghana_pl,
            _season("2016", 2016, 2016),
            "rsssf",
            [
                _match("rsssf", "2016", 1, "Hearts", "Kotoko"),
                _match("rsssf", "2016", 2, "Kotoko", "Hearts of Oak"),
            ],
        )
        # A succeeded run with zero matches is not selected.
        _load(conn, ghana_pl, _season("2017", 2017, 2017), "rsssf", [])

        league = replace(ghana_pl, expected_matches={"2016": 2})
        seasons, held = submission_seasons(conn, league)

    assert len(seasons) == 1
    assert (seasons[0].label, seasons[0].teams, seasons[0].found) == ("2016", 2, 2)
    assert held == {}


def test_write_submission_reuses_provided_connection(
    pipeline_database, ghana_pl, tmp_path, monkeypatch
):
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        _load(
            conn,
            ghana_pl,
            _season("2016", 2016, 2016),
            "rsssf",
            [
                _match("rsssf", "2016", 1, "Hearts", "Kotoko"),
                _match("rsssf", "2016", 2, "Kotoko", "Hearts"),
            ],
        )

    league = replace(ghana_pl, expected_matches={"2016": 2})
    with psycopg.connect(pipeline_database) as shared_conn:

        def _forbid_connect(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("write_submission should reuse the given connection")

        monkeypatch.setattr(psycopg, "connect", _forbid_connect)
        result = write_submission(
            pipeline_database,
            league,
            tmp_path,
            canonical_dir=tmp_path / "none",
            conn=shared_conn,
        )
        assert not shared_conn.closed

    assert result.files == [tmp_path / "ghana" / "gh_pl" / "2016_gh1.txt"]


def test_write_submission_prunes_stale_season_files(
    pipeline_database, ghana_pl, tmp_path
):
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        _load(
            conn,
            ghana_pl,
            _season("2016", 2016, 2016),
            "rsssf",
            [
                _match("rsssf", "2016", 1, "Hearts", "Kotoko"),
                _match("rsssf", "2016", 2, "Kotoko", "Hearts"),
            ],
        )
        _load(
            conn,
            ghana_pl,
            _season("2017", 2017, 2017),
            "rsssf",
            [
                _match("rsssf", "2017", 1, "Hearts", "Kotoko"),
                _match("rsssf", "2017", 2, "Kotoko", "Hearts"),
            ],
        )

    league = replace(ghana_pl, expected_matches={"2016": 2, "2017": 2})
    write_submission(
        pipeline_database, league, tmp_path, canonical_dir=tmp_path / "none"
    )
    league_dir = tmp_path / "ghana" / "gh_pl"
    assert sorted(p.name for p in league_dir.glob("*.txt")) == [
        "2016_gh1.txt",
        "2017_gh1.txt",
    ]
    note_file = league_dir / "README.md"
    note_file.write_text("keep", encoding="utf-8")

    # Mark 2017 as incomplete: its stale .txt file must be removed, while
    # 2016 and non-.txt files remain.
    updated = replace(league, incomplete_seasons={"2017": "missing rounds"})
    result = write_submission(
        pipeline_database, updated, tmp_path, canonical_dir=tmp_path / "none"
    )

    assert [p.name for p in result.files] == ["2016_gh1.txt"]
    assert sorted(p.name for p in league_dir.glob("*.txt")) == ["2016_gh1.txt"]
    assert note_file.exists()


def test_write_submission_backfills_missing_date_from_matching_pair(
    pipeline_database, ghana_pl, tmp_path
):
    s2010 = _season("2010/2011", 2010, 2011)
    rsssf_missing = SourceMatch(
        source="rsssf",
        source_match_id="rsssf-2010-1",
        source_url="https://www.rsssf.org/tablesg/gha2011.html",
        league_code="gh_pl",
        season="2010/2011",
        stage="Premier League",
        round_name="Round 8",
        round_number=8,
        timezone="Africa/Accra",
        match_date=None,
        home_team_raw="Hearts",
        away_team_raw="Kotoko",
        home_goals=2,
        away_goals=2,
        status=MatchStatus.PLAYED,
    )
    rsssf_other = _match("rsssf", "2010/2011", 2, "Kotoko", "Hearts").model_copy(
        update={"match_date": date(2011, 3, 20)}
    )
    soccerway_dated = SourceMatch(
        source="soccerway",
        source_match_id="sw-2010-1",
        source_url="https://ng.soccerway.com/match/hearts-kotoko/",
        league_code="gh_pl",
        season="2010/2011",
        stage="Premier League",
        round_name="Round 8",
        round_number=8,
        timezone="Africa/Accra",
        match_date=date(2010, 11, 30),
        home_team_raw="Hearts",
        away_team_raw="Kotoko",
        home_goals=2,
        away_goals=2,
        status=MatchStatus.PLAYED,
    )
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        _load(conn, ghana_pl, s2010, "rsssf", [rsssf_missing, rsssf_other])
        _load(conn, ghana_pl, s2010, "soccerway", [soccerway_dated])
        rsssf_pk = conn.execute(
            "SELECT source_match_pk FROM source_matches WHERE source_match_id = %s",
            ("rsssf-2010-1",),
        ).fetchone()
        sw_pk = conn.execute(
            "SELECT source_match_pk FROM source_matches WHERE source_match_id = %s",
            ("sw-2010-1",),
        ).fetchone()
        assert rsssf_pk is not None and sw_pk is not None
        conn.execute(
            "INSERT INTO match_pairs "
            "(source_match_pk_a, source_match_pk_b, days_apart, same_status, same_score) "
            "VALUES (%s, %s, NULL, TRUE, TRUE)",
            (rsssf_pk[0], sw_pk[0]),
        )

    league = replace(ghana_pl, expected_matches={"2010/2011": 2})
    result = write_submission(
        pipeline_database, league, tmp_path, canonical_dir=tmp_path / "none"
    )
    text = result.files[0].read_text(encoding="utf-8")
    assert "# Matches    2\n" in text
    assert "# No date" not in text
    assert "Tue Nov 30 2010" in text
    assert "# Source     https://ng.soccerway.com/match/hearts-kotoko/" in text


def test_write_submission_skips_date_backfill_when_score_differs(
    pipeline_database, ghana_pl, tmp_path
):
    s2010 = _season("2010/2011", 2010, 2011)
    rsssf_missing = SourceMatch(
        source="rsssf",
        source_match_id="rsssf-2010-1",
        league_code="gh_pl",
        season="2010/2011",
        stage="Premier League",
        round_name="Round 8",
        round_number=8,
        timezone="Africa/Accra",
        match_date=None,
        home_team_raw="Hearts",
        away_team_raw="Kotoko",
        home_goals=2,
        away_goals=2,
        status=MatchStatus.PLAYED,
    )
    rsssf_other = _match("rsssf", "2010/2011", 2, "Kotoko", "Hearts").model_copy(
        update={"match_date": date(2011, 3, 20)}
    )
    soccerway_mismatch = SourceMatch(
        source="soccerway",
        source_match_id="sw-2010-1",
        source_url="https://ng.soccerway.com/match/hearts-kotoko/",
        league_code="gh_pl",
        season="2010/2011",
        stage="Premier League",
        round_name="Round 8",
        round_number=8,
        timezone="Africa/Accra",
        match_date=date(2010, 11, 30),
        home_team_raw="Hearts",
        away_team_raw="Kotoko",
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
    )
    with psycopg.connect(pipeline_database, autocommit=True) as conn:
        _load(conn, ghana_pl, s2010, "rsssf", [rsssf_missing, rsssf_other])
        _load(conn, ghana_pl, s2010, "soccerway", [soccerway_mismatch])
        rsssf_pk = conn.execute(
            "SELECT source_match_pk FROM source_matches WHERE source_match_id = %s",
            ("rsssf-2010-1",),
        ).fetchone()
        sw_pk = conn.execute(
            "SELECT source_match_pk FROM source_matches WHERE source_match_id = %s",
            ("sw-2010-1",),
        ).fetchone()
        assert rsssf_pk is not None and sw_pk is not None
        conn.execute(
            "INSERT INTO match_pairs "
            "(source_match_pk_a, source_match_pk_b, days_apart, same_status, same_score) "
            "VALUES (%s, %s, NULL, TRUE, FALSE)",
            (rsssf_pk[0], sw_pk[0]),
        )

    league = replace(ghana_pl, expected_matches={"2010/2011": 2})
    result = write_submission(
        pipeline_database, league, tmp_path, canonical_dir=tmp_path / "none"
    )
    text = result.files[0].read_text(encoding="utf-8")
    assert "# Matches    1\n" in text
    assert "# No date    Hearts v Kotoko  2-2" in text
    assert "soccerway.com" not in text
