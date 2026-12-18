"""
team_normalizer.py — Team name normalisation for the African football pipeline.

Resolves raw scraped team names to their canonical forms with exact alias
matching only (matching PostgreSQL, decision 31). Unmatched names stay
unchanged and go to a review log with an optional similar-name suggestion
for manual curation.

Typical usage:
    from african_football.utils.team_normalizer import TeamNormalizer

    normalizer = TeamNormalizer(
        canonical_path="config/canonical_teams/nigeria_npfl.yaml",
        review_log_path="data/logs/unmatched/nigeria_npfl_2024-25.txt",
    )
    canonical_name = normalizer.resolve("Enyimba International FC")
"""

from difflib import SequenceMatcher, get_close_matches
from pathlib import Path

from african_football.db.teams import TeamsError, alias_rows, name_key, parse_team_file

# Minimum similarity to include a suggested canonical name in the review log.
# Suggestions are never applied automatically.
REVIEW_THRESHOLD = 0.70


class TeamNormalizer:
    """
    Resolve raw scraped team names to canonical forms with exact aliases only.

    Uses the same key rule as PostgreSQL (lowercase, trimmed, single spaces).
    If a name matches no known alias or canonical name, keep the original name
    and write it once to the review log with the closest canonical suggestion
    above REVIEW_THRESHOLD (if any).

    Attributes:
        canonical_path:  Path to the canonical teams YAML file.
        review_log_path: Path to the review log file for unmatched names.
        season:          Optional start year of the season for dated aliases.
    """

    def __init__(
        self,
        canonical_path: str | Path,
        review_log_path: str | Path,
        season: int | None = None,
    ) -> None:
        """
        Initialise the normalizer and build internal lookup structures.

        Args:
            canonical_path:  Path to the canonical teams YAML file.
            review_log_path: Path to write unmatched team names for review.
            season:          Start year of the season of the names, for
                             example 2020 for 2020/2021. A name for other
                             seasons only is not used. None uses all names.

        Raises:
            FileNotFoundError: If the canonical teams YAML does not exist.
            ValueError: If the YAML structure is invalid.
        """
        self.canonical_path = Path(canonical_path)
        self.review_log_path = Path(review_log_path)
        self.season = season

        # Maps normalised alias key -> canonical name.
        self._alias_map: dict[str, str] = {}

        # Maps normalised canonical key -> canonical name for review suggestions.
        self._canonical_keys: dict[str, str] = {}

        # Tracks unmatched keys already written by this instance.
        self._logged_names: set[str] = set()

        self._load(self.canonical_path)
        self._ensure_review_log_dir()

    def resolve(self, raw_name: str) -> str:
        """
        Resolve a raw scraped team name to its canonical form by exact alias.

        Returns the original name unchanged if no exact alias matches, and
        writes the unmatched name once to the review log with a suggestion.

        Args:
            raw_name: The raw team name as scraped from the source.

        Returns:
            The canonical team name if matched exactly, or the original raw
            name if no exact alias exists.
        """
        exact = self._exact_match(raw_name)
        if exact is not None:
            return exact

        raw_key = name_key(raw_name)
        if raw_key not in self._logged_names:
            self._logged_names.add(raw_key)
            suggested, confidence = self._suggest_match(raw_name)
            self._log_flagged(raw_name, suggested, confidence, reason="no match")

        return raw_name

    def _load(self, path: Path) -> None:
        """
        Load the canonical teams YAML and build alias lookup structures.

        Reads the file with db/teams.py so the export and the database accept
        the same files (decision 34). When a season is set, omits names outside
        that season and omits inactive teams from review suggestions.

        Args:
            path: Path to the canonical teams YAML file.

        Raises:
            FileNotFoundError: If the YAML file does not exist.
            ValueError: If the YAML structure is invalid.
        """
        if not path.exists():
            raise FileNotFoundError(
                f"Canonical teams file not found: {path}. "
                "Create a YAML file with 'teams' list containing "
                "'canonical', 'slug', and optional 'aliases' fields."
            )
        try:
            teams = parse_team_file(path)
        except TeamsError as error:
            raise ValueError(str(error)) from None

        for team in teams:
            active = False
            for name, (first, last) in alias_rows(team):
                if self.season is not None and (
                    (first is not None and self.season < first)
                    or (last is not None and self.season > last)
                ):
                    continue
                active = True
                self._alias_map[name_key(name)] = team.canonical_name
            if active:
                self._canonical_keys[name_key(team.canonical_name)] = (
                    team.canonical_name
                )

    def _exact_match(self, raw_name: str) -> str | None:
        """
        Look up an exact match against known aliases and canonical names.

        Uses name_key() so case and extra whitespace match the database rule.

        Args:
            raw_name: The raw team name to look up.

        Returns:
            The canonical name if found, or None if no exact match exists.
        """
        return self._alias_map.get(name_key(raw_name))

    def _suggest_match(self, raw_name: str) -> tuple[str | None, float]:
        """
        Find the closest canonical name for the review log.

        Compares normalised keys so differences in letter case or extra spaces
        do not hide a close suggestion. Never applied automatically.

        Args:
            raw_name: The raw team name to compare.

        Returns:
            A tuple of (best_match, confidence) where best_match is the
            closest canonical name or None, and confidence is a float
            between 0 and 1. Returns (None, 0.0) if no suggestion reaches
            REVIEW_THRESHOLD.
        """
        raw_key = name_key(raw_name)
        matches = get_close_matches(
            raw_key,
            list(self._canonical_keys),
            n=1,
            cutoff=REVIEW_THRESHOLD,
        )
        if not matches:
            return None, 0.0

        best_key = matches[0]
        confidence = SequenceMatcher(None, raw_key, best_key).ratio()
        return self._canonical_keys[best_key], confidence

    def _ensure_review_log_dir(self) -> None:
        """Create the review log directory if it does not exist."""
        self.review_log_path.parent.mkdir(parents=True, exist_ok=True)

    def _log_flagged(
        self, raw_name: str, suggested: str | None, confidence: float, reason: str
    ) -> None:
        """
        Append an unmatched team name to the review file for manual curation.

        Args:
            raw_name:   The raw name that matched no known alias.
            suggested:  The best canonical suggestion for review, or None.
            confidence: The similarity score of the suggestion.
            reason:     Human-readable reason for flagging.
        """
        with open(self.review_log_path, "a", encoding="utf-8") as file:
            suggestion_string = (
                f"{suggested} (confidence: {confidence:.2f})"
                if suggested
                else "no suggestion"
            )
            file.write(f"[{reason.upper()}] '{raw_name}' -> {suggestion_string}\n")
