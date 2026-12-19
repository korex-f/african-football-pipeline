"""
standings.py — Read the stored Soccerway standings page (the final tables).

This module does not use a browser or the network, as parser.py. The
adapter gets the page (adapter.py) and keeps it in the raw store.

The standings page of a season has the same address as its results page,
with '/standings/' in place of '/results/'. Soccerway then redirects to
'.../standings/<season id>/standings/overall/'. The page opens on the
'Overall' table: no click is necessary. All the rows are in the HTML.

Selectors: the same rules as parser.py. Only 'ui-table*', 'table__*' and
'tableCell*' classes, without a build hash.

parse_standings_page() reads the page and gives one SourceTableRow for each
row of each table:

    - A page has one '.ui-table' for each table. The header cell of the
      team column gives the stage. The text 'Team' means one table with no
      name: the caller gives the stage in default_stage. Other text, for
      example 'Group A', is the stage.
    - The 'title' of the rank cell is the qualification or relegation text.
      The 'title' of the element around the points is a points deduction.
      Both go to the note of the row.
    - The goal difference and the form cells are not read. The
      SourceTableRow model checks won + drawn + lost against played.

Errors: a row that the parser cannot read gives a ValueError with the
season, the stage, the row number and the team. A ValidationError of
SourceTableRow is also changed to a ValueError with the same context.
"""

from bs4 import BeautifulSoup
from bs4.element import Tag
from pydantic import ValidationError

from african_football.models.source_table import SourceTableRow
from african_football.sources.soccerway.parser import SOURCE_NAME

STANDINGS_NAME = "standings.html"

# The browser waits for this selector: a row of a table.
STANDINGS_ROW = ".ui-table__row"

# Table
TABLE = ".ui-table"
TABLE_STAGE = ".table__headerCell--participant"
TABLE_ROW = ".ui-table__body > .ui-table__row"

# Row
ROW_RANK = ".tableCellRank"
ROW_TEAM = ".tableCellParticipant__name"
ROW_VALUES = ".table__cell--value"
ROW_POINTS = ".table__cell--points"

# The text of the header cell of a table that has no name.
UNNAMED_STAGE = "Team"

# Seven value cells: played, won, drawn, lost, goals 'for:against',
# goal difference, points.
VALUE_COUNT = 7


def standings_url(results_url: str) -> str:
    """Give the address of the standings page of a season.

    Args:
        results_url: The results page of the season (SeasonRecord.url), for
            example 'https://ng.soccerway.com/ghana/premier-league-2017/results/'.

    Returns:
        The same address with '/standings/' in place of the last '/results/'.

    Raises:
        ValueError: The address does not end with '/results/'.
    """
    if not results_url.endswith("/results/"):
        raise ValueError(f"Not a Soccerway results page: {results_url}")
    return results_url.removesuffix("/results/") + "/standings/"


def _title(tag: Tag | None) -> str:
    """Give the 'title' attribute of a tag, or '' if there is none."""
    if tag is None:
        return ""
    title = tag.get("title")
    return title.strip() if isinstance(title, str) else ""


def _parse_row(
    row: Tag, *, league_code: str, season: str, stage: str, row_number: int
) -> SourceTableRow:
    """Read one row of a table.

    Raises:
        ValueError: A cell is missing, a number is not valid, or the
            SourceTableRow model does not accept the values. The row is not
            read in the last case.
    """
    team_raw = ""
    try:
        rank = row.select_one(ROW_RANK)
        team = row.select_one(ROW_TEAM)
        if rank is None or team is None:
            raise ValueError("rank or team cell is missing")
        team_raw = team.get_text(strip=True)

        values = [v.get_text(strip=True) for v in row.select(ROW_VALUES)]
        if len(values) != VALUE_COUNT:
            raise ValueError(f"{len(values)} value cells, not {VALUE_COUNT}")
        played, won, drawn, lost, goals, _goal_diff, points = values
        goals_for, separator, goals_against = goals.partition(":")
        if not separator:
            raise ValueError(f"goals '{goals}' has no ':'")

        points_cell = row.select_one(ROW_POINTS)
        notes = [_title(rank), _title(points_cell.parent if points_cell else None)]
        return SourceTableRow(
            source=SOURCE_NAME,
            league_code=league_code,
            season=season,
            stage=stage,
            row_number=row_number,
            position=int(rank.get_text(strip=True).rstrip(".")),
            team_raw=team_raw,
            played=int(played),
            won=int(won),
            drawn=int(drawn),
            lost=int(lost),
            goals_for=int(goals_for),
            goals_against=int(goals_against),
            points=int(points),
            note="; ".join(n for n in notes if n) or None,
        )
    except (ValueError, ValidationError) as error:
        raise ValueError(
            f"Soccerway standings {season}, stage '{stage}', row {row_number}, "
            f"team '{team_raw}': {error}"
        ) from error


def parse_standings_page(
    html: str, *, league_code: str, season: str, default_stage: str
) -> list[SourceTableRow]:
    """Read the standings page of a season.

    Args:
        html: The HTML text of the standings page.
        league_code: The league code from leagues.yaml.
        season: The season label, for example '2023/2024'.
        default_stage: The stage of a table that has no name (the header
            text is 'Team'). The adapter gives the league name.

    Returns:
        The rows of all the tables, in page order. The row_number starts at
        1 in each table. A page with no table gives an empty list.

    Raises:
        ValueError: A row cannot be read. The message has the season, the
            stage, the row number and the team.
    """
    soup = BeautifulSoup(html, "html.parser")
    rows: list[SourceTableRow] = []
    used_stages: set[str] = set()
    for table in soup.select(TABLE):
        header = table.select_one(TABLE_STAGE)
        header_text = header.get_text(strip=True) if header else UNNAMED_STAGE
        base_stage = default_stage if header_text == UNNAMED_STAGE else header_text
        stage = base_stage
        suffix = 2
        while stage in used_stages:
            stage = f"{base_stage} ({suffix})"
            suffix += 1
        used_stages.add(stage)
        for row_number, row in enumerate(table.select(TABLE_ROW), start=1):
            rows.append(
                _parse_row(
                    row,
                    league_code=league_code,
                    season=season,
                    stage=stage,
                    row_number=row_number,
                )
            )
    return rows
