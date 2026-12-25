"""
parser.py: read the matches of the top league from an RSSSF season page.

An RSSSF season page has the results of one country and one season, often
for several competitions (the league, the cup, lower divisions). The
project examined the pages of Nigeria, Ghana and Egypt, and samples of
three more countries (decision 22). The pages have two structures:

    A (newer):  each competition has a heading <h4><a name="...">Name</a></h4>
                and its own <pre> block. In the block, <b> lines are stages
                and <u> lines are groups.
    B (older):  one <pre> block for the page. split_one_block() finds the
                competitions in it.

The parser does these steps:

    1. split_competitions(): the competitions of the page, with their text.
    2. top_league(): the first competition that has results.
    3. parse_lines(): one ResultRow for each result line, and the lines that
       look like a result but do not have the known form (unparsed).
    4. to_source_match(): a SourceMatch for each ResultRow.

A result line has the home team, the result and the away team. After the
away team, two spaces or a tab can start a note:

    Real Tamale United      1-0 Hearts of Oak
    Kwara\t\t3-0 Nationale
    Great Olympics          awd Real Tamale United      [awarded 3-0, RTU forfeited]
    FC De Leo               1-1 EFCC                    [4-5 pen]

A note can continue on the next lines, in a column at the right of the next
result lines:

    Gombe United            1-1 Rivers United           [Gombe United 3 points and 3 goals
    Enyimba                 2-0 Sporting Lagos           deducted due to fan misconduct
    Akwa United             3-1 Abia Warriors            (assault on match officials)]

The dates have no year: [Sep 15]. A calendar-year season gives the year. In
a season over two years, a month on or after the first month of the
competition is in the first year, and an earlier month is in the second
year.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date

from pydantic import ValidationError

from african_football.models.league_model import SwappedMatch
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.sources.rsssf.competitions import (
    Competition as Competition,
    LeagueChoice as LeagueChoice,
    anchored_page as anchored_page,
    choose_league as choose_league,
    competition_kind as competition_kind,
    season_part as season_part,
    split_competitions as split_competitions,
    split_one_block as split_one_block,
    top_league as top_league,
)
from african_football.sources.rsssf.index import parse_season_years
from african_football.sources.rsssf.patterns import (
    _ANNULLED_NOTE,
    _AWARD_REVOKED,
    _AWARDED,
    _COLUMNS_ROW,
    _DATE,
    _DATE_LINE,
    _LOOKS_LIKE_RESULT,
    _NOT_A_TEAM,
    _OR_SCORE,
    _PAGE_TITLE,
    _PENALTIES,
    _PLAYOFF_STAGE,
    _REPLAY_NOTE,
    _REPLAY_ORDERED,
    _REPLAY_ROUND,
    _ROUND,
    _SCORE_RESULT,
    _SCORES,
    _SPACES,
    _STAGE_TAG,
    _TABLE_ROW,
    _TITLE_SEASON,
    _ZONE,
    _clean,
    _clean_line,
    _has_date_range,
    _is_grid_row,
    _is_two_leg,
    _month,
    _result_parts,
)

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResultRow:
    """
    One result line, before it becomes a SourceMatch.

    result: the result text of the line: '2-1', 'awd', 'abd', 'w/o', 'unk',
            'bt' (the home team won, no score), 'lt' (the home team lost)
            or 'drw' (a draw, no score).
    note:   the note of the line, or None. A note in [ ] that continues on
            the next lines has all its parts here, with one space between
            them (decision 25).
    """

    stage: str
    round_name: str | None
    round_number: int | None
    match_date: date | None
    home: str
    away: str
    result: str
    note: str | None


@dataclass
class ParseResult:
    """The rows of a competition, and the lines that the parser did not read."""

    rows: list[ResultRow] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)
    # Lines with two or more scores: rows of a results grid or a crosstable.
    # The parser does not read this form.
    grid_lines: int = 0
    # Lines of a two-leg tie ('A  1-0 3-2  B'). The order of the second leg
    # is not certain from the line, thus the parser does not read them.
    two_leg_lines: int = 0
    # Dates more than 200 days before the date of the row before them
    # (decision 29). A season of more than 12 months (Egypt 2019/20, after
    # the stop for COVID-19) does not fit the window of 12 months: some of
    # its dates can have a wrong year. The limit is lower than the 250 days
    # of _date_window(): a problem tells a person to look, and Egypt
    # 2019/20 goes back 210 days.
    year_jumps: int = 0


# ---------------------------------------------------------------------------
# Step 3: the lines
# ---------------------------------------------------------------------------


class _DateResolver:
    """Resolve RSSSF dates step by step inside a 12-month window.

    A date with its year keeps that year. A date without a year is in
    first_year when its month is on or after first_month, else in
    first_year + 1. After the sequence has seen both first_year and
    first_year + 1, a date without a year in first_year moves forward by one
    year when it is more than 183 days (half a leap year) before last_date,
    or more than 120 days before last_date and before season_start. One
    forward jump of more than 200 days does not move last_date and does not
    mark first_year + 1 as seen. Inside a named round or playoff stage that
    opens in first_year, later dates more than 60 days after the round's
    opening date also do not advance last_date or seen_next_year, so two
    postponed matches appended to one round cannot ladder the resolver into
    the next year.
    """

    def __init__(self, first_month: int, first_year: int) -> None:
        self.first_month = first_month
        self.first_year = first_year
        self.last_date: date | None = None
        self.season_start: date | None = None
        self.seen_first_year = False
        self.seen_next_year = False
        self.in_round = False
        self.round_anchor: date | None = None
        self.last_skipped_as_late = False

    def start_round(self) -> None:
        """Start tracking the opening date of a named round or playoff stage."""
        self.in_round = True
        self.round_anchor = None

    def end_round(self) -> None:
        """Clear round-anchor tracking at a stage boundary without a round."""
        self.in_round = False
        self.round_anchor = None

    def resolve(self, month: int, day: int, explicit_year: int | None) -> date | None:
        self.last_skipped_as_late = False
        if explicit_year is not None:
            try:
                return date(explicit_year, month, day)
            except ValueError:
                return None
        year = self.first_year if month >= self.first_month else self.first_year + 1
        try:
            parsed = date(year, month, day)
        except ValueError:
            return None
        if self.season_start is None:
            self.season_start = parsed
        if (
            self.seen_first_year
            and self.seen_next_year
            and parsed.year == self.first_year
            and self.last_date is not None
        ):
            back = (self.last_date - parsed).days
            if back > 183 or (back > 120 and parsed < self.season_start):
                try:
                    parsed = date(parsed.year + 1, parsed.month, parsed.day)
                except ValueError:
                    return None
        # One forward jump (>200 days, for example a postponed match) must
        # not move last_date ahead or mark the next year as seen too early.
        is_spike = self.last_date is not None and (parsed - self.last_date).days > 200
        # Inside a round opened in first_year, a two-step postponed-match
        # ladder (>60 days after round_anchor) must not advance last_date or
        # mark first_year + 1 as seen. Rounds already in first_year + 1 keep
        # advancing (for example COVID pauses inside a single spring round).
        is_late_in_round = (
            self.in_round
            and self.round_anchor is not None
            and self.round_anchor.year == self.first_year
            and (parsed - self.round_anchor).days > 60
        )
        self.last_skipped_as_late = is_late_in_round
        if not is_spike and not is_late_in_round:
            if self.in_round and self.round_anchor is None:
                self.round_anchor = parsed
            if parsed.year == self.first_year:
                self.seen_first_year = True
            elif parsed.year == self.first_year + 1:
                self.seen_next_year = True
            self.last_date = parsed
        return parsed


def parse_lines(
    competition: Competition, start_year: int, end_year: int
) -> ParseResult:
    """Read the result lines of a competition."""
    result = ParseResult()
    stage = competition.name
    round_name: str | None = None
    round_number: int | None = None
    current_date: date | None = None
    # The first month of the date window and its year (decision 29).
    first_month, first_year = _date_window(competition.text, start_year, end_year)
    open_note = False
    # The index in result.rows of the row whose note is open, or None (an
    # open list of scorers, or no open note).
    note_row: int | None = None

    def continue_note(text: str) -> None:
        """Add the next part of an open note to the note of its row."""
        nonlocal open_note, note_row
        part = text.split("]", 1)[0].strip()
        if note_row is not None and part:
            row = result.rows[note_row]
            note = f"{row.note} {part}" if row.note else part
            result.rows[note_row] = replace(row, note=note)
        if "]" in text:
            open_note = False
            note_row = None

    resolver = _DateResolver(first_month, first_year)

    def to_date(match: re.Match[str]) -> date | None:
        month = _month(match["mon"])
        if month is None:
            return None
        explicit_year = int(match["year"]) if match["year"] is not None else None
        return resolver.resolve(month, int(match["day"]), explicit_year)

    for raw_line in competition.text.splitlines():
        stage_tag = _STAGE_TAG.match(raw_line)
        if stage_tag is not None:
            stage = _clean(stage_tag["text"])
            round_name = round_number = None
            current_date = None
            open_note = False
            note_row = None
            resolver.end_round()
            continue

        line = _clean_line(raw_line)
        if not line.strip():
            continue

        # A line that starts with a space or a tab is a list of scorers, a
        # note, or the next part of a note. It is never a result line.
        if line[0] in (" ", "\t"):
            if "[" in line:
                open_note = "]" not in line[line.rindex("[") :]
                note_row = None
            elif open_note:
                continue_note(line)
            continue
        if (
            _TABLE_ROW.match(line)
            or _COLUMNS_ROW.match(line)
            or line.startswith(("NB", "-", "("))
        ):
            continue
        # 'Civics  1-0 or 2-1  Life Fighters': keep the first score.
        line = _OR_SCORE.sub("", line)

        date_match = _DATE_LINE.match(line)
        if date_match is None and line.startswith("["):
            # A note at the start of a line, for example
            # '[*14] w/o goals rd 14 (Liberty bt Goldfields by 1)'.
            open_note = "]" not in line
            note_row = None
            continue
        if date_match is not None:
            current_date = to_date(date_match)
            line = line[date_match.end() :].strip()
            if not line:
                continue

        round_match = _ROUND.match(line)
        if round_match is not None:
            round_name = _SPACES.sub(" ", round_match["name"]).strip()
            round_number = int(round_match["number"]) if round_match["number"] else None
            # A round without a date has no date: the date of the round
            # before it is not correct for it.
            resolver.start_round()
            current_date = to_date(round_match) if round_match["mon"] else None
            continue

        playoff = _PLAYOFF_STAGE.match(line)
        if playoff is not None:
            stage = _SPACES.sub(" ", playoff["name"]).strip()
            round_name = round_number = None
            resolver.start_round()
            current_date = to_date(playoff) if playoff["mon"] else None
            continue

        zone = _ZONE.match(line)
        if zone is not None:
            if zone["mon"]:
                current_date = to_date(zone)
            continue

        row = _result_parts(line)
        if row is None and open_note and note_row is not None and date_match:
            # The next part of the note of a row, in a column after a date:
            # '[Aug 15]                    abandoned at 1-0 in 72''. Only
            # after a date: if a page does not close a note, the other
            # lines must not disappear into the note.
            continue_note(line)
            continue
        if row is None:
            # A grid row first: a grid row also has two scores and a team.
            if _is_grid_row(line):
                result.grid_lines += 1
            elif _is_two_leg(line):
                result.two_leg_lines += 1
            elif len(_SCORES.findall(line)) >= 2:
                result.grid_lines += 1
            # A heading with numbers ('Rounds 6-9 missing') is not a result.
            elif (
                _LOOKS_LIKE_RESULT.search(line)
                and not _NOT_A_TEAM.match(line.strip())
                and not _has_date_range(line)
            ):
                result.unparsed.append(line.strip())
            elif "]" in line:
                open_note = False
            continue

        rest = row.rest
        note: str | None = None
        if rest.startswith("["):
            # A new bracketed note on this result line starts fresh and
            # replaces any unclosed note from an earlier line.
            note = rest[1:].split("]", 1)[0].strip()
            open_note = "]" not in rest
            note_row = len(result.rows) if open_note else None
        elif open_note:
            # The rest is the next part of an open note, in a column at the
            # right of this result line.
            continue_note(rest)
        result.rows.append(
            ResultRow(
                stage=stage,
                round_name=round_name,
                round_number=round_number,
                match_date=current_date,
                home=row.home,
                away=row.away,
                result=row.result,
                note=note or None,
            )
        )
    dates = [r.match_date for r in result.rows if r.match_date is not None]
    result.year_jumps = sum(
        (a - b).days > 200 for a, b in zip(dates, dates[1:], strict=False)
    )
    return result


def _date_window(text: str, start_year: int, end_year: int) -> tuple[int, int]:
    """Give the first month of the date window of a season, and its year
    (decision 29, decision 68).

    A date without a year is in the first year if its month is on or after
    the first month, else in the next year. The function tests each first
    month (1 to 12) and each first year (the year before the season, the
    start year, the end year). Each candidate uses _DateResolver so that
    this search and parse_lines() apply the same forward-wrap rule. A date
    with its year keeps that year and counts in the jump check; one explicit
    forward jump of more than 200 days does not move the anchor. The
    function keeps the window with:

    1. the fewest dates more than 250 days before the anchor date in page
       sequence. A long gap forward is not a jump: a page can have rounds
       without dates;
    2. then the fewest dates outside the years of the season;
    3. then, for a season over two years, the fewest dates in the wrong
       half: July to December in the start year, January to June in the
       end year (a page with only the dates of February to June of a
       season 2023/24 gives 2024);
    4. then the first month nearest to the first date without a year on the
       page (the rule before decision 29).

    Examples from the survey: Burkina Faso 2001 starts on [Dec 23] in 2000;
    Namibia 1992 ends in January 1993; Chad 2008 lists August before July;
    Lesotho 2020-22 anchors yearless 2021 dates between explicit 2020 and
    2022 rounds; Togo 2006/07 wraps Round 23-30 September dates into 2007.
    """
    tokens: list[tuple[int, int, int | None] | str] = []
    for raw_line in text.splitlines():
        if _STAGE_TAG.match(raw_line):
            tokens.append("stage")
            continue
        line = _clean_line(raw_line)
        if _ROUND.match(line) or _PLAYOFF_STAGE.match(line):
            tokens.append("round")
        for match in re.finditer(_DATE, raw_line):
            month = _month(match["mon"])
            if month is None:
                continue
            explicit_year = int(match["year"]) if match["year"] is not None else None
            tokens.append((month, min(int(match["day"]), 28), explicit_year))
    yearless_months = [
        tok[0] for tok in tokens if not isinstance(tok, str) and tok[2] is None
    ]
    if not yearless_months:
        return 1, start_year
    page_first = yearless_months[0]
    best: tuple[tuple[int, int, int, int], tuple[int, int]] | None = None
    for first_year in sorted({start_year - 1, start_year, end_year}):
        for first_month in range(1, 13):
            resolver = _DateResolver(first_month, first_year)
            days: list[date] = []
            jumps = 0
            anchor: date | None = None
            for tok in tokens:
                if isinstance(tok, str):
                    if tok == "stage":
                        resolver.end_round()
                    else:
                        resolver.start_round()
                    continue
                month, day, explicit_year = tok
                parsed = resolver.resolve(month, day, explicit_year)
                if parsed is None:
                    continue
                days.append(parsed)
                if anchor is None:
                    anchor = parsed
                    continue
                if (anchor - parsed).days > 250:
                    jumps += 1
                is_explicit = explicit_year is not None
                if not resolver.last_skipped_as_late and not (
                    is_explicit and (parsed - anchor).days > 200
                ):
                    anchor = parsed
            outside = sum(not start_year <= d.year <= end_year for d in days)
            wrong_half = (
                sum(d.year != (start_year if d.month >= 7 else end_year) for d in days)
                if start_year != end_year
                else 0
            )
            distance = min(
                (first_month - page_first) % 12, (page_first - first_month) % 12
            )
            score = (jumps, outside, wrong_half, distance)
            if best is None or score < best[0]:
                best = (score, (first_month, first_year))
    if best is None:
        raise RuntimeError("Date window search evaluated no candidate windows")
    return best[1]


# ---------------------------------------------------------------------------
# Step 4: SourceMatch
# ---------------------------------------------------------------------------


def to_source_match(
    row: ResultRow,
    *,
    match_id: str,
    source_url: str,
    league_code: str,
    season: str,
    timezone: str,
    raw_documents: tuple[str, ...],
) -> SourceMatch:
    """Make a SourceMatch from a ResultRow.

    Raises pydantic.ValidationError if the row is not a valid match, for
    example a penalty shootout after a match that was not a draw.
    """
    home_goals = away_goals = pen_home = pen_away = None
    note = row.note or ""
    if re.fullmatch(r"\d{1,2}-\d{1,2}\*?", row.result):
        status = MatchStatus.PLAYED
        home_goals, away_goals = (int(x) for x in row.result.rstrip("*").split("-"))
        penalties = _PENALTIES.search(note)
        # A note can name a penalty in a match without a shootout, for
        # example '1-0 [Masry scored a pen]'. A shootout needs a draw.
        if penalties is not None and home_goals == away_goals:
            pen_home, pen_away = int(penalties["home"]), int(penalties["away"])
    elif row.result == "awd" and _AWARD_REVOKED.search(note):
        # '[awarded 2-0; later annulled]': the award does not count.
        status = MatchStatus.CANCELLED
    elif row.result == "awd":
        status = MatchStatus.AWARDED
        awarded = _AWARDED.search(note)
        if awarded is not None:
            home_goals = int(awarded["h1"] or awarded["h2"])
            away_goals = int(awarded["a1"] or awarded["a2"])
    elif row.result == "w/o":
        status = MatchStatus.AWARDED
    elif row.result == "abd":
        status = MatchStatus.ABANDONED
    elif row.result == "ann":
        # Annulled: the match does not count (it is replayed later).
        status = MatchStatus.CANCELLED
    elif row.result == "n/p":
        # Not played. 'n/p  [awarded 2-0]' is an awarded match.
        awarded = _AWARDED.search(note)
        if awarded is not None and not _AWARD_REVOKED.search(note):
            status = MatchStatus.AWARDED
            home_goals = int(awarded["h1"] or awarded["h2"])
            away_goals = int(awarded["a1"] or awarded["a2"])
        else:
            status = MatchStatus.CANCELLED
    elif row.result == "ppd":
        status = MatchStatus.POSTPONED
    else:
        # unk, bt, lt, drw, tie, ---, '3-?', '?-?': the source does not
        # give a score.
        status = MatchStatus.UNKNOWN

    return SourceMatch(
        source="rsssf",
        source_match_id=match_id,
        source_url=source_url,
        raw_documents=raw_documents,
        league_code=league_code,
        season=season,
        stage=row.stage or None,
        round_name=row.round_name,
        round_number=row.round_number,
        match_date=row.match_date,
        timezone=timezone,
        home_team_raw=row.home,
        away_team_raw=row.away,
        home_goals=home_goals,
        away_goals=away_goals,
        pen_home=pen_home,
        pen_away=pen_away,
        status=status,
    )


def supersede_replayed(rows: list[ResultRow]) -> list[ResultRow]:
    """Cancel the matches that a later replay of the same match replaces.

    The project keeps one result for each match: the result of the replay.
    The row of the replaced match gets the result 'ann' (CANCELLED), and it
    stays in the list. A replaced match has a result (a score or an award),
    the same home and away team as the replay, and the same stage. Three
    forms tell that a row is a replay:

    - Its round is 'Replay Round 20'. It replaces a row of 'Round 20'.
      Nigeria 2005, week 20: seven matches were played, and then cancelled
      (a dispute about referees). The replay round has the final results.
    - Its note starts with 'replay'. It replaces the last earlier row of the
      same teams. Nigeria 2008/09: 'Kano Pillars 0-0 Ocean Boys
      [annulled?!]', and later the same line with '[replay?!]'.
    - The note of the earlier row says 'replay ordered', or marks the match
      as 'annulled' (not uncertain 'annulled?', and not a revoked award where
      the original result stands). The next row of the same teams replaces
      it. Nigeria 2007/08: 'Kwara United awd Niger Tornadoes [awarded 3-0,
      ...; later replay ordered]', and then 'Kwara United 3-1 Niger
      Tornadoes'. Swaziland 2007/08: 'Mbabane Swallows 2-1 Young Buffaloes
      [annulled]', and then 'Mbabane Swallows 1-3 Young Buffaloes'.
    """
    rows = list(rows)
    for i, row in enumerate(rows):
        in_round = _REPLAY_ROUND.match(row.round_name or "")
        if in_round is not None or _REPLAY_NOTE.match(row.note or ""):
            for j in range(i - 1, -1, -1):
                earlier = rows[j]
                if (
                    earlier.stage != row.stage
                    or (earlier.home, earlier.away) != (row.home, row.away)
                    or not _has_result(earlier)
                ):
                    continue
                if in_round is not None and earlier.round_name != in_round["round"]:
                    continue
                rows[j] = replace(earlier, result="ann")
                break
        note = row.note or ""
        superseded_by_note = _REPLAY_ORDERED.search(note) is not None or (
            _ANNULLED_NOTE.search(note) is not None
            and _AWARD_REVOKED.search(note) is None
        )
        if superseded_by_note and _has_result(row):
            for later in rows[i + 1 :]:
                if later.stage == row.stage and (later.home, later.away) == (
                    row.home,
                    row.away,
                ):
                    rows[i] = replace(row, result="ann")
                    break
    return rows


def _single_fixture_rounds(
    rows: Sequence[ResultRow],
) -> set[tuple[str, str | None]]:
    """Return numbered rounds where each team plays only one distinct opponent.

    RSSSF pages sometimes stop writing Round N headers mid-season, leaving
    the last round header active across multiple rounds. Checking that every
    team in a numbered round faces only one distinct opponent separates real
    single-round blocks from sticky multi-round headers.
    """
    opponents: dict[tuple[str, str | None], dict[str, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    for row in rows:
        if row.round_number is None or row.round_name is None:
            continue
        round_key = (row.stage, row.round_name)
        opponents[round_key][row.home].add(row.away)
        opponents[round_key][row.away].add(row.home)
    return {
        round_key
        for round_key, teams in opponents.items()
        if all(len(ops) == 1 for ops in teams.values())
    }


def drop_repeated(rows: list[ResultRow]) -> list[ResultRow]:
    """Remove a result line that the page gives again (decision 52).

    Nigeria 2004, round 34: the page gives 'Pillars 7-1 Gombe' and 'Wikki 3-0
    Gabros' two times, because a long note is at the right of the lines.
    Algeria 1969/70, round 10: the page repeats 'USM Bel-Abbès 0-0 NAA
    Hussein Dey' under a second date in the same round.

    A line is a repeat if the stage, the round, the date, the two teams and
    the score are the same. Inside a numbered round where every team plays
    only one distinct opponent, a second line with the same stage, round,
    teams and score under a different date is also a repeat. A line without a
    date or without a score is not removed.
    """
    single_rounds = _single_fixture_rounds(rows)
    seen: set[tuple[object, ...]] = set()
    kept = []
    for row in rows:
        if row.match_date is not None and _SCORE_RESULT.fullmatch(row.result):
            round_key = (row.stage, row.round_name)
            if round_key in single_rounds:
                key: tuple[object, ...] = (
                    row.stage,
                    row.round_name,
                    row.home,
                    row.away,
                    row.result,
                )
            else:
                key = (
                    row.stage,
                    row.round_name,
                    row.match_date,
                    row.home,
                    row.away,
                    row.result,
                )
            if key in seen:
                continue
            seen.add(key)
        kept.append(row)
    return kept


def swap_teams(
    matches: list[SourceMatch], swaps: Sequence[SwappedMatch]
) -> tuple[list[SourceMatch], list[str]]:
    """Correct the matches that the page gives with the wrong home team.

    The two teams and their scores change places. The source_match_id does
    not change, thus a new run updates the row in the database.

    Returns:
        The matches, and a problem for each swap that does not agree with
        exactly one match of the page.
    """
    matches = list(matches)
    problems = []
    for swap in swaps:
        found = [
            i
            for i, m in enumerate(matches)
            if (m.match_date, m.home_team_raw, m.away_team_raw)
            == (swap.match_date, swap.home, swap.away)
        ]
        if len(found) != 1:
            problems.append(
                f"swapped_matches: {len(found)} matches for {swap.match_date} "
                f"{swap.home} v {swap.away}, not 1: no change"
            )
            continue
        m = matches[found[0]]
        matches[found[0]] = m.model_copy(
            update={
                "home_team_raw": m.away_team_raw,
                "away_team_raw": m.home_team_raw,
                "home_goals": m.away_goals,
                "away_goals": m.home_goals,
                "ht_home": m.ht_away,
                "ht_away": m.ht_home,
                "pen_home": m.pen_away,
                "pen_away": m.pen_home,
            }
        )
    return matches, problems


def _has_result(row: ResultRow) -> bool:
    """True if the row is a match with a score or an award."""
    return row.result == "awd" or _SCORE_RESULT.fullmatch(row.result) is not None


def match_ids(rows: list[ResultRow], league_code: str, season: str) -> list[str]:
    """Give a stable ID for each row: league/season/stage/home-away.

    A second meeting of the same teams in the same stage (for example a
    replay) gets '#2' at the end.
    """
    seen: dict[str, int] = {}
    ids = []
    for row in rows:
        key = f"{league_code}/{season}/{row.stage}/{row.home}-{row.away}"
        seen[key] = seen.get(key, 0) + 1
        ids.append(key if seen[key] == 1 else f"{key}#{seen[key]}")
    return ids


def title_years(page: str) -> tuple[int, int] | None:
    """Give the years of the season in the <title> of a season page, or None.

    The list of champions can give one year for a season over two years:
    '2019' links to the page 'Angola 2018/19' (375 seasons of the survey).
    The page title is exact. The parser uses it only for the year of the
    dates; the season label stays the label of the list (decision 29).
    The last season text of the title is used. A multi-year range such as
    'Togo 2009-2011' gives None so callers keep the season's own years.
    """
    match = _PAGE_TITLE.search(page)
    if match is None:
        return None
    seasons = _TITLE_SEASON.findall(_clean(match["title"]))
    return parse_season_years(seasons[-1]) if seasons else None


def parse_page(
    page: str,
    *,
    league_code: str,
    season: str,
    start_year: int,
    end_year: int,
    timezone: str,
    source_url: str,
    raw_documents: tuple[str, ...],
    anchor: str = "",
    league_pattern: str = "",
) -> tuple[list[SourceMatch], list[str]]:
    """Give the matches of the top league of a page, and the problems.

    anchor: for a page with many seasons, the anchor of the season (from the
    season URL, for example '72' in nig72.html#72). The parser reads only
    the part of the page for that season.

    league_pattern: the rsssf_league of leagues.yaml, or ''. See
    choose_league().

    The problems are the lines that look like a result but were not read,
    and the rows that are not a valid SourceMatch.
    """
    anchored = anchored_page(page, anchor, league_pattern)
    if anchored is None:
        return [], [f"no season part for the anchor #{anchor}"]
    part, league_pattern = anchored
    # A season part of a page with many seasons has no title of the season.
    many_seasons = part is not page
    page = part
    competition = top_league(page, league_pattern)
    if competition is None:
        # No result lines. A page with the results only as a grid must not
        # look the same as a page without results.
        grid_lines = sum(
            len(_SCORES.findall(_clean_line(line))) >= 2
            for c in split_competitions(page)
            for line in c.text.splitlines()
            if not _TABLE_ROW.match(_clean_line(line))
        )
        if grid_lines:
            return [], [f"{grid_lines} lines of a results grid or crosstable not read"]
        return [], []
    # The years for the dates: the page title, if it has a season
    # (decision 29). A page with many seasons has one title for all.
    years = (None if many_seasons else title_years(page)) or (start_year, end_year)
    parsed = parse_lines(competition, *years)
    parsed.rows = drop_repeated(supersede_replayed(parsed.rows))
    problems = [f"not read: {line}" for line in parsed.unparsed]
    if parsed.grid_lines:
        problems.append(
            f"{parsed.grid_lines} lines of a results grid or crosstable not read"
        )
    if parsed.two_leg_lines:
        problems.append(f"{parsed.two_leg_lines} lines of two-leg ties not read")
    if parsed.year_jumps:
        problems.append(
            f"{parsed.year_jumps} dates more than 200 days before the date before"
            " them: the season can be longer than 12 months, and some dates can"
            " have a wrong year"
        )
    matches = []
    for row, match_id in zip(
        parsed.rows, match_ids(parsed.rows, league_code, season), strict=True
    ):
        try:
            matches.append(
                to_source_match(
                    row,
                    match_id=match_id,
                    source_url=source_url,
                    league_code=league_code,
                    season=season,
                    timezone=timezone,
                    raw_documents=raw_documents,
                )
            )
        except ValidationError as error:
            reason = error.errors()[0]["msg"]
            problems.append(f"not valid: {row.home} {row.result} {row.away}: {reason}")
    return matches, problems
