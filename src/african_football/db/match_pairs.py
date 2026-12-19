"""
match_pairs.py: find the matches of two sources that are one match (roadmap step 5.3).

Two linked seasons (season_links.py) are one season in two sources. Each
match of one source then has, almost always, the same match in the other
source. A pair is the two rows of one match. The pair keeps the differences
between the two rows: the days between the dates, and if the status and the
score are the same. The rules of step 5.4 use these differences to choose
the correct row.

The functions at the start of the module do not use the database. Thus the
tests can give them the cases of the real data directly.
"""

import itertools
import os
import sys
from dataclasses import dataclass
from datetime import date

import psycopg

from african_football.config.config_loader import load_leagues
from african_football.db.teams import LEAGUES_FILE

# One row of fixture_rows(): season_key, source, home_team_id, away_team_id,
# source_match_pk, match_date, home_goals, away_goals, status.
FixtureRow = tuple[int, str, str, str, int, date | None, int | None, int | None, str]

# A fixture: the season key, the home team id and the away team id.
FixtureKey = tuple[int, str, str]


@dataclass(frozen=True)
class MatchFacts:
    """The data of one match row that the comparison uses.

    status is text, not MatchStatus: the rows come from a text column of
    the database, and its CHECK constraint permits only the MatchStatus
    values.
    """

    match_date: date | None
    home_goals: int | None
    away_goals: int | None
    status: str


@dataclass(frozen=True)
class Comparison:
    """The differences between the two rows of one match.

    Each field is a column of the table match_pairs.
    """

    days_apart: int | None
    same_status: bool
    same_score: bool


def compare_matches(a: MatchFacts, b: MatchFacts) -> Comparison:
    """Compare two rows of one match, one row from each source.

    days_apart is the date of b minus the date of a, in days. It is negative
    if the date of a is after the date of b. It is None if a row has no
    date: an unknown date is not the same as 0 days.

    same_score is True only if the two rows have a full score and the two
    scores are the same. Thus False has two meanings: the scores are
    different, or a row has no score (for example, an abandoned match).
    same_status tells which meaning applies.

    Args:
        a: The row of one source.
        b: The row of the other source.

    Returns:
        The differences between the two rows.
    """
    # The distance between two dates, not a count of days: the same day
    # gives 0. Thus no 1 is added, as in same_season().
    days_apart = (
        (b.match_date - a.match_date).days
        if a.match_date is not None and b.match_date is not None
        else None
    )
    same_status = a.status == b.status
    # If the goals of a are not None and are equal to the goals of b, the
    # goals of b are also not None.
    same_score = (
        a.home_goals is not None
        and a.away_goals is not None
        and (a.home_goals, a.away_goals) == (b.home_goals, b.away_goals)
    )

    return Comparison(
        days_apart=days_apart,
        same_status=same_status,
        same_score=same_score,
    )


@dataclass(frozen=True)
class Pair:
    """Two rows of one match, one row from each source, and their differences.

    pk_a and pk_b are the source_match_pk of the two rows.
    """

    pk_a: int
    pk_b: int
    comparison: Comparison


def pair_fixture(
    rows_a: dict[int, MatchFacts], rows_b: dict[int, MatchFacts]
) -> list[Pair]:
    """Pair the rows of one fixture: one season, one home team, one away team.

    Usually each source has one row, and the two rows are a pair. A source
    can have more rows for one fixture: an abandoned match and the match
    that was played again, or a league in which two teams meet two times at
    the same ground. The rows with the nearest dates are then a pair. Each
    row is in one pair or in no pair. A row without a pair stays unpaired,
    for example an abandoned match that only one source gives.

    The dates choose only between the rows of one fixture. Thus two rows
    are a pair even if their dates are far apart: days_apart keeps the
    difference, and the rules of step 5.4 use it.

    Args:
        rows_a: The rows of the fixture in one source, by source_match_pk.
        rows_b: The rows of the fixture in the other source, by
            source_match_pk.

    Returns:
        The pairs, in the order of their distance in days.
    """
    # Each row of A with each row of B is a candidate. The nearest dates
    # come first. A candidate without a date comes last, because its
    # distance is not known. The two ids make the order the same each time
    # if two distances are equal.
    candidates = [
        Pair(pk_a, pk_b, compare_matches(facts_a, facts_b))
        for (pk_a, facts_a), (pk_b, facts_b) in itertools.product(
            rows_a.items(), rows_b.items()
        )
    ]
    candidates.sort(key=_nearest_first)

    used_a: set[int] = set()
    used_b: set[int] = set()
    chosen: list[Pair] = []

    # A candidate with a row that is already in a pair is not a pair. The
    # nearest candidates come first, thus each row gets the nearest row
    # that is not used.
    for candidate in candidates:
        if candidate.pk_a in used_a or candidate.pk_b in used_b:
            continue

        used_a.add(candidate.pk_a)
        used_b.add(candidate.pk_b)
        chosen.append(candidate)

    return chosen


def _nearest_first(pair: Pair) -> tuple[bool, int, int, int]:
    """Give the sort key of a candidate: the nearest dates first.

    Tuples compare item by item. False comes before True, thus a candidate
    with a known distance comes before a candidate without a date. The 0 of
    a candidate without a date is compared only with the 0 of another
    candidate without a date. The two ids decide between equal distances.
    """
    days = pair.comparison.days_apart
    if days is None:
        return (True, 0, pair.pk_a, pair.pk_b)
    return (False, abs(days), pair.pk_a, pair.pk_b)


def fixture_rows(conn: psycopg.Connection, league_code: str) -> list[FixtureRow]:
    """Give the match rows of one league that can be in a pair.

    The function uses only the matches of the last run of each season and
    source with the status 'succeeded', as season_ranges() does. A row
    without a home team id or an away team id is not in the result: the
    teams make the fixture.

    One season can be one season row (the two sources give the same label)
    or two linked season rows (season_links). The season key is the same
    for the two shapes. It is the season_id_a of the link if the season of
    the row is the season_id_b of a link. Else it is the season_id of the
    row. Thus the rows of one match in two sources have the same season
    key, home team id and away team id.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'gh_pl'.

    Returns:
        One tuple (season_key, source, home_team_id, away_team_id,
        source_match_pk, match_date, home_goals, away_goals, status) for
        each row, in the order of the season key, the teams, the source and
        the source_match_pk.
    """
    # Resolve transitive links (season_id_a < season_id_b) and collapse
    # multiple links sharing season_id_b so each match joins at most one root.
    rows = conn.execute(
        """
        WITH RECURSIVE latest AS (
            SELECT season_id, source, max(run_id) AS run_id
            FROM collection_runs
            WHERE status = 'succeeded'
            GROUP BY season_id, source
        ),
        link_root(season_id, root_id) AS (
            SELECT season_id_b, season_id_a
            FROM season_links
            UNION
            SELECT lr.season_id, sl.season_id_a
            FROM link_root AS lr
            JOIN season_links AS sl ON sl.season_id_b = lr.root_id
        ),
        canonical_link AS (
            SELECT season_id, min(root_id) AS season_id_a
            FROM link_root
            GROUP BY season_id
        )
        SELECT  coalesce(cl.season_id_a, m.season_id) AS season_key,
                m.source, m.home_team_id, m.away_team_id, m.source_match_pk,
                m.match_date, m.home_goals, m.away_goals, m.status
        FROM source_matches AS m
        JOIN latest AS l ON m.last_run_id = l.run_id
        JOIN seasons AS s ON m.season_id = s.season_id
        LEFT JOIN canonical_link AS cl ON cl.season_id = m.season_id
        WHERE s.league_code = %s AND m.home_team_id IS NOT NULL
        AND m.away_team_id IS NOT NULL
        ORDER BY season_key, m.home_team_id,
        m.away_team_id, m.source, m.source_match_pk
        """,
        (league_code,),
    ).fetchall()

    return rows


def group_fixtures(
    rows: list[FixtureRow],
) -> dict[FixtureKey, dict[str, dict[int, MatchFacts]]]:
    """Put the rows of fixture_rows() in their fixtures and their sources.

    Args:
        rows: The rows of fixture_rows().

    Returns:
        For each fixture, the rows of each source, by source_match_pk. The
        input for pair_fixture().
    """
    fixtures: dict[FixtureKey, dict[str, dict[int, MatchFacts]]] = {}
    for (
        season_key,
        source,
        home_team_id,
        away_team_id,
        pk,
        match_date,
        home_goals,
        away_goals,
        status,
    ) in rows:
        # setdefault() gives the value of the key, and first adds an empty
        # value if the key is not there.
        sources = fixtures.setdefault((season_key, home_team_id, away_team_id), {})
        sources.setdefault(source, {})[pk] = MatchFacts(
            match_date, home_goals, away_goals, status
        )
    return fixtures


def pair_rows(rows: list[FixtureRow]) -> list[Pair]:
    """Give the pairs of all the fixtures of the rows.

    Each fixture with rows from two sources or more gives the pairs of each
    two sources. The source whose name comes first in alphabetical order is
    a. A fixture with rows from one source only gives no pair.

    Args:
        rows: The rows of fixture_rows().

    Returns:
        The pairs, in the order of the fixtures.
    """
    pairs: list[Pair] = []
    for sources in group_fixtures(rows).values():
        # sorted() gives the source names in alphabetical order, thus the
        # same source is a in each fixture.
        for source_a, source_b in itertools.combinations(sorted(sources), 2):
            pairs.extend(pair_fixture(sources[source_a], sources[source_b]))
    return pairs


def write_pairs(conn: psycopg.Connection, league_code: str) -> int:
    """Write the pairs of one league again.

    The function deletes the pairs of the league, then writes the pairs of
    the rows of the last runs. Thus the pairs agree with the data. Run the
    season links (season_links.py) first: the pairs of two linked seasons
    need the link.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'gh_pl'.

    Returns:
        The number of pairs that the function wrote.
    """
    # The two rows of a pair are in one league, thus the league of the row
    # a is the league of the pair.
    conn.execute(
        """
        DELETE FROM match_pairs AS p
        USING source_matches AS m, seasons AS s
        WHERE p.source_match_pk_a = m.source_match_pk
        AND m.season_id = s.season_id
        AND s.league_code = %s
        """,
        (league_code,),
    )

    pairs = pair_rows(fixture_rows(conn, league_code))
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO match_pairs (
                source_match_pk_a, source_match_pk_b,
                days_apart, same_status, same_score
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            [
                (
                    pair.pk_a,
                    pair.pk_b,
                    pair.comparison.days_apart,
                    pair.comparison.same_status,
                    pair.comparison.same_score,
                )
                for pair in pairs
            ],
        )
    return len(pairs)


def main() -> None:
    """The command line: write the pairs of each league again.

    Each league has its own transaction, as in season_links.main(). A line
    is printed only after the commit.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. Run uv run --env-file .env python -m ...")

    leagues = load_leagues(LEAGUES_FILE)

    with psycopg.connect(url, autocommit=True) as conn:
        for league in leagues:
            with conn.transaction():
                count = write_pairs(conn, league.code)

            print(f"{league.code}: {count} pairs")


if __name__ == "__main__":
    main()
