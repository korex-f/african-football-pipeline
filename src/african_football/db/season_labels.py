"""
season_labels.py: remove the RSSSF data of a season label that changed (decision 54).

The list of champions of RSSSF can give a season over two years by its last
year: '2018' for the page 'Botswana 2017/18'. From decision 54, the title of
the page gives the label '2017/2018'. The database of an earlier run has the
data of the old label '2018'. Without a removal, the submission export writes
the old file '2018_bw1.txt' and also the new file '2017-18_bw1.txt' for one
season.

The removal is narrow. A label 'Y' is old only if the RSSSF discovery gives
the label 'Y-1/Y' and does not give 'Y'. Thus an empty or a short list of
champions removes nothing.
"""

import re

import psycopg

_ONE_YEAR = re.compile(r"\d{4}")

# The seasons of the league with a run of RSSSF.
RSSSF_LABELS = """
    SELECT DISTINCT s.label
    FROM seasons AS s
    INNER JOIN collection_runs AS r ON s.season_id = r.season_id
    WHERE s.league_code = %s AND r.source = 'rsssf'
"""

# The statements remove the rows that refer to other rows first: the foreign
# keys do not permit the other sequence. Each statement gets the season_id.
_REMOVE_RSSSF = (
    """
    DELETE FROM match_pairs AS p
    USING source_matches AS m
    WHERE m.season_id = %(season_id)s AND m.source = 'rsssf'
    AND m.source_match_pk IN (p.source_match_pk_a, p.source_match_pk_b)
    """,
    # The coverage refers to a run. The next run of the season writes it again.
    "DELETE FROM season_coverage WHERE season_id = %(season_id)s",
    "DELETE FROM source_tables WHERE season_id = %(season_id)s AND source = 'rsssf'",
    "DELETE FROM source_matches WHERE season_id = %(season_id)s AND source = 'rsssf'",
    "DELETE FROM raw_documents WHERE season_id = %(season_id)s AND source = 'rsssf'",
    "DELETE FROM collection_runs WHERE season_id = %(season_id)s AND source = 'rsssf'",
)

# A season without runs of other sources has no data after the removal.
_REMOVE_EMPTY_SEASON = (
    """
    DELETE FROM season_links
    WHERE %(season_id)s IN (season_id_a, season_id_b)
    AND NOT EXISTS (
        SELECT 1 FROM collection_runs AS r WHERE r.season_id = %(season_id)s
    )
    """,
    """
    DELETE FROM seasons AS s
    WHERE s.season_id = %(season_id)s
    AND NOT EXISTS (SELECT 1 FROM collection_runs AS r WHERE r.season_id = s.season_id)
    """,
)


def old_labels(stored: set[str], discovered: set[str]) -> list[str]:
    """Give the stored RSSSF labels that the page titles changed.

    Args:
        stored: The labels of the seasons with a run of RSSSF.
        discovered: The labels that the RSSSF discovery gives now.

    Returns:
        The old labels, in order. A label 'Y' is old if 'discovered' has
        'Y-1/Y' and not 'Y'.
    """
    return sorted(
        label
        for label in stored
        if _ONE_YEAR.fullmatch(label)
        and label not in discovered
        and f"{int(label) - 1}/{label}" in discovered
    )


def remove_old_labels(
    conn: psycopg.Connection, league_code: str, discovered: set[str]
) -> list[str]:
    """Remove the RSSSF data of the old labels of one league.

    The function removes the RSSSF rows of each old label: the match pairs,
    the coverage, the tables, the matches, the pages and the runs. A season
    without the data of another source is then removed, with its links. The
    data of another source (for example Soccerway '2018') stays.

    The caller gives the transaction: all the old labels go, or none.

    Args:
        conn: The connection.
        league_code: The league.
        discovered: The labels that the RSSSF discovery gives now.

    Returns:
        The old labels that the function removed.
    """
    stored = {row[0] for row in conn.execute(RSSSF_LABELS, (league_code,))}
    labels = old_labels(stored, discovered)
    for label in labels:
        row = conn.execute(
            "SELECT season_id FROM seasons WHERE league_code = %s AND label = %s",
            (league_code, label),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Season {league_code}/{label} vanished during cleanup")
        params = {"season_id": row[0]}
        for statement in _REMOVE_RSSSF + _REMOVE_EMPTY_SEASON:
            conn.execute(statement, params)  # pyright: ignore[reportArgumentType]
    return labels
