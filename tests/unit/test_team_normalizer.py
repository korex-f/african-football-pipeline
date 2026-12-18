"""
test_team_normalizer.py — Unit tests for the team name normalizer.

Uses pytest's tmp_path fixture to create isolated canonical team YAML
files and review log paths without touching real config files.
"""

import pytest
import yaml

from african_football.utils.team_normalizer import (
    REVIEW_THRESHOLD,
    TeamNormalizer,
)
from tests.helpers import write_canonical_yaml

# ---------------------------- Helper -------------------------------------------


def make_normalizer(tmp_path, teams: list, season: int | None = None) -> TeamNormalizer:
    """Create a TeamNormalizer with given teams and a temp review log."""
    canonical_path = write_canonical_yaml(tmp_path, teams)
    review_log = tmp_path / "review.txt"
    return TeamNormalizer(canonical_path, review_log, season=season)


# ------------------------------ Initialisation -----------------------------------


class TestTeamNormalizerInit:
    """Tests for TeamNormalizer initialisation."""

    def test_raises_file_not_found_for_missing_yaml(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            TeamNormalizer(tmp_path / "zilch.yaml", tmp_path / "review.yaml")

    def test_raises_value_error_for_invalid_yaml_structure(self, tmp_path):
        bad_yaml = tmp_path / "teams.yaml"
        bad_yaml.write_text("not_teams: []")
        with pytest.raises(ValueError):
            TeamNormalizer(bad_yaml, tmp_path / "review.txt")

    def test_raises_value_error_for_missing_canonical_fields(self, tmp_path):
        bad_yaml = tmp_path / "teams.yaml"
        with open(bad_yaml, "w") as file:
            yaml.dump({"teams": [{"slug": "enyimba", "aliases": []}]}, file)
        with pytest.raises(ValueError):
            TeamNormalizer(bad_yaml, tmp_path / "review.txt")

    def test_creates_review_log_directory(self, tmp_path, sample_teams):
        canonical_path = write_canonical_yaml(tmp_path, sample_teams)
        review_log = tmp_path / "nested" / "dir" / "review.txt"
        TeamNormalizer(canonical_path, review_log)
        assert review_log.parent.exists()


# --------------------------- Exact Matching -------------------------------------


class TestExactMatching:
    """Tests for exact alias matching."""

    def test_resolves_canonical_name_exactly(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        assert normalizer.resolve("Enyimba FC") == "Enyimba FC"

    def test_resolves_known_alias(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        assert normalizer.resolve("Enyimba International FC") == "Enyimba FC"

    def test_resolves_short_alias(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        assert normalizer.resolve("Enppi") == "ENPPI SC"

    def test_resolves_case_insensitive(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        assert normalizer.resolve("orlando pirates") == "Orlando Pirates FC"
        assert normalizer.resolve("Enyimba Fc") == "Enyimba FC"

    def test_resolves_extra_whitespace_like_database(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        assert normalizer.resolve("  Enyimba   FC  ") == "Enyimba FC"
        assert normalizer.resolve("Orlando\tPirates\nFC") == "Orlando Pirates FC"


# ------------------------ Unmatched Names & Suggestions --------------------------


class TestUnmatchedAndSuggestions:
    """Unmatched names stay unchanged; close names appear only as log suggestions."""

    def test_does_not_auto_apply_close_spelling_variation(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        result = normalizer.resolve("Enyimba F.C.")
        assert result == "Enyimba F.C."
        log_content = normalizer.review_log_path.read_text(encoding="utf-8")
        assert "[NO MATCH] 'Enyimba F.C.' -> Enyimba FC" in log_content

    def test_suggests_case_insensitively_in_review_log(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        result = normalizer.resolve("ENYIMBA F.C.")
        assert result == "ENYIMBA F.C."
        log_content = normalizer.review_log_path.read_text(encoding="utf-8")
        assert "[NO MATCH] 'ENYIMBA F.C.' -> Enyimba FC" in log_content

    def test_returns_original_for_completely_unknown_teams(
        self, tmp_path, sample_teams
    ):
        normalizer = make_normalizer(tmp_path, sample_teams)
        result = normalizer.resolve("Blank FC")
        assert result == "Blank FC"


# -------------------------------- Review Log -------------------------------------


class TestReviewLog:
    """Tests for the unmatched team review log."""

    def test_logs_unmatched_team(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        normalizer.resolve("Blank FC")
        log_content = normalizer.review_log_path.read_text(encoding="utf-8")
        assert "Blank FC" in log_content
        assert "no suggestion" in log_content

    def test_log_contains_reason(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        normalizer.resolve("Blank FC")
        log_content = normalizer.review_log_path.read_text(encoding="utf-8")
        assert "NO MATCH" in log_content

    def test_exact_match_does_not_write_to_log(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        normalizer.resolve("Orlando Pirates FC")
        assert not normalizer.review_log_path.exists()

    def test_multiple_unmatched_teams_accumulate_in_logs(self, tmp_path, sample_teams):
        normalizer = make_normalizer(tmp_path, sample_teams)
        normalizer.resolve("Zilch Team A")
        normalizer.resolve("Zilch Team B")
        log_content = normalizer.review_log_path.read_text(encoding="utf-8")
        assert "Zilch Team A" in log_content
        assert "Zilch Team B" in log_content

    def test_same_unmatched_team_is_logged_once_per_instance(
        self, tmp_path, sample_teams
    ):
        normalizer = make_normalizer(tmp_path, sample_teams)
        normalizer.resolve("Blank FC")
        normalizer.resolve("Blank FC")
        normalizer.resolve("  blank   fc  ")
        lines = normalizer.review_log_path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1


# ------------------------- Threshold Constants -----------------------------------


class TestThresholds:
    """Tests that the suggestion threshold constant is within expected bounds."""

    def test_review_threshold_is_valid_fraction(self):
        assert 0.0 < REVIEW_THRESHOLD < 1.0


class TestTeamFileForms:
    """The forms of the database team files (decision 34)."""

    FILE = """
teams:
  - slug: asc-bouake
    canonical: ASC Bouaké
    aliases:
      - {name: Bouaké, to: 1988}
      - AS Bouake
  - slug: bouake-fc
    canonical: Bouaké FC
    aliases:
      - {name: Bouaké, from: 1989}
  - slug: agama
    canonical: Agama
    aliases:
  - slug: old-stars
    canonical: Old Stars FC
    canonical_to: 1995
    aliases:
      - {name: Old Stars, to: 1995}
"""

    def _normalizer(self, tmp_path, season):
        path = tmp_path / "teams.yaml"
        path.write_text(self.FILE, encoding="utf-8")
        return TeamNormalizer(path, tmp_path / "review.txt", season)

    def test_a_team_with_an_empty_alias_list(self, tmp_path):
        assert self._normalizer(tmp_path, 2000).resolve("Agama") == "Agama"

    def test_a_dated_alias_gives_the_club_of_the_season(self, tmp_path):
        assert self._normalizer(tmp_path, 1985).resolve("Bouaké") == "ASC Bouaké"
        assert self._normalizer(tmp_path, 1995).resolve("Bouaké") == "Bouaké FC"
        assert self._normalizer(tmp_path, 1995).resolve("AS Bouake") == "ASC Bouaké"

    def test_inactive_team_is_excluded_from_suggestions(self, tmp_path):
        normalizer = self._normalizer(tmp_path, 2020)
        assert normalizer.resolve("Old Stars F.C.") == "Old Stars F.C."
        log_content = normalizer.review_log_path.read_text(encoding="utf-8")
        assert "Old Stars FC" not in log_content
        assert "no suggestion" in log_content
