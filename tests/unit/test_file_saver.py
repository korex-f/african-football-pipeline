"""
test_file_saver.py — Unit tests for file persistence utilities.

Tests focus on pure helper functions: path building, season string
formatting, checksum generation, and score formatting.
save_json and most save_txt checks are in the integration tests; the match
lines of save_txt are tested here.
"""

import json

import pytest

from african_football.models.league_model import LeagueConfig
from african_football.utils.file_saver import (
    _build_json_path,
    _build_txt_path,
    _compute_checksum,
    _format_round_header,
    _format_score,
    build_season_str,
    save_json,
    save_txt,
)

# ------------------------------- Season String --------------------------------------


class TestBuildSeasonString:
    """Test for the season string formatter."""

    def test_returns_short_end_year(self):
        assert build_season_str(2024, 2025) == "2024-25"
        assert build_season_str(2019, 2020) == "2019-20"
        assert build_season_str(2012, 2013) == "2012-13"

    def test_calendar_year_season_has_the_year_only(self):
        assert build_season_str(2019, 2019) == "2019"


class TestCalendarYearFileNames:
    """A calendar-year season gets its year as the file name."""

    def test_json_path(self, nigeria_npfl, tmp_path):
        assert _build_json_path(nigeria_npfl, 2019, 2019, tmp_path).name == "2019.json"

    def test_txt_path(self, nigeria_npfl, tmp_path):
        path = _build_txt_path(nigeria_npfl, 2019, 2019, tmp_path)
        assert path.name == "2019_ng1.txt"


# ------------------------------- Path Builders ---------------------------------------


class TestBuildJsonPath:
    """Tests for the JSON output path builder."""

    def test_includes_neccessary_things_in_path(self, nigeria_npfl, tmp_path):
        path = _build_json_path(nigeria_npfl, 2024, 2025, tmp_path)
        assert "nigeria" in str(path)
        assert "npfl" in str(path)
        assert "2024-25" in path.name
        assert path.suffix == ".json"


class TestBuilTxtPath:
    """Tests for the TXT export path builder."""

    def test_txt_filename_includes_submission_code(self, tmp_path):
        league = LeagueConfig(
            code="npfl",
            name="Ghana Premier League",
            country="ghana",
            slug="premier-league",
            fetch_halftime=True,
            timezone="Africa/Accra",
            submission_code="gh1",
        )
        path = _build_txt_path(league, 2009, 2010, tmp_path)
        assert "2009-10" in path.name
        assert "gh1" in path.name
        assert path.suffix == ".txt"


# ------------------------------- Checksum ---------------------------------------


class TestComputeChecksum:
    """Tests for the SHA256 checksum utility."""

    def test_returns_string(self):
        result = _compute_checksum({"key": "value"})
        assert isinstance(result, str)

    def test_returns_64_char_hex(self):
        result = _compute_checksum({"key": "value"})
        assert len(result) == 64

    def test_same_data_returns_same_checksum(self):
        data = {"season": "2024-25", "matches": 10}
        assert _compute_checksum(data) == _compute_checksum(data)

    def test_different_data_returns_different_checksum(self):
        assert _compute_checksum({"a": 1}) != _compute_checksum({"a": 2})

    def test_key_order_does_not_affect_checksum(self):
        data1 = {"a": 1, "b": 2}
        data2 = {"b": 2, "a": 1}
        assert _compute_checksum(data1) == _compute_checksum(data2)

    def test_volatile_fields_do_not_affect_checksum(self):
        data1 = {
            "season": "2024-25",
            "scraped_at": "2026-01-01T00:00:00",
            "checksum": "old",
        }
        data2 = {"season": "2024-25", "scraped_at": "2026-12-31T23:59:59"}
        assert _compute_checksum(data1) == _compute_checksum(data2)


# ------------------------------- Score Formatting ---------------------------------------


class TestFormatScore:
    """Tests for the match score formatter."""

    def test_regular_score(self):
        match = {
            "home_score": "2",
            "away_score": "1",
            "penalty_shootout": False,
            "half_time_score": None,
        }
        assert _format_score(match) == "2-1"

    def test_legacy_halftime_with_spaces_has_no_spaces(self):
        match = {
            "home_score": "2",
            "away_score": "1",
            "penalty_shootout": False,
            "half_time_score": "1 - 0",
        }
        assert _format_score(match) == "2-1 (1-0)"

    def test_score_with_halftime(self):
        match = {
            "home_score": "2",
            "away_score": "1",
            "penalty_shootout": False,
            "half_time_score": "1-0",
        }
        assert _format_score(match) == "2-1 (1-0)"

    def test_score_with_penalty_shootout_and_halftime(self):
        match = {
            "home_score": "4",
            "away_score": "3",
            "penalty_shootout": True,
            "full_time_score": "2-2",
            "half_time_score": "1-1",
        }
        assert _format_score(match) == "4-3 pen (2-2 aet; 1-1)"

    def test_score_with_penalty_shootout_no_halftime(self):
        match = {
            "home_score": "4",
            "away_score": "3",
            "penalty_shootout": True,
            "full_time_score": "2-2",
            "half_time_score": None,
        }
        assert _format_score(match) == "4-3 pen (2-2)"

    def test_missing_scores_returns_vs(self):
        match = {
            "home_score": None,
            "away_score": None,
            "penalty_shoutout": False,
            "half_time_score": None,
        }
        assert _format_score(match) == "vs"

    def test_zero_zero_scoreline_renders_correctly(self):
        match = {
            "home_score": "0",
            "away_score": "0",
            "penalty_shootout": False,
            "half_time_score": None,
        }
        assert _format_score(match) == "0-0"

    def test_integer_zero_score(self):
        match = {
            "home_score": 0,
            "away_score": 0,
            "penalty_shootout": False,
            "half_time_score": None,
        }
        assert _format_score(match) == "0-0"

    def test_awarded_match(self):
        match = {
            "home_score": "3",
            "away_score": "0",
            "awarded": True,
            "awarded_reason": "walkover",
            "penalty_shootout": False,
            "half_time_score": None,
            "full_time_score": None,
        }
        assert _format_score(match) == "3-0 (awarded)"


# ------------------------------- Round Header Formatting ---------------------------------------


class TestFormatRoundHeader:
    """Tests for the round header formatter."""

    def test_regular_round_becomes_matchday(self):
        assert _format_round_header("Round 1") == "Matchday 1"

    def test_round_case_insensitivity(self):
        assert _format_round_header("round 5") == "Matchday 5"

    def test_playoff_round_unchanged(self):
        assert _format_round_header("Final") == "Final"

    def test_semi_final_unchanged(self):
        assert _format_round_header("Semi-Final") == "Semi-Final"


# ------------------------------- Source folders --------------------------------------


class TestSourceFolder:
    """The files of a source other than Soccerway are in a subfolder."""

    def test_soccerway_paths_do_not_change(self, nigeria_npfl, tmp_path):
        assert _build_json_path(nigeria_npfl, 2023, 2024, tmp_path) == (
            tmp_path / "nigeria" / "npfl" / "2023-24.json"
        )
        assert _build_txt_path(nigeria_npfl, 2023, 2024, tmp_path, "soccerway") == (
            tmp_path / "nigeria" / "npfl" / "2023-24_ng1.txt"
        )

    def test_rsssf_paths_have_a_source_folder(self, nigeria_npfl, tmp_path):
        assert _build_json_path(nigeria_npfl, 2023, 2024, tmp_path, "rsssf") == (
            tmp_path / "nigeria" / "npfl" / "rsssf" / "2023-24.json"
        )
        assert _build_txt_path(nigeria_npfl, 2023, 2024, tmp_path, "rsssf") == (
            tmp_path / "nigeria" / "npfl" / "rsssf" / "2023-24_ng1.txt"
        )


# ------------------------------- TXT match lines -------------------------------------


def _txt_data(date: str, left_out: list | None = None) -> dict:
    match = {
        "round": "Round 1",
        "round_number": 1,
        "date": date,
        "home_team": "Hearts",
        "away_team": "Kotoko",
        "home_score": "2",
        "away_score": "1",
        "half_time_score": None,
        "awarded": False,
        "penalty_shootout": False,
        "full_time_score": None,
    }
    data = {
        "season": "2017",
        "stages": [
            {"stage_name": "", "total_matches": 1, "matches": [match]},
        ],
    }
    if left_out is not None:
        data["left_out"] = left_out
    return data


class TestTxtMatchLines:
    """The match lines show only the data that the source gives."""

    def test_a_match_without_a_kick_off_time_has_no_time(self, ghana_pl, tmp_path):
        path = save_txt(_txt_data("05.03.2017"), ghana_pl, 2017, 2017, tmp_path)
        text = path.read_text(encoding="utf-8")
        assert "15.00" not in text
        assert "\n    Hearts" in text

    def test_a_match_with_a_kick_off_time_has_the_time(self, ghana_pl, tmp_path):
        path = save_txt(_txt_data("05.03.2017 16:00"), ghana_pl, 2017, 2017, tmp_path)
        assert "\n    16:00  Hearts" in path.read_text(encoding="utf-8")

    def test_a_left_out_match_is_a_comment_in_the_header(self, ghana_pl, tmp_path):
        left_out = [
            {
                "date": "06.10.2017",
                "home_team": "Wikki",
                "away_team": "Nasarawa",
                "left_out_reason": "cancelled",
            }
        ]
        data = _txt_data("05.03.2017", left_out)
        path = save_txt(data, ghana_pl, 2017, 2017, tmp_path)
        text = path.read_text(encoding="utf-8")
        assert "# Matches    1\n" in text
        assert "# Left out   Wikki v Nasarawa  06.10.2017 (cancelled)\n" in text
        assert "Wikki" not in text.split("\n\n", 1)[1]

    def test_dates_sort_chronologically_and_unknown_last(self, ghana_pl, tmp_path):
        def _m(date_str: str | None, home: str) -> dict:
            return {
                "round": "Round 1",
                "round_number": 1,
                "date": date_str,
                "home_team": home,
                "away_team": "Kotoko",
                "home_score": "1",
                "away_score": "0",
                "half_time_score": None,
                "awarded": False,
                "penalty_shootout": False,
                "full_time_score": None,
            }

        data = {
            "season": "2017",
            "stages": [
                {
                    "stage_name": "",
                    "total_matches": 3,
                    "matches": [
                        _m(None, "NoDate FC"),
                        _m("05.03.2017", "March FC"),
                        _m("12.02.2017", "Feb FC"),
                    ],
                }
            ],
        }
        path = save_txt(data, ghana_pl, 2017, 2017, tmp_path)
        text = path.read_text(encoding="utf-8")
        assert text.index("12.02.2017") < text.index("05.03.2017")
        assert text.index("05.03.2017") < text.index("Unknown")

    def test_save_txt_propagates_os_error(self, ghana_pl, tmp_path):
        target = _build_txt_path(ghana_pl, 2017, 2017, tmp_path)
        target.mkdir(parents=True)
        with pytest.raises(OSError):
            save_txt(_txt_data("05.03.2017"), ghana_pl, 2017, 2017, tmp_path)


class TestSaveJsonHardening:
    """Tests for save_json sorting, immutability, and error propagation."""

    def test_handles_none_date_and_round_without_mutating_input(
        self, ghana_pl, tmp_path
    ):
        original = {
            "season": "2017",
            "scraped_at": "2026-01-01T00:00:00",
            "stages": [
                {
                    "stage_name": "",
                    "matches": [
                        {"round_number": None, "date": None, "home_team": "A"},
                        {"round_number": 1, "date": "05.03.2017", "home_team": "B"},
                    ],
                }
            ],
        }
        path = save_json(original, ghana_pl, 2017, 2017, base_dir=tmp_path)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert [m["home_team"] for m in saved["stages"][0]["matches"]] == ["B", "A"]
        # Caller's list was not mutated.
        assert [m["home_team"] for m in original["stages"][0]["matches"]] == ["A", "B"]

    def test_save_json_propagates_os_error(self, ghana_pl, tmp_path):
        target = _build_json_path(ghana_pl, 2017, 2017, tmp_path)
        target.mkdir(parents=True)
        with pytest.raises(OSError):
            save_json({"stages": []}, ghana_pl, 2017, 2017, base_dir=tmp_path)
