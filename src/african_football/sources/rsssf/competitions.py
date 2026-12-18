"""
competitions.py: split an RSSSF season page into competitions and choose the top league.

Steps 1 and 2 of the RSSSF season parser (decisions 22 and 24):
    1. split_competitions(): find the competitions of the page, in structure A
       (<h4> + <pre>) or structure B (one <pre> block).
    2. choose_league() / top_league(): pick the national league among the
       competitions, ignoring cups, lower divisions, notes, and regional sets.
"""

import re
from dataclasses import dataclass
from typing import Optional

from african_football.sources.rsssf.patterns import (
    _AFTER_TABLE,
    _CHAMPIONSHIP_WORD,
    _COMPETITION_HEADING,
    _CONNECTORS,
    _CUP,
    _CUP_HEADING_TAIL,
    _CUP_HEADING_WORD,
    _CUP_SEASON_HEADING,
    _DATE_LINE,
    _FINAL_TABLE,
    _H4_PRE,
    _HEADING_ANCHOR,
    _LEAGUE_ABBREVIATION,
    _LEAGUE_WORD,
    _LOWER,
    _NATIONAL,
    _NEXT_SEASON,
    _NOTE_WORDS,
    _PLAYOFF,
    _PRE,
    _ROUND,
    _SEASON_ANCHOR,
    _STAGE_WORD,
    _TABLE_ROW,
    _TITLE,
    _UNDERLINE,
    _YEAR_HEADING,
    _clean,
    _clean_line,
    _is_result,
)


@dataclass(frozen=True)
class Competition:
    """One competition of a season page: its name and the text of its block.

    is_title: True for the first part of a structure B page, which has the
    title of the page as its name ('Nigeria 2003'). This part is the league.
    """

    name: str
    text: str
    is_title: bool = False


@dataclass(frozen=True)
class LeagueChoice:
    """
    The competition of a page that choose_league() took as the league.

    competition:  the chosen competition, or None.
    reason:       why: 'leagues.yaml', 'national name', 'first league',
                  'tables only' or 'fallback'.
    alternatives: the names of the other competitions with results or a
                  table. The log shows them, thus a wrong choice is
                  visible.
    """

    competition: Optional[Competition]
    reason: str
    alternatives: tuple[str, ...] = ()


def split_competitions(page: str) -> list[Competition]:
    """Give the competitions of a season page, in page sequence."""
    blocks = []
    for m in _H4_PRE.finditer(page):
        name = _clean(m["name"])
        parts = split_one_block(m["text"], name, cup_only=True)
        blocks.extend(parts or [Competition(name, m["text"])])
    if blocks:
        return blocks
    pre = _PRE.search(page)
    if pre is None:
        return []
    title = _TITLE.search(page)
    return split_one_block(pre["text"], _clean(title["title"]) if title else "")


def split_one_block(
    text: str, first_name: str, cup_only: bool = False
) -> list[Competition]:
    """Split the one <pre> block of structure B into competitions.

    A new competition starts at:
    1. a heading with a line of '=' under it;
    2. a heading line with a competition word (League, Division, Cup, ...)
       and without ':', for example 'Division One (Second Level) early 2003',
       or a cup heading with a season and a wide gap ('Cup  1994/95');
    3. the first line after a final table, if the results came before the
       table, and if the line is not a round, a date or a result of the
       league. Some pages start the cup there without a heading. A table in
       the middle of a league ('Table:' after round 10) does not end it.
    """
    competitions: list[Competition] = []
    name = first_name
    current: list[str] = []
    has_results = False
    final_table = False
    in_table = False
    lines = text.splitlines()

    def close(new_name: str) -> None:
        nonlocal name, current, has_results, final_table, in_table
        if any(line.strip() for line in current):
            is_title = not cup_only and not competitions and name == first_name
            competitions.append(Competition(name, "\n".join(current), is_title))
        name, current = new_name, []
        has_results = final_table = in_table = False

    for i, raw_line in enumerate(lines):
        line = _clean_line(raw_line)
        next_line = _clean_line(lines[i + 1]) if i + 1 < len(lines) else ""
        if cup_only:
            if _is_cup_heading(lines, i):
                close(_clean(line))
                continue
            current.append(raw_line)
            continue
        if _UNDERLINE.match(line):
            continue
        # A numbered round with a line of '=' under it ('Round 1') is a
        # part of the league, not a new competition (decision 25).
        if (
            line.strip()
            and _UNDERLINE.match(next_line)
            and not _is_numbered_round(line)
        ):
            close(_clean(line))
            continue
        if (
            _CUP_SEASON_HEADING.match(line)
            or _is_cup_heading(lines, i)
            or (
                _COMPETITION_HEADING.match(line)
                and not _is_result(line)
                and not _is_note(line)
                # A row of a table of participants ('Liga Muçulmana    Maputo
                # Cidade de Maputo') has gaps of two or more spaces.
                and not re.search(r"\S {2,}\S|\t", line.strip())
                # A line with a score is a result, also without a space
                # ('Estrela Vermelha2-0 Liga Muçulmana').
                and not re.search(r"\d-\d", line)
            )
        ):
            close(_clean(line))
            continue
        if _FINAL_TABLE.match(line):
            final_table = True
        elif _TABLE_ROW.match(line):
            in_table = has_results and final_table
        elif in_table and line.strip() and not _AFTER_TABLE.match(line):
            in_table = final_table = False
            if not _continues_league(line):
                close("")
        if _is_result(line):
            has_results = True
        current.append(raw_line)
    close("")
    return competitions


def _is_cup_heading(lines: list[str], i: int) -> bool:
    """True if line i is the heading of a cup, in any form.

    The line is short, starts with a capital letter, a digit or a quote, and
    has a cup word. It has no ':' with text after it ('Iwisa Cup : Orlando
    Pirates' is a list of winners), no score and no gap of two spaces. It
    does not end with '.': that is a note. The line before it is empty. The line after it
    has no word like 'Championship' or 'Playoff'. A result must follow it
    within 10 lines, thus a note about a cup does not split the league.
    """
    # A line after a text line is the end of a sentence that wraps
    # ('... the FIFA Under-17' / 'World Cup').
    if i > 0 and lines[i - 1].strip():
        return False
    line = _clean_line(lines[i]).strip()
    head = _CUP_HEADING_TAIL.sub("", line).strip()
    if (
        not head
        or not re.match(r"[\"“'A-Z0-9]", head)
        or head.endswith(".")
        or len(head.split()) > 8
        or ":" in head
        or "|" in head
        or _CHAMPIONSHIP_WORD.search(head)
        or re.search(r"\d-\d|\S {2,}\S|\t", head)
        or not _CUP_HEADING_WORD.search(head)
        or _is_result(line)
    ):
        return False
    # The next line with text can say that the cup decides the league.
    following = [_clean_line(x) for x in lines[i + 1 : i + 11]]
    next_text = next((x for x in following if x.strip()), "")
    if _CHAMPIONSHIP_WORD.search(next_text):
        return False
    return any(_is_result(x) for x in following)


def _is_numbered_round(line: str) -> bool:
    """True for a round heading with a number ('Round 12')."""
    round_match = _ROUND.match(line)
    return round_match is not None and round_match["number"] is not None


def _continues_league(line: str) -> bool:
    """True for a numbered round, a date or a result line."""
    return (
        _is_numbered_round(line)
        or _DATE_LINE.match(line) is not None
        or _is_result(line)
    )


def season_part(page: str, anchor: str) -> Optional[str]:
    """Give the part of a page with many seasons that is one season.

    The part starts at the anchor and stops at the next season anchor, a
    heading, or the end of the <pre> block. The
    result is a page with one <pre> block (structure B). None if the page
    has no such anchor.
    """
    start = re.search(
        _SEASON_ANCHOR.format(anchor=re.escape(anchor)),
        page,
        re.IGNORECASE | re.MULTILINE,
    )
    if start is None:
        return None
    body_start = page.find("\n", start.end())
    if body_start == -1:
        return None
    end = _NEXT_SEASON.search(page, body_start)
    body = page[body_start : end.start() if end else len(page)]
    title = _clean(page[start.start() : body_start])
    return f"<h2>{title}</h2>\n<pre>{body}</pre>"


def anchored_page(
    page: str, anchor: str, league_pattern: str = ""
) -> Optional[tuple[str, str]]:
    """Give the page part and the league pattern for the anchor of a season URL.

    - No anchor: the page and league_pattern.
    - A season anchor (a page with many seasons): the part of the season
      (season_part()) and league_pattern.
    - An anchor in a competition heading: the full page, and a pattern for
      the name of that competition. A league_pattern of leagues.yaml wins.
    - Else None: the page has no such anchor.
    """
    if not anchor:
        return page, league_pattern
    part = season_part(page, anchor)
    if part is not None:
        return part, league_pattern
    heading = re.search(
        _HEADING_ANCHOR.format(anchor=re.escape(anchor)),
        page,
        re.IGNORECASE | re.DOTALL,
    )
    if heading is None:
        return None
    name = _clean(heading["name"])
    if _YEAR_HEADING.fullmatch(name):
        # A heading with only a season ('1956'): a page with many seasons
        # (Morocco, Reunion). One title does not give the years of each
        # season, thus the rule does not apply.
        return None
    return page, league_pattern or rf"^{re.escape(name)}$"


def competition_kind(name: str) -> str:
    """Give the kind of a competition name: 'unnamed', 'note', 'cup',
    'lower', 'playoff' or 'league'.

    'unnamed' is a part of a page without a heading, for example the text
    after a final table. It is something other than the league.

    'note' is a sentence that a page has at the place of a heading, for
    example 'Winners qualify for CAF Cup.'. 'league' is all other names: a
    league name, or a page title such as 'Egypt 2004/05'.
    """
    if not name.strip():
        return "unnamed"
    if _is_note(name):
        return "note"
    if _CUP.search(name):
        return "cup"
    if _LOWER.search(name):
        return "lower"
    if _PLAYOFF.search(name):
        return "playoff"
    return "league"


def choose_league(
    competitions: list[Competition], league_pattern: str = ""
) -> LeagueChoice:
    """Choose the national league among the competitions of a page.

    The steps (decision 24):
    1. leagues.yaml (league_pattern): the first competition whose name
       matches it, and that has results or a final table. If no name
       matches, the page has no league: the rules do not guess.
    2. The candidates: competitions with results or a final table whose
       kind is 'league' (not a cup, a lower level, a play-off or a note).
       If the first candidate and 3 or more others have only a place name
       ('Boa Vista', 'Brava', 'Fogo', ...), the page has regional leagues
       only: no league.
    3. If the first candidate has no league word (for example 'Boa Vista',
       an island league of Cape Verde) and a later candidate has a national
       name ('Campeonato Nacional'), the later candidate. An abbreviation
       that ends with L ('NPFL 2023/24') is a league word: else the NPFL
       page gives 'Nigeria National League', the second level. The title
       part of a structure B page ('Nigeria 2003') is the league: this step
       does not apply to it.
    4. Else the first candidate with results; else the first candidate (a
       page with tables only).
    5. Else the first competition with results that is not a cup, as a
       fallback. The reason gives its kind, for example 'fallback (lower)'.
    """
    with_data = [c for c in competitions if _has_results(c) or _has_table(c)]
    names = tuple(c.name for c in with_data)

    def choice(competition: Competition, reason: str) -> LeagueChoice:
        others = tuple(n for n in names if n != competition.name)
        return LeagueChoice(competition, reason, others)

    if league_pattern:
        for competition in with_data:
            if re.search(league_pattern, competition.name, re.IGNORECASE):
                return choice(competition, "leagues.yaml")
        # leagues.yaml names the league, and the page does not have it.
        return LeagueChoice(None, "leagues.yaml: no match", names)

    candidates = [c for c in with_data if competition_kind(c.name) == "league"]
    if candidates:
        first = candidates[0]
        # Many candidates with only a place name ('Boa Vista', 'Brava',
        # 'Fogo', ...): the page has the regional leagues of a season, and
        # not the national league.
        place_names = [
            c
            for c in candidates
            if not c.is_title
            and not _has_league_word(c.name)
            and not _STAGE_WORD.search(c.name)
            and not _NATIONAL.search(c.name)
            # A season of a page with many seasons ('1938/39') is not a
            # place.
            and not re.search(r"\b(?:18|19|20)\d{2}\b", c.name)
        ]
        if first in place_names and len(place_names) >= 4:
            return LeagueChoice(None, "regional leagues only", names)
        if not first.is_title and not _has_league_word(first.name):
            for competition in candidates[1:]:
                national = _NATIONAL.search(competition.name) and _LEAGUE_WORD.search(
                    competition.name
                )
                # A stage of the league ('First Stage') stays the choice
                # unless the national competition has more results.
                if national and (
                    not _STAGE_WORD.search(first.name)
                    or _result_count(competition) > _result_count(first)
                ):
                    return choice(competition, "national name")
        for competition in candidates:
            if _has_results(competition):
                return choice(competition, "first league")
        return choice(first, "tables only")

    # No competition of the kind 'league'. A cup is never the league. A
    # lower level, a play-off or a part without a name can be the only
    # league data of the page (for example the provincial championships of
    # Angola before 1979); the reason shows it.
    for competition in with_data:
        kind = competition_kind(competition.name)
        if kind != "cup" and _has_results(competition):
            return choice(competition, f"fallback ({kind})")
    return LeagueChoice(None, "none", names)


def top_league(page: str, league_pattern: str = "") -> Optional[Competition]:
    """Give the competition of the page that is the national league, or
    None if the page has no competition with results."""
    choice = choose_league(split_competitions(page), league_pattern)
    if choice.competition is None or not _has_results(choice.competition):
        return None
    return choice.competition


def _has_results(competition: Competition) -> bool:
    return any(_is_result(_clean_line(line)) for line in competition.text.splitlines())


def _has_table(competition: Competition) -> bool:
    """True for a final-table heading, or for 3 or more table rows. Some
    pages give the table of a league without a heading, directly under the
    name of the competition ('NSL League - Final Table 1986')."""
    lines = [_clean_line(line) for line in competition.text.splitlines()]
    if any(re.match(r"^\s*Final Tables?\b", line, re.IGNORECASE) for line in lines):
        return True
    rows = sum(bool(re.match(r"^\s*\d+\.\s*\S.*\s\d", line)) for line in lines)
    return rows >= 3


def _vocabulary_pattern() -> re.Pattern[str]:
    """The words of competition names, in all forms: a name in lower case
    ('Championnat national de première division') is not a sentence."""
    parts = [r.pattern for r in (_CUP, _LOWER, _PLAYOFF, _LEAGUE_WORD, _NATIONAL)]
    return re.compile("|".join(f"(?:{p})" for p in parts), re.IGNORECASE)


def _result_count(competition: Competition) -> int:
    return sum(_is_result(_clean_line(line)) for line in competition.text.splitlines())


def _has_league_word(name: str) -> bool:
    return bool(_LEAGUE_WORD.search(name) or _LEAGUE_ABBREVIATION.search(name))


def _is_note(name: str) -> bool:
    """True for a sentence, not a name.

    A sentence ends with '.', or is long, or has more than 5 words and words
    such as 'the', 'were', or has 3 or more words in lower case that are not
    connectors ('Santo Antão (South Zone) no provincial championship held').
    """
    # A note in brackets is a part of a name: 'Championnat National de 1ère
    # Division [aka Primus Ligue]'.
    name = re.sub(r"\[[^\]]*\]?|\([^)]*\)?", "", name).strip()
    words = name.split()
    lower = [
        w
        for w in words
        if w[:1].islower()
        and w.strip("(),'").lower() not in _CONNECTORS
        and not _VOCABULARY.search(w)
    ]
    return (
        name.rstrip().endswith(".")
        or len(words) > 9
        or (len(words) > 5 and _NOTE_WORDS.search(name) is not None)
        or len(lower) >= 3
    )


_VOCABULARY = _vocabulary_pattern()
