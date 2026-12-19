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

The files have the Football.TXT format of openfootball/world, the
repository that gets the submission (exports/football_txt.py, decision 47).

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
from african_football.db.coverage import expected_matches
from african_football.db.reader import read_season_matches
from african_football.db.teams import LEAGUES_FILE, name_key
from african_football.exports.football_txt import heading_title, render_season
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.source_manager import SOURCE_PRIORITY
from african_football.utils.file_saver import build_season_str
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

# Teams and played/awarded matches for the last succeeded run of each source
# of each season of a league. Follows the team-id rule of coverage.RUN_COUNTS.
LAST_RUN_COUNTS = """
    WITH latest AS (
        SELECT
            s.season_id, s.label, s.start_year, s.end_year,
            r.source, max(r.run_id) AS run_id
        FROM seasons AS s
        INNER JOIN collection_runs AS r ON s.season_id = r.season_id
        WHERE s.league_code = %s AND r.status = 'succeeded'
        GROUP BY s.season_id, s.label, s.start_year, s.end_year, r.source
    ),
    run_matches AS (
        SELECT
            l.run_id,
            coalesce(m.home_team_id, 'raw:' || m.home_team_raw) AS home_team,
            coalesce(m.away_team_id, 'raw:' || m.away_team_raw) AS away_team,
            m.status
        FROM latest AS l
        INNER JOIN source_matches AS m ON m.last_run_id = l.run_id
    ),
    team_counts AS (
        SELECT run_id, count(DISTINCT team) AS teams
        FROM (
            SELECT run_id, home_team AS team FROM run_matches
            UNION
            SELECT run_id, away_team FROM run_matches
        ) AS t
        GROUP BY run_id
    ),
    match_counts AS (
        SELECT
            run_id,
            count(*) FILTER (WHERE status IN ('played', 'awarded')) AS found
        FROM run_matches
        GROUP BY run_id
    )
    SELECT
        l.label, l.start_year, l.end_year, l.source,
        coalesce(tc.teams, 0),
        coalesce(mc.found, 0)
    FROM latest AS l
    LEFT JOIN team_counts AS tc ON l.run_id = tc.run_id
    LEFT JOIN match_counts AS mc ON l.run_id = mc.run_id
"""

# The pages of a season that are not match pages: the '# Source' lines.
# The standings page of Soccerway is not a source of the matches.
SOURCE_PAGES = """
    SELECT DISTINCT d.url
    FROM raw_documents AS d
    INNER JOIN seasons AS s ON d.season_id = s.season_id
    WHERE
        s.league_code = %s AND s.label = %s AND d.source = %s
        AND d.path NOT LIKE 'matches/%%' AND d.path NOT LIKE 'standings%%'
    ORDER BY d.url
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
    normalizer = TeamNormalizer(canonical_path, review_path, season.start_year)
    matches = [m for stage in data.get("stages", []) for m in stage["matches"]]
    for match in matches + data.get("left_out", []):
        home_raw = match["home_team"]
        away_raw = match["away_team"]
        home = normalizer.resolve(home_raw)
        away = normalizer.resolve(away_raw)
        if name_key(home) == name_key(away):
            raise ValueError(
                f"{league.code} {season.season}: {home_raw!r} and {away_raw!r} "
                f"both resolved to {home!r}"
            )
        match["home_team"] = home
        match["away_team"] = away
    return data


def submission_seasons(
    conn: psycopg.Connection, league: LeagueConfig
) -> tuple[list[SubmissionSeason], dict[str, str]]:
    """Give the seasons of the league that get a submission file, and the
    held-back seasons with the reason of each (hold_back())."""
    runs = [
        (label, start, end, source, (teams, found))
        for label, start, end, source, teams, found in conn.execute(
            LAST_RUN_COUNTS, (league.code,)
        ).fetchall()
    ]
    chosen = choose_sources(runs, league.expected_matches)
    return hold_back(chosen, league.expected_matches, league.incomplete_seasons)


def split_matches(
    matches: Sequence[SourceMatch],
) -> tuple[list[SourceMatch], list[SourceMatch]]:
    """Divide the matches into the matches of the file and the left-out
    matches (for example a cancelled match).

    Returns:
        The played and awarded matches, and the other matches.
    """
    kept = [m for m in matches if m.status in FILE_STATUSES]
    left_out = [m for m in matches if m.status not in FILE_STATUSES]
    return kept, left_out


def canonical_matches(
    matches: Sequence[SourceMatch],
    league: LeagueConfig,
    season: SubmissionSeason,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
    review_dir: Path = REVIEW_DIR,
) -> list[SourceMatch]:
    """Change the team names of the matches to the canonical names.

    The matches of a league without a file of canonical teams do not
    change. A name without a canonical team stays, and goes to a review
    file (as in normalise_team_names()).
    """
    canonical_path = canonical_dir / f"{league.country}_{league.code}.yaml"
    if not canonical_path.exists():
        return list(matches)
    season_str = build_season_str(season.start_year, season.end_year)
    review_path = review_dir / f"{league.country}_{league.code}_{season_str}.txt"
    normalizer = TeamNormalizer(canonical_path, review_path, season.start_year)
    resolved: list[SourceMatch] = []
    for m in matches:
        home = normalizer.resolve(m.home_team_raw)
        away = normalizer.resolve(m.away_team_raw)
        if name_key(home) == name_key(away):
            raise ValueError(
                f"{league.code} {season.label}: match {m.source_match_id!r} "
                f"resolved both {m.home_team_raw!r} and {m.away_team_raw!r} "
                f"to {home!r}"
            )
        resolved.append(
            m.model_copy(update={"home_team_raw": home, "away_team_raw": away})
        )
    return resolved


def submission_path(
    league: LeagueConfig, season: SubmissionSeason, out_dir: Path
) -> Path:
    """Give the path of the file of a season, for example
    data/submission/ghana/gh_pl/2017_gh1.txt. The name is the same as in
    openfootball/world."""
    season_str = build_season_str(season.start_year, season.end_year)
    name = (
        f"{season_str}_{league.submission_code}.txt"
        if league.submission_code
        else f"{season_str}.txt"
    )
    return out_dir / league.country / league.code / name


def season_text(
    conn: psycopg.Connection,
    league: LeagueConfig,
    season: SubmissionSeason,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
) -> str:
    """Give the Football.TXT text of one season (decision 47).

    The team names are the canonical names. The '# Source' lines are the
    pages of the chosen source.
    """
    matches = read_season_matches(conn, league.code, season.label, season.source)
    matches = canonical_matches(matches, league, season, canonical_dir)
    kept, left_out = split_matches(matches)
    sources = [
        row[0]
        for row in conn.execute(
            SOURCE_PAGES, (league.code, season.label, season.source)
        ).fetchall()
    ]
    title = heading_title(league.name, league.country, season.label)
    return render_season(title, kept, left_out, sources)


def _write_league_submission(
    conn: psycopg.Connection,
    league: LeagueConfig,
    out_dir: Path,
    canonical_dir: Path,
) -> SubmissionResult:
    files: list[Path] = []
    seasons, held = submission_seasons(conn, league)
    for season in seasons:
        path = submission_path(league, season, out_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            season_text(conn, league, season, canonical_dir), encoding="utf-8"
        )
        files.append(path)
    league_dir = out_dir / league.country / league.code
    if league_dir.is_dir():
        written_names = {path.name for path in files}
        for stale in league_dir.glob("*.txt"):
            if stale.name not in written_names:
                stale.unlink()
    return SubmissionResult(files, held)


def write_submission(
    database_url: str,
    league: LeagueConfig,
    out_dir: Path = SUBMISSION_DIR,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
    conn: psycopg.Connection | None = None,
) -> SubmissionResult:
    """Write the submission file of each complete season of the league.

    The files are in the Football.TXT format of openfootball/world
    (season_text(), decision 47). A held-back season gets no file
    (hold_back()). Reuses ``conn`` when provided; otherwise opens a short
    connection to ``database_url``.

    Returns:
        The files that the function wrote (oldest season first) and the
        held-back seasons.
    """
    if conn is not None:
        return _write_league_submission(conn, league, out_dir, canonical_dir)
    with psycopg.connect(database_url) as active:
        return _write_league_submission(active, league, out_dir, canonical_dir)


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
    with psycopg.connect(database_url) as conn:
        for league in leagues:
            result = write_submission(database_url, league, conn=conn)
            print(f"{league.code}: {len(result.files)} submission file(s)")
            for label, reason in result.held_back.items():
                print(f"  held back: {label} ({reason})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
