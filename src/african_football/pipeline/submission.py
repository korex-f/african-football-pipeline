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
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg

from african_football.config.config_loader import load_leagues, select_leagues
from african_football.db.coverage import expected_matches
from african_football.db.queries import connect_db, require_database_url
from african_football.db.reader import read_season_matches
from african_football.db.teams import LEAGUES_FILE, name_key
from african_football.exports.football_txt import heading_title, render_season
from african_football.models.league_model import LeagueConfig
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.pipeline.source_manager import SOURCE_PRIORITY
from african_football.utils.team_normalizer import TeamNormalizer

SUBMISSION_DIR = Path("data/submission")


def build_season_str(start_year: int, end_year: int) -> str:
    """Format season years for filenames: '2024-25' for split, '2019' for single."""
    if start_year == end_year:
        return str(start_year)
    return f"{start_year}-{str(end_year)[-2:]}"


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
# Soccerway standings and GSA gameweek AJAX fragments are excluded so only
# top-level competition/results pages appear in '# Source'.
SOURCE_PAGES = """
    SELECT DISTINCT d.url
    FROM raw_documents AS d
    INNER JOIN seasons AS s ON d.season_id = s.season_id
    WHERE
        s.league_code = %s AND s.label = %s AND d.source = %s
        AND d.path NOT LIKE 'matches/%%'
        AND d.path NOT LIKE 'standings%%'
        AND d.path NOT LIKE 'gameweeks/%%'
    ORDER BY d.url
"""

# Maximum backward jump (days) before the highest earlier numbered round's
# median date that marks a date as an anomalous typo candidate for repair
# from a higher-priority paired source.
ANOMALOUS_BACKWARD_DAYS = 60

# Missing or differing dates on the chosen source filled from a paired match
# in another source that agrees on both status and score (decision 36).
PAIRED_DATES = """
    WITH latest AS (
        SELECT max(r.run_id) AS run_id
        FROM collection_runs AS r
        INNER JOIN seasons AS s ON r.season_id = s.season_id
        WHERE
            s.league_code = %s AND s.label = %s
            AND r.source = %s AND r.status = 'succeeded'
    ),
    pairs AS (
        SELECT
            mp.source_match_pk_a AS target_pk,
            mp.source_match_pk_b AS other_pk
        FROM match_pairs AS mp
        WHERE mp.same_status AND mp.same_score
        UNION ALL
        SELECT
            mp.source_match_pk_b AS target_pk,
            mp.source_match_pk_a AS other_pk
        FROM match_pairs AS mp
        WHERE mp.same_status AND mp.same_score
    )
    SELECT
        target.source_match_id,
        other.match_date,
        other.source,
        other.source_url
    FROM latest AS l
    INNER JOIN source_matches AS target ON target.last_run_id = l.run_id
    INNER JOIN pairs AS p ON p.target_pk = target.source_match_pk
    INNER JOIN source_matches AS other ON other.source_match_pk = p.other_pk
    WHERE
        other.match_date IS NOT NULL
        AND other.source <> target.source
        AND (target.match_date IS NULL OR other.match_date <> target.match_date)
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
    file.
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


def _earlier_round_medians(matches: Sequence[SourceMatch]) -> dict[str, date]:
    """Return the highest earlier numbered round median date per match ID.

    Groups dated matches by ``(stage, round_number)``, walks each stage's
    rounds in ascending ``round_number`` order, and records the running
    maximum median date seen in earlier rounds.
    """
    by_stage_round: dict[str, dict[int, list[SourceMatch]]] = {}
    for m in matches:
        if m.round_number is None or m.match_date is None:
            continue
        by_stage_round.setdefault(m.stage or "", {}).setdefault(
            m.round_number, []
        ).append(m)

    refs: dict[str, date] = {}
    for rounds in by_stage_round.values():
        running_max_median: date | None = None
        for round_num in sorted(rounds):
            round_matches = rounds[round_num]
            if running_max_median is not None:
                for m in round_matches:
                    refs[m.source_match_id] = running_max_median
            median_ordinal = int(
                statistics.median_low(
                    m.match_date.toordinal()
                    for m in round_matches
                    if m.match_date is not None
                )
            )
            round_median = date.fromordinal(median_ordinal)
            if running_max_median is None or round_median > running_max_median:
                running_max_median = round_median
    return refs


def backfill_missing_dates(
    conn: psycopg.Connection,
    league: LeagueConfig,
    season: SubmissionSeason,
    matches: Sequence[SourceMatch],
) -> tuple[list[SourceMatch], list[str]]:
    """Fill missing dates and repair severe backward typos from match_pairs.

    Only uses pairs in match_pairs where same_status and same_score are both
    true. For missing dates, prefers sources in SOURCE_PRIORITY order. For
    dated matches that jump more than ANOMALOUS_BACKWARD_DAYS before the
    highest earlier numbered round median in the same stage, replaces the
    date only when a strictly higher-priority source supplies a date that
    differs by more than ANOMALOUS_BACKWARD_DAYS and does not jump more than
    ANOMALOUS_BACKWARD_DAYS before that earlier round median.

    Returns:
        The updated matches and any extra source URLs that supplied dates.
    """
    earlier_refs = _earlier_round_medians(matches)
    anomalous_ids = {
        m.source_match_id
        for m in matches
        if m.match_date is not None
        and (ref := earlier_refs.get(m.source_match_id)) is not None
        and (ref - m.match_date).days > ANOMALOUS_BACKWARD_DAYS
    }
    if not anomalous_ids and all(m.match_date is not None for m in matches):
        return list(matches), []

    candidates: dict[str, list[tuple[int, date, str | None]]] = {}
    priority = {src: idx for idx, src in enumerate(SOURCE_PRIORITY)}
    season_rank = priority.get(season.source, len(SOURCE_PRIORITY))
    for match_id, other_date, other_source, other_url in conn.execute(
        PAIRED_DATES, (league.code, season.label, season.source)
    ).fetchall():
        rank = priority.get(other_source, len(SOURCE_PRIORITY))
        candidates.setdefault(match_id, []).append((rank, other_date, other_url))

    if not candidates:
        return list(matches), []

    updated: list[SourceMatch] = []
    extra_sources: list[str] = []
    for m in matches:
        raw_options = candidates.get(m.source_match_id)
        if not raw_options:
            updated.append(m)
            continue

        if m.match_date is None:
            options = raw_options
        elif m.source_match_id in anomalous_ids:
            ref = earlier_refs[m.source_match_id]
            match_date = m.match_date
            options = [
                opt
                for opt in raw_options
                if opt[0] < season_rank
                and abs((opt[1] - match_date).days) > ANOMALOUS_BACKWARD_DAYS
                and (ref - opt[1]).days <= ANOMALOUS_BACKWARD_DAYS
            ]
        else:
            options = []

        if not options:
            updated.append(m)
            continue
        _, chosen_date, other_url = min(options, key=lambda item: (item[0], item[1]))
        updated.append(m.model_copy(update={"match_date": chosen_date}))
        if other_url and other_url not in extra_sources:
            extra_sources.append(other_url)
    return updated, extra_sources


def season_text(
    conn: psycopg.Connection,
    league: LeagueConfig,
    season: SubmissionSeason,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
) -> str:
    """Give the Football.TXT text of one season (decision 47).

    The team names are the canonical names. Missing dates and severe
    backward-jumping date typos on the chosen source are repaired from
    verified match_pairs in another source when available. The '# Source'
    lines list the pages of the chosen source (falling back to distinct
    match ``source_url`` values when no raw_documents rows exist) plus any
    source URL that supplied a repaired date.
    """
    matches = read_season_matches(conn, league.code, season.label, season.source)
    matches, extra_sources = backfill_missing_dates(conn, league, season, matches)
    matches = canonical_matches(matches, league, season, canonical_dir)
    kept, left_out = split_matches(matches)
    sources = [
        row[0]
        for row in conn.execute(
            SOURCE_PAGES, (league.code, season.label, season.source)
        ).fetchall()
    ]
    if not sources:
        sources = sorted({m.source_url for m in matches if m.source_url})
    for url in extra_sources:
        if url not in sources:
            sources.append(url)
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
    with connect_db(database_url) as active:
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
    database_url = require_database_url()
    try:
        leagues = select_leagues(load_leagues(LEAGUES_FILE), args.league)
    except ValueError as e:
        sys.exit(str(e))
    with connect_db(database_url) as conn:
        for league in leagues:
            result = write_submission(database_url, league, conn=conn)
            print(f"{league.code}: {len(result.files)} submission file(s)")
            for label, reason in result.held_back.items():
                print(f"  held back: {label} ({reason})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
