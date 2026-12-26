"""
parser.py: parse Global Sports Archive (GSA) HTML pages.

This module does not use the network. It reads stored HTML from:

    - competition pages: metadata (competition_id, round_key, weeks, stage,
      and season dropdown links) and standings tables.
    - gameweek widget fragments: match rows with dates, kick-off times,
      team names, and full-time scores.
    - match detail pages: halftime scores from the timeline period label.
"""

import json
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, time
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from bs4.element import Tag
from pydantic import ValidationError

from african_football.config.config_loader import parse_season_label
from african_football.models.season_model import season_label
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.models.source_table import SourceTableRow
from african_football.sources.gsa.http import BASE_URL

SOURCE_NAME = "gsa"

_DATE_DMY_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")
_DATE_URL_RE = re.compile(r"/match/(\d{4})-(\d{2})-(\d{2})/")
_TIME_HM_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
_SCORE_RE = re.compile(r"(\d+)\s*[:\-]\s*(\d+)")
_PURE_SCORE_RE = re.compile(r"^(\d+)\s*[:\-]\s*(\d+)$")
_HALF_SCORE_RE = re.compile(r"^\s*1st\s+half\b.*?(\d+)\s*[\-:]\s*(\d+)\s*$", re.I)
_SEASON_SPLIT_RE = re.compile(r"\b(\d{4})\s*[/\-]\s*(\d{4})\b")
_SEASON_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_TEAM_NOTE_RE = re.compile(r"^(.*?)\s*\(([A-Za-z0-9]{1,6})\)$")
_COMP_ID_URL_RE = re.compile(r"/competition/(?:[^/]+/)*(\d+)/?$")

_STATUS_PATTERNS: tuple[tuple[MatchStatus, re.Pattern[str]], ...] = (
    (MatchStatus.POSTPONED, re.compile(r"\b(postponed|postp|ppd)\b", re.I)),
    (MatchStatus.CANCELLED, re.compile(r"\b(cancell?ed|canc)\b", re.I)),
    (
        MatchStatus.AWARDED,
        re.compile(r"\b(awarded|awd|walkover|forfeit|w/o)\b", re.I),
    ),
    (MatchStatus.ABANDONED, re.compile(r"\b(abandoned|aban|abd)\b", re.I)),
)

_GENERIC_STANDING_TITLES = {"standings", "table", "tables"}


@dataclass(frozen=True)
class SeasonLink:
    """One season entry extracted from a GSA competition dropdown.

    Attributes:
        label:          Normalized season label, for example '2025/2026'.
        url:            Full competition URL for the season.
        competition_id: GSA competition ID for the season, if present.
    """

    label: str
    url: str
    competition_id: str | None = None


@dataclass(frozen=True)
class CompetitionMeta:
    """Metadata extracted from a GSA competition page.

    Attributes:
        competition_id: GSA competition identifier (data-competition_id).
        round_key:      GSA round key (data-round_key or prefix of week key).
        weeks:          Mapping of sub-round key to gameweek number.
        stage:          Stage title text, for example 'Regular Season'.
        seasons:        Season links found in the season dropdown.
        sport:          Sport slug, for example 'soccer'.
        current_season: Normalized label of the current page season, if known.
    """

    competition_id: str | None
    round_key: str | None
    weeks: dict[str, int]
    stage: str | None
    seasons: tuple[SeasonLink, ...]
    sport: str = "soccer"
    current_season: str | None = None


def _clean_text(text: str) -> str:
    """Replace non-breaking spaces and collapse repeated whitespace."""
    return " ".join(text.replace("\xa0", " ").split())


def _attr_str(tag: Tag | None, name: str) -> str | None:
    """Return a non-empty string attribute value from a tag, or None."""
    if tag is None:
        return None
    value = tag.get(name)
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _parse_season_label(text: str) -> str | None:
    """Extract a normalized season label from text, or return None."""
    cleaned = _clean_text(text)
    match = _SEASON_SPLIT_RE.search(cleaned)
    if match:
        start_year, end_year = int(match.group(1)), int(match.group(2))
        if end_year == start_year + 1:
            return season_label(start_year, end_year)
    match = _SEASON_YEAR_RE.search(cleaned)
    if match:
        year = int(match.group(1))
        return season_label(year, year)
    return None


def _parse_weeks(raw: str | None) -> dict[str, int]:
    """Parse the data-weeks JSON attribute into a sub-round-key map."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    weeks: dict[str, int] = {}
    for key, value in parsed.items():
        if not isinstance(key, str) or not key.strip():
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            weeks[key.strip()] = value
        elif isinstance(value, str) and value.strip().isdigit():
            weeks[key.strip()] = int(value.strip())
    return weeks


def _extract_seasons(soup: BeautifulSoup) -> tuple[SeasonLink, ...]:
    """Extract season links from the GSA competition dropdown."""
    seasons: list[SeasonLink] = []
    seen_labels: set[str] = set()
    for item in soup.select(".gsa-comp-dropdown__list-item"):
        link = item.select_one("a[href*='/competition/']")
        if link is None:
            continue
        href = _attr_str(link, "href")
        if href is None:
            continue
        label_text = _clean_text(link.get_text(" ", strip=True))
        if not (
            _SEASON_SPLIT_RE.fullmatch(label_text)
            or re.fullmatch(r"(19\d{2}|20\d{2})", label_text)
        ):
            continue
        label = _parse_season_label(label_text)
        if label is None or label in seen_labels:
            continue
        full_url = urljoin(BASE_URL, href)
        comp_id = _attr_str(item, "data-value")
        if comp_id is None:
            id_match = _COMP_ID_URL_RE.search(full_url)
            comp_id = id_match.group(1) if id_match else None
        seen_labels.add(label)
        seasons.append(SeasonLink(label=label, url=full_url, competition_id=comp_id))
    return tuple(seasons)


def parse_competition_meta(html: str) -> CompetitionMeta:
    """Read competition metadata and season links from a competition page."""
    soup = BeautifulSoup(html, "html.parser")
    calendar = soup.select_one(".gsa-comp-calendar[data-competition_id]")
    round_title = soup.select_one(
        ".gsa-widget-match-competition-list__rounds-item__title"
    )
    fallback_widget = soup.select_one("[data-competition_id]")

    competition_id = (
        _attr_str(calendar, "data-competition_id")
        or _attr_str(round_title, "data-competition_id")
        or _attr_str(fallback_widget, "data-competition_id")
    )
    sport = (
        _attr_str(calendar, "data-sport")
        or _attr_str(round_title, "data-sport")
        or _attr_str(fallback_widget, "data-sport")
        or "soccer"
    )
    weeks = _parse_weeks(_attr_str(calendar, "data-weeks"))
    round_key = _attr_str(round_title, "data-round_key")
    if round_key is None:
        current = _attr_str(calendar, "data-current")
        if current and "_" in current:
            round_key = current.split("_", 1)[0]
        elif weeks:
            first_key = next(iter(weeks))
            if "_" in first_key:
                round_key = first_key.split("_", 1)[0]

    stage = _clean_text(round_title.get_text(" ", strip=True)) if round_title else None
    if stage == "":
        stage = None

    title_text = soup.title.get_text(" ", strip=True) if soup.title else ""
    current_season = _parse_season_label(title_text)
    seasons = _extract_seasons(soup)

    return CompetitionMeta(
        competition_id=competition_id,
        round_key=round_key,
        weeks=weeks,
        stage=stage,
        seasons=seasons,
        sport=sport,
        current_season=current_season,
    )


def _parse_match_date(date_text: str, href: str | None) -> date | None:
    """Parse DD.MM.YYYY date text, falling back to YYYY-MM-DD in match URL."""
    match = _DATE_DMY_RE.match(date_text)
    if match:
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            return date(year, month, day)
        except ValueError:
            return None
    if href:
        url_match = _DATE_URL_RE.search(href)
        if url_match:
            year, month, day = (
                int(url_match.group(1)),
                int(url_match.group(2)),
                int(url_match.group(3)),
            )
            try:
                return date(year, month, day)
            except ValueError:
                return None
    return None


def _parse_team_name(row: Tag, selector: str) -> str:
    """Extract the full team name from one side of a match row."""
    team_el = row.select_one(selector)
    if team_el is None:
        return ""
    name_el = team_el.select_one(".gsa-match-row__name--full") or team_el.select_one(
        ".gsa-match-row__name"
    )
    if name_el is None:
        return ""
    return _clean_text(name_el.get_text(" ", strip=True))


def _parse_score_state(
    score_el: Tag | None,
    match_date: date | None,
) -> tuple[int | None, int | None, time | None, MatchStatus]:
    """Read score, kick-off time, and MatchStatus from a match score element."""
    if score_el is None:
        return None, None, None, MatchStatus.UNKNOWN

    # Live matches show an in-progress score inside .gsa-match-playing.
    if score_el.select_one(".gsa-match-playing") is not None:
        return None, None, None, MatchStatus.UNKNOWN

    text = _clean_text(score_el.get_text(" ", strip=True))
    if not text:
        return None, None, None, MatchStatus.UNKNOWN

    score_match = _SCORE_RE.search(text)
    for status, pattern in _STATUS_PATTERNS:
        if pattern.search(text):
            if status in (MatchStatus.POSTPONED, MatchStatus.CANCELLED):
                return None, None, None, status
            if score_match:
                return (
                    int(score_match.group(1)),
                    int(score_match.group(2)),
                    None,
                    status,
                )
            return None, None, None, status

    time_match = _TIME_HM_RE.match(text)
    if time_match:
        hour, minute = int(time_match.group(1)), int(time_match.group(2))
        if match_date is not None and 0 <= hour <= 23 and 0 <= minute <= 59:
            return None, None, time(hour, minute), MatchStatus.UNKNOWN
        return None, None, None, MatchStatus.UNKNOWN

    pure_score = _PURE_SCORE_RE.match(text)
    if pure_score:
        return (
            int(pure_score.group(1)),
            int(pure_score.group(2)),
            None,
            MatchStatus.PLAYED,
        )

    if score_el.select_one(".gsa-match-played") is not None and score_match:
        return (
            int(score_match.group(1)),
            int(score_match.group(2)),
            None,
            MatchStatus.PLAYED,
        )

    return None, None, None, MatchStatus.UNKNOWN


def parse_matches(
    html: str,
    *,
    league_code: str,
    season: str,
    timezone: str,
    source_url: str | None = None,
    stage: str | None = None,
    round_name: str | None = None,
    round_number: int | None = None,
    raw_documents: tuple[str, ...] = (),
) -> list[SourceMatch]:
    """Parse match rows from a GSA competition page or gameweek fragment."""
    soup = BeautifulSoup(html, "html.parser")
    matches: list[SourceMatch] = []
    for row in soup.select("a.gsa-match-row[data-match_id]"):
        match_id = _attr_str(row, "data-match_id")
        if match_id is None:
            continue
        href = _attr_str(row, "href")
        match_url = urljoin(BASE_URL, href) if href else source_url

        home_team = _parse_team_name(row, ".gsa-match-row__team--a")
        away_team = _parse_team_name(row, ".gsa-match-row__team--b")
        if not home_team or not away_team or home_team == away_team:
            continue

        date_el = row.select_one(".gsa-match-row__date")
        date_text = _clean_text(date_el.get_text(" ", strip=True)) if date_el else ""
        match_date = _parse_match_date(date_text, match_url)

        score_el = row.select_one(".gsa-match-row__score")
        home_goals, away_goals, kickoff_local, status = _parse_score_state(
            score_el, match_date
        )

        try:
            record = SourceMatch(
                source=SOURCE_NAME,
                source_match_id=f"{SOURCE_NAME}:{match_id}",
                source_url=match_url,
                raw_documents=raw_documents,
                league_code=league_code,
                season=season,
                stage=stage,
                round_name=round_name,
                round_number=round_number,
                match_date=match_date,
                kickoff_local=kickoff_local,
                timezone=timezone,
                home_team_raw=home_team,
                away_team_raw=away_team,
                home_goals=home_goals,
                away_goals=away_goals,
                status=status,
            )
        except ValidationError:
            continue
        matches.append(record)
    return matches


def _split_team_and_note(text: str) -> tuple[str, str | None]:
    """Split a trailing status marker such as '(CW)' from a team name."""
    cleaned = _clean_text(text)
    match = _TEAM_NOTE_RE.match(cleaned)
    if match:
        team = match.group(1).strip()
        note = match.group(2).strip()
        if team:
            return team, note
    return cleaned, None


def _read_int_cell(row: Tag, selector: str) -> int | None:
    """Read an integer value from a standings row cell, or return None."""
    cell = row.select_one(selector)
    if cell is None:
        return None
    text = _clean_text(cell.get_text(" ", strip=True))
    try:
        return int(text)
    except ValueError:
        return None


def _table_stage(table: Tag, default_stage: str) -> str:
    """Determine the stage name for one GSA standings table."""
    standing = table.find_parent(class_="gsa-match-standing")
    if standing is not None:
        heading = standing.select_one(".gsa-match-standing__title")
        if heading is not None:
            title = _clean_text(heading.get_text(" ", strip=True))
            if title and title.lower() not in _GENERIC_STANDING_TITLES:
                return title
    container = table.find_parent(class_="gsa-widget-match-team-standing")
    if container is not None:
        heading = container.select_one(".gsa-widget-match-team-standing__swiper-title")
        if heading is not None:
            title = _clean_text(heading.get_text(" ", strip=True))
            if title and title.lower() not in _GENERIC_STANDING_TITLES:
                return title
    return default_stage


def _unique_stage(stage: str, seen_stages: dict[str, int]) -> str:
    """Return a unique stage label across all standings tables on one page."""
    count = seen_stages.get(stage, 0) + 1
    seen_stages[stage] = count
    if count == 1:
        return stage
    candidate = f"{stage} ({count})"
    while candidate in seen_stages:
        count += 1
        candidate = f"{stage} ({count})"
    seen_stages[stage] = count
    seen_stages[candidate] = 1
    return candidate


def parse_standings(
    html: str,
    *,
    league_code: str,
    season: str,
    source_url: str | None = None,
    stage: str | None = None,
    raw_documents: tuple[str, ...] = (),
) -> list[SourceTableRow]:
    """Parse standings tables from a GSA competition page."""
    del source_url, raw_documents
    soup = BeautifulSoup(html, "html.parser")
    default_stage = stage.strip() if stage and stage.strip() else "Regular Season"
    result: list[SourceTableRow] = []
    seen_stages: dict[str, int] = {}

    for table in soup.select(".gsa-comp-table"):
        base_stage = _table_stage(table, default_stage)
        table_rows: list[SourceTableRow] = []
        row_number = 0
        for row in table.select(".gsa-comp-table__row"):
            position = _read_int_cell(row, ".gsa-comp-table__row-ranking")
            team_el = row.select_one(".gsa-comp-table__row-team")
            if position is None or team_el is None:
                continue
            full_name_el = team_el.select_one(".gsa-d-sm-md-none") or team_el
            team_raw, note = _split_team_and_note(
                full_name_el.get_text(" ", strip=True)
            )
            if not team_raw:
                continue

            played = _read_int_cell(row, ".gsa-comp-table__stat-matches_total")
            won = _read_int_cell(row, ".gsa-comp-table__stat-matches_won")
            drawn = _read_int_cell(row, ".gsa-comp-table__stat-matches_draw")
            lost = _read_int_cell(row, ".gsa-comp-table__stat-matches_lost")
            goals_for = _read_int_cell(row, ".gsa-comp-table__stat-score_for")
            goals_against = _read_int_cell(row, ".gsa-comp-table__stat-score_against")
            points = _read_int_cell(row, ".gsa-comp-table__stat-points")
            if (
                played is None
                or won is None
                or drawn is None
                or lost is None
                or goals_for is None
                or goals_against is None
                or points is None
            ):
                continue

            row_number += 1
            try:
                table_row = SourceTableRow(
                    source=SOURCE_NAME,
                    league_code=league_code,
                    season=season,
                    stage=base_stage,
                    row_number=row_number,
                    position=position,
                    team_raw=team_raw,
                    played=played,
                    won=won,
                    drawn=drawn,
                    lost=lost,
                    goals_for=goals_for,
                    goals_against=goals_against,
                    points=points,
                    note=note,
                )
            except ValidationError:
                row_number -= 1
                continue
            table_rows.append(table_row)

        if not table_rows:
            continue
        table_stage = _unique_stage(base_stage, seen_stages)
        if table_stage != base_stage:
            table_rows = [
                r.model_copy(update={"stage": table_stage}) for r in table_rows
            ]
        result.extend(table_rows)
    return result


def parse_halftime(html: str) -> tuple[int, int] | None:
    """Extract the (home, away) halftime score from a GSA match detail page.

    Reads the '1st Half X - Y' timeline period label. Returns None if no
    halftime score is present.
    """
    soup = BeautifulSoup(html, "html.parser")
    for label in soup.select(".gsa-match-timeline__content-period__label"):
        text = _clean_text(label.get_text(" ", strip=True))
        match = _HALF_SCORE_RE.match(text)
        if match:
            return int(match.group(1)), int(match.group(2))
    return None


def fix_round_year_typos(
    matches: Sequence[SourceMatch],
    season: str,
) -> list[SourceMatch]:
    """Repair off-by-one year typos on single matches inside a numbered GSA round.

    Archived GSA gameweek pages occasionally print one match with the wrong
    explicit year (for example ``06.05.2007`` inside Matchday 20 of ``bf_pl``
    ``2005/2006`` where the other six matches are on ``06.05.2006`` and
    ``07.05.2006``). When a numbered round has at least 3 dated matches, any
    match more than 240 days away from the round median whose +/-1 year
    shifted date falls within ``[start_year, end_year]`` and within 30 days of
    the round median is shifted by one year.
    """
    try:
        start_year, end_year = parse_season_label(season)
    except ValueError:
        return list(matches)

    round_dates: dict[tuple[str | None, int], list[date]] = defaultdict(list)
    for match in matches:
        if match.round_number is not None and match.match_date is not None:
            round_dates[(match.stage, match.round_number)].append(match.match_date)

    medians: dict[tuple[str | None, int], date] = {}
    for key, days in round_dates.items():
        if len(days) >= 3:
            ordered = sorted(days)
            medians[key] = ordered[len(ordered) // 2]

    if not medians:
        return list(matches)

    fixed: list[SourceMatch] = []
    for match in matches:
        if match.round_number is None or match.match_date is None:
            fixed.append(match)
            continue
        median = medians.get((match.stage, match.round_number))
        if median is None:
            fixed.append(match)
            continue
        diff_days = (match.match_date - median).days
        if abs(diff_days) <= 240:
            fixed.append(match)
            continue
        delta = -1 if diff_days > 0 else 1
        try:
            shifted = date(
                match.match_date.year + delta,
                match.match_date.month,
                match.match_date.day,
            )
        except ValueError:
            fixed.append(match)
            continue
        if (
            start_year <= shifted.year <= end_year
            and abs((shifted - median).days) <= 30
        ):
            fixed.append(match.model_copy(update={"match_date": shifted}))
        else:
            fixed.append(match)
    return fixed
