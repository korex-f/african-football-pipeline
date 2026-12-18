"""
verification.py: make a season 'verified' when the data has a proof (decision 37).

Decision 7 gives the rule. A season is verified when these two conditions
are true:

- The number of matches is equal to the expected number.
- An independent source agrees, or the goals agree with a final table.

The loader writes the coverage of one source only ('complete_single_source'
or 'incomplete'). This module runs after the season links
(season_links.py) and the match pairs (match_pairs.py), because the second
source needs the pairs. It only changes a season to 'verified'. It never
changes a verified season back: data of a later run does not remove a
proof.

The functions at the start of the module do not use the database.
"""

import os
import sys
from dataclasses import dataclass

import psycopg

from african_football.config.config_loader import load_leagues
from african_football.db import coverage
from african_football.db.teams import LEAGUES_FILE


@dataclass(frozen=True)
class SourceFacts:
    """The facts of one season in one source, from the last succeeded run.

    A match counts if its status is 'played' or 'awarded', as in the
    coverage of the loader.

    Attributes:
        season_id: The season row.
        label: The label of the season row, for expected_matches.
        source: The source, for example 'rsssf'.
        run_id: The last succeeded run of the season and the source.
        teams: The number of different teams in the matches of the run.
        found: The number of matches that count.
        goals: The goals of the matches that count.
        equal_pairs: The matches that count and have a pair in which the
            status and the score are the same (match_pairs).
        unequal_pairs: The matches of the run in a pair with a different
            status or score.
        table_stages: The number of stages of the final table of the run.
            0: the run has no table.
        table_goals_for: The sum of goals_for of the table, or None.
        table_goals_against: The sum of goals_against of the table, or None.
    """

    season_id: int
    label: str
    source: str
    run_id: int
    teams: int
    found: int
    goals: int
    equal_pairs: int
    unequal_pairs: int
    table_stages: int
    table_goals_for: int | None
    table_goals_against: int | None


def expected_matches(facts: SourceFacts, overrides: dict[str, int]) -> int:
    """Give the expected number of matches of a season.

    The rule is coverage.expected_matches(): the value of leagues.yaml
    (expected_matches) wins, else n * (n - 1).
    """
    return coverage.expected_matches(facts.teams, facts.label, overrides)


def source_agrees(facts: SourceFacts) -> bool:
    """Tell if a second source agrees with each match of the season.

    Each match that counts must have a pair with the same status and the
    same score, and no match may be in a pair with a difference. The dates
    have no effect (decision 36: one day apart is still the same match).
    """
    return facts.equal_pairs == facts.found and facts.unequal_pairs == 0


def table_agrees(facts: SourceFacts) -> bool:
    """Tell if the final table agrees with the goals of the matches.

    The table must have one stage: with groups or a second stage, a team
    is in more than one table, and the sums are not the sums of the season.
    Each goal is a goal for one team and a goal against another team, thus
    the two sums of a correct table are the same.
    """
    return (
        facts.table_stages == 1
        and facts.table_goals_for == facts.table_goals_against
        and facts.table_goals_for == facts.goals
    )


def is_verified(facts: SourceFacts, overrides: dict[str, int]) -> bool:
    """Apply the rule of decision 7 to one season in one source.

    A season without matches is not verified: there is nothing to prove.

    Args:
        facts: The facts of the season in the source.
        overrides: The expected_matches of the league, by label.

    Returns:
        True if the count is exact and a second source or the table agrees.
    """
    if facts.found == 0 or facts.found != expected_matches(facts, overrides):
        return False
    return source_agrees(facts) or table_agrees(facts)


def source_facts(conn: psycopg.Connection, league_code: str) -> list[SourceFacts]:
    """Give the facts of each season and source of one league.

    Only the matches and the tables of the last succeeded run of each
    season and source count, as in season_ranges() and fixture_rows(). A
    team without a team id counts as its name, as in the coverage of the
    loader.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'gh_pl'.

    Returns:
        One SourceFacts for each season and source with matches, in the
        order of the season and the source.
    """
    rows = conn.execute(
        """
        WITH latest AS (
            SELECT season_id, source, max(run_id) AS run_id
            FROM collection_runs
            WHERE status = 'succeeded'
            GROUP BY season_id, source
        ),
        run_matches AS (
            SELECT
                m.season_id, m.source, l.run_id, m.source_match_pk,
                m.home_goals, m.away_goals,
                m.status IN ('played', 'awarded') AS counts,
                coalesce(m.home_team_id, 'raw:' || m.home_team_raw) AS home_team,
                coalesce(m.away_team_id, 'raw:' || m.away_team_raw) AS away_team
            FROM source_matches AS m
            JOIN latest AS l ON m.last_run_id = l.run_id
            JOIN seasons AS s ON m.season_id = s.season_id
            WHERE s.league_code = %s
        ),
        teams AS (
            SELECT season_id, source, count(DISTINCT team) AS teams
            FROM (
                SELECT season_id, source, home_team AS team FROM run_matches
                UNION
                SELECT season_id, source, away_team FROM run_matches
            ) AS t
            GROUP BY season_id, source
        ),
        paired AS (
            SELECT source_match_pk_a AS pk, same_status AND same_score AS equal
            FROM match_pairs
            UNION ALL
            SELECT source_match_pk_b, same_status AND same_score
            FROM match_pairs
        ),
        match_totals AS (
            SELECT
                season_id, source, max(run_id) AS run_id,
                count(*) FILTER (WHERE counts) AS found,
                coalesce(
                    sum(home_goals + away_goals) FILTER (WHERE counts), 0
                ) AS goals
            FROM run_matches
            GROUP BY season_id, source
        ),
        pair_counts AS (
            SELECT
                r.season_id, r.source,
                count(DISTINCT r.source_match_pk)
                    FILTER (WHERE r.counts AND p.equal) AS equal_pairs,
                count(DISTINCT r.source_match_pk)
                    FILTER (WHERE NOT p.equal) AS unequal_pairs
            FROM run_matches AS r
            JOIN paired AS p ON r.source_match_pk = p.pk
            GROUP BY r.season_id, r.source
        ),
        tables AS (
            SELECT
                t.season_id, t.source,
                count(DISTINCT t.stage) AS stages,
                sum(t.goals_for) AS goals_for,
                sum(t.goals_against) AS goals_against
            FROM source_tables AS t
            JOIN latest AS l ON t.run_id = l.run_id
            GROUP BY t.season_id, t.source
        )
        SELECT
            m.season_id, s.label, m.source, m.run_id, tm.teams, m.found,
            m.goals,
            coalesce(pc.equal_pairs, 0),
            coalesce(pc.unequal_pairs, 0),
            coalesce(tb.stages, 0), tb.goals_for, tb.goals_against
        FROM match_totals AS m
        JOIN seasons AS s ON m.season_id = s.season_id
        JOIN teams AS tm ON m.season_id = tm.season_id AND m.source = tm.source
        LEFT JOIN pair_counts AS pc
            ON m.season_id = pc.season_id AND m.source = pc.source
        LEFT JOIN tables AS tb
            ON m.season_id = tb.season_id AND m.source = tb.source
        ORDER BY m.season_id, m.source
        """,
        (league_code,),
    ).fetchall()
    return [SourceFacts(*row) for row in rows]


def verify_league(
    conn: psycopg.Connection, league_code: str, overrides: dict[str, int]
) -> int:
    """Change each season of one league with a proof to 'verified'.

    A season can have facts from two sources. The first source in the
    order of source_facts() with a proof gives the numbers and the run of
    the coverage row. A season that is already verified does not change.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'gh_pl'.
        overrides: The expected_matches of the league
            (LeagueConfig.expected_matches).

    Returns:
        The number of seasons that the function changed to 'verified'.
    """
    count = 0
    done: set[int] = set()
    for facts in source_facts(conn, league_code):
        if facts.season_id in done or not is_verified(facts, overrides):
            continue
        done.add(facts.season_id)
        # Insert the row if season_labels.py removed it while keeping another
        # source on this season. The WHERE keeps a verified row as it is, so
        # rowcount stays 0 for already-verified seasons.
        cursor = conn.execute(
            """
            INSERT INTO season_coverage (
                season_id,
                expected_matches,
                found_matches,
                status,
                last_run_id,
                updated_at
            )
            VALUES (%s, %s, %s, 'verified', %s, now())
            ON CONFLICT (season_id) DO UPDATE SET
                status = 'verified',
                expected_matches = EXCLUDED.expected_matches,
                found_matches = EXCLUDED.found_matches,
                last_run_id = EXCLUDED.last_run_id,
                updated_at = now()
            WHERE season_coverage.status <> 'verified'
            """,
            (
                facts.season_id,
                expected_matches(facts, overrides),
                facts.found,
                facts.run_id,
            ),
        )
        count += cursor.rowcount
    return count


def main() -> None:
    """The command line: verify the seasons of each league.

    Run it after season_links and match_pairs. Each league has its own
    transaction. A line is printed only after the commit.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. Run uv run --env-file .env python -m ...")

    leagues = load_leagues(LEAGUES_FILE)

    with psycopg.connect(url, autocommit=True) as conn:
        for league in leagues:
            with conn.transaction():
                count = verify_league(conn, league.code, league.expected_matches)

            print(f"{league.code}: {count} seasons verified")


if __name__ == "__main__":
    main()
