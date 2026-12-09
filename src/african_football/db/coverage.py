"""
coverage.py: write the coverage of the seasons (decision 7).

Two modules use this module:

- loader.py writes the coverage of a season after each run.
- teams.py writes the coverage of all the seasons of a league again after a
  change of the canonical teams. A new alias can make two names one team, and
  then the number of teams and the expected number of matches change.
"""

import psycopg

# Write the coverage of the season from the matches of this run (decision 7).
# - n is the number of different teams in the matches of the run. For a double
#   round-robin league, the expected number of matches is n * (n - 1).
# - A team is its team id. A name without a team id counts as its name
#   ('raw:' cannot be the start of a slug). Thus 'Pillars' and 'Kano Pillars'
#   are one team when both are aliases of kano-pillars (decision 31), and a
#   league without a file of canonical teams counts its names, as before.
# - found counts only the played and awarded matches. A postponed or
#   cancelled match is not a result.
# - Data of one source never replaces a 'verified' season. The WHERE of
#   DO UPDATE then writes nothing.
UPSERT_COVERAGE = """
    WITH run_matches AS (
        SELECT
            coalesce(home_team_id, 'raw:' || home_team_raw) AS home_team,
            coalesce(away_team_id, 'raw:' || away_team_raw) AS away_team,
            status
        FROM source_matches WHERE last_run_id = %(run_id)s
    ),
    teams AS (
        SELECT home_team AS team FROM run_matches
        UNION
        SELECT away_team FROM run_matches
    ),
    counts AS (
        SELECT
            (SELECT count(*) FROM teams) AS n,
            (SELECT count(*) FROM run_matches
             WHERE status IN ('played', 'awarded')) AS found
    )
    INSERT INTO season_coverage
        (season_id, expected_matches, found_matches, status, last_run_id)
    SELECT
        %(season_id)s,
        n * (n - 1),
        found,
        CASE
            WHEN found > 0 AND found >= n * (n - 1) THEN 'complete_single_source'
            ELSE 'incomplete'
        END,
        %(run_id)s
    FROM counts
    ON CONFLICT (season_id) DO UPDATE SET
        expected_matches = EXCLUDED.expected_matches,
        found_matches = EXCLUDED.found_matches,
        status = EXCLUDED.status,
        last_run_id = EXCLUDED.last_run_id,
        updated_at = now()
    WHERE season_coverage.status <> 'verified'
    RETURNING expected_matches, status
"""


# The teams and the matches that count of one run, with the rules of
# UPSERT_COVERAGE: a team without a team id counts as its name, and only the
# played and awarded matches count.
RUN_COUNTS = """
    WITH run_matches AS (
        SELECT
            coalesce(home_team_id, 'raw:' || home_team_raw) AS home_team,
            coalesce(away_team_id, 'raw:' || away_team_raw) AS away_team,
            status
        FROM source_matches WHERE last_run_id = %(run_id)s
    )
    SELECT
        (SELECT count(*) FROM (
            SELECT home_team FROM run_matches
            UNION
            SELECT away_team FROM run_matches
        ) AS teams),
        (SELECT count(*) FROM run_matches WHERE status IN ('played', 'awarded'))
"""


def expected_matches(teams: int, label: str, overrides: dict[str, int]) -> int:
    """Give the expected number of matches of a season (decision 37).

    The value of leagues.yaml (expected_matches) wins. Else the season is a
    double round-robin: each team plays each other team two times, thus
    n * (n - 1) matches. The verification and the Source Manager use this
    one rule.

    Args:
        teams: The number of different teams in the matches.
        label: The season label, for example '2019'.
        overrides: The expected_matches of the league, by label.
    """
    if label in overrides:
        return overrides[label]
    return teams * (teams - 1)


def refresh_coverage(conn: psycopg.Connection, league_code: str) -> int:
    """Write the coverage of each season of one league again.

    Call this function after resolve_team_ids, in the same transaction. Then
    the count of the teams uses the new team ids.

    Args:
        conn: An open connection to the pipeline database.
        league_code: The code of the league, as in the seasons table.

    Returns:
        The number of seasons with a changed coverage row. A 'verified'
        season does not change and does not count.
    """
    # A 'failed' row (see RunRecorder.fail) has the id of a run without
    # matches. A new count makes it 'incomplete' and hides the failure. Thus
    # the query does not select it.
    rows = conn.execute(
        """
        SELECT c.season_id, c.last_run_id
        FROM season_coverage AS c
        JOIN seasons AS s ON c.season_id = s.season_id
        WHERE c.last_run_id IS NOT NULL AND s.league_code = %s
        AND c.status <> 'failed'
        """,
        (league_code,),
    ).fetchall()

    count: int = 0
    for season_id, last_run_id in rows:
        coverage_row = conn.execute(
            UPSERT_COVERAGE, {"season_id": season_id, "run_id": last_run_id}
        ).fetchone()

        # UPSERT_COVERAGE gives no row for a 'verified' season. This is not
        # an error: the WHERE of DO UPDATE keeps the row.
        if coverage_row is not None:
            count += 1

    return count
