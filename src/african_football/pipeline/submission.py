"""
submission.py: the OpenFootball TXT files from the database (roadmap step
6.4, decision 42).

The files are for the submission to OpenFootball. Each complete season of a
league gets one file, from one source:

    data/submission/{country}/{league_code}/{season}_{submission_code}.txt

The source of a season is the first source in SOURCE_PRIORITY whose last
succeeded run is complete: its played and awarded matches are at least the
expected number (the override of leagues.yaml, or n x (n - 1)). This is the
rule of the Source Manager (decision 39), thus the file uses the same data
as the run chose. A season without a complete source gets no file.

A complete count is not always a complete season (decision 44). A page can
have only the final, a play-off or the known results: 2 teams and 2 matches
are a complete count. Thus a season gets no file (it is held back) if:
  - incomplete_seasons of leagues.yaml has its label, or
  - it has fewer teams than MIN_TEAMS or than half the median number of
    teams of the complete seasons of the league. A season with an
    expected_matches override is not held back by this rule: a person
    examined its format.

The files come from the database, not from the run in memory. Thus a season
that a run skipped (decision 41: resume) still gets its file, and a second
export writes the same text.

Usage:
    uv run --env-file .env python -m african_football.pipeline.submission --all
    uv run --env-file .env python -m african_football.pipeline.submission --league gh_pl
"""

import argparse
import os
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from african_football.config.config_loader import load_leagues, select_leagues
from african_football.db.coverage import RUN_COUNTS, expected_matches
from african_football.db.reader import read_season_matches
from african_football.db.teams import LEAGUES_FILE
from african_football.exports.legacy import to_legacy_match, to_legacy_stages
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.source_manager import SOURCE_PRIORITY
from african_football.utils.file_saver import build_season_str, save_txt
from african_football.utils.team_normalizer import TeamNormalizer

SUBMISSION_DIR = Path("data/submission")
CANONICAL_TEAMS_DIR = Path("config/canonical_teams")
REVIEW_DIR = Path("data/logs/unmatched_teams")

# A season with fewer teams is not a full league season (decision 44). The
# RSSSF survey of 56 countries: 44 seasons with a complete count have 2 to 5
# teams, for example a final (2 teams) or a final round (4 teams).
MIN_TEAMS = 4

# The matches with a result. The submission file has only these matches
# (decision 45). An abandoned, postponed or cancelled match gets a comment
# line '# Left out' (a replay of an abandoned match is a played match).
FILE_STATUSES = frozenset({MatchStatus.PLAYED, MatchStatus.AWARDED})

# The last succeeded run of each source of each season of a league.
LAST_RUNS = """
    SELECT s.label, s.start_year, s.end_year, r.source, max(r.run_id)
    FROM seasons AS s
    INNER JOIN collection_runs AS r ON s.season_id = r.season_id
    WHERE s.league_code = %s AND r.status = 'succeeded'
    GROUP BY s.label, s.start_year, s.end_year, r.source
"""


@dataclass(frozen=True)
class SubmissionSeason:
    """One season that gets a submission file.

    Attributes:
        label:      The season label in the database.
        start_year: The first year of the season.
        end_year:   The last year of the season.
        source:     The source of the data of the file.
        found:      The played and awarded matches of the run.
        expected:   The expected number of matches.
        teams:      The number of teams of the run.
    """

    label: str
    start_year: int
    end_year: int
    source: str
    found: int
    expected: int
    teams: int


@dataclass(frozen=True)
class SubmissionResult:
    """The result of the submission export of one league.

    Attributes:
        files:     The files that the export wrote, oldest season first.
        held_back: The seasons with a complete count that got no file, by
                   label, with the reason (decision 44).
    """

    files: list[Path]
    held_back: dict[str, str]


def choose_sources(
    runs: Sequence[tuple[str, int, int, str, tuple[int, int]]],
    overrides: dict[str, int],
) -> list[SubmissionSeason]:
    """Give the seasons with a complete source, and the source of each.

    Args:
        runs: (label, start year, end year, source, (teams, found)) of the
            last succeeded run of each source of each season.
        overrides: The expected_matches of the league.

    Returns:
        One SubmissionSeason for each season with a complete source, oldest
        first. The source is the first complete source in SOURCE_PRIORITY.
    """
    by_label: dict[str, dict[str, tuple[int, int, int, int]]] = {}
    for label, start, end, source, (teams, found) in runs:
        by_label.setdefault(label, {})[source] = (start, end, teams, found)

    chosen: list[SubmissionSeason] = []
    for label, sources in by_label.items():
        for source in SOURCE_PRIORITY:
            if source not in sources:
                continue
            start, end, teams, found = sources[source]
            expected = expected_matches(teams, label, overrides)
            if found > 0 and found >= expected:
                chosen.append(
                    SubmissionSeason(label, start, end, source, found, expected, teams)
                )
                break
    return sorted(chosen, key=lambda s: (s.start_year, s.end_year, s.label))


def hold_back(
    seasons: Sequence[SubmissionSeason],
    overrides: dict[str, int],
    incomplete: dict[str, str],
) -> tuple[list[SubmissionSeason], dict[str, str]]:
    """Remove the seasons that have a complete count but are not complete.

    Args:
        seasons:    The seasons with a complete source (choose_sources()).
        overrides:  The expected_matches of the league. The team rule does
                    not hold back a season with an override.
        incomplete: The incomplete_seasons of the league: label and reason.

    Returns:
        The seasons that get a file, and the held-back seasons with the
        reason of each.
    """
    counted = [s.teams for s in seasons if s.label not in incomplete]
    median = statistics.median(counted) if counted else 0
    limit = max(MIN_TEAMS, median / 2)

    kept: list[SubmissionSeason] = []
    held: dict[str, str] = {}
    for season in seasons:
        if season.label in incomplete:
            held[season.label] = incomplete[season.label]
        elif season.label not in overrides and season.teams < limit:
            held[season.label] = (
                f"{season.teams} teams; a full season of the league has at "
                f"least {limit:g} (the median is {median:g})"
            )
        else:
            kept.append(season)
    return kept, held


def normalise_team_names(
    data: dict[str, Any],
    league: LeagueConfig,
    season: SeasonRecord,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
    review_dir: Path = REVIEW_DIR,
) -> dict[str, Any]:
    """Change the team names of the exported data to the canonical names.

    The data of a league without a file of canonical teams does not change.
    A name without a canonical team stays, and goes to a review file.
    """
    canonical_path = canonical_dir / f"{league.country}_{league.code}.yaml"
    if not canonical_path.exists():
        return data
    season_str = build_season_str(season.start_year, season.end_year)
    review_path = review_dir / f"{league.country}_{league.code}_{season_str}.txt"
    normalizer = TeamNormalizer(canonical_path, review_path)
    matches = [m for stage in data.get("stages", []) for m in stage["matches"]]
    for match in matches + data.get("left_out", []):
        match["home_team"] = normalizer.resolve(match["home_team"])
        match["away_team"] = normalizer.resolve(match["away_team"])
    return data


def submission_seasons(
    conn: psycopg.Connection, league: LeagueConfig
) -> tuple[list[SubmissionSeason], dict[str, str]]:
    """Give the seasons of the league that get a submission file, and the
    held-back seasons with the reason of each (hold_back())."""
    runs = []
    for label, start, end, source, run_id in conn.execute(
        LAST_RUNS, (league.code,)
    ).fetchall():
        counts = conn.execute(RUN_COUNTS, {"run_id": run_id}).fetchone()
        if counts is not None:
            runs.append((label, start, end, source, (counts[0], counts[1])))
    chosen = choose_sources(runs, league.expected_matches)
    return hold_back(chosen, league.expected_matches, league.incomplete_seasons)


def split_matches(
    matches: Sequence[SourceMatch],
) -> tuple[list[SourceMatch], list[dict[str, Any]]]:
    """Divide the matches into the matches of the file and the left-out matches.

    Returns:
        The played and awarded matches, and a legacy dict of each other
        match with the key 'left_out_reason' (its status, for example
        'cancelled').
    """
    kept = [m for m in matches if m.status in FILE_STATUSES]
    left_out = []
    for match in matches:
        if match.status not in FILE_STATUSES:
            legacy = to_legacy_match(match)
            legacy["left_out_reason"] = match.status.value
            left_out.append(legacy)
    return kept, left_out


def season_data(
    conn: psycopg.Connection, league: LeagueConfig, season: SubmissionSeason
) -> dict[str, Any]:
    """Give the data of one season in the form that save_txt() reads.

    The stages have only the played and awarded matches; the other
    matches are in 'left_out' (split_matches()).
    """
    matches = read_season_matches(conn, league.code, season.label, season.source)
    kept, left_out = split_matches(matches)
    stages = to_legacy_stages(kept)
    return {
        "league": league.code,
        "league_name": league.name,
        "country": league.country,
        "season": season.label,
        "start_year": season.start_year,
        "end_year": season.end_year,
        "source": season.source,
        "stages": stages,
        "total_matches": sum(len(s["matches"]) for s in stages),
        "left_out": left_out,
    }


def write_submission(
    database_url: str,
    league: LeagueConfig,
    out_dir: Path = SUBMISSION_DIR,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
) -> SubmissionResult:
    """Write the submission file of each complete season of the league.

    The team names change to the canonical names (the file of canonical
    teams of the league), as in the other exports. A held-back season gets
    no file (hold_back()).

    Returns:
        The files that the function wrote (oldest season first) and the
        held-back seasons.
    """
    files: list[Path] = []
    with psycopg.connect(database_url) as conn:
        seasons, held = submission_seasons(conn, league)
        for season in seasons:
            data = season_data(conn, league, season)
            record = SeasonRecord(
                season=season.label,
                start_year=season.start_year,
                end_year=season.end_year,
                status=SeasonStatus.COMPLETED,
            )
            data = normalise_team_names(data, league, record, canonical_dir)
            files.append(
                save_txt(
                    data,
                    league,
                    season.start_year,
                    season.end_year,
                    base_dir=out_dir,
                    source=None,
                )
            )
    return SubmissionResult(files, held)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Write the OpenFootball files of the complete seasons."
    )
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--all", action="store_true", help="all the leagues")
    which.add_argument(
        "--league", action="append", metavar="CODE", help="a league code (repeatable)"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """The command line. Returns the exit code."""
    args = parse_args(argv)
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        sys.exit("DATABASE_URL is not set. Run: uv run --env-file .env python -m ...")
    try:
        leagues = select_leagues(load_leagues(LEAGUES_FILE), args.league)
    except ValueError as e:
        sys.exit(str(e))
    for league in leagues:
        result = write_submission(database_url, league)
        print(f"{league.code}: {len(result.files)} submission file(s)")
        for label, reason in result.held_back.items():
            print(f"  held back: {label} ({reason})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
