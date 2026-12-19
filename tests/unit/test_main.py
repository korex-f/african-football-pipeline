"""
test_main.py — Unit tests for the pipeline CLI orchestrator.

Tests focus on pure functions: selection parsing and team name
normalisation. Async orchestration and interactive menus are
covered in integration tests.
"""

import asyncio

import pytest
import yaml

import main
from african_football import __version__
from african_football.models.league_model import LeagueConfig
from african_football.scraping.scraper import DEFAULT_RAW_ROOT, PIPELINE_VERSION
from african_football.sources.rsssf.http import USER_AGENT
from african_football.utils.logger import PipelineLogger
from main import normalise_team_names, parse_selection

# ----------------------------- parse_selection ----------------------------------


class TestParseSelection:
    """Tests for the flexible selection input parser."""

    # Single value
    def test_single_value(self):
        assert parse_selection("1", 5) == [1]
        assert parse_selection("5", 5) == [5]

    # Comma separated values
    def test_comma_separated(self):
        assert parse_selection("1,3,5", 5) == [1, 3, 5]
        assert parse_selection("1, 3, 5", 5) == [1, 3, 5]
        assert parse_selection("5,1,3", 5) == [1, 3, 5]
        assert parse_selection("1,1,3,3", 5) == [1, 3]

    # Ranges
    def test_range(self):
        assert parse_selection("1-5", 5) == [1, 2, 3, 4, 5]
        assert parse_selection("2-4", 10) == [2, 3, 4]
        assert parse_selection("1-3,7,9-11", 12) == [1, 2, 3, 7, 9, 10, 11]
        assert parse_selection("1-5,3-7", 10) == [1, 2, 3, 4, 5, 6, 7]

    # All
    def test_all_keyword(self):
        assert parse_selection("all", 5) == [1, 2, 3, 4, 5]
        assert parse_selection("ALL", 5) == [1, 2, 3, 4, 5]
        assert parse_selection(" all ", 5) == [1, 2, 3, 4, 5]
        assert parse_selection("0", 5) == [1, 2, 3, 4, 5]

    # Edge cases
    def test_single_item_max_index_one(self):
        assert parse_selection("1", 1) == [1]

    def test_all_with_max_index_one(self):
        assert parse_selection("all", 1) == [1]

    # Error cases
    def test_index_below_one_raises(self):
        with pytest.raises(ValueError):
            parse_selection("-1", 5)

    def test_index_above_max_raises(self):
        with pytest.raises(ValueError):
            parse_selection("1-10", 5)

    def test_range_above_max_raises(self):
        with pytest.raises(ValueError):
            parse_selection("6", 5)

    def test_range_start_above_end_raises(self):
        with pytest.raises(ValueError):
            parse_selection("5-1", 5)

    def test_non_numeric_raises(self):
        with pytest.raises(ValueError):
            parse_selection("abc", 5)

    def test_empty_string_returns_empty(self):
        assert parse_selection("", 5) == []


# ------------------------ normalise_team_names --------------------------------------


class TestNormalizeTeamNames:
    """main.py uses the shared team-name step (pipeline/submission.py)."""

    def test_skips_gracefully_when_no_canonical_file(
        self, nigeria_npfl, completed_season, sample_data, tmp_path
    ):
        """Normalisation should return data unchanged when no file exists."""
        result = normalise_team_names(
            sample_data,
            nigeria_npfl,
            completed_season,
            canonical_dir=tmp_path / "nonexistent",
        )

        assert result["stages"][0]["matches"][0]["home_team"] == "Enyimba"
        assert (
            result["stages"][0]["matches"][1]["home_team"] == "Enyimba International FC"
        )

    def test_normalises_when_canonical_file_exists(
        self, nigeria_npfl, completed_season, sample_data, sample_teams, tmp_path
    ):
        """Team names should resolve to canonical forms."""
        canonical_dir = tmp_path / "canonical"
        canonical_dir.mkdir()
        with open(canonical_dir / "nigeria_npfl.yaml", "w") as file:
            yaml.dump({"teams": sample_teams}, file)

        result = normalise_team_names(
            sample_data,
            nigeria_npfl,
            completed_season,
            canonical_dir=canonical_dir,
            review_dir=tmp_path / "review",
        )

        matches = result["stages"][0]["matches"]
        assert matches[0]["home_team"] == "Enyimba FC"
        assert matches[0]["away_team"] == "Kano Pillars FC"
        assert matches[1]["home_team"] == "Enyimba FC"
        assert matches[1]["away_team"] == "Kano Pillars FC"

    def test_handles_empty_stages(self, nigeria_npfl, completed_season, tmp_path):
        """Should handle data with no stages gracefully."""
        data: dict = {"stages": []}
        result = normalise_team_names(
            data, nigeria_npfl, completed_season, canonical_dir=tmp_path / "none"
        )
        assert result["stages"] == []


# ----------------------------- parse_args ----------------------------------------


class TestParseArgs:
    """The --source option of the command line."""

    def test_default_source_is_soccerway(self):
        assert main.parse_args([]).source == "soccerway"

    def test_rsssf_source(self):
        assert main.parse_args(["--source", "rsssf"]).source == "rsssf"

    def test_unknown_source_stops(self):
        with pytest.raises(SystemExit):
            main.parse_args(["--source", "flashscore"])

    def test_headless_flag(self):
        assert main.parse_args([]).headless is False
        assert main.parse_args(["--headless"]).headless is True


# ----------------------------- discover ----------------------------------


def test_discover_soccerway_refuses_a_league_without_slug(tmp_path):
    league = LeagueConfig(
        code="na_pl",
        name="Namibia Premiership",
        country="namibia",
        slug="",
        fetch_halftime=False,
        timezone="Africa/Windhoek",
    )
    logger = PipelineLogger(log_dir=tmp_path / "logs")
    with pytest.raises(ValueError, match="no Soccerway page"):
        asyncio.run(main.discover(league, logger, "soccerway"))


def test_discover_rsssf_passes_default_raw_root(monkeypatch, ghana_pl, tmp_path):
    seen_raw_roots = []

    class _FakeRsssfAdapter:
        def __init__(self, logger, raw_root=None):
            seen_raw_roots.append(raw_root)

        async def discover_seasons(self, league):
            return []

    monkeypatch.setattr(main, "RsssfAdapter", _FakeRsssfAdapter)
    logger = PipelineLogger(log_dir=tmp_path / "logs")
    asyncio.run(main.discover(ghana_pl, logger, "rsssf"))
    assert seen_raw_roots == [DEFAULT_RAW_ROOT]


def test_package_version_is_consistent_across_modules():
    assert PIPELINE_VERSION == __version__
    assert f"african-football-pipeline/{__version__}" in USER_AGENT
