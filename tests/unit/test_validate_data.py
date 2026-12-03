"""
Tests for FootballScraper.validate_data().

validate_data() reports each match that has a required field without a
value. A score of 0 is a value. A match that has no final score (POSTPONED,
CANCELLED, ABANDONED) is not reported for its scores. A match with an
UNKNOWN result is reported: the source does not give its score.

The matches are SourceMatch records. The model does not permit some
matches (for example a PLAYED match without a score, or a team without a
name), thus there are no tests for them here.

The tests do not use the network, the browser or the database.
"""

from datetime import date
from typing import Any

from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.scraping.scraper import FootballScraper
from african_football.utils.logger import PipelineLogger

# A season for the scraper. validate_data() does not use its URL.
SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url="https://www.rsssf.org/tablesn/nig2024.html",
)

# The fields of a match that are the same in each test.
CONTEXT: dict[str, Any] = dict(
    league_code="npfl", season="2023/2024", timezone="Africa/Lagos"
)


def _scraper(league, tmp_path, source: str) -> FootballScraper:
    """Make a FootballScraper for one test.

    Each test gets a new scraper, because validate_data() writes its
    reports into the scraper. The database URL is not used:
    validate_data() does not connect to the database.
    """
    return FootballScraper(
        league,
        SEASON,
        PipelineLogger(log_dir=str(tmp_path / "logs")),
        raw_root=tmp_path,
        database_url="postgresql://unused",
        source=source,
    )


def _match(**changes: Any) -> SourceMatch:
    """Give a PLAYED match with a value in each field that is checked.

    The match is 0-0. Each named value in changes replaces a field, for
    example _match(status=MatchStatus.UNKNOWN, home_goals=None,
    away_goals=None). The names are the field names of SourceMatch: an
    unknown name stops the test with a ValidationError.
    """
    fields: dict[str, Any] = dict(
        source="soccerway",
        source_match_id="h4zYGtCC",
        source_url="https://ng.soccerway.com/match/a/b/?mid=h4zYGtCC",
        stage="NPFL 2023/24",
        round_name="Round 10",
        round_number=10,
        match_date=date(2024, 1, 7),
        home_team_raw="Enyimba",
        away_team_raw="Rivers United",
        home_goals=0,
        away_goals=0,
        status=MatchStatus.PLAYED,
        **CONTEXT,
    )
    fields.update(changes)
    return SourceMatch(**fields)


def test_new_scraper_has_no_missing_data(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    assert scraper.stats["missing_data"] == []


def test_real_zero_zero_match_is_not_reported(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    match = _match()
    scraper.validate_data([match])
    assert scraper.stats["missing_data"] == []


def test_unknown_result_is_reported(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    match = _match(status=MatchStatus.UNKNOWN, home_goals=None, away_goals=None)
    scraper.validate_data([match])
    assert scraper.stats["missing_data"][0]["issues"] == ["home_goals", "away_goals"]


def test_missing_date_is_reported(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    match = _match(match_date=None)
    scraper.validate_data([match])
    assert scraper.stats["missing_data"][0]["issues"] == ["match_date"]


def test_postponed_match_without_a_score_is_not_reported(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    match = _match(status=MatchStatus.POSTPONED, home_goals=None, away_goals=None)
    scraper.validate_data([match])
    assert scraper.stats["missing_data"] == []


def test_cancelled_match_without_a_score_is_not_reported(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    match = _match(status=MatchStatus.CANCELLED, home_goals=None, away_goals=None)
    scraper.validate_data([match])
    assert scraper.stats["missing_data"] == []


def test_abandoned_match_without_a_score_is_not_reported(nigeria_npfl, tmp_path):
    scraper = _scraper(nigeria_npfl, tmp_path, "soccerway")
    match = _match(status=MatchStatus.ABANDONED, home_goals=None, away_goals=None)
    scraper.validate_data([match])
    assert scraper.stats["missing_data"] == []
