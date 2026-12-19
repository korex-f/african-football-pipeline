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

An alias is for all seasons, unless the file gives a first season (from) or
a last season (to), as season labels, both included (decision 34):

      aliases:
        - Spurs
        - {name: Cape Town Spurs, from: 2020/2021}

The canonical name has the keys canonical_from and canonical_to for the same
purpose. The same name can be in two teams of a league if their seasons do
not overlap.

A name of a match gets a team id only if it is the same as an alias of its
league (or the canonical name) in the season of the match, after these
changes: lower case, no spaces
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
import re
import sys
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Optional, Union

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
class Alias:
    """
    A name of a club that is for some seasons only (decision 34).

    name:        the name, as the source writes it.
    from_season: the label of the first season of the name, for example
                 '2020/2021', or None (no limit).
    to_season:   the label of the last season of the name, or None.
                 Both seasons are included.
    """

    name: str
    from_season: Optional[str] = None
    to_season: Optional[str] = None


@dataclass(frozen=True)
class Team:
    """
    One club of a file of canonical teams.

    team_id:        the slug, for example 'enyimba'.
    canonical_name: the name that the pipeline shows, for example
                    'Enyimba FC'.
    aliases:        the other names of the club in this league. A plain
                    text is a name for all seasons. An Alias can have a
                    first and a last season.
    canonical_from, canonical_to:
                    the seasons of the canonical name, as for an Alias.
                    Needed when another club of the league used this name
                    in other seasons. None: all seasons.
    """

    team_id: str
    canonical_name: str
    aliases: tuple[Union[str, Alias], ...]
    canonical_from: Optional[str] = None
    canonical_to: Optional[str] = None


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
        teams = parse_team_file(path)
        for team in teams:
            known = names.setdefault(team.team_id, (team.canonical_name, path.name))
            if known[0] != team.canonical_name:
                raise TeamsError(
                    f"The slug {team.team_id!r} is {known[0]!r} in {known[1]} "
                    f"and {team.canonical_name!r} in {path.name}"
                )
        check_aliases(league.code, teams)
        files[league.code] = teams
    return files


_SEASON_LABEL = re.compile(r"(\d{4})(?:/\d{2,4})?")

# The seasons of one name, as start years: (first, last), None for no limit.
_Years = tuple[Optional[int], Optional[int]]


def season_start_year(label: str) -> int:
    """Give the start year of a season label: '2020/2021' and '2020' give
    2020. This is the number of seasons.start_year.

    Raises TeamsError if the label has another form.
    """
    found = _SEASON_LABEL.fullmatch(label.strip())
    if found is None:
        raise TeamsError(f"{label!r} is not a season label (for example 2020/2021)")
    return int(found.group(1))


def _years(first: Optional[str], last: Optional[str]) -> _Years:
    """Give the start years of two optional season labels."""
    low = None if first is None else season_start_year(first)
    high = None if last is None else season_start_year(last)
    if low is not None and high is not None and low > high:
        raise TeamsError(f"The first season {first!r} is after the last {last!r}")
    return low, high


def alias_rows(team: Team) -> list[tuple[str, _Years]]:
    """Give each name of a team (the canonical name first) with its years.

    Raises TeamsError if a season label is not correct.
    """
    rows = [(team.canonical_name, _years(team.canonical_from, team.canonical_to))]
    for alias in team.aliases:
        if isinstance(alias, str):
            rows.append((alias, (None, None)))
        else:
            rows.append((alias.name, _years(alias.from_season, alias.to_season)))
    return rows


def _overlap(a: _Years, b: _Years) -> bool:
    """True if two ranges of start years have a season in common."""
    return (a[0] is None or b[1] is None or a[0] <= b[1]) and (
        b[0] is None or a[1] is None or b[0] <= a[1]
    )


def name_key(name: str) -> str:
    """Give the key of a name, as the database makes it (migration 003)."""
    return " ".join(name.split()).lower()


def check_aliases(league_code: str, teams: list[Team]) -> None:
    """Check the names of one league, before the database sees them.

    The same name can be in two teams only if their seasons do not overlap.
    The same name twice in one team is correct only with the same seasons
    (the canonical name is often also an alias).

    Raises TeamsError at the first name that breaks a rule.
    """
    seen: dict[str, list[tuple[str, _Years, str]]] = {}
    for team in teams:
        for name, years in alias_rows(team):
            earlier = seen.setdefault(name_key(name), [])
            if any(t == team.team_id and y == years for t, y, _ in earlier):
                continue  # the same name and seasons twice: one row
            for team_id, other_years, other_name in earlier:
                if _overlap(years, other_years):
                    raise TeamsError(
                        f"{league_code}: the name {name!r} is an alias of "
                        f"{team_id!r} (as {other_name!r}) and of "
                        f"{team.team_id!r} in the same season"
                    )
            earlier.append((team.team_id, years, name))


def parse_team_file(path: Path) -> list[Team]:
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
        if not isinstance(aliases, list):
            raise TeamsError(f"{path.name}: the aliases of {slug!r} are not a list")
        parsed = tuple(_parse_alias(path, slug, alias) for alias in aliases)
        first = _label(path, slug, entry.get("canonical_from"))
        last = _label(path, slug, entry.get("canonical_to"))
        teams.append(Team(slug, canonical, parsed, first, last))
    return teams


def _label(path: Path, slug: str, value: object) -> Optional[str]:
    """Read an optional season label of a file. A year without quotes is a
    number in YAML, thus it also gives a label."""
    if value is None:
        return None
    label = str(value)
    try:
        season_start_year(label)
    except TeamsError as error:
        raise TeamsError(f"{path.name}: {slug!r}: {error}") from None
    return label


def _parse_alias(path: Path, slug: str, alias: object) -> Union[str, Alias]:
    """Read one alias: a text, or a mapping with 'name', 'from' and 'to'."""
    if isinstance(alias, str):
        return alias
    if (
        not isinstance(alias, dict)
        or not isinstance(alias.get("name"), str)
        or not set(alias) <= {"name", "from", "to"}
    ):
        raise TeamsError(
            f"{path.name}: an alias of {slug!r} is text, or a mapping with "
            f"'name' and the optional 'from' and 'to'"
        )
    first = _label(path, slug, alias.get("from"))
    last = _label(path, slug, alias.get("to"))
    try:
        _years(first, last)
    except TeamsError as error:
        raise TeamsError(f"{path.name}: {slug!r}: {error}") from None
    return Alias(alias["name"], first, last)


def sync_teams(conn: psycopg.Connection, files: dict[str, list[Team]]) -> None:
    """Write the teams and the aliases of the files to the database, and give
    the matches of these leagues their team ids again.

    One transaction. The aliases of a league in the file replace all its
    aliases in the database. Thus an alias that a person removes from the
    file is also removed from the database, and its matches lose the team.

    A canonical name change updates the teams row when no other league outside
    ``files`` still references that slug in team_aliases. Raises TeamsError if
    a slug has another canonical name in another league, or if one alias is a
    name of two teams of one league in the same season (check_aliases). The
    database has the same alias rule as an exclusion constraint (migration 004).
    """
    canonical_by_id: dict[str, tuple[str, str]] = {}
    for league_code, teams in files.items():
        check_aliases(league_code, teams)
        for team in teams:
            known = canonical_by_id.setdefault(
                team.team_id, (team.canonical_name, league_code)
            )
            if known[0] != team.canonical_name:
                raise TeamsError(
                    f"The slug {team.team_id!r} is {known[0]!r} in {known[1]} "
                    f"and {team.canonical_name!r} in {league_code}"
                )
    synced_leagues = list(files)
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
                if row is None:
                    raise RuntimeError(
                        f"INSERT INTO teams returned no row for {team.team_id}"
                    )
                if row[0] != team.canonical_name:
                    other = conn.execute(
                        """
                        SELECT league_code FROM team_aliases
                        WHERE team_id = %s AND NOT (league_code = ANY(%s))
                        LIMIT 1
                        """,
                        (team.team_id, synced_leagues),
                    ).fetchone()
                    if other is not None:
                        raise TeamsError(
                            f"The slug {team.team_id!r} is {row[0]!r} in the "
                            f"database (used by {other[0]}) and "
                            f"{team.canonical_name!r} in the file of "
                            f"{league_code}"
                        )
                    conn.execute(
                        "UPDATE teams SET canonical_name = %s WHERE team_id = %s",
                        (team.canonical_name, team.team_id),
                    )

            conn.execute(
                "DELETE FROM team_aliases WHERE league_code = %s", (league_code,)
            )
            written: set[tuple[str, str, _Years]] = set()
            for team in teams:
                for alias, years in alias_rows(team):
                    # The same name and seasons twice in one team (an alias
                    # that is the canonical name after the key changes) is
                    # one row. check_aliases already refused two teams with
                    # one name in one season.
                    once = (team.team_id, name_key(alias), years)
                    if once in written:
                        continue
                    written.add(once)
                    conn.execute(
                        """
                        INSERT INTO team_aliases (
                            league_code, alias, team_id,
                            from_start_year, to_start_year
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (league_code, alias, team.team_id, years[0], years[1]),
                    )
            resolve_team_ids(conn, league_code=league_code)
            refresh_coverage(conn, league_code=league_code)


# Give each match the ids of its teams: the team of the alias with the same
# key in the league of the match, whose seasons contain the season of the
# match (a missing limit is no limit), or NULL. At most one alias fits
# (migration 004). NULL also replaces an old id whose alias is not in the
# file any more, or is not for this season.
_RESOLVE = """
    UPDATE source_matches AS sm
    SET
        home_team_id = (
            SELECT a.team_id FROM team_aliases AS a
            WHERE a.league_code = s.league_code AND a.alias_key = sm.home_team_key
              AND (a.from_start_year IS NULL OR a.from_start_year <= s.start_year)
              AND (a.to_start_year IS NULL OR a.to_start_year >= s.start_year)
        ),
        away_team_id = (
            SELECT a.team_id FROM team_aliases AS a
            WHERE a.league_code = s.league_code AND a.alias_key = sm.away_team_key
              AND (a.from_start_year IS NULL OR a.from_start_year <= s.start_year)
              AND (a.to_start_year IS NULL OR a.to_start_year >= s.start_year)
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
