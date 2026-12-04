"""
teams.py: write the canonical teams to the database, and give each match the
ids of its teams (roadmap step 5, part 1, decision 31).

The files in config/canonical_teams/ give the teams of each league:

    - canonical: Enyimba FC
      slug: enyimba
      aliases:
        - Enyimba
        - Enyimba International FC

The slug is the team id. One club has one id in all leagues: a club that
goes down from the NPFL to the NNL keeps its id. Thus a slug must have the
same canonical name in all files.

A name of a match gets a team id only if it is the same as an alias of its
league (or the canonical name), after these changes: lower case, no spaces
at the start and at the end, one space between words. The database makes
this key (migration 003). A similar name is never a match: a wrong match
would put the matches of two clubs together, and no person would see it.
The review list shows the names without a team, with a suggestion that a
person must confirm in the file.

To write all files to the database and give the matches their team ids:
    uv run --env-file .env python -m african_football.db.teams sync

To list the names of a league that have no team:
    uv run --env-file .env python -m african_football.db.teams review npfl
"""

import argparse
import os
import sys
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Optional

import psycopg
import yaml

from african_football.config.config_loader import load_leagues
from african_football.db.coverage import refresh_coverage
from african_football.models.league_model import LeagueConfig

# The folder of the files of the canonical teams.
CANONICAL_TEAMS_DIR = Path("config/canonical_teams")

# The file of the leagues.
LEAGUES_FILE = Path("config/leagues.yaml")


class TeamsError(Exception):
    """A file of canonical teams is not correct, or two files do not agree."""


@dataclass(frozen=True)
class Team:
    """
    One club of a file of canonical teams.

    team_id:        the slug, for example 'enyimba'.
    canonical_name: the name that the pipeline shows, for example
                    'Enyimba FC'.
    aliases:        the other names of the club in this league.
    """

    team_id: str
    canonical_name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class UnmatchedName:
    """
    A name of the matches of a league that has no team.

    name:       the name as the source writes it.
    matches:    the number of matches with this name (home and away).
    seasons:    the first and the last season label with this name.
    suggestion: the team of the most similar alias of the league, and that
                alias, for example ('enyimba', 'Enyimba'), or None. Only a
                suggestion: a person must add the alias to the file.
    """

    name: str
    matches: int
    seasons: tuple[str, str]
    suggestion: Optional[tuple[str, str]]


def team_file(league: LeagueConfig, folder: Path = CANONICAL_TEAMS_DIR) -> Path:
    """Give the path of the file of canonical teams of a league."""
    return folder / f"{league.country}_{league.code}.yaml"


def read_team_files(
    leagues: list[LeagueConfig], folder: Path = CANONICAL_TEAMS_DIR
) -> dict[str, list[Team]]:
    """Read the files of canonical teams of the leagues that have a file.

    Returns a lookup from the league code to its teams. A league without a
    file is not in the result: its matches keep no team ids.

    Raises TeamsError if a file is not correct, or if a slug has two
    different canonical names in the files.
    """
    files: dict[str, list[Team]] = {}
    names: dict[str, tuple[str, str]] = {}  # slug -> (canonical name, file)
    for league in leagues:
        path = team_file(league, folder)
        if not path.exists():
            continue
        teams = _parse(path)
        for team in teams:
            known = names.setdefault(team.team_id, (team.canonical_name, path.name))
            if known[0] != team.canonical_name:
                raise TeamsError(
                    f"The slug {team.team_id!r} is {known[0]!r} in {known[1]} "
                    f"and {team.canonical_name!r} in {path.name}"
                )
        files[league.code] = teams
    return files


def _parse(path: Path) -> list[Team]:
    """Read one file of canonical teams."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = data.get("teams")
    if not isinstance(entries, list):
        raise TeamsError(f"{path.name}: the file has no list 'teams'")
    teams = []
    for number, entry in enumerate(entries, 1):
        slug = entry.get("slug") if isinstance(entry, dict) else None
        canonical = entry.get("canonical") if isinstance(entry, dict) else None
        if not isinstance(slug, str) or not isinstance(canonical, str):
            raise TeamsError(f"{path.name}: team {number} needs 'slug' and 'canonical'")
        aliases = entry.get("aliases") or []
        if not isinstance(aliases, list) or not all(
            isinstance(a, str) for a in aliases
        ):
            raise TeamsError(
                f"{path.name}: the aliases of {slug!r} are not a list of text"
            )
        teams.append(Team(slug, canonical, tuple(aliases)))
    return teams


def sync_teams(conn: psycopg.Connection, files: dict[str, list[Team]]) -> None:
    """Write the teams and the aliases of the files to the database, and give
    the matches of these leagues their team ids again.

    One transaction. The aliases of a league in the file replace all its
    aliases in the database. Thus an alias that a person removes from the
    file is also removed from the database, and its matches lose the team.

    Raises TeamsError if a slug has another canonical name in the database
    (from the file of another league), or if one alias is a name of two
    teams of one league.
    """
    with conn.transaction():
        for league_code, teams in files.items():
            for team in teams:
                row = conn.execute(
                    """
                    INSERT INTO teams (team_id, canonical_name) VALUES (%s, %s)
                    ON CONFLICT (team_id) DO UPDATE SET team_id = EXCLUDED.team_id
                    RETURNING canonical_name
                    """,
                    (team.team_id, team.canonical_name),
                ).fetchone()
                assert row is not None
                if row[0] != team.canonical_name:
                    raise TeamsError(
                        f"The slug {team.team_id!r} is {row[0]!r} in the database "
                        f"and {team.canonical_name!r} in the file of {league_code}"
                    )

            conn.execute(
                "DELETE FROM team_aliases WHERE league_code = %s", (league_code,)
            )
            for team in teams:
                for alias in (team.canonical_name, *team.aliases):
                    # An alias that is already there gives back its team. The
                    # same team is correct (an alias that is the same as the
                    # canonical name after the key changes). Another team is
                    # a contradiction in the file.
                    row = conn.execute(
                        """
                        INSERT INTO team_aliases (league_code, alias, team_id)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (league_code, alias_key)
                            DO UPDATE SET league_code = EXCLUDED.league_code
                        RETURNING team_id
                        """,
                        (league_code, alias, team.team_id),
                    ).fetchone()
                    assert row is not None
                    if row[0] != team.team_id:
                        raise TeamsError(
                            f"{league_code}: the name {alias!r} is an alias of "
                            f"{row[0]!r} and of {team.team_id!r}"
                        )
            resolve_team_ids(conn, league_code=league_code)
            refresh_coverage(conn, league_code=league_code)


# Give each match the ids of its teams: the team of the alias with the same
# key in the league of the match, or NULL. NULL also replaces an old id whose
# alias is not in the file any more.
_RESOLVE = """
    UPDATE source_matches AS sm
    SET
        home_team_id = (
            SELECT a.team_id FROM team_aliases AS a
            WHERE a.league_code = s.league_code AND a.alias_key = sm.home_team_key
        ),
        away_team_id = (
            SELECT a.team_id FROM team_aliases AS a
            WHERE a.league_code = s.league_code AND a.alias_key = sm.away_team_key
        )
    FROM seasons AS s
    WHERE s.season_id = sm.season_id
"""


def resolve_team_ids(
    conn: psycopg.Connection,
    *,
    league_code: Optional[str] = None,
    run_id: Optional[int] = None,
) -> int:
    """Give the matches the ids of their teams, and give the number of
    matches that the statement changed.

    league_code: only the matches of this league (after a change of its
    aliases). run_id: only the matches of this run (the loader). Give one
    of the two.
    """
    if (league_code is None) == (run_id is None):
        raise ValueError("Give league_code or run_id, not both and not none")
    if run_id is not None:
        cur = conn.execute(_RESOLVE + " AND sm.last_run_id = %s", (run_id,))
    else:
        cur = conn.execute(_RESOLVE + " AND s.league_code = %s", (league_code,))
    return cur.rowcount


def unmatched_names(conn: psycopg.Connection, league_code: str) -> list[UnmatchedName]:
    """Give the names of the matches of a league that have no team, the most
    frequent name first, each with a suggestion from the aliases of the
    league."""
    rows = conn.execute(
        """
        WITH names AS (
            SELECT sm.home_team_raw AS name, s.label, s.start_year
            FROM source_matches AS sm JOIN seasons AS s USING (season_id)
            WHERE s.league_code = %(league)s AND sm.home_team_id IS NULL
            UNION ALL
            SELECT sm.away_team_raw, s.label, s.start_year
            FROM source_matches AS sm JOIN seasons AS s USING (season_id)
            WHERE s.league_code = %(league)s AND sm.away_team_id IS NULL
        )
        SELECT
            name,
            count(*) AS matches,
            (array_agg(label ORDER BY start_year, label))[1] AS first_season,
            (array_agg(label ORDER BY start_year DESC, label DESC))[1] AS last_season
        FROM names
        GROUP BY name
        ORDER BY matches DESC, name
        """,
        {"league": league_code},
    ).fetchall()
    teams_of = dict(
        conn.execute(
            "SELECT alias, team_id FROM team_aliases WHERE league_code = %s",
            (league_code,),
        ).fetchall()
    )
    result = []
    for name, matches, first, last in rows:
        close = get_close_matches(name, list(teams_of), n=1, cutoff=0.6)
        suggestion = (teams_of[close[0]], close[0]) if close else None
        result.append(UnmatchedName(name, matches, (first, last), suggestion))
    return result


def main(argv: Optional[list[str]] = None) -> None:
    """The command line: 'sync', or 'review LEAGUE'."""
    parser = argparse.ArgumentParser(description="The canonical teams")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="write the files to the database")
    review = commands.add_parser("review", help="list the names without a team")
    review.add_argument("league", help="a league code, for example npfl")
    args = parser.parse_args(argv)

    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. Run: uv run --env-file .env python -m ...")

    with psycopg.connect(url, autocommit=True) as conn:
        if args.command == "sync":
            files = read_team_files(load_leagues(str(LEAGUES_FILE)))
            sync_teams(conn, files)
            for league_code, teams in files.items():
                print(f"{league_code}: {len(teams)} teams")
            return
        names = unmatched_names(conn, args.league)
        print(f"{args.league}: {len(names)} names without a team")
        for n in names:
            hint = (
                f"   suggestion: {n.suggestion[0]} (like {n.suggestion[1]!r})"
                if n.suggestion
                else ""
            )
            print(f"{n.matches:6}  {n.name:30}  {n.seasons[0]} to {n.seasons[1]}{hint}")


if __name__ == "__main__":
    main()
