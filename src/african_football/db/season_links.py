"""
season_links.py: find the seasons of two sources that are one season (decision 35).

Two sources can give one season different labels. For example, RSSSF can
call a season '2023' and Soccerway can call it '2022/2023'. The database then
has two season rows for one season. A link between the two rows tells the
comparison of the sources (roadmap step 5.3) to compare their matches.

The rule uses the dates of the matches, not the labels. The labels are text
that each source writes in its own way. The dates are the days when the
matches were played.
"""

import itertools
import os
import sys
from datetime import date

import psycopg

from african_football.config.config_loader import load_leagues
from african_football.db.teams import LEAGUES_FILE

# Two different seasons of one league share almost no days, and one season of
# two sources shares almost all its days. Thus 0.5 is far from the two cases.
SAME_SEASON_MIN_RATIO = 0.5


def same_season(a: tuple[date, date], b: tuple[date, date]) -> bool:
    """Tell if two date ranges are one season.

    A range is (date of the first match, date of the last match). The
    overlap is the number of days that are in both ranges. The ratio is the
    overlap divided by the number of days in the shorter range. Thus a short
    season in a long season gives the ratio 1.

    Args:
        a: The date range of one season.
        b: The date range of the other season.

    Returns:
        True if the ratio is SAME_SEASON_MIN_RATIO or more.

    Raises:
        ValueError: A range ends before it starts.
    """
    # The count includes the first day and the last day. Thus a season with
    # all its matches on one day has 1 day, and the division is never by 0.
    a_days = (a[1] - a[0]).days + 1
    b_days = (b[1] - b[0]).days + 1

    # A range that ends before it starts has 0 days or fewer. The dates come
    # from the first and the last match, so such a range is an error in the
    # data or the code.
    if a_days <= 0 or b_days <= 0:
        raise ValueError("Invalid date range: end date precedes start date")

    shorter_days = min(a_days, b_days)

    latest_start = max(a[0], b[0])
    earliest_end = min(a[1], b[1])
    # Two ranges without common days give a negative number. 0 replaces it.
    overlap_days = max(0, (earliest_end - latest_start).days + 1)

    ratio = overlap_days / shorter_days

    return ratio >= SAME_SEASON_MIN_RATIO


def season_ranges(
    conn: psycopg.Connection, league_code: str
) -> list[tuple[int, str, date, date]]:
    """Give the date range of each season of one league, for each source.

    The range of a season and a source is the date of its first match and
    the date of its last match. The function uses only the matches of the
    last run of the season and the source with the status 'succeeded'. A
    match that is not on the page of that run keeps the id of an earlier run
    (RunRecorder.load), and its date can be wrong.

    A match without a date has no effect on the range. A season with no
    dates is not in the result: only an override can link it.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'gh_pl'.

    Returns:
            One tuple (season_id, source, first_date, last_date) for each season
        and source, in the order of season_id and source.
    """
    # latest is the last succeeded run of each season and each source. A run
    # id is for one season and one source, thus the join on the run id is
    # sufficient: it keeps only the matches of that run.
    rows = conn.execute(
        """
        WITH latest AS (
            SELECT season_id, source, max(run_id) AS run_id
            FROM collection_runs
            WHERE status = 'succeeded'
            GROUP BY season_id, source
        )
        SELECT m.season_id, m.source,
               min(m.match_date) AS first_date,
               max(m.match_date) AS last_date
        FROM source_matches AS m
        JOIN latest AS l ON m.last_run_id = l.run_id
        JOIN seasons AS s ON m.season_id = s.season_id
        WHERE s.league_code = %s AND m.match_date IS NOT NULL
        GROUP BY m.season_id, m.source
        ORDER BY m.season_id, m.source
        """,
        (league_code,),
    ).fetchall()

    return rows


def link_seasons(conn: psycopg.Connection, league_code: str) -> int:
    """Write the 'dates' links of one league again.

    The function deletes the 'dates' links of the league, then compares the
    date range of each season and source with each other one. Two seasons
    get a link if their sources are different, their season rows are
    different, and same_season() is True. Thus the links agree with the
    data of the last runs. The 'override' links stay: a person wrote them.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'npfl'.

    Returns:
        The number of 'dates' links that the function wrote.
    """
    ranges = season_ranges(conn, league_code)

    pairs = itertools.combinations(ranges, 2)

    # The two seasons of a link are in the same league, thus the league of
    # season_id_a is the league of the link.
    conn.execute(
        """
        DELETE FROM season_links AS l
        USING seasons AS s
        WHERE l.method = 'dates' AND l.season_id_a = s.season_id
        AND s.league_code = %s
        """,
        (league_code,),
    )

    # combinations() gives each pair of ranges one time, in one order.
    count: int = 0
    for a, b in pairs:
        (season_id_a, source_a, first_date_a, last_date_a) = a
        (season_id_b, source_b, first_date_b, last_date_b) = b
        # Two ranges of one source are two seasons. Two ranges of one
        # season row are already one season: the labels are the same.
        if season_id_a == season_id_b or source_a == source_b:
            continue

        if same_season((first_date_a, last_date_a), (first_date_b, last_date_b)):
            # The smaller id is season_id_a (chk_season_links_pair_order).
            # Two pairs can be for the same two season rows, if each source
            # has matches in each of the two seasons. Also, an 'override'
            # link can have the same two rows. The primary key then refuses
            # the row, and rowcount is 0.
            cursor = conn.execute(
                """
                INSERT INTO season_links (season_id_a, season_id_b, method) VALUES (%s, %s, 'dates')
                ON CONFLICT DO NOTHING
                """,
                (min(season_id_a, season_id_b), max(season_id_a, season_id_b)),
            )

            count += cursor.rowcount

    return count


def link_overrides(
    conn: psycopg.Connection,
    league_code: str,
    pairs: tuple[tuple[str, str], ...],
) -> int:
    """Write the 'override' links of one league again, from leagues.yaml.

    leagues.yaml is the only record of the overrides. Thus the function
    deletes the 'override' links of the league, then writes one link for
    each pair. A pair that is not in the file any more loses its link.

    A label without a season row (the season is not loaded yet) gives no
    link. The link comes on a later run, after the load of the season.

    An override wins over the dates. If a 'dates' link has the same two
    seasons, the function changes its method to 'override'. If the overrides
    are written first, link_seasons() cannot write a 'dates' row for the
    pair (ON CONFLICT DO NOTHING). Thus the order of the two functions has no
    effect on the result.

    Args:
        conn: An open connection to the database.
        league_code: The league, for example 'npfl'.
        pairs: The label pairs of the league (LeagueConfig.season_links).
            The config loader makes sure that the 2 labels are different.

    Returns:
        The number of 'override' links that the function wrote or changed.
    """
    conn.execute(
        """
        DELETE FROM season_links AS l
        USING seasons AS s
        WHERE l.method = 'override' AND l.season_id_a = s.season_id
        AND s.league_code = %s
        """,
        (league_code,),
    )

    count = 0

    for label_a, label_b in pairs:
        season_id_a = _season_id(conn, league_code, label_a)
        season_id_b = _season_id(conn, league_code, label_b)

        if season_id_a is None or season_id_b is None:
            continue

        cursor = conn.execute(
            """
            INSERT INTO season_links (season_id_a, season_id_b, method)
            VALUES (%s, %s, 'override')
            ON CONFLICT (season_id_a, season_id_b) DO UPDATE SET method = 'override'
            """,
            (min(season_id_a, season_id_b), max(season_id_a, season_id_b)),
        )
        count += cursor.rowcount

    return count


def _season_id(conn: psycopg.Connection, league_code: str, label: str) -> int | None:
    """Give the season_id of a label of a league, or None if the label has no
    season row."""
    row = conn.execute(
        """
        SELECT season_id
        FROM seasons
        WHERE league_code = %s
        AND label = %s
        """,
        (league_code, label),
    ).fetchone()
    return row[0] if row else None


def main() -> None:
    """The command line: write the season links of each league again.

    Each league has its own transaction. If the links of a league fail, the
    links of that league stay as they were, and the other leagues keep
    their new links. A line is printed only after the commit.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. Run uv run --env-file .env python -m ...")

    leagues = load_leagues(LEAGUES_FILE)

    with psycopg.connect(url, autocommit=True) as conn:
        for league in leagues:
            with conn.transaction():
                overrides = link_overrides(conn, league.code, league.season_links)
                dates = link_seasons(conn, league.code)

            print(f"{league.code}: {overrides} overrides, {dates} dates links")


if __name__ == "__main__":
    main()
