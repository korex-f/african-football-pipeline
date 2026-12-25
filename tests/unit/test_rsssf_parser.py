"""
Tests for sources/rsssf/parser.py.

Two kinds of tests:

- Page tests read real RSSSF season pages (tests/fixtures/rsssf/seasons/,
  with their authors in tests/fixtures/rsssf/README.md). Each page shows one
  form that the project found in the pages of Nigeria, Ghana and Egypt. The
  numbers in these tests come from the parser output, after a check against
  the page, and for Ghana 2023/24 against Soccerway.
- Line tests give a short text to one function, for one rule.

The tests do not use the network.
"""

from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from african_football.models.league_model import SwappedMatch
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.sources.rsssf.http import decode_page
from african_football.sources.rsssf.parser import (
    Competition,
    ResultRow,
    _DateResolver,
    _month,
    drop_repeated,
    match_ids,
    parse_lines,
    parse_page,
    split_competitions,
    split_one_block,
    supersede_replayed,
    swap_teams,
    title_years,
    to_source_match,
    top_league,
)

SEASONS = Path(__file__).parent.parent / "fixtures" / "rsssf" / "seasons"


def _page(name: str) -> str:
    return decode_page((SEASONS / name).read_bytes())


def _parse(
    name: str, start: int, end: int, anchor: str = ""
) -> tuple[list[SourceMatch], list[str]]:
    return parse_page(
        _page(name),
        league_code="npfl",
        season="test",
        start_year=start,
        end_year=end,
        timezone="Africa/Lagos",
        source_url=f"https://www.rsssf.org/x/{name}",
        raw_documents=("a" * 64,),
        anchor=anchor,
    )


def _find(matches: list[SourceMatch], home: str, away: str) -> list[SourceMatch]:
    return [m for m in matches if m.home_team_raw == home and m.away_team_raw == away]


def _rows(text: str, start: int = 2023, end: int = 2024) -> list[ResultRow]:
    return parse_lines(Competition("League", text), start, end).rows


# ---------------------------------------------------------------------------
# Page tests: structure A (<h4> and a <pre> block for each competition)
# ---------------------------------------------------------------------------


def test_nigeria_2023_24():
    matches, problems = _parse("nig2024.html", 2023, 2024)
    assert top_league(_page("nig2024.html")).name == "NPFL 2023/24"  # pyright: ignore[reportOptionalMemberAccess]
    # 20 teams: 380 matches, and 1 replay of an abandoned match.
    assert len(matches) == 381
    assert problems == []


def test_note_in_a_column_at_the_right():
    # The note of 'Gombe United 1-1 Rivers United' continues at the right of
    # the next two result lines. These two lines are results.
    matches, _ = _parse("nig2024.html", 2023, 2024)
    [enyimba] = _find(matches, "Enyimba", "Sporting Lagos")
    [akwa] = _find(matches, "Akwa United", "Abia Warriors")
    assert (enyimba.home_goals, enyimba.away_goals) == (2, 0)
    assert (akwa.home_goals, akwa.away_goals) == (3, 1)
    assert enyimba.match_date == date(2024, 1, 7)


def test_ghana_2023_24_agrees_with_soccerway():
    # Soccerway has 306 matches; RSSSF has them all with the same date and
    # score, and also the abandoned match before a replay.
    matches, problems = _parse("gha2024.html", 2023, 2024)
    assert len(matches) == 307
    assert problems == []
    dates = [m.match_date for m in matches if m.match_date]
    assert (min(dates), max(dates)) == (date(2023, 9, 15), date(2024, 6, 16))

    abandoned, replay = _find(matches, "Medeama", "Aduana")
    assert (abandoned.status, abandoned.match_date) == (
        MatchStatus.ABANDONED,
        date(2024, 3, 20),
    )
    assert (replay.status, replay.home_goals, replay.away_goals) == (
        MatchStatus.PLAYED,
        2,
        0,
    )
    assert replay.source_match_id.endswith("#2")


def test_awarded_score_from_the_note():
    # Great Olympics  awd Real Tamale United  [awarded 3-0, RTU forfeited]
    matches, _ = _parse("gha2024.html", 2023, 2024)
    [awarded] = _find(matches, "Great Olympics", "Real Tamale United")
    assert awarded.status is MatchStatus.AWARDED
    assert (awarded.home_goals, awarded.away_goals) == (3, 0)


def test_stages_and_groups():
    matches, _ = _parse("nig2019.html", 2019, 2019)
    assert Counter(m.stage for m in matches) == {
        "Group A": 132,
        "Group B": 132,
        "Playoff Stage": 16,
    }


# ---------------------------------------------------------------------------
# Page tests: structure B (one <pre> block)
# ---------------------------------------------------------------------------


def test_tabs_and_replays():
    matches, problems = _parse("nig05.html", 2005, 2005)
    # 389 played and 4 postponed ('ppd') matches.
    assert len(matches) == 393
    assert problems == []
    [kwara] = _find(matches, "Kwara", "Nationale")  # 'Kwara\t\t3-0 Nationale'
    assert (kwara.home_goals, kwara.away_goals, kwara.match_date) == (
        3,
        0,
        date(2005, 2, 12),
    )
    assert Counter(m.round_name for m in matches)["Replay Round 20"] == 10


def test_table_in_the_middle_does_not_end_the_league():
    # nig01 has 'Table:' after round 10 and after round 20.
    matches, _ = _parse("nig01.html", 2001, 2001)
    # 241 played/awarded (after dropping Round 15 duplicate Katsina 1-0 Sharks),
    # 1 postponed ('ppd'), and 1 annulled ('ann') match.
    assert len(matches) == 243
    assert {m.stage for m in matches} == {"Nigeria 2001"}


def test_heading_without_underline_ends_the_league():
    # 'Division One (Second Level) early 2003' starts the next competition.
    matches, problems = _parse("gha02.html", 2002, 2002)
    assert len(matches) == 240
    assert problems == []
    [match] = _find(matches, "Bofoakwa", "King Faisal")  # ' \t[also reported 1-0]'
    assert (match.home_goals, match.away_goals) == (1, 1)


def test_cup_after_the_final_table_is_not_the_league():
    # The Egypt Cup starts after the final table, without a heading. It has
    # 'bt' and 'drw' lines; the league has none.
    matches, _ = _parse("egy05.html", 2004, 2005)
    # 26 rounds of 7 matches. Round 19 has scores with an en dash ('3–1').
    assert len(matches) == 182
    assert {m.status for m in matches} == {MatchStatus.PLAYED}
    assert "Assiut Petrol." not in {m.home_team_raw for m in matches}


def test_underlined_heading_and_date_on_the_round_line():
    matches, _ = _parse("gha08.html", 2007, 2008)
    assert top_league(_page("gha08.html")).name == "Onetouch Premier League"  # pyright: ignore[reportOptionalMemberAccess]
    assert len(matches) == 241
    first = matches[0]  # 'Round 1 [Dec 2]'
    assert (first.round_name, first.match_date, first.home_team_raw) == (
        "Round 1",
        date(2007, 12, 2),
        "Liberty",
    )


def test_date_of_two_days_and_round_without_date():
    matches, _ = _parse("nig99.html", 1999, 1999)
    # 'Round 16 [Mar 24,25]' gives the first day.
    assert {m.match_date for m in matches if m.round_name == "Round 16"} == {
        date(1999, 3, 24)
    }
    # 'Round 21' has no date. Its matches must not get the date of round 20.
    assert {m.match_date for m in matches if m.round_name == "Round 21"} == {None}


# ---------------------------------------------------------------------------
# Page tests: pages with many seasons, and pages without results
# ---------------------------------------------------------------------------


def test_season_part_of_a_page_with_many_seasons():
    matches_77, _ = _parse("nig72.html", 1977, 1977, anchor="77")
    assert [(m.home_team_raw, m.away_team_raw) for m in matches_77] == [
        ("Racca Rovers", "IICC Shooting Stars"),
        ("IICC Shooting Stars", "Spartans (Owerri)"),
        ("Stationery Stores", "Enugu Rangers"),
    ]
    assert {m.match_date for m in matches_77} == {date(1977, 12, 8)}

    # 1972 has no results on the page: not the results of 1977.
    matches_72, problems = _parse("nig72.html", 1972, 1972, anchor="72")
    assert (matches_72, problems) == ([], [])


def test_anchor_without_bold():
    # ghahist.html: '<a name="64">1963/64</a>' without <b>. Tables only.
    assert _parse("ghahist.html", 1963, 1964, anchor="64") == ([], [])


def test_unknown_anchor_is_a_problem():
    assert _parse("ghahist.html", 1963, 1964, anchor="99") == (
        [],
        ["no season part for the anchor #99"],
    )


def test_anchor_in_a_competition_heading():
    # zaire2022.html: '<h4><a name="lina">Linafoot 2021/22</a></h4>'. The
    # anchor names the competition of a page with one season. The page has
    # the cup and the regional leagues too.
    matches, _ = _parse("zaire2022.html", 2022, 2022, anchor="lina")
    counted = [
        m for m in matches if m.status in (MatchStatus.PLAYED, MatchStatus.AWARDED)
    ]
    # 20 teams, one round-robin: 190 matches.
    assert len(counted) == 190
    assert {m.stage for m in matches} == {"Linafoot 2021/22"}
    # The page title (2021/22) gives the years of the dates, not the label.
    assert min(m.match_date for m in matches if m.match_date) == date(2021, 9, 15)


def test_crosstable_is_reported():
    matches, problems = _parse("gha2013.html", 2012, 2013)
    assert len(matches) == 242
    assert problems == ["16 lines of a results grid or crosstable not read"]


def test_page_with_only_a_grid_is_reported():
    # 'Zamalek  0-0 2-2': the two results of one team against Zamalek.
    assert _parse("egy53.html", 1952, 1953) == (
        [],
        ["9 lines of a results grid or crosstable not read"],
    )


def test_page_with_a_table_only():
    # The only result-like line is 'Cup Final: Al Mokaoulun 2-0 Al Mehalla'.
    assert _parse("egy95.html", 1994, 1995) == ([], [])


# ---------------------------------------------------------------------------
# Line tests
# ---------------------------------------------------------------------------


def test_result_line_forms():
    rows = _rows(
        "[Sep 15]\n"
        "Real Tamale United      1-0 Hearts of Oak\n"
        "Kwara\t\t3-0 Nationale\n"
        "Bofoakwa\t      1-1 King Faisal \t[also reported 1-0]\n"
        "FC De Leo               1-1 EFCC                    [4-5 pen]\n"
    )
    assert [(r.home, r.result, r.away, r.note) for r in rows] == [
        ("Real Tamale United", "1-0", "Hearts of Oak", None),
        ("Kwara", "3-0", "Nationale", None),
        ("Bofoakwa", "1-1", "King Faisal", "also reported 1-0"),
        ("FC De Leo", "1-1", "EFCC", "4-5 pen"),
    ]


def test_lines_that_are_not_results():
    rows = _rows(
        " 1.Enyimba FC (Aba)                  38 21  9  8 63-22 72 Champions\n"
        "Cup Final: Al Mokaoulun 2-0 Al Mehalla\n"
        "Zamalek     0-0 2-2 [*1]\n"
        "NB: the 3-0 result was annulled\n"
        "  [Tamer Abdel Hamid 47, Sameh Youssef 53]\n"
        "[*14] w/o goals rd 14 (Liberty bt Goldfields by 1)\n"
    )
    assert rows == []


def test_scorer_list_over_two_lines():
    rows = _rows(
        "Zamalek       4-1 G Mehalla\n"
        "  [Tamer Abdel Hamid 47, Sameh Youssef 53, Tarek El-Sayed 56,\n"
        "   Abdel Halim Ali 80; Ikrami Abdel Aziz 45+2]\n"
        "Ahly          2-0 Masry\n"
    )
    assert [(r.home, r.away) for r in rows] == [
        ("Zamalek", "G Mehalla"),
        ("Ahly", "Masry"),
    ]


def test_line_that_looks_like_a_result_is_reported():
    parsed = parse_lines(
        Competition("League", "Sportnet                4-0     [?]\n"), 2002, 2002
    )
    assert parsed.rows == []
    assert parsed.unparsed == ["Sportnet                4-0     [?]"]


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        # A season over two years: a month before the first month is in the
        # second year.
        (["[Sep 15]", "[Dec 30]", "[Jan 2]", "[Jun 16]"], [2023, 2023, 2024, 2024]),
        # A date with its year.
        (["[Sep 15]", "[Jan 2, 2025]"], [2023, 2025]),
    ],
)
def test_year_of_a_date(dates, expected):
    text = "".join(f"{d}\nHome {i}   1-0 Away {i}\n" for i, d in enumerate(dates))
    assert [r.match_date.year for r in _rows(text)] == expected  # pyright: ignore[reportOptionalMemberAccess]


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        # A calendar-year season that ends in January (Namibia 1992).
        (["[Mar 7]", "[Dec 30]", "[Jan 2]"], [(2015, 3), (2015, 12), (2016, 1)]),
        # A calendar-year season that starts in December (Burkina Faso 2001):
        # most dates are in 2015, thus December is in 2014 (decision 29).
        (["[Dec 23]", "[Jan 5]", "[Mar 1]"], [(2014, 12), (2015, 1), (2015, 3)]),
        # All dates in one year.
        (["[Feb 1]", "[Jun 6]", "[Nov 30]"], [(2015, 2), (2015, 6), (2015, 11)]),
        # A date with its year does not move.
        (
            ["[Dec 23]", "[Jan 5]", "[Mar 1]", "[Dec 20, 2015]"],
            [(2014, 12), (2015, 1), (2015, 3), (2015, 12)],
        ),
    ],
)
def test_dates_of_a_calendar_year_season(dates, expected):
    text = "".join(f"{d}\nHome {i}   1-0 Away {i}\n" for i, d in enumerate(dates))
    rows = _rows(text, 2015, 2015)
    assert [(r.match_date.year, r.match_date.month) for r in rows] == expected  # pyright: ignore[reportOptionalMemberAccess]


def test_round_with_a_date_and_a_round_without():
    rows = _rows("Round 1 [Dec 2]\nA   1-0 B\nRound 2\nC   1-0 D\n")
    assert [(r.round_name, r.round_number, r.match_date) for r in rows] == [
        ("Round 1", 1, date(2023, 12, 2)),
        ("Round 2", 2, None),
    ]


def test_play_off_is_a_stage():
    rows = _rows("Round 30\nA   1-0 B\nRelegation Playoff [May 4]\nC   1-0 D\n")
    assert [r.stage for r in rows] == ["League", "Relegation Playoff"]


def test_a_playoff_heading_with_a_colon_is_a_stage():
    # Egypt 1997/98: 'Relegation Playoff:' after the table. Without the
    # colon rule, its match was a match of the last round of the league.
    rows = _rows(
        "Round 20 [Jun 9]\n"
        "Shams       2-4 Masry\n"
        "\n"
        "Relegation Playoff:\n"
        "\n"
        "Baladeya M  2-1 Ghazl Suez\n"
    )
    assert [(r.stage, r.round_name) for r in rows] == [
        ("League", "Round 20"),
        ("Relegation Playoff", None),
    ]


NIGERIA_2005_WEEK_20 = (
    "Round 20\n"
    "[Jul 16]\n"
    "Kwara\t\t1-1 Insurance\n"
    "NPA\t\t3-1 Berger\n"
    "[Aug 24]\n"
    "Tornadoes\tppd Sharks\n"
    "\n"
    "Replay Round 20\n"
    "[Nov 20]\n"
    "Tornadoes\t3-0 Sharks\n"
    "[Nov 23]\n"
    "NPA\t\t3-0 Berger\n"
    "[Nov 23]\n"
    "Kwara\t\tawd Insurance\t\t[0-3 awarded; Kwara walkover]\n"
)


def test_a_replay_round_replaces_the_played_matches_of_its_round():
    # Nigeria 2005: the matches of week 20 were played, and then cancelled
    # (a dispute about referees). The replay round has the final results.
    rows = supersede_replayed(_rows(NIGERIA_2005_WEEK_20, 2005, 2005))
    assert [(r.home, r.away, r.round_name, r.result) for r in rows] == [
        ("Kwara", "Insurance", "Round 20", "ann"),
        ("NPA", "Berger", "Round 20", "ann"),
        ("Tornadoes", "Sharks", "Round 20", "ppd"),
        ("Tornadoes", "Sharks", "Replay Round 20", "3-0"),
        ("NPA", "Berger", "Replay Round 20", "3-0"),
        ("Kwara", "Insurance", "Replay Round 20", "awd"),
    ]


def test_a_replay_that_a_note_names_replaces_the_earlier_match():
    # Nigeria 2008/09, round 30: the first match is annulled, and the same
    # line comes again as a replay. The earlier row of the same teams in
    # another round is not a match that the replay replaces.
    rows = supersede_replayed(
        _rows(
            "Round 4\n"
            "Kano Pillars        0-0 Ocean Boys\n"
            "Round 30\n"
            "[Mar 28]\n"
            "Kano Pillars        0-0 Ocean Boys             [annulled?!]\n"
            "[Apr 15]\n"
            "Kano Pillars        0-0 Ocean Boys             [replay?!]\n",
            2008,
            2009,
        )
    )
    assert [r.result for r in rows] == ["0-0", "ann", "0-0"]


def test_a_match_with_a_replay_ordered_note_is_replaced_by_the_next_one():
    # Nigeria 2007/08, round 35: the award is replaced by a replay. The
    # note of the other row has 'replay ordered' too, but no later row of
    # the same teams: the row stays.
    rows = supersede_replayed(
        _rows(
            "Round 35\n"
            "[Apr 19]\n"
            "Nasarawa United     1-1 Kano Pillars             [award of 0-3 revoked; replay\n"
            "[Apr 20]                                          ordered but also revoked;\n"
            "Gombe United        2-0 Wikki Tourists            original result stood]\n"
            "Kwara United        awd Niger Tornadoes          [awarded 3-0, Tornadoes walked\n"
            "[May 15]                                          off at 1-1; later replay ordered]\n"
            "Kwara United        3-1 Niger Tornadoes       \n",
            2007,
            2008,
        )
    )
    assert [(r.home, r.result) for r in rows] == [
        ("Nasarawa United", "1-1"),
        ("Gombe United", "2-0"),
        ("Kwara United", "ann"),
        ("Kwara United", "3-1"),
    ]


def test_a_match_without_a_replay_does_not_change():
    rows = _rows("Round 1\nA   1-0 B\nRound 2\nB   1-0 A\n")
    assert supersede_replayed(rows) == rows


# ---------------------------------------------------------------------------
# to_source_match and match_ids
# ---------------------------------------------------------------------------


def _row(**changes: Any) -> ResultRow:
    fields: dict[str, Any] = dict(
        stage="League",
        round_name="Round 1",
        round_number=1,
        match_date=date(2023, 9, 15),
        home="Hearts of Oak",
        away="Kotoko",
        result="2-1",
        note=None,
    )
    fields.update(changes)
    return ResultRow(**fields)


def _match(row: ResultRow) -> SourceMatch:
    return to_source_match(
        row,
        match_id="id",
        source_url="https://www.rsssf.org/tablesg/gha2024.html",
        league_code="gh_pl",
        season="2023/2024",
        timezone="Africa/Accra",
        raw_documents=("a" * 64,),
    )


@pytest.mark.parametrize(
    ("result", "note", "status", "goals", "penalties"),
    [
        ("2-1", None, MatchStatus.PLAYED, (2, 1), (None, None)),
        ("1-1", "4-5 pen", MatchStatus.PLAYED, (1, 1), (4, 5)),
        ("1-1", "aet, 0-3 pen", MatchStatus.PLAYED, (1, 1), (0, 3)),
        # A penalty in a match that is not a draw is not a shootout.
        (
            "1-0",
            "Masry scored from a 1-0 pen",
            MatchStatus.PLAYED,
            (1, 0),
            (None, None),
        ),
        (
            "awd",
            "awarded 3-0, RTU forfeited",
            MatchStatus.AWARDED,
            (3, 0),
            (None, None),
        ),
        (
            "awd",
            "0-3 awarded; originally 1-1",
            MatchStatus.AWARDED,
            (0, 3),
            (None, None),
        ),
        ("awd", None, MatchStatus.AWARDED, (None, None), (None, None)),
        ("w/o", None, MatchStatus.AWARDED, (None, None), (None, None)),
        ("abd", "abandoned at 1-1", MatchStatus.ABANDONED, (None, None), (None, None)),
        ("unk", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("bt", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("lt", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("drw", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        # Decision 25.
        ("3-0*", "* aet", MatchStatus.PLAYED, (3, 0), (None, None)),
        ("3-?", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("?-?", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("tie", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("---", None, MatchStatus.UNKNOWN, (None, None), (None, None)),
        ("ppd", None, MatchStatus.POSTPONED, (None, None), (None, None)),
        (
            "ann",
            "annulled; finished 1-0",
            MatchStatus.CANCELLED,
            (None, None),
            (None, None),
        ),
        ("n/p", None, MatchStatus.CANCELLED, (None, None), (None, None)),
        (
            "n/p",
            "0-3 awarded; Ranchers Bees dns",
            MatchStatus.AWARDED,
            (0, 3),
            (None, None),
        ),
        # An award that the note revokes does not count.
        (
            "n/p",
            "awarded 3-0, Hearts of Oak dns; decision revoked on appeal",
            MatchStatus.CANCELLED,
            (None, None),
            (None, None),
        ),
        (
            "n/p",
            "first awarded 0-3, Forest dns; award revoked Aug 6",
            MatchStatus.CANCELLED,
            (None, None),
            (None, None),
        ),
        (
            "awd",
            "African Stars dns; awarded 2-0; later annulled",
            MatchStatus.CANCELLED,
            (None, None),
            (None, None),
        ),
        (
            "awd",
            "Kagera dns, awarded 2-0 - annulled",
            MatchStatus.CANCELLED,
            (None, None),
            (None, None),
        ),
        (
            "n/p",
            "Raadsan dns; awarded 3-0 but later annulled",
            MatchStatus.CANCELLED,
            (None, None),
            (None, None),
        ),
        # These notes do not revoke the award.
        (
            "awd",
            "annulled; 0-3 awarded; originally 2-1",
            MatchStatus.AWARDED,
            (0, 3),
            (None, None),
        ),
        (
            "awd",
            "awarded 0-2; abandoned at 0-1 after a penalty award to Karonga was revoked",
            MatchStatus.AWARDED,
            (0, 2),
            (None, None),
        ),
        (
            "awd",
            "awarded 2-0, Nakuru dns; to be annulled?",
            MatchStatus.AWARDED,
            (2, 0),
            (None, None),
        ),
        (
            "awd",
            "awarded 0-3, BA United used ineligible player; award revoked?",
            MatchStatus.AWARDED,
            (0, 3),
            (None, None),
        ),
    ],
)
def test_result_to_source_match(result, note, status, goals, penalties):
    match = _match(_row(result=result, note=note))
    assert match.status is status
    assert (match.home_goals, match.away_goals) == goals
    assert (match.pen_home, match.pen_away) == penalties
    assert match.source == "rsssf"
    assert match.kickoff_local is None


def test_same_teams_cannot_play():
    with pytest.raises(ValidationError):
        _match(_row(away="Hearts of Oak"))


def test_match_ids_are_stable_and_unique():
    rows = [
        _row(),
        _row(stage="Playoff"),
        _row(),
        _row(home="Kotoko", away="Hearts of Oak"),
    ]
    assert match_ids(rows, "gh_pl", "2023/2024") == [
        "gh_pl/2023/2024/League/Hearts of Oak-Kotoko",
        "gh_pl/2023/2024/Playoff/Hearts of Oak-Kotoko",
        "gh_pl/2023/2024/League/Hearts of Oak-Kotoko#2",
        "gh_pl/2023/2024/League/Kotoko-Hearts of Oak",
    ]


def test_split_competitions_of_structure_a():
    names = [c.name for c in split_competitions(_page("gha2024.html"))]
    assert names[:3] == ["Ghana Premier League", "MTN FA Cup 2023/24", "Super Cup 2024"]


# ---------------------------------------------------------------------------
# Structure B boundaries: forms that the fixtures do not show alone
# ---------------------------------------------------------------------------


def _one_block(text: str) -> str:
    return f"<h2>Ghana 2003</h2>\n<pre>\n{text}</pre>"


def test_final_table_before_the_results():
    # The table rows are not results. Thus 'Top scorers:' after the table
    # does not end the league, and the results after it are in the league.
    # A row from 10 has no space at the start. With single spaces and a word
    # after the points, '10.Kotoko 2 0 0 2 1-3 0 Relegated' has the form of
    # a result line ('0 Relegated' as the away team) without the table rule.
    # Two such rows (the relegated teams) start a 'table after results'.
    page = _one_block(
        "Final Table:\n"
        " 9.Hearts of Oak     2  2  0  0  3-1  6\n"
        "10.Kotoko 2 0 0 2 1-3 0 Relegated\n"
        "11.Ashanti 2 0 0 2 0-2 0 Relegated\n"
        "\n"
        "Top scorers: Ofori 2\n"
        "\n"
        "Round 1\n"
        "Hearts of Oak   2-1 Kotoko\n"
    )
    league = top_league(page)
    assert league is not None
    assert [r.home for r in parse_lines(league, 2003, 2003).rows] == ["Hearts of Oak"]


def test_table_in_the_middle_with_text_after_it():
    # Only a 'Final Table' can end the league, not a table after round 1.
    page = _one_block(
        "Round 1\n"
        "Hearts of Oak   2-1 Kotoko\n"
        "Table:\n"
        " 1.Hearts of Oak     1  1  0  0  2-1  3\n"
        "Top scorers after round 1: Ofori 2\n"
        "Round 2\n"
        "Kotoko          1-1 Hearts of Oak\n"
    )
    league = top_league(page)
    assert league is not None
    assert len(parse_lines(league, 2003, 2003).rows) == 2


def test_competition_heading_without_underline():
    page = _one_block(
        "Round 1\n"
        "Hearts of Oak   2-1 Kotoko\n"
        "\n"
        "Division One (Second Level) early 2003\n"
        "\n"
        "Round 1\n"
        "Voradep         1-0 Delorm Royals\n"
    )
    assert [c.name for c in split_competitions(page)] == [
        "Ghana 2003",
        "Division One (Second Level) early 2003",
    ]
    league = top_league(page)
    assert league is not None
    assert [r.home for r in parse_lines(league, 2003, 2003).rows] == ["Hearts of Oak"]


# ---------------------------------------------------------------------------
# Result-line forms (decision 25)
# ---------------------------------------------------------------------------


def test_algeria_1972_73_scores_with_an_en_dash():
    # All scores have an en dash ('1–1'). Before decision 25, 1 match.
    # The page gives round 10 two times (the same 8 lines). The repeated
    # lines are removed (decision 52): 240 matches, 16 teams.
    matches, problems = _parse("alg73.html", 1972, 1973)
    assert len(matches) == 240
    assert problems == []
    assert Counter(m.round_name for m in matches)["Round 10"] == 8
    [match] = _find(matches, "CS Constantine", "MC Alger")[:1]
    assert (match.home_goals, match.away_goals) == (1, 1)


def test_morocco_1995_96_teams_first_and_underlined_rounds():
    # 'COD Meknes      - SA Sale           5-2'. Each 'Round N' has a line
    # of '=' under it: a round of the league, not a new competition.
    matches, problems = _parse("maro96.html", 1995, 1996)
    assert top_league(_page("maro96.html")).name == "Morocco 1995/96"  # pyright: ignore[reportOptionalMemberAccess]
    assert len(matches) == 240
    assert problems == []
    [match] = _find(matches, "COD Meknes", "SA Sale")
    assert (match.round_name, match.home_goals, match.away_goals) == ("Round 1", 5, 2)


def test_two_leg_lines_are_reported():
    # 'ex-Benfica Nampula  2-0  1-5 AD Pemba  [agg 3-5]': the order of the
    # second leg is not certain. The parser does not read these lines.
    matches, problems = _parse("moz78.html", 1978, 1978)
    assert len(matches) == 11
    assert problems == ["5 lines of two-leg ties not read"]
    assert _find(matches, "ex-Benfica Nampula", "AD Pemba") == []


def test_grid_rows_with_a_mark_are_reported():
    # 'Simunye FC 0-2 1-1 awd 0-3 ... xxx 0-2': not 'Simunye FC 0-2 1-1'.
    matches, problems = _parse("swaz97.html", 1997, 1997)
    assert len(matches) == 13
    assert problems == ["16 lines of a results grid or crosstable not read"]


def test_score_in_a_note_is_not_a_result():
    # '[Sep 26]       as a 2-0 win]' ends the note of 'Stade  awd
    # Bingerville', in a column at the right: it is a part of that note.
    matches, problems = _parse("ivo04.html", 2004, 2004)
    assert len(matches) == 182
    assert problems == []
    league = top_league(_page("ivo04.html"))
    assert league is not None
    rows = parse_lines(league, 2004, 2004).rows
    [row] = [r for r in rows if (r.home, r.away) == ("Stade", "Bingerville")]
    assert row.note is not None and row.note.endswith("as a 2-0 win")


def test_sentence_with_numbers_is_not_a_result():
    # 'Rounds 10-14 and final tables missing.'
    matches, problems = _parse("burkf98.html", 1997, 1998)
    assert len(matches) == 8
    assert problems == []


def test_team_name_in_lower_case():
    # 'kotoko           2-0 New Edubiase': a wide gap, thus not a sentence.
    matches, _ = _parse("gha2010.html", 2009, 2010)
    assert len(matches) == 240
    assert len(_find(matches, "kotoko", "New Edubiase")) == 1


def test_scores_in_a_note_do_not_make_a_grid_row():
    # 'Fovu  1-1 Canon  [awarded 3-0; originally 1-1, ...': three scores,
    # two of them in the note.
    matches, problems = _parse("kam2015.html", 2015, 2015)
    assert len(matches) == 309
    assert problems == []
    assert len(_find(matches, "Fovu", "Canon")) == 1


def test_result_word_in_upper_case():
    # 'Express   Ppd UEB'
    matches, _ = _parse("oeg97.html", 1997, 1997)
    assert Counter(m.status for m in matches) == {
        MatchStatus.PLAYED: 91,
        MatchStatus.POSTPONED: 4,
    }


def test_new_result_line_forms():
    rows = _rows(
        "MC Oran \t\t1–1 JSM Tiaret\n"
        "Académica   1-0  0-2* Desportivo\t[* aet]\n"
        "Jijel SD    3-0* CRE Constantine\n"
        "Jijel SD    3-0*CRE Constantine\n"
        "Sharks      ?-? Lobi\n"
        "Wikki       3-? Pillars\n"
        "Bo Rangers  --- Old Edwardians\n"
        "Gombe       ppd Enyimba\n"
        "Gabros      ann El Kanemi   [annulled; finished 1-0]\n"
        "Kenya Rlys  tie Lake Warriors\n"
        "Al-Menya - Al-Ahly   1-3\n"
        "FC HellBourg. - US Ste Anne : 6-1\n"
    )
    assert [(r.home, r.result, r.away) for r in rows] == [
        ("MC Oran", "1-1", "JSM Tiaret"),
        ("Jijel SD", "3-0*", "CRE Constantine"),
        ("Jijel SD", "3-0*", "CRE Constantine"),
        ("Sharks", "?-?", "Lobi"),
        ("Wikki", "3-?", "Pillars"),
        ("Bo Rangers", "---", "Old Edwardians"),
        ("Gombe", "ppd", "Enyimba"),
        ("Gabros", "ann", "El Kanemi"),
        ("Kenya Rlys", "tie", "Lake Warriors"),
        ("Al-Menya", "1-3", "Al-Ahly"),
        ("FC HellBourg.", "6-1", "US Ste Anne"),
    ]


def test_new_lines_that_are_not_results():
    parsed = parse_lines(
        Competition(
            "League",
            "MC Alger   -  Paradou AC\n"
            "Round 19 [postponed from Mar 2-4 due to a strike]\n"
            "Table (based on known results w/o some goals):\n"
            "losing 1-2 to SO Armée in round 13\n"
            "Fovu  1-1 Canon  [award of 3-0 revoked\n"
            "Denver Sun 1-0 xxx 1-0 2-1\n"
            "Buffles du Borgou        XXX    1-0    XXX    0-0    3-1\n"
            "13 CS Hammam Lif   \t26   6   8  12  22  30   26  [0 1 1 2-3 1] Relegated\n"
            "Etoile du Congo  11-0 5-0 Racing Club\n",
        ),
        2003,
        2003,
    )
    assert [(r.home, r.away) for r in parsed.rows] == [("Fovu", "Canon")]
    # A table row without '13.' has the form of a result: it is reported.
    assert parsed.unparsed == [
        "losing 1-2 to SO Armée in round 13",
        "13 CS Hammam Lif   \t26   6   8  12  22  30   26  [0 1 1 2-3 1] Relegated",
    ]
    assert (parsed.grid_lines, parsed.two_leg_lines) == (2, 1)


def test_note_parts_in_a_column_join_their_note():
    # The next parts of a note are at the right of the next lines: after a
    # date, or after the next result.
    rows = _rows(
        "Orlando Pirates   awd African Stars     [African Stars dns;\n"
        "[Jun 17]                                 awarded 2-0; later annulled]\n"
        "Tema Youth        n/p Hearts of Oak     [awarded 3-0, Hearts of Oak dns;\n"
        "King Faisal       1-1 Heart of Lions     3 points deducted;\n"
        "[Oct 22]                                 decision revoked on appeal]\n"
        "Kotoko            2-0 Hearts of Oak\n"
        "Fovu              1-1 Canon             [awarded 3-0; Canon used an\n"
        "                                         ineligible player]\n"
    )
    assert [(r.home, r.note) for r in rows] == [
        ("Orlando Pirates", "African Stars dns; awarded 2-0; later annulled"),
        (
            "Tema Youth",
            "awarded 3-0, Hearts of Oak dns; 3 points deducted; "
            "decision revoked on appeal",
        ),
        ("King Faisal", None),
        ("Kotoko", None),
        ("Fovu", "awarded 3-0; Canon used an ineligible player"),
    ]
    assert rows[3].match_date == date(2023, 10, 22)


def test_scorers_do_not_join_the_note_of_a_result():
    rows = _rows(
        "Zamalek       4-1 G Mehalla   [replay;\n"
        "  [Tamer Abdel Hamid 47,\n"
        "   Abdel Halim Ali 80]\n"
    )
    assert rows[0].note == "replay;"


# ---------------------------------------------------------------------------
# Dates (decision 29)
# ---------------------------------------------------------------------------


def test_title_years_give_the_dates_of_a_season_over_two_years():
    # The list of champions gives '2019'; the page title is 'Angola 2018/19'.
    page = _page("ango2019.html")
    assert title_years(page) == (2018, 2019)
    matches, _ = _parse("ango2019.html", 2019, 2019)
    dates = [m.match_date for m in matches if m.match_date]
    assert (min(dates), max(dates)) == (date(2018, 10, 27), date(2019, 5, 19))


def test_title_years_when_the_list_gives_the_start_year():
    # The list gives '2014'; the title is 'Chad 2014/15'. Without the title,
    # most dates (January to June) are in the year of the list.
    page = (
        "<title>Chad 2014/15</title>\n<h2>Chad 2014/15</h2>\n<pre>\n"
        + "".join(
            f"{d}\nHome {i}   1-0 Away {i}\n"
            for i, d in enumerate(
                [
                    "[Sep 20]",
                    "[Nov 1]",
                    "[Feb 7]",
                    "[Mar 14]",
                    "[Apr 4]",
                    "[May 9]",
                    "[Jun 6]",
                ]
            )
        )
        + "</pre>"
    )
    matches, _ = parse_page(
        page,
        league_code="x",
        season="2014",
        start_year=2014,
        end_year=2014,
        timezone="Africa/Ndjamena",
        source_url="u",
        raw_documents=(),
    )
    assert [m.match_date.year for m in matches] == [2014, 2014] + [2015] * 5  # pyright: ignore[reportOptionalMemberAccess]


def test_date_with_its_year_does_not_move_the_window():
    # Eritrea 2009. As December dates without a year, the two dates of
    # 2008 make the window December 2009 to November 2010: [Jan 7] in 2010.
    rows = _rows(
        "[Dec 28, 2008]\nA   1-0 B\n[Dec 30, 2008]\nC   1-0 D\n[Jan 7]\nE   1-0 F\n",
        2009,
        2009,
    )
    assert [r.match_date for r in rows] == [
        date(2008, 12, 28),
        date(2008, 12, 30),
        date(2009, 1, 7),
    ]


def test_calendar_year_season_that_starts_in_december():
    matches, _ = _parse("burkf01.html", 2001, 2001)
    years = Counter(m.match_date.year for m in matches if m.match_date)
    assert years == {2000: 12, 2001: 120}
    assert min(m.match_date for m in matches if m.match_date) == date(2000, 12, 23)


def test_dates_out_of_sequence_stay_in_one_year():
    # Chad 2008 lists August before July. The first date on the page is not
    # the start of the season.
    matches, _ = _parse("tsja08.html", 2008, 2008)
    dates = [m.match_date for m in matches if m.match_date]
    assert {d.year for d in dates} == {2008}
    assert min(dates) == date(2008, 7, 20)


def test_date_on_a_group_heading():
    # Nigeria 2006, round 18: 'Group A [Aug 13]'.
    league = top_league(_page("nig06.html"))
    assert league is not None
    rows = [
        r for r in parse_lines(league, 2006, 2006).rows if r.round_name == "Round 18"
    ]
    assert len(rows) == 11
    assert None not in {r.match_date for r in rows}
    assert rows[0].match_date == date(2006, 8, 13)


@pytest.mark.parametrize(
    ("word", "month"),
    [
        ("Sep", 9),
        ("Sept", 9),
        ("September", 9),
        ("Mai", 5),
        ("Maio", 5),
        ("Févr", 2),
        ("Fev", 2),
        ("Avr", 4),
        ("Abr", 4),
        ("Juin", 6),
        ("Juil", 7),
        ("Juillet", 7),
        ("Août", 8),
        ("Ago", 8),
        ("Set", 9),
        ("Outubro", 10),
        ("Déc", 12),
        ("Dez", 12),
        ("Round", None),
        ("Kogi", None),
    ],
)
def test_month_names(word, month):
    assert _month(word) == month


def test_french_and_portuguese_dates():
    rows = _rows(
        "[Mai 19]\nA   1-0 B\n[Févr 3]\nC   1-0 D\n[Out 12]\nE   1-0 F\n", 2023, 2024
    )
    assert [r.match_date for r in rows] == [
        date(2024, 5, 19),
        date(2024, 2, 3),
        date(2023, 10, 12),
    ]


@pytest.mark.parametrize(
    ("dates", "years"),
    [
        # A season over two years with dates only in January to June: the
        # second half of the season.
        (["[Feb 3]", "[Mar 10]", "[Jun 2]"], [2024, 2024, 2024]),
        # A postponed match listed in its round (a short step back) does not
        # change the window.
        (["[Sep 1]", "[Nov 30]", "[Sep 8]", "[Feb 1]"], [2023, 2023, 2023, 2024]),
    ],
)
def test_window_of_a_season_over_two_years(dates, years):
    text = "".join(f"{d}\nHome {i}   1-0 Away {i}\n" for i, d in enumerate(dates))
    assert [r.match_date.year for r in _rows(text, 2023, 2024)] == years  # pyright: ignore[reportOptionalMemberAccess]


def test_season_longer_than_12_months_wraps_late_rounds():
    # Egypt 2019/20: the league stopped in March 2020 and started again in
    # August 2020. Late dates wrap into 2020 instead of jumping back to 2019.
    dates = ["[Sep 20]", "[Dec 1]", "[Mar 10]", "[Aug 8]", "[Sep 12]"]
    text = "".join(f"{d}\nHome {i}   1-0 Away {i}\n" for i, d in enumerate(dates))
    parsed = parse_lines(Competition("League", text), 2019, 2020)
    assert [r.match_date for r in parsed.rows] == [
        date(2019, 9, 20),
        date(2019, 12, 1),
        date(2020, 3, 10),
        date(2020, 8, 8),
        date(2020, 9, 12),
    ]
    assert parsed.year_jumps == 0


def test_season_longer_than_12_months_keeps_postponed_matches_safe():
    # Morocco 2019/20: a delayed Round 9 match was played on Jul 27 2020
    # before Round 10 resumes on Dec 21 2019. Rounds 21-30 finish in Aug-Oct 2020.
    rows = _rows(
        "Round 1\n"
        "[Sep 14]\n"
        "A   1-0 B\n"
        "Round 9\n"
        "[Jan 5]\n"
        "C   1-0 D\n"
        "[Jul 27]\n"
        "E   0-0 F\n"
        "Round 10\n"
        "[Dec 21]\n"
        "G   2-1 H\n"
        "Round 21\n"
        "[Mar 13]\n"
        "I   2-1 J\n"
        "[Aug 10]\n"
        "K   3-2 L\n"
        "Round 30\n"
        "[Oct 11]\n"
        "M   1-0 N\n",
        2019,
        2020,
    )
    assert [r.match_date for r in rows] == [
        date(2019, 9, 14),
        date(2020, 1, 5),
        date(2020, 7, 27),
        date(2019, 12, 21),
        date(2020, 3, 13),
        date(2020, 8, 10),
        date(2020, 10, 11),
    ]


def test_date_window_keeps_rescheduled_late_round_in_second_year():
    # Somalia 2025/26: Round 20 starts with Feb 20-22 rescheduled fixtures
    # before Aug 6-14 finish the season. August dates stay in 2026.
    rows = _rows(
        "Round 1\n"
        "[Dec 31]\n"
        "A   1-0 B\n"
        "[Feb 11]\n"
        "C   1-0 D\n"
        "Round 19\n"
        "[Jul 18]\n"
        "E   1-0 F\n"
        "Round 20\n"
        "[Feb 20]\n"
        "G   0-0 H\n"
        "[Feb 22]\n"
        "I   1-3 J\n"
        "[Aug 6]\n"
        "K   2-4 L\n"
        "Round 22\n"
        "[Aug 14]\n"
        "M   0-0 N\n",
        2025,
        2026,
    )
    assert [r.match_date for r in rows] == [
        date(2025, 12, 31),
        date(2026, 2, 11),
        date(2026, 7, 18),
        date(2026, 2, 20),
        date(2026, 2, 22),
        date(2026, 8, 6),
        date(2026, 8, 14),
    ]


def test_early_postponed_match_does_not_push_next_round_forward():
    rows = _rows(
        "Round 1\n"
        "[Sep 15]\n"
        "Home A   1-0 Away A\n"
        "Round 2\n"
        "[Sep 22]\n"
        "Home B   1-0 Away B\n"
        "[May 10]\n"
        "Home C   1-0 Away C\n"
        "Round 3\n"
        "[Sep 20]\n"
        "Home D   1-0 Away D\n",
        2023,
        2024,
    )
    assert [r.match_date for r in rows] == [
        date(2023, 9, 15),
        date(2023, 9, 22),
        date(2024, 5, 10),
        date(2023, 9, 20),
    ]


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Togo 2009-2011", None),
        ("Togo 2009-11", None),
        ("Togo 2009–2011", None),
        ("Nigeria 1970-1979", None),
        ("Lesotho 2021-22", (2021, 2022)),
        ("Angola 2018/19", (2018, 2019)),
    ],
)
def test_title_years_multi_year_ranges(title, expected):
    assert title_years(f"<TITLE>{title}</TITLE>") == expected


def test_parse_page_uses_season_years_for_multi_year_title():
    page = (
        "<TITLE>Togo 2009-2011</TITLE>\n"
        "<h4>Championnat National 2009</h4>\n"
        "<pre>\n"
        "Round 1 [Feb 22]\n"
        "A   1-0 B\n"
        "Round 30 [Aug 23]\n"
        "C   2-1 D\n"
        "</pre>"
    )
    matches, problems = parse_page(
        page,
        league_code="tg_cn",
        season="2009",
        start_year=2009,
        end_year=2009,
        timezone="Africa/Lome",
        source_url="https://www.rsssf.org/tablest/togo09.html",
        raw_documents=("a" * 64,),
    )
    assert problems == []
    assert [m.match_date for m in matches] == [date(2009, 2, 22), date(2009, 8, 23)]


def test_explicit_years_anchor_multi_year_covid_season():
    # Lesotho 2020-22 (ls_pl, 2021/2022): explicit 2020 opening rounds and
    # explicit 2022 closing rounds anchor yearless 2021 rounds in 2021.
    page = (
        "<TITLE>Lesotho 2020-22</TITLE>\n"
        "<h4>Lesotho Premier League</h4>\n"
        "<pre>\n"
        "Round 1\n[Dec 12, 2020]\nA   1-0 B\n"
        "Round 3\n[Dec 20, 2020]\nC   0-0 D\n[May 12]\nE   2-1 F\n"
        "Round 4 [Dec 23, 2020]\nG   1-1 H\n"
        "Round 5\n[May 15]\nI   1-0 J\n"
        "Round 8\n[Jun 2]\nK   0-1 L\n[Dec 11]\nM   2-0 N\n[Jan 15, 2022]\nO   1-1 P\n"
        "Round 9\n[Jun 5]\nQ   1-0 R\n[Jan 23, 2022]\nS   0-0 T\n"
        "Round 14\n[Jun 23]\nU   3-0 V\n[Nov 27]\nW   1-0 X\n"
        "Round 16\n[Jul 10]\nY   2-1 Z\n[Apr 9, 2022]\nAA  0-2 BB\n"
        "Round 17\n[Jul 14]\nCC  1-1 DD\n"
        "Round 18\n[Jul 18]\nEE  2-0 FF\n[Dec 12]\nGG  1-0 HH\n[Dec 22]\nII  0-0 JJ\n"
        "Round 19\n[Jan 29, 2022]\nKK  1-0 LL\n"
        "Round 30\n[May 8, 2022]\nMM  2-1 NN\n"
        "</pre>"
    )
    matches, problems = parse_page(
        page,
        league_code="ls_pl",
        season="2021/2022",
        start_year=2021,
        end_year=2022,
        timezone="Africa/Maseru",
        source_url="https://www.rsssf.org/tablesl/leso2021.html",
        raw_documents=("a" * 64,),
    )
    by_home = {m.home_team_raw: m.match_date for m in matches}
    assert by_home["A"] == date(2020, 12, 12)
    assert by_home["E"] == date(2021, 5, 12)
    assert by_home["G"] == date(2020, 12, 23)
    assert by_home["I"] == date(2021, 5, 15)
    assert by_home["M"] == date(2021, 12, 11)
    assert by_home["O"] == date(2022, 1, 15)
    assert by_home["Q"] == date(2021, 6, 5)
    assert by_home["W"] == date(2021, 11, 27)
    assert by_home["AA"] == date(2022, 4, 9)
    assert by_home["CC"] == date(2021, 7, 14)
    assert by_home["GG"] == date(2021, 12, 12)
    assert by_home["II"] == date(2021, 12, 22)
    assert by_home["KK"] == date(2022, 1, 29)
    assert by_home["MM"] == date(2022, 5, 8)
    # Three explicit 2022 postponed fixtures step back >200 days to 2021 rounds.
    assert problems == [
        "3 dates more than 200 days before the date before them: the season can be"
        " longer than 12 months, and some dates can have a wrong year"
    ]


def test_date_window_simulates_forward_wrap_for_season_over_365_days():
    # Togo 2006/07 (tg_cn): September 2006 to September 2007 (372 days).
    # _date_window() simulates forward wrap so (9, 2006) beats (12, 2005).
    text = (
        "Round 1\n[Sep 23]\nA   1-0 B\n[Sep 24]\nC   0-0 D\n"
        "[Feb 18, replay]\nE   2-1 F\n"
        "Round 2 [Oct 1]\nG   1-0 H\n"
        "Round 10 [Nov 26]\nI   0-1 J\n"
        "Round 11 [Feb 25]\nK   2-0 L\n"
        "Round 22 [Aug 19]\nM   1-1 N\n"
        "Round 23\n[Aug 29]\nO   0-0 P\n[sep 23]\nQ   1-2 R\n"
        "Round 24 [Sep 2]\nS   2-0 T\n"
        "Round 30 [Sep 30]\nU   1-0 V\n"
    )
    parsed = parse_lines(Competition("League", text), 2006, 2007)
    assert parsed.year_jumps == 0
    assert [r.match_date for r in parsed.rows] == [
        date(2006, 9, 23),
        date(2006, 9, 24),
        date(2007, 2, 18),
        date(2006, 10, 1),
        date(2006, 11, 26),
        date(2007, 2, 25),
        date(2007, 8, 19),
        date(2007, 8, 29),
        date(2007, 9, 23),
        date(2007, 9, 2),
        date(2007, 9, 30),
    ]


def test_six_month_covid_pause_wraps_at_183_days():
    # Mauritania 2019/20 (mr_l1): Round 19 ends Mar 11, 2020 and Round 20
    # resumes Sep 4, 2020 (189 days behind 2019-09-04 -> wraps to 2020).
    # Round 1 postponed Feb 10, 2020 is 152 days before Sep 11, 2019 (stays 2019).
    text = (
        "Round 1\n[Aug 30]\nA   1-0 B\n[Feb 10]\nC   2-1 D\n"
        "Round 2 [Sep 11]\nE   0-0 F\n"
        "Round 8 [Nov 2]\nM   1-0 N\n"
        "Round 14 [Jan 18]\nO   2-2 P\n"
        "Round 19 [Mar 11]\nG   1-1 H\n"
        "Round 20 [Sep 4]\nI   2-0 J\n"
        "Round 26 [Oct 28]\nK   0-1 L\n"
    )
    parsed = parse_lines(Competition("League", text), 2019, 2020)
    assert parsed.year_jumps == 0
    assert [r.match_date for r in parsed.rows] == [
        date(2019, 8, 30),
        date(2020, 2, 10),
        date(2019, 9, 11),
        date(2019, 11, 2),
        date(2020, 1, 18),
        date(2020, 3, 11),
        date(2020, 9, 4),
        date(2020, 10, 28),
    ]


def test_forward_wrap_keeps_182_day_step_in_first_year():
    # 182 days back is closer without wrapping (+1 year is 183 days forward).
    # Egypt 2018/19 Round 10 postponed Apr 18, 2019 -> Round 11 Oct 18, 2018.
    text = (
        "Round 1 [Jul 31]\nA   1-0 B\n"
        "Round 10\n[Oct 7]\nC   0-0 D\n[Jan 25]\nE   1-1 F\n[Apr 18]\nG   2-0 H\n"
        "Round 11 [Oct 18]\nI   0-1 J\n"
    )
    parsed = parse_lines(Competition("League", text), 2018, 2019)
    assert parsed.year_jumps == 0
    assert [r.match_date for r in parsed.rows] == [
        date(2018, 7, 31),
        date(2018, 10, 7),
        date(2019, 1, 25),
        date(2019, 4, 18),
        date(2018, 10, 18),
    ]


def test_explicit_forward_spike_does_not_shift_window():
    # Sudan 2019/20: one explicit [Oct 18, 2020] postponed match in Round 9
    # must not push the window from (8, 2019) to (8, 2020).
    text = (
        "Round 1 [Aug 16]\nA   1-0 B\n"
        "Round 9\n[Dec 25]\nC   2-0 D\n[Oct 18, 2020]\nE   0-0 F\n"
        "Round 10 [Nov 6]\nG   1-0 H\n"
        "Round 18 [Feb 4]\nI   1-1 J\n"
    )
    rows = _rows(text, 2019, 2020)
    assert [r.match_date for r in rows] == [
        date(2019, 8, 16),
        date(2019, 12, 25),
        date(2020, 10, 18),
        date(2019, 11, 6),
        date(2020, 2, 4),
    ]


def test_early_forward_spike_does_not_mark_next_year_seen():
    # One forward postponed match (>200 days) must not mark first_year + 1 as
    # seen or advance last_date ahead of the following round.
    resolver = _DateResolver(first_month=8, first_year=2023)
    assert resolver.resolve(9, 15, None) == date(2023, 9, 15)
    assert resolver.resolve(9, 22, None) == date(2023, 9, 22)
    assert resolver.resolve(5, 10, None) == date(2024, 5, 10)
    assert resolver.seen_next_year is False
    assert resolver.last_date == date(2023, 9, 22)
    assert resolver.resolve(8, 20, None) == date(2023, 8, 20)


def test_two_step_postponed_ladder_in_round_does_not_wrap_next_round():
    # South Africa 2016/17 (zaf2017.html): Round 4 has [Sep 23..25] followed by
    # postponed [Feb 14] (+142d) and [May 4] (+79d). Round 5 [Sep 27] must stay
    # in 2016 instead of wrapping into 2017.
    text = """
Round 1
[Aug 23]
Team A        1-0 Team B
Round 4
[Sep 23]
Team C        1-0 Team D
[Sep 25]
Team E        0-0 Team F
[Feb 14]
Chippa        1-1 Sundowns
[May 4]
Wits          1-0 Pirates
Round 5
[Sep 27]
Highlands     1-1 Cape Town
Round 16
[Feb 7]
Wits          5-0 Ajax
Round 30
[May 27]
Team G        2-1 Team H
"""
    rows = _rows(text, 2016, 2017)
    assert [(r.round_name, r.match_date) for r in rows] == [
        ("Round 1", date(2016, 8, 23)),
        ("Round 4", date(2016, 9, 23)),
        ("Round 4", date(2016, 9, 25)),
        ("Round 4", date(2017, 2, 14)),
        ("Round 4", date(2017, 5, 4)),
        ("Round 5", date(2016, 9, 27)),
        ("Round 16", date(2017, 2, 7)),
        ("Round 30", date(2017, 5, 27)),
    ]


def test_zaf01_postponed_ladder_keeps_window_and_round_13_dates():
    # South Africa 2000/01 (zaf01.html): Round 5 ladders [Aug 25] -> [Nov 22]
    # -> [May 16]. _date_window() must keep (8, 2000) and Round 6 [Sep 1] and
    # Round 14 [Oct 28] must stay in 2000 while Round 13 postponed matches stay
    # in early 2001.
    text = """
Round 1
[Aug 8]
Rangers       2-2 Supersport
Round 5
[Aug 25]
Wits          2-2 Hellenic
[Nov 22]
Chiefs        1-0 Ria Stars
[May 16]
Sundowns      0-0 Pirates
Round 6
[Sep 1]
Hellenic      1-2 Golden Arrows
Round 13
[Oct 25]
Celtic        0-0 Wanderers
[Jan 17]
Sundowns      1-2 Chiefs
[Feb 14]
Hellenic      3-0 Ajax
Round 14
[Oct 28]
Free State    2-2 Celtic
Round 34
[May 20]
Ajax          0-1 Cosmos
"""
    rows = _rows(text, 2000, 2001)
    assert [(r.round_name, r.match_date) for r in rows] == [
        ("Round 1", date(2000, 8, 8)),
        ("Round 5", date(2000, 8, 25)),
        ("Round 5", date(2000, 11, 22)),
        ("Round 5", date(2001, 5, 16)),
        ("Round 6", date(2000, 9, 1)),
        ("Round 13", date(2000, 10, 25)),
        ("Round 13", date(2001, 1, 17)),
        ("Round 13", date(2001, 2, 14)),
        ("Round 14", date(2000, 10, 28)),
        ("Round 34", date(2001, 5, 20)),
    ]


def test_round_in_second_year_still_advances_across_long_pause():
    # Egypt 2019/20 (egy2020.html.gz): Round 18 starts in March 2020 (second
    # year) and resumes in August–October 2020 after the COVID-19 pause.
    text = """
Round 1
[Sep 21]
Team A        1-0 Team B
Round 4
[Oct 18]
Team E        2-0 Team F
Round 8
[Nov 25]
Team G        1-1 Team H
Round 12
[Jan 12]
Team I        0-2 Team J
Round 17
[Feb 8]
Team C        0-0 Team D
Round 18
[Mar 9]
Ismaily       1-1 Gouna
[Aug 9]
Misr Maqasah  2-1 Aswan
[Sep 14]
Haras Hodoud  1-2 Masry
[Oct 12]
Masr          0-3 Intag Harby
"""
    rows = _rows(text, 2019, 2020)
    assert [r.match_date for r in rows] == [
        date(2019, 9, 21),
        date(2019, 10, 18),
        date(2019, 11, 25),
        date(2020, 1, 12),
        date(2020, 2, 8),
        date(2020, 3, 9),
        date(2020, 8, 9),
        date(2020, 9, 14),
        date(2020, 10, 12),
    ]


def test_headerless_stage_without_rounds_still_wraps_next_year():
    # DR Congo 2021/22 (zaire2022.html.gz): a stage with no Round N headers
    # must not freeze round_anchor on its first autumn date.
    text = """
<b>Regular Season</b>
[Sep 18]
Team A        1-0 Team B
[Nov 20]
Team C        2-0 Team D
[Feb 12]
Team E        1-1 Team F
[Jun 29]
Team G        3-0 Team H
[Jul 2]
Team I        3-0 Team J
"""
    rows = _rows(text, 2021, 2022)
    assert [r.match_date for r in rows] == [
        date(2021, 9, 18),
        date(2021, 11, 20),
        date(2022, 2, 12),
        date(2022, 6, 29),
        date(2022, 7, 2),
    ]


# ---------------------------------------------------------------------------
# Text that is not a club (the names without a team of the 47 leagues)
# ---------------------------------------------------------------------------


def test_a_second_score_with_or_keeps_the_first_score():
    # Namibia 2003/04: 'Civics 1-0 or 2-1 Life Fighters' is one match.
    rows = _rows(
        "Civics              1-0 or 2-1  Life Fighters\n"
        "African Stars       0-0 or 1-1  Ramblers\n"
    )
    assert [(r.home, r.result, r.away) for r in rows] == [
        ("Civics", "1-0", "Life Fighters"),
        ("African Stars", "0-0", "Ramblers"),
    ]


def test_a_line_with_two_scores_and_no_away_team_is_not_a_match():
    # Egypt 1990/91: the results of one team against Ismaily.
    parsed = parse_lines(
        Competition(
            "League",
            "Port Fouad 4-0\nSekka      2-1 and 1-0\nKoroum     1-0 and 2-0\n",
        ),
        1990,
        1991,
    )
    assert parsed.rows == []
    assert parsed.grid_lines == 2


def test_a_result_word_after_a_score_is_not_an_away_team():
    # Egypt 1965/66: 'Qanah 1-3 ann (0-0)'. Mozambique 1976: the second leg
    # of a tie is 'lt'.
    parsed = parse_lines(
        Competition(
            "League",
            "Qanah       1-3 ann (0-0)\n"
            "Desportivo de Maputo \t4-0  lt  AD Pemba\n"
            "Académica de Maputo     4-0 AD Pemba\n",
        ),
        1976,
        1976,
    )
    assert [(r.home, r.away) for r in parsed.rows] == [
        ("Académica de Maputo", "AD Pemba")
    ]
    assert (parsed.grid_lines, parsed.two_leg_lines) == (1, 1)


def test_a_role_is_not_a_club_and_is_a_problem():
    # Mozambique 1976, Namibia 2001/02: the other team is a region
    # champion that the page does not name. The match is not read, and the
    # parser reports the line.
    parsed = parse_lines(
        Competition(
            "League",
            "AD Pemba \t\tbt       Nampula champions\n"
            "Desportivo de Tete \tbt       Manica e Sofala runners-up\n"
            "African Stars             bt    Oshikoto region winners\n",
        ),
        1976,
        1976,
    )
    assert parsed.rows == []
    assert len(parsed.unparsed) == 3


def test_the_words_of_a_sentence_are_not_an_away_team():
    # Namibia 2002/03: 'Liverpool lost  0-3  at home (to Ramblers?)'.
    parsed = parse_lines(
        Competition(
            "League",
            "Friends         4-4     Young Ones\n"
            "Liverpool lost  0-3     at home (to Ramblers?)\n",
        ),
        2002,
        2003,
    )
    assert [(r.home, r.away) for r in parsed.rows] == [("Friends", "Young Ones")]
    assert parsed.unparsed == ["Liverpool lost  0-3     at home (to Ramblers?)"]


def test_a_heading_with_a_range_of_rounds_is_not_a_match():
    # Namibia 2004/05. A club called 'Go Round' stays a team (Nigeria 2018).
    parsed = parse_lines(
        Competition(
            "League",
            "In round 9-12 Santos had 2 wins, 2 draws\n"
            "In rounds 9-12 Black Africa won 4 points (4 draws or 1 win)\n"
            "Go Round                1-0 Akwa United\n",
        ),
        2004,
        2005,
    )
    assert [(r.home, r.away) for r in parsed.rows] == [("Go Round", "Akwa United")]
    assert parsed.unparsed == []


def test_a_range_of_days_is_not_a_score():
    # Sierra Leone 1992.
    parsed = parse_lines(
        Competition("League", "Held 27-29 November 1992 at Freetown\n"), 1992, 1992
    )
    assert parsed.rows == []
    assert parsed.unparsed == []


def test_a_cup_heading_with_a_season_and_a_wide_gap_starts_a_competition():
    # Tunisia 1994/95: the cup follows the league on the page. Its lines
    # ('A(1) - B(1)   1-2', '(6-7 pen)') are not league matches.
    text = (
        "   Jamel Limam (ST)\n"
        "\n"
        "Cup  1994/95\n"
        "\n"
        "1 = 1st Division.\n"
        "x = Division unknown.\n"
        "Quarterfinals:\n"
        "AS Marsa(1)                 - Esperance Tunis(1)          1-2\n"
        "CS Korba(x)                 - CS Sfaxien Sfax(1)          1-1 (6-7 pen)\n"
    )
    competitions = split_one_block(text, "Tunisia 1994/95")
    assert [c.name for c in competitions] == ["Tunisia 1994/95", "Cup 1994/95"]
    assert "AS Marsa" not in competitions[0].text


def test_a_cup_final_heading_with_a_colon_starts_a_competition():
    # Djibouti 1991: the final of the cup follows the league table.
    text = (
        "[why AS Port played one round less, or rather all the other teams "
        "played\n"
        " one extra round is unknown]\n"
        "\n"
        "Cup Final:\n"
        "Aéroport Djibouti      2-1     AS Port Djibouti\n"
    )
    competitions = split_one_block(text, "Djibouti 1991")
    assert [c.name for c in competitions] == ["Djibouti 1991", "Cup Final:"]
    assert "Aéroport" not in competitions[0].text


def test_a_cup_final_heading_with_a_date_starts_a_competition():
    # Cameroon 1981.
    text = "Promoted: Foudre Akonolinga\n\nCup Final [Aug 9]\nDynamo Douala 2-0 Union Douala\n"
    assert [c.name for c in split_one_block(text, "Cameroon 1981")] == [
        "Cameroon 1981",
        "Cup Final [Aug 9]",
    ]


def test_a_cup_heading_with_a_quote_starts_a_competition():
    # Namibia 2002/03: the heading starts with a quote.
    text = (
        "Topscorer: William Shilufya (Liverpool)  27\n"
        "\n"
        '"Tafel Lager" NFA Cup \n'
        "\n"
        "[Mar 1]\n"
        "Tough Guys              2-2     Young Ones              [3-1 pen]\n"
    )
    names = [c.name for c in split_one_block(text, "Namibia 2002/03")]
    assert names == ["Namibia 2002/03", '"Tafel Lager" NFA Cup']


def test_a_knock_out_heading_starts_a_competition():
    # Liberia 2007: 'Liberia FA Knock-Out Competition' has no cup word of
    # the older rule.
    text = (
        "Cups 2007\n"
        "\n"
        "\n"
        "Liberia FA Knock-Out Competition\n"
        "\n"
        "Round 1\n"
        "[Aug 8]\n"
        "Black Star              0-1 Zelor\n"
    )
    names = [c.name for c in split_one_block(text, "Liberia 2007")]
    assert names[-1] == "Liberia FA Knock-Out Competition"


def test_a_cup_heading_with_a_year_and_a_note_in_brackets():
    # Kenya 1998 and Congo 2008.
    text = (
        "           after 9 rounds had already been played.\n"
        "\n"
        'Supercup ("Charity Shield") 1998 [played Jan 30, 1999]\n'
        "Mathare United (Nairobi)        2-1   AFC Leopards (Nairobi)\n"
        "\n"
        "Coupe de la Ligue de Brazzaville 2008\n"
        "\n"
        "Round 1\n"
        "Racing Club Oualembo       4-3 Ngando\n"
    )
    names = [c.name for c in split_one_block(text, "Kenya 1998")]
    assert len(names) == 3
    assert names[2] == "Coupe de la Ligue de Brazzaville 2008"


def test_a_sentence_with_a_cup_word_does_not_start_a_competition():
    # Nigeria 2009/10: a note that wraps ends with 'World Cup', and a league
    # round follows it. 'Winners qualify for CAF Cup.' is a note too.
    text = (
        "[*1] Kaduna United played home matches in Gusau while the\n"
        "     Kaduna Stadium was being prepared for the FIFA Under-17\n"
        "     World Cup\n"
        "\n"
        "Round 1\n"
        "Dolphins 1-1 Ocean Boys\n"
        "\n"
        "Winners qualify for CAF Cup.\n"
        "\n"
        "Round 2\n"
        "Enyimba 0-0 Lobi Stars\n"
    )
    assert len(split_one_block(text, "Nigeria 2009/10")) == 1


def test_a_cup_without_a_result_after_it_does_not_start_a_competition():
    # Ethiopia: 'Cup Winners: ...' is a list of names, not a cup.
    text = "Round 1\nA 1-0 B\n\nCup Winners: Benfica\n\nTop scorers:\nJohn 12\n"
    assert len(split_one_block(text, "Page")) == 1


def test_a_cup_with_a_championship_word_is_not_a_cup_heading():
    # Ethiopia 1996: the 'Super League Championship Cup' decides the league.
    text = '\n"Ethiopian Super League Championship Cup" 1996\n\nFinal [17-Nov-96]\nSt George  3-0 Dire Dawa Railways\n'
    assert len(split_one_block(text, "Ethiopia 1996")) == 1


def test_a_cup_that_is_a_championship_playoff_is_not_a_cup_heading():
    # Lesotho 1999: the 'Independence Cup' is the championship playoff. Its
    # final table decides the champion.
    text = (
        "LDF             0-2     Linare\n"
        "\n"
        "Independence Cup [Oct 1999]\n"
        "(Championship Playoff)\n"
        "\n"
        "Arsenal      2-0 LMPS\n"
        "Linare       2-1 LDF\n"
    )
    assert len(split_one_block(text, "Castle Premier League")) == 1


def test_a_cup_heading_in_a_block_of_structure_a_starts_a_competition():
    # Congo 2008: the <pre> block of the league has two cups at its end.
    page = (
        '<h4><a name="natpo">Championnat National 2008</a></h4>\n<pre>\n'
        "Round 1\n"
        "FC Bilombé 1-1 ASP\n"
        "\n\n"
        "Coupe du Congo 2008\n"
        "\n"
        "1/16 Finals\n"
        "[Apr 5]\n"
        "Interclub de N'kayi        0-1 La Mancha de Pointe-Noire\n"
        "</pre>"
    )
    competitions = split_competitions(page)
    assert [c.name for c in competitions] == [
        "Championnat National 2008",
        "Coupe du Congo 2008",
    ]
    assert not competitions[0].is_title
    assert "Interclub" not in competitions[0].text


def test_a_replay_on_the_line_of_the_first_match_is_not_read():
    # South Africa 1989: 'A-B 1-1, 5-1 (replay)' has two matches.
    parsed = parse_lines(
        Competition(
            "League",
            "Moroka Swallows-Mamelodi Sundowns 1-1, 5-1 (replay)\n",
        ),
        1989,
        1989,
    )
    assert parsed.rows == []
    assert parsed.grid_lines == 1


def test_a_table_row_without_a_dot_is_not_a_match():
    # Guinea-Bissau 1994: the note 'Relegated' follows the points.
    parsed = parse_lines(
        Competition(
            "League",
            "13 Sp. Bafatá\t24   2  10  12  23-43  14 Relegated\n"
            "14 Ajuda Sport\t00   0   0   0   0-0    0 Relegated\n",
        ),
        1994,
        1994,
    )
    assert parsed.rows == []
    assert parsed.unparsed == []


# ---------------------------------------------------------------------------
# Decision 52: lines that the page gives two times, and wrong home teams
# ---------------------------------------------------------------------------


def test_a_line_that_the_page_repeats_is_one_match():
    # Nigeria 2004, round 34: the long note is at the right of the lines.
    rows = _rows(
        """
Round 34 [Sep 22]
Pillars         7-1 Gombe
Wikki           3-0 Gabros
Pillars         7-1 Gombe
Wikki           3-0 Gabros

Round 35 [Sep 29]
Pillars         7-1 Gombe
""",
        2004,
        2004,
    )
    assert len(rows) == 5
    kept = drop_repeated(rows)
    assert [(r.round_number, r.home) for r in kept] == [
        (34, "Pillars"),
        (34, "Wikki"),
        (35, "Pillars"),
    ]


def test_cross_date_repeat_in_single_numbered_round_drops_second_entry():
    # Algeria 1969/70, round 10: USM Bel-Abbès 0-0 NAA Hussein Dey appears
    # under Dec 28 and again under Feb 22 in the same round.
    rows = _rows(
        """
Round 10 [Dec 28]
JS Djidjelli     2-0 USM Alger
USM Bel-Abbès    0-0 NAA Hussein Dey
ES Guelma        1-0 USM Annaba
[Feb 22]
USM Bel-Abbès    0-0 NAA Hussein Dey
""",
        1969,
        1970,
    )
    assert len(rows) == 4
    kept = drop_repeated(rows)
    assert [(r.match_date, r.home, r.away) for r in kept] == [
        (date(1969, 12, 28), "JS Djidjelli", "USM Alger"),
        (date(1969, 12, 28), "USM Bel-Abbès", "NAA Hussein Dey"),
        (date(1969, 12, 28), "ES Guelma", "USM Annaba"),
    ]


def test_sticky_round_header_across_season_keeps_later_fixture_on_other_date():
    # Kenya 2006 stops printing Round N headers after Round 3, so teams face
    # multiple opponents under 'Round 3'. Return fixtures on later dates stay.
    rows = _rows(
        """
Round 3 [Sep 25]
Mathare U.       1-1 Kisumu Telkom
[Oct 1]
Mathare U.       2-0 Tusker
[Mar 25]
Mathare U.       1-1 Kisumu Telkom
""",
        2005,
        2006,
    )
    kept = drop_repeated(rows)
    assert len(kept) == 3


def test_annulled_and_replayed_same_score_in_one_round_keeps_replay():
    # Nigeria 2008/09, round 30: annulled 0-0 then replayed 0-0 on a later
    # date. supersede_replayed() runs before drop_repeated(), so the replay
    # is never dropped.
    html = """
<html><head><title>Nigeria 2008/09</title></head><body>
<h4><a name="premier">Premier League</a></h4>
<pre>
Round 30
[Mar 28]
Kano Pillars     0-0 Ocean Boys         [annulled?!]
[Apr 15]
Kano Pillars     0-0 Ocean Boys         [replay?!]
</pre>
</body></html>
"""
    matches, problems = parse_page(
        html,
        league_code="npfl",
        season="2008/2009",
        start_year=2008,
        end_year=2009,
        timezone="Africa/Lagos",
        source_url="https://www.rsssf.org/tablesn/nig09.html",
        raw_documents=("a" * 64,),
    )
    assert problems == []
    assert [(m.match_date, m.status) for m in matches] == [
        (date(2009, 3, 28), MatchStatus.CANCELLED),
        (date(2009, 4, 15), MatchStatus.PLAYED),
    ]


def test_a_swap_changes_the_teams_and_the_scores():
    matches, _ = _parse("gha2024.html", 2023, 2024)
    old = next(m for m in matches if m.home_goals != m.away_goals and m.match_date)
    assert old.match_date is not None
    swap = SwappedMatch(old.match_date, old.home_team_raw, old.away_team_raw, "test")
    changed, problems = swap_teams(matches, [swap])
    new = next(m for m in changed if m.source_match_id == old.source_match_id)
    assert problems == []
    assert (new.home_team_raw, new.away_team_raw) == (
        old.away_team_raw,
        old.home_team_raw,
    )
    assert (new.home_goals, new.away_goals) == (old.away_goals, old.home_goals)
    assert sum(a != b for a, b in zip(matches, changed, strict=True)) == 1


def test_a_swap_without_a_match_is_a_problem():
    matches, _ = _parse("gha2024.html", 2023, 2024)
    swap = SwappedMatch(date(2000, 1, 1), "A", "B", "test")
    changed, problems = swap_teams(matches, [swap])
    assert changed == matches
    assert len(problems) == 1 and "0 matches" in problems[0]


def test_new_bracketed_note_after_unclosed_note_is_preserved():
    rows = _rows(
        """
Round 1 [Sep 10]
Enyimba         1-0 Pillars      [abandoned at 60'
Rangers         0-0 Shooting     [awarded 3-0]
""",
        2023,
        2024,
    )
    assert len(rows) == 2
    assert rows[0].note == "abandoned at 60'"
    assert rows[1].note == "awarded 3-0"


def test_round_heading_with_semicolon_note_parses_date():
    # Ghana 2019 Playoff Stage: 'Semifinals [Jun 16; hosted by group winners]'.
    rows = _rows(
        """
Semifinals [Jun 16; hosted by group winners]
Hearts of Oak           1-1 Asante Kotoko           [4-5 pen (no extra time)]
Ashanti Gold            0-1 Karela
""",
        2019,
        2019,
    )
    assert [(r.round_name, r.match_date, r.home, r.away) for r in rows] == [
        ("Semifinals", date(2019, 6, 16), "Hearts of Oak", "Asante Kotoko"),
        ("Semifinals", date(2019, 6, 16), "Ashanti Gold", "Karela"),
    ]


def test_round_heading_with_hyphenated_date_range_parses_date():
    # South Africa 1998/99 uses hyphen and en-dash ranges in round headings.
    rows = _rows(
        """
Round 1 [Jul 31-Aug 2]
Kaizer Chiefs           2-0 Orlando Pirates
Round 11 [Nov 6-8]
Mamelodi Sundowns       1-0 Ajax Cape Town
Round 17 [Dec 12–13]
Santos                  1-1 Jomo Cosmos
""",
        1998,
        1999,
    )
    assert [(r.round_name, r.match_date) for r in rows] == [
        ("Round 1", date(1998, 7, 31)),
        ("Round 11", date(1998, 11, 6)),
        ("Round 17", date(1998, 12, 12)),
    ]


def test_annulled_match_superseded_by_later_match_of_same_teams():
    # Swaziland 2007/08 and Reunion 2001 list an earlier match with [annulled]
    # followed later by the replay without a [replay] note.
    rows = supersede_replayed(
        _rows(
            """
Round 8
[Jan 16]
Mbabane Swallows        2-1 Young Buffaloes         [annulled]
[May 20]
Mbabane Swallows        1-3 Young Buffaloes
Round 9
Excelsior               2-0 Capricorne              [annulled]
""",
            2007,
            2008,
        )
    )
    assert [(r.home, r.result) for r in rows] == [
        ("Mbabane Swallows", "ann"),
        ("Mbabane Swallows", "1-3"),
        ("Excelsior", "2-0"),
    ]


def test_annulled_uncertain_or_award_revoked_not_superseded():
    rows = supersede_replayed(
        _rows(
            """
Round 1
Hearts   2-1 Kotoko   [annulled?]
Hearts   1-0 Kotoko
Round 2
Enyimba  1-1 Pillars  [award of 3-0 annulled; original result stood]
Enyimba  0-2 Pillars
""",
            2023,
            2024,
        )
    )
    assert [(r.home, r.result) for r in rows] == [
        ("Hearts", "2-1"),
        ("Hearts", "1-0"),
        ("Enyimba", "1-1"),
        ("Enyimba", "0-2"),
    ]
