"""
football_txt.py — Write one season in the Football.TXT format of OpenFootball.

The submission files go to the repository openfootball/world (decision 47).
This module writes them in the same form as the files in that repository,
for example africa/ghana/2017_gh1.txt:

    = Ghana | Premier League 2017

    # Date       Sun Feb 12 2017 - Sun Oct 22 2017 (252d)
    # Teams      16
    # Matches    240
    # Source     https://www.rsssf.org/tablesg/gha2017.html


    ▪ Matchday 1
      Sun Feb 12 2017
        15:00  Aduana FC        v Ashanti Gold SC  1-0 (0-0)
               Medeama SC       v Tema Youth FC    3-0 [awarded]

The rules of the format:
    - A date line applies to all the match lines below it. The parser does
      not clear the last date on a new round line. Thus a match without a
      date can be a match line only when it is in a named round before the
      first date line. An undated match after a date line, or without a
      round name, gets a '# No date' comment line in the header.
    - The year is on the first date line and on each date line where the
      year changes.
    - A season with more than one stage has the stage in each round line,
      for example '▪ Championship, Matchday 1'. The stages are in the
      sequence of their first match.
    - A match that is not played or awarded gets a '# Left out' comment
      line in the header (decision 45).
    - A team name has no brackets: the parser of OpenFootball reads
      brackets after a team as the goal scorers. 'Olympic Club
      (Alexandria)' becomes 'Olympic Club Alexandria' (team_name()).
"""

import re
from collections.abc import Sequence
from datetime import date, time

from african_football.models.source_match import MatchStatus, SourceMatch

# The width of the time column: '    15:00  ' or 11 spaces.
TIME_COLUMN = 11

# The brackets of a team name, with the space in front.
_BRACKETS = re.compile(r"\s*\(([^()]*)\)")


def heading_title(league_name: str, country: str, label: str) -> str:
    """Give the text of the heading line, without the '= '.

    The country is in front, as in the files of openfootball/world. A
    league name that starts with the country name loses that part:
    'Ghana Premier League' becomes 'Ghana | Premier League 2017'.

    Args:
        league_name: The league name from leagues.yaml.
        country:     The country slug, for example 'south-africa'.
        label:       The season label, for example '2024/2025'.
    """
    country_name = country.replace("-", " ").title()
    name = league_name
    prefix = country_name + " "
    if name.lower().startswith(prefix.lower()):
        # The league name gives the spelling of the country: 'DR Congo
        # Linafoot' gives 'DR Congo', not 'Dr Congo'.
        country_name = name[: len(prefix) - 1]
        name = name[len(prefix) :]
    return f"{country_name} | {name} {label}"


def team_name(name: str) -> str:
    """Give the team name without brackets: 'Olympic Club (Alexandria)'
    becomes 'Olympic Club Alexandria'. The canonical name does not change;
    only the text of the file."""
    return " ".join(_BRACKETS.sub(r" \1", name).split())


def match_score(match: SourceMatch) -> str:
    """Give the result text of a match line.

    Examples: '2-1 (1-0)', '2-1', '3-0 [awarded]', '1-1, 4-5 pen'. The
    sources do not tell if a shootout came after extra time, thus the
    text has no 'aet'.
    """
    if match.home_goals is None or match.away_goals is None:
        return "[awarded]" if match.status is MatchStatus.AWARDED else ""
    score = f"{match.home_goals}-{match.away_goals}"
    if match.pen_home is not None and match.pen_away is not None:
        return f"{score}, {match.pen_home}-{match.pen_away} pen"
    if match.ht_home is not None and match.ht_away is not None:
        score += f" ({match.ht_home}-{match.ht_away})"
    if match.status is MatchStatus.AWARDED:
        score += " [awarded]"
    return score


def round_label(round_name: str | None) -> str | None:
    """Give the round text: 'Round 5' becomes 'Matchday 5'. Other names
    (for example 'Final') do not change."""
    if round_name is None:
        return None
    if round_name.lower().startswith("round "):
        return "Matchday " + round_name.split()[-1]
    return round_name


# English abbreviations keep OpenFootball dates independent of the OS locale.
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = (
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _long_date(day: date) -> str:
    """'Sun Feb 12 2017', as in the '# Date' line of OpenFootball."""
    return (
        f"{_WEEKDAYS[day.weekday()]} {_MONTHS[day.month]} {day.day:02d} {day.year:04d}"
    )


def _date_line(day: date, with_year: bool) -> str:
    """'  Sun Feb 12 2017' or '  Mon Feb 13': the day has no leading zero."""
    text = f"  {_WEEKDAYS[day.weekday()]} {_MONTHS[day.month]} {day.day}"
    return f"{text} {day.year:04d}" if with_year else text


# A stage name that is only the heading of the RSSSF page: a country and a
# season, for example 'Egypt 2008/09' or "Côte d'Ivoire 2019/20".
_HEADING_STAGE = re.compile(r"^[^\W\d_](?:[^\W\d_]|[' .-])* \d{4}(?:/\d{2}|/\d{4})?$")
REGULAR_SEASON = "Regular Season"


def stage_name(stage: str | None) -> str | None:
    """Give the stage name for the file.

    A stage name that is the heading of the page (a country and a season)
    becomes 'Regular Season', the name of openfootball/world for the main
    stage (decision 47).
    """
    if stage and stage[0].isupper() and _HEADING_STAGE.match(stage):
        return REGULAR_SEASON
    return stage


def _stages(
    matches: Sequence[SourceMatch],
) -> list[tuple[str | None, list[SourceMatch]]]:
    """Put the matches into stages. The stages are in the sequence of their
    first match date; a stage without dates is last, in page sequence."""
    groups: dict[str | None, list[SourceMatch]] = {}
    for match in matches:
        groups.setdefault(stage_name(match.stage), []).append(match)

    def first_day(item: tuple[str | None, list[SourceMatch]]) -> date:
        days = [m.match_date for m in item[1] if m.match_date is not None]
        return min(days) if days else date.max

    return sorted(groups.items(), key=first_day)


def _rounds(
    matches: Sequence[SourceMatch],
) -> list[tuple[str | None, list[SourceMatch]]]:
    """Put the matches of a stage into rounds. If all rounds have a number,
    the rounds are in number sequence. If not, they are in the sequence of
    their first match date."""
    groups: dict[str | None, list[SourceMatch]] = {}
    numbers: dict[str | None, int | None] = {}
    for match in matches:
        groups.setdefault(match.round_name, []).append(match)
        numbers.setdefault(match.round_name, match.round_number)

    items = list(groups.items())
    if all(numbers[name] is not None for name, _ in items):
        return sorted(items, key=lambda item: numbers[item[0]] or 0)

    def first_day(item: tuple[str | None, list[SourceMatch]]) -> date:
        days = [m.match_date for m in item[1] if m.match_date is not None]
        return min(days) if days else date.max

    return sorted(items, key=first_day)


def _dated_sort_key(match: SourceMatch) -> tuple[date, bool, time]:
    """Give the sort key for a match that has a date."""
    if match.match_date is None:
        raise ValueError("Dated match is missing match_date")
    return (
        match.match_date,
        match.kickoff_local is None,
        match.kickoff_local or time.min,
    )


def _match_line(
    match: SourceMatch, home_width: int, away_width: int, *, show_time: bool
) -> str:
    """Format one Football.TXT match line."""
    kickoff = (
        f"    {match.kickoff_local.strftime('%H:%M')}  "
        if show_time and match.kickoff_local is not None
        else " " * TIME_COLUMN
    )
    line = (
        f"{kickoff}{match.home_team_raw:<{home_width}} v "
        f"{match.away_team_raw:<{away_width}}  {match_score(match)}"
    )
    return line.rstrip()


def render_season(
    title: str,
    matches: Sequence[SourceMatch],
    left_out: Sequence[SourceMatch] = (),
    sources: Sequence[str] = (),
) -> str:
    """Give the Football.TXT text of one season.

    Args:
        title:    The heading text (heading_title()).
        matches:  The played and awarded matches, in page sequence.
        left_out: The other matches (for example cancelled matches). Each
                  one gets a '# Left out' comment line.
        sources:  The URLs of the source pages. Each one gets a '# Source'
                  line.

    Returns:
        The text of the file, with a newline at the end.
    """
    matches = [
        m.model_copy(
            update={
                "home_team_raw": team_name(m.home_team_raw),
                "away_team_raw": team_name(m.away_team_raw),
            }
        )
        for m in matches
    ]
    left_out = [
        m.model_copy(
            update={
                "home_team_raw": team_name(m.home_team_raw),
                "away_team_raw": team_name(m.away_team_raw),
            }
        )
        for m in left_out
    ]

    date_seen = False
    round_blocks: list[
        tuple[str | None, str | None, list[SourceMatch], list[SourceMatch]]
    ] = []
    emitted_stages: list[tuple[str | None, list[SourceMatch]]] = []
    emitted: list[SourceMatch] = []
    no_date_ids: set[int] = set()

    for stage, stage_matches in _stages(matches):
        stage_emitted: list[SourceMatch] = []
        for round_name, round_matches in _rounds(stage_matches):
            round_undated = [m for m in round_matches if m.match_date is None]
            round_dated = [m for m in round_matches if m.match_date is not None]
            # OpenFootball keeps the previous date across round headings.
            # Emit undated matches only inside a named round before the first date line.
            emit_undated: list[SourceMatch] = []
            if not date_seen and round_name is not None and round_undated:
                emit_undated = round_undated
            else:
                no_date_ids.update(id(m) for m in round_undated)

            if round_dated:
                date_seen = True

            if emit_undated or round_dated:
                round_blocks.append((stage, round_name, emit_undated, round_dated))
                stage_emitted.extend(emit_undated)
                stage_emitted.extend(round_dated)
        if stage_emitted:
            emitted_stages.append((stage, stage_emitted))
            emitted.extend(stage_emitted)

    no_date = [m for m in matches if id(m) in no_date_ids]
    several_stages = len(emitted_stages) > 1

    teams = {m.home_team_raw for m in matches} | {m.away_team_raw for m in matches}
    home_width = max((len(m.home_team_raw) for m in emitted), default=0)
    away_width = max((len(m.away_team_raw) for m in emitted), default=0)

    lines = [f"= {title}", ""]
    days = [m.match_date for m in emitted if m.match_date is not None]
    if days:
        first, last = min(days), max(days)
        lines.append(
            f"# Date       {_long_date(first)} - {_long_date(last)} "
            f"({(last - first).days}d)"
        )
    lines.append(f"# Teams      {len(teams)}")
    lines.append(f"# Matches    {len(emitted)}")
    if several_stages:
        counts = "  ".join(f"{name} ({len(group)})" for name, group in emitted_stages)
        lines.append(f"# Stages     {counts}")
    lines.extend(f"# Source     {url}" for url in sources)
    for match in no_date:
        lines.append(
            f"# No date    {match.home_team_raw} v {match.away_team_raw}  "
            f"{match_score(match)}".rstrip()
        )
    for match in left_out:
        day = match.match_date.isoformat() if match.match_date else "no date"
        lines.append(
            f"# Left out   {match.home_team_raw} v {match.away_team_raw}  "
            f"{day} ({match.status.value})"
        )
    lines.extend(["", ""])

    last_year: int | None = None
    for stage, round_name, emit_undated, round_dated in round_blocks:
        label = round_label(round_name)
        if several_stages and stage:
            header = f"{stage}, {label}" if label else stage
        else:
            header = label
        if header:
            lines.append(f"▪ {header}")

        for match in emit_undated:
            lines.append(_match_line(match, home_width, away_width, show_time=False))

        ordered = sorted(round_dated, key=_dated_sort_key)
        last_day: date | None = None
        for match in ordered:
            day = match.match_date
            if day is None:
                raise ValueError("Kept match is missing match_date")
            if day != last_day:
                lines.append(_date_line(day, with_year=day.year != last_year))
                last_day, last_year = day, day.year
            lines.append(_match_line(match, home_width, away_width, show_time=True))
        lines.append("")

    return "\n".join(lines).rstrip("\n") + "\n"
