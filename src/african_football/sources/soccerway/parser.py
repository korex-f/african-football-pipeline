"""
parser.py — Read stored Soccerway pages and make match records.

This module does not use a browser or the network. It reads HTML text
with BeautifulSoup. Thus, you can parse the pages in the raw store
again, and the tests do not need Chromium.

The module has three levels:

    1. extract_stages:    reads the results page. It started as a copy
                          of the JavaScript function of the old scraper
                          (EXTRACT_STAGE_JS, removed in version 1.1.0).
    2. parse_results_page and parse_match_page: give typed data with
                          the round and the stage of each row.
    3. to_source_match:   converts the data to a SourceMatch. The
                          SourceMatch model checks the values.

Selectors: Soccerway uses the Flashscore frontend. Class names that
start with 'wcl-' have a build hash, for example 'wcl-name_jjfMf'.
The hash changes at each release. Thus, the selectors use only
'event__*' classes, data-testid attributes, and class prefixes
without the hash ([class*=...]).
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from bs4 import BeautifulSoup
from bs4.element import Comment, NavigableString, Tag

from african_football.models.source_match import MatchStatus, SourceMatch

BASE_URL = "https://ng.soccerway.com"
SOURCE_NAME = "soccerway"

# Results page
STAGE_HEADER = "div.headerLeague__wrapper"
STAGE_TITLE = ".headerLeague__title-text"
ROW_DATE = '[data-testid="wcl-stageTime"] [class*="wcl-dateContent"]'
ROW_INDICATOR = '[data-testid="wcl-stageTime"] [class*="wcl-stageContent"]'
ROW_HOME_TEAM = '.event__homeParticipant [class*="wcl-name"]'
ROW_AWAY_TEAM = '.event__awayParticipant [class*="wcl-name"]'
ROW_LINK = "a.eventRowLink"

# Match page
HALFTIME_LABEL = '[data-testid="wcl-overline-02"]'
KICKOFF_TIME = ".duelParticipant__startTime"

# Indicator texts that show an awarded result. The teams did not play.
AWARDED_INDICATORS = {"awrd", "wo"}

SCORE_PATTERN = re.compile(r"^(\d+)\s*-\s*(\d+)$")
KICKOFF_PATTERN = re.compile(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")
DATE_PATTERN = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
# The date of a results row: '23.06.2024', or without the year (the rows of
# the current season): '23.05. 15:00'. The time is in the browser timezone.
ROW_DATE_PATTERN = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})?(?:\s+(\d{2}):(\d{2}))?$")


# ---------------------------------------------------------------------------
# Small text functions
# ---------------------------------------------------------------------------


def clean_score(value: str | None) -> str | None:
    """Return the score if it is a number. If not (for example '-'), return None."""
    if value is None:
        return None
    value = value.strip()
    return value if value.isdigit() else None


def parse_kickoff(text: str | None) -> str | None:
    """
    Get the kick-off date and time from the text of a match page.

    Args:
        text: The kick-off text, for example '15.09.2023 19:30'.

    Returns:
        The kick-off as 'DD.MM.YYYY HH:MM'. If the text does not have
        this format, return None.
    """
    if text is None:
        return None
    text = " ".join(text.split())
    return text if KICKOFF_PATTERN.match(text) else None


def parse_round(round_text: str) -> int | None:
    """
    Get the round number from a round header, for example 'Round 12'.

    Args:
        round_text: The text of the round header.

    Returns:
        The round number. For a round with a name (for example
        'Semi-finals'), return None.
    """
    lowered = round_text.lower()
    if "round" not in lowered:
        return None
    num_str = lowered.replace("round", "").strip()
    return int(num_str) if num_str.isdigit() else None


# ---------------------------------------------------------------------------
# Level 1: the stages and rows of the results page
# ---------------------------------------------------------------------------


def _text(root: Tag, selector: str) -> str | None:
    """Return the stripped text of the first match of `selector`, or None.

    This is the same as `el.textContent.trim()` in JavaScript.
    """
    el = root.select_one(selector)
    return el.get_text().strip() if el else None


def _score(row: Tag, side: str) -> dict[str, str | None]:
    """Return the main score and the penalty score of one side of a row.

    The main score is the direct text of the score element. The penalty
    shootout score is in a <sup> child, for example 0<sup>(3)</sup>.
    """
    el = row.select_one(f".event__score--{side}")
    if el is None:
        return {"main": None, "pen": None}
    # Use only the direct text nodes, not the text of the <sup> child.
    # A comment is also a NavigableString. Do not use it.
    main = "".join(
        str(node)
        for node in el.children
        if isinstance(node, NavigableString) and not isinstance(node, Comment)
    )
    sup = el.find("sup")
    pen = sup.get_text().replace("(", "").replace(")", "").strip() if sup else None
    return {"main": main.strip() or None, "pen": pen}


def _has_class(el: Tag, name: str) -> bool:
    return name in (el.get("class") or [])


def extract_stages(html: str) -> list[tuple[str, list[dict[str, Any]]]]:
    """
    Read all stages of a results page.

    Each stage has a header. The round markers and the match rows of the
    stage are the sibling elements after the header, until the next header.

    Args:
        html: The HTML of the results page, after all rows are loaded.

    Returns:
        A list of (stage_name, elements). The elements are in page
        sequence. Each element is a dict:
            {'type': 'round', 'text': ...} or
            {'type': 'match', 'id': ..., 'date': ..., 'indicator': ...,
             'home_team': ..., 'away_team': ..., 'home_score': ...,
             'away_score': ..., 'home_pen': ..., 'away_pen': ..., 'link': ...}
    """
    soup = BeautifulSoup(html, "html.parser")
    headers = soup.select(STAGE_HEADER)
    stages = []

    for idx, header in enumerate(headers):
        title = _text(header, STAGE_TITLE)
        stage_name = title if title else f"Stage {idx + 1}"
        next_header = headers[idx + 1] if idx + 1 < len(headers) else None
        elements: list[dict[str, Any]] = []

        for el in header.next_siblings:
            if el is next_header:
                break
            if not isinstance(el, Tag):
                continue
            if _has_class(el, "event__round"):
                elements.append({"type": "round", "text": el.get_text().strip()})
            elif _has_class(el, "event__match"):
                home = _score(el, "home")
                away = _score(el, "away")
                link = el.select_one(ROW_LINK)
                elements.append(
                    {
                        "type": "match",
                        "id": el.get("id") or "",
                        "date": _text(el, ROW_DATE),
                        "indicator": _text(el, ROW_INDICATOR),
                        "home_team": _text(el, ROW_HOME_TEAM),
                        "away_team": _text(el, ROW_AWAY_TEAM),
                        "home_score": home["main"],
                        "away_score": away["main"],
                        "home_pen": home["pen"],
                        "away_pen": away["pen"],
                        "link": link.get("href") if link else None,
                    }
                )
        stages.append((stage_name, elements))

    return stages


# ---------------------------------------------------------------------------
# Level 2: typed data
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResultRow:
    """
    One match row of a results page, with its stage and round.

    The values are the page text. The scores are not numbers yet.

    Attributes:
        match_id:     The Soccerway match ID, for example 'h4zYGtCC'.
        url:          The full URL of the match page, or None.
        stage:        The stage name, for example 'NPFL'.
        round_name:   The round text, for example 'Round 38', or None.
        round_number: The round number, or None.
        date:         The date text, for example '23.06.2024', or None.
        indicator:    The text below the date, for example 'Pen' or 'WO'.
        home_team:    The home team name, or None.
        away_team:    The away team name, or None.
        home_score:   The home score text, or None.
        away_score:   The away score text, or None.
        home_pen:     The home penalty shootout score text, or None.
        away_pen:     The away penalty shootout score text, or None.
    """

    match_id: str
    url: str | None
    stage: str
    round_name: str | None
    round_number: int | None
    date: str | None
    indicator: str | None
    home_team: str | None
    away_team: str | None
    home_score: str | None
    away_score: str | None
    home_pen: str | None
    away_pen: str | None


@dataclass(frozen=True)
class MatchPage:
    """
    The data from one match page.

    Attributes:
        halftime: The halftime score as (home, away), or None.
        kickoff:  The kick-off date and time in the browser timezone, or None.
    """

    halftime: tuple[int, int] | None
    kickoff: datetime | None


def _absolute_url(link: str | None) -> str | None:
    if not link:
        return None
    return link if link.startswith("http") else f"{BASE_URL}{link}"


def parse_results_page(html: str) -> list[ResultRow]:
    """
    Read a results page and return one ResultRow for each match row.

    A round marker sets the round of the rows after it. A row without
    an ID is not included, because the pipeline cannot identify it.

    Args:
        html: The HTML of the results page, after all rows are loaded.

    Returns:
        The rows of all stages, in page sequence.
    """
    rows = []
    for stage_name, elements in extract_stages(html):
        round_name: str | None = None
        round_number: int | None = None
        for el in elements:
            if el["type"] == "round":
                round_name = el["text"]
                round_number = parse_round(el["text"])
                continue
            # The ID has the format 'g_1_h4zYGtCC'. The match ID is the last part.
            match_id = el["id"].rsplit("_", 1)[-1]
            if not match_id:
                continue
            rows.append(
                ResultRow(
                    match_id=match_id,
                    url=_absolute_url(el["link"]),
                    stage=stage_name,
                    round_name=round_name,
                    round_number=round_number,
                    date=el["date"],
                    indicator=el["indicator"],
                    home_team=el["home_team"],
                    away_team=el["away_team"],
                    home_score=el["home_score"],
                    away_score=el["away_score"],
                    home_pen=el["home_pen"],
                    away_pen=el["away_pen"],
                )
            )
    return rows


def parse_match_page(html: str) -> MatchPage:
    """
    Read a match page and return the halftime score and the kick-off.

    The halftime score is the element after the '1st Half' label.
    If a value is not on the page, it is None.

    Args:
        html: The HTML of the match page.

    Returns:
        A MatchPage.
    """
    soup = BeautifulSoup(html, "html.parser")

    halftime = None
    for label in soup.select(HALFTIME_LABEL):
        if label.get_text().strip() != "1st Half":
            continue
        value = label.find_next_sibling("span")
        found = SCORE_PATTERN.match(value.get_text().strip()) if value else None
        if found:
            halftime = (int(found.group(1)), int(found.group(2)))
        break

    kickoff = None
    kickoff_text = parse_kickoff(_text(soup, KICKOFF_TIME))
    if kickoff_text:
        try:
            kickoff = datetime.strptime(kickoff_text, "%d.%m.%Y %H:%M")
        except ValueError:
            kickoff = None

    return MatchPage(halftime=halftime, kickoff=kickoff)


# ---------------------------------------------------------------------------
# Level 3: SourceMatch
# ---------------------------------------------------------------------------


def _to_int(value: str | None) -> int | None:
    cleaned = clean_score(value)
    return int(cleaned) if cleaned is not None else None


def _season_years(season: str) -> list[int]:
    """The years of a season label: '2025/2026' gives [2025, 2026]."""
    return sorted({int(y) for y in re.findall(r"\d{4}", season)})


def stage_date_window(
    rows: Sequence[ResultRow],
    season: str,
    *,
    kickoffs: Mapping[str, date] | None = None,
) -> tuple[int, int] | None:
    """Return ``(first_month, first_year)`` for yearless rows of one stage.

    For a single-year season or a stage with no yearless ``DD.MM.`` rows,
    return ``None``. For a multi-year season, evaluate the rows of the stage
    in chronological order (reversed from Soccerway's newest-first page
    order, and sorted by ``round_number`` ascending when every row has a
    round number). Explicit 4-digit row dates and known match-page kick-off
    dates act as fixed anchors.

    The chosen window gives:
      1. the fewest backward jumps of more than 200 days below the highest
         earlier date in chronological sequence;
      2. then the fewest inferred dates outside ``[start_year, end_year]``;
      3. then the fewest inferred dates in the wrong half (July to December
         in ``start_year``, January to June in ``end_year``);
      4. then the smallest distance from the first yearless month in
         chronological sequence.
    """
    years = _season_years(season)
    if len(years) < 2:
        return None
    start_year, end_year = years[0], years[-1]

    chronological = list(reversed(rows))
    if chronological and all(r.round_number is not None for r in chronological):
        chronological.sort(key=lambda r: r.round_number or 0)

    entries: list[tuple[date | None, tuple[int, int] | None]] = []
    for row in chronological:
        fixed = kickoffs.get(row.match_id) if kickoffs else None
        if fixed is not None:
            entries.append((fixed, None))
            continue
        found = ROW_DATE_PATTERN.match((row.date or "").strip())
        if found is None:
            continue
        day_s, month_s, year_s, _, _ = found.groups()
        day, month = int(day_s), int(month_s)
        if year_s is not None:
            try:
                entries.append((date(int(year_s), month, day), None))
            except ValueError:
                continue
        elif 1 <= month <= 12 and 1 <= day <= 31:
            entries.append((None, (month, min(day, 28))))

    yearless = [md for fixed, md in entries if fixed is None and md is not None]
    if not yearless:
        return None

    first_month_seen = yearless[0][0]
    best: tuple[tuple[int, int, int, int], tuple[int, int]] | None = None
    for first_year in sorted({start_year - 1, start_year, end_year}):
        for first_month in range(1, 13):
            days: list[date] = []
            inferred: list[date] = []
            for fixed, md in entries:
                if fixed is not None:
                    days.append(fixed)
                elif md is not None:
                    month, day = md
                    target_year = first_year if month >= first_month else first_year + 1
                    candidate = date(target_year, month, day)
                    days.append(candidate)
                    inferred.append(candidate)
            jumps = 0
            running_max = days[0]
            for current in days[1:]:
                if current > running_max:
                    running_max = current
                elif (running_max - current).days > 200:
                    jumps += 1
            outside = sum(not start_year <= d.year <= end_year for d in inferred)
            wrong_half = sum(
                d.year != (start_year if d.month >= 7 else end_year) for d in inferred
            )
            distance = min(
                (first_month - first_month_seen) % 12,
                (first_month_seen - first_month) % 12,
            )
            score = (jumps, outside, wrong_half, distance)
            if best is None or score < best[0]:
                best = (score, (first_month, first_year))
    return best[1] if best is not None else None


def fix_stage_explicit_year_typos(
    matches: Sequence[SourceMatch],
    season: str,
) -> list[SourceMatch]:
    """Shift explicit off-by-one ``start_year`` postponed dates forward one year.

    Some archived multi-year Soccerway pages print explicit 4-digit dates with
    ``start_year`` on early-year postponed matches inside an early round (for
    example ``17.01.2000`` and ``14.02.2000`` inside Round 3 of ``za_psl``
    ``2000/2001`` while the season runs ``08.08.2000`` to ``09.06.2001``).

    For each stage in a multi-year season (``start_year < end_year``):
      - Find ``season_start`` as the median date of the earliest numbered round
        that has at least 2 dated matches. Skip the stage unless
        ``season_start`` is in ``start_year`` with month ``>= 7``.
      - Find ``season_end`` as the latest match date in ``end_year``. Skip the
        stage when no match falls in ``end_year``.
      - Shift a match's ``match_date`` forward by one year only when it is in
        ``start_year``, more than 120 days before ``season_start``, and the
        shifted date falls within ``[season_start, season_end + 60 days]``.

    Single-year seasons and legitimate early-season matches (within 120 days
    before ``season_start``) are never modified.
    """
    years = _season_years(season)
    if len(years) < 2:
        return list(matches)
    start_year, end_year = years[0], years[-1]
    if start_year >= end_year:
        return list(matches)

    by_stage: dict[str | None, list[int]] = {}
    for idx, match in enumerate(matches):
        by_stage.setdefault(match.stage, []).append(idx)

    result = list(matches)
    for indices in by_stage.values():
        by_round: dict[int, list[date]] = {}
        end_year_dates: list[date] = []
        for idx in indices:
            m = matches[idx]
            d = m.match_date
            if d is None:
                continue
            if m.round_number is not None:
                by_round.setdefault(m.round_number, []).append(d)
            if d.year == end_year:
                end_year_dates.append(d)

        candidate_rounds = [rn for rn, ds in by_round.items() if len(ds) >= 2]
        if not candidate_rounds or not end_year_dates:
            continue
        first_dates = sorted(by_round[min(candidate_rounds)])
        season_start = first_dates[len(first_dates) // 2]
        if season_start.year != start_year or season_start.month < 7:
            continue
        season_end = max(end_year_dates)
        latest_allowed = season_end + timedelta(days=60)

        for idx in indices:
            m = matches[idx]
            d = m.match_date
            if d is None or d.year != start_year:
                continue
            if (season_start - d).days <= 120:
                continue
            try:
                shifted = date(start_year + 1, d.month, d.day)
            except ValueError:
                continue
            if season_start <= shifted <= latest_allowed:
                result[idx] = m.model_copy(update={"match_date": shifted})
    return result


def row_datetime(
    text: str | None,
    season: str,
    near: date | None = None,
    *,
    date_window: tuple[int, int] | None = None,
) -> tuple[date | None, time | None]:
    """Give the date and the time of a results row.

    A row without the year ('03.04. 15:00') gets a year of the season label.
    When ``date_window=(first_month, first_year)`` is given, a month on or
    after ``first_month`` gets ``first_year``, and an earlier month gets
    ``first_year + 1`` (falling back to the candidate list on an invalid
    date such as 29 February in a non-leap year). Without ``date_window``,
    in a season over two years, the year is the one that puts the date
    nearest to 'near' (the date of the row above it on the page). Without
    'near', a month from July is in the first year.

    Args:
        text:        The date text of the row, for example '23.05. 15:00'.
        season:      The season label, for example '2025/2026'.
        near:        The date of a nearby row, or None.
        date_window: Optional ``(first_month, first_year)`` from
                     ``stage_date_window()``.

    Returns:
        The date and the time; None for a part that the text does not give.
    """
    found = ROW_DATE_PATTERN.match((text or "").strip())
    if found is None:
        return None, None
    day, month, year, hour, minute = found.groups()
    kickoff: time | None = None
    if hour is not None:
        try:
            kickoff = time(int(hour), int(minute))
        except ValueError:
            kickoff = None

    if year is None and date_window is not None:
        first_month, first_year = date_window
        target_year = first_year if int(month) >= first_month else first_year + 1
        try:
            return date(target_year, int(month), int(day)), kickoff
        except ValueError:
            pass

    if year is not None:
        years = [int(year)]
    else:
        years = _season_years(season)
    candidates = []
    for candidate in years:
        try:
            candidates.append(date(candidate, int(month), int(day)))
        except ValueError:
            continue
    if not candidates:
        return None, None
    if len(candidates) == 1:
        return candidates[0], kickoff
    if near is not None:
        return min(candidates, key=lambda d: abs((d - near).days)), kickoff
    return (candidates[0] if int(month) >= 7 else candidates[-1]), kickoff


def to_source_match(
    row: ResultRow,
    page: MatchPage | None,
    *,
    league_code: str,
    season: str,
    timezone: str,
    raw_documents: tuple[str, ...] = (),
    near: date | None = None,
    date_window: tuple[int, int] | None = None,
) -> SourceMatch | None:
    """
    Make a SourceMatch from a results row and its match page.

    Rules:
      - A row without two team names gives None.
      - The indicator 'AWRD' or 'WO' gives an awarded match. A walkover
        can have no score.
      - A row that is not awarded and has no score gives None. The old
        scraper has the same rule.
      - The date and the kick-off time come from the match page. If the
        page has no kick-off (or there is no page, as for an awarded match),
        they come from the results row (row_datetime()).

    Args:
        row:           The results row.
        page:          The data from the match page, or None.
        league_code:   The league code, for example 'npfl'.
        season:        The season label, for example '2023/2024'.
        timezone:      The timezone that the browser used for the pages.
        raw_documents: The sha256 values of the pages that gave the data.
        near:          The date of the row above on the page, for a row
                       date without the year (row_datetime()).
        date_window:   Optional ``(first_month, first_year)`` from
                       ``stage_date_window()``.

    Returns:
        A SourceMatch, or None if the row has no usable match.

    Raises:
        pydantic.ValidationError: The data breaks a rule of SourceMatch,
            for example a penalty shootout without a draw.
    """
    if not row.home_team or not row.away_team:
        return None

    awarded = (row.indicator or "").strip().lower() in AWARDED_INDICATORS
    home_goals, away_goals = _to_int(row.home_score), _to_int(row.away_score)
    has_goals = home_goals is not None and away_goals is not None
    if not has_goals and not awarded:
        return None
    if not has_goals:
        home_goals = away_goals = None

    pen_home = pen_away = None
    if not awarded:
        pen_home, pen_away = _to_int(row.home_pen), _to_int(row.away_pen)
        if pen_home is None or pen_away is None:
            pen_home = pen_away = None

    match_date: date | None = None
    kickoff_local: time | None = None
    if page and page.kickoff:
        match_date, kickoff_local = page.kickoff.date(), page.kickoff.time()
    else:
        match_date, kickoff_local = row_datetime(
            row.date, season, near, date_window=date_window
        )

    ht_home = ht_away = None
    if page and page.halftime and has_goals:
        ht_home, ht_away = page.halftime

    return SourceMatch(
        source=SOURCE_NAME,
        source_match_id=row.match_id,
        source_url=row.url,
        raw_documents=raw_documents,
        league_code=league_code,
        season=season,
        stage=row.stage,
        round_name=row.round_name,
        round_number=row.round_number,
        match_date=match_date,
        kickoff_local=kickoff_local,
        timezone=timezone,
        home_team_raw=row.home_team.strip(),
        away_team_raw=row.away_team.strip(),
        home_goals=home_goals,
        away_goals=away_goals,
        ht_home=ht_home,
        ht_away=ht_away,
        pen_home=pen_home,
        pen_away=pen_away,
        status=MatchStatus.AWARDED if awarded else MatchStatus.PLAYED,
    )
