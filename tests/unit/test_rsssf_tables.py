"""
Tests for sources/rsssf/tables.py and models/source_table.py.

Page tests read the RSSSF season pages in tests/fixtures/rsssf/seasons/.
Line tests give a short page to parse_tables(), for one rule. The numbers
in the page tests come from the reader output, after a check against the
page. The tests do not use the network.
"""

from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.models.source_table import SourceTableRow
from african_football.sources.rsssf.http import decode_page
from african_football.sources.rsssf.parser import parse_page
from african_football.sources.rsssf.tables import parse_tables, table_check

SEASONS = Path(__file__).parent.parent / "fixtures" / "rsssf" / "seasons"


def _tables(name: str, anchor: str = "") -> tuple[list[SourceTableRow], list[str]]:
    page = decode_page((SEASONS / name).read_bytes())
    return parse_tables(page, league_code="gh_pl", season="test", anchor=anchor)


def _page_tables(text: str) -> tuple[list[SourceTableRow], list[str]]:
    page = f"<h2>Ghana 2003</h2>\n<pre>\n{text}</pre>"
    return parse_tables(page, league_code="gh_pl", season="2003")


def _check(name: str, start: int, end: int):
    page = decode_page((SEASONS / name).read_bytes())
    matches, _ = parse_page(
        page,
        league_code="x",
        season="test",
        start_year=start,
        end_year=end,
        timezone="Africa/Accra",
        source_url="u",
        raw_documents=(),
    )
    rows, _ = parse_tables(page, league_code="x", season="test")
    return table_check(rows, matches)


# ---------------------------------------------------------------------------
# SourceTableRow
# ---------------------------------------------------------------------------


def _row(**changes: Any) -> SourceTableRow:
    fields: dict[str, Any] = dict(
        source="rsssf",
        league_code="gh_pl",
        season="2023/2024",
        stage="Ghana Premier League",
        row_number=1,
        position=1,
        team_raw="FC Samartex 1996",
        played=34,
        won=19,
        drawn=4,
        lost=11,
        goals_for=45,
        goals_against=28,
        points=61,
        note="Champions",
    )
    fields.update(changes)
    return SourceTableRow(**fields)


def test_valid_row():
    assert _row().points == 61


def test_results_must_add_up_to_played():
    with pytest.raises(ValidationError, match="is not played"):
        _row(won=20)


def test_points_can_be_negative():
    # A deduction can give a team fewer than 0 points.
    assert _row(won=0, drawn=1, lost=33, points=-2).points == -2


# ---------------------------------------------------------------------------
# Page tests
# ---------------------------------------------------------------------------


def test_ghana_2023_24_table_and_check():
    rows, problems = _tables("gha2024.html")
    assert problems == []
    # The page has the final table two times (before and after the
    # results). The rows are the same, thus there is one table.
    assert len(rows) == 18
    first = rows[0]
    assert (first.position, first.team_raw, first.played, first.points, first.note) == (
        1,
        "FC Samartex 1996",
        34,
        61,
        "Champions",
    )
    [check] = _check("gha2024.html", 2023, 2024)
    assert (check.table_matches, check.found_matches) == (306, 306)
    assert (check.table_goals, check.match_goals) == (628, 628)
    assert check.agrees


def test_group_tables_agree_with_their_matches():
    checks = _check("nig2019.html", 2019, 2019)
    assert [(c.stage, c.table_matches, c.table_goals, c.agrees) for c in checks] == [
        ("Group A", 132, 235, True),
        ("Group B", 132, 262, True),
        ("Playoff Stage", 15, 46, True),
    ]


def test_goal_deduction_shows_in_the_check():
    # 'Gombe United 3 points and 3 goals deducted': the table has 6 goals
    # fewer than the matches (845 and 851). The matches agree.
    [check] = _check("nig2024.html", 2023, 2024)
    assert (check.table_matches, check.found_matches) == (380, 380)
    assert (check.table_goals, check.match_goals) == (845, 851)
    assert not check.agrees


def test_page_without_results_has_its_table():
    rows, problems = _tables("egy95.html")
    assert (len(rows), problems) == (14, [])
    assert (rows[0].team_raw, rows[0].played, rows[0].points) == ("Al Ahly", 26, 58)


def test_table_of_a_season_part_without_a_heading():
    # ghahist.html: '<a name="64">1963/64</a>', then the rows.
    rows, _ = _tables("ghahist.html", anchor="64")
    assert len(rows) == 18
    assert rows[0].team_raw == "Asante Kotoko (Kumasi)"


def test_table_of_a_season_part_with_a_heading():
    rows, _ = _tables("nig72.html", anchor="72")
    assert len(rows) == 8
    assert rows[0].team_raw == "Mighty Jets (Jos)"


def test_row_that_does_not_add_up_is_a_problem():
    # 16.El-Kanemi Warriors: 12 + 18 + 14 is 44, not 34 (a typo on the page).
    rows, problems = _tables("nig99.html")
    assert len(rows) == 17
    assert len(problems) == 1
    assert problems[0].startswith("table row not valid: 16.El-Kanemi Warriors")


def test_two_different_final_tables_are_a_problem():
    _, problems = _tables("nig01.html")
    assert problems == ["two different final tables for the stage 'Nigeria 2001'"]


# ---------------------------------------------------------------------------
# Line tests
# ---------------------------------------------------------------------------


def test_row_forms():
    rows, problems = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26  Championship Playoff\n"
        " 2.Ismaily\t\t14  8  2  4  27-15  18\n"
        " 3.3SC Shooting Stars      14   7  1/ 2  4  20-15  23  [-1]\n"
    )
    assert problems == []
    assert [(r.team_raw, r.drawn, r.goals_against, r.note) for r in rows] == [
        ("Zamalek", 2, 9, "Championship Playoff"),
        ("Ismaily", 2, 15, None),
        # '1/ 2': a score draw and a goalless draw (Nigeria 1991, 1992).
        ("3SC Shooting Stars", 3, 15, "[-1]"),
    ]


def test_tied_row_has_the_position_of_the_row_above():
    # Egypt 2008/09: RSSSF prints a tied team without a position number.
    rows, problems = _page_tables(
        "Final Table:\n"
        " 1.Al-Ahly (Cairo)              30 18  9  3  52-25  63  Playoff\n"
        "   Ismaily (Ismailiya)          30 20  3  7  52-31  63  Playoff\n"
        " 3.Petrojet                     30 13 12  5  47-38  51\n"
    )
    assert problems == []
    assert [(r.row_number, r.position, r.team_raw) for r in rows] == [
        (1, 1, "Al-Ahly (Cairo)"),
        (2, 1, "Ismaily (Ismailiya)"),
        (3, 3, "Petrojet"),
    ]
    assert rows[1].note == "Playoff"


def test_tied_row_after_a_separator_line():
    rows, problems = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26\n"
        "-------------------------------------------------\n"
        "   Ismaily                 14  12  2  0  30- 9  26\n"
    )
    assert problems == []
    assert [(r.position, r.team_raw) for r in rows] == [(1, "Zamalek"), (1, "Ismaily")]


def test_note_line_is_not_a_tied_row():
    # An indented text without the numbers of a row is the note of the row
    # above. A line with some numbers, but not all, is a note too.
    rows, problems = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26\n"
        "   Ismaily were fined 3 points after 14 matches\n"
        "   Replay 2-1 on 12 June\n"
        " 2.Ismaily                 14   8  2  4  27-15  18\n"
    )
    assert problems == []
    assert [(r.position, r.team_raw) for r in rows] == [(1, "Zamalek"), (2, "Ismaily")]


def test_record_line_after_a_note_is_not_a_tied_row():
    # Libya 2006/07: the 'record' of a team with annulled matches has the
    # numbers of a row, but it is a part of the note above it.
    rows, _ = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26\n"
        " 2.Al-Charara     all matches annulled;\n"
        "   record:        12  1  4  7  9-15  7  Relegated\n"
    )
    assert [(r.position, r.team_raw) for r in rows] == [(1, "Zamalek")]


def test_team_without_a_position_is_not_a_tied_row():
    # Uganda 1996: ' -.Arua FC' withdrew. It has no position.
    rows, _ = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26\n"
        " -.Arua Municipal FC        4   0  2  2   3-10   2  [withdrew]\n"
    )
    assert [(r.position, r.team_raw) for r in rows] == [(1, "Zamalek")]


def test_team_without_a_position_and_with_a_full_record_is_a_row():
    # Ghana 2024/25: ' -.Nsoatreman FC' withdrew on Mar 14, and lost its
    # last matches by awards. It played 34 matches, as the team above it, and
    # its matches are in the results. It takes the place after the row above.
    rows, problems = _page_tables(
        "Final Table:\n"
        "16.Accra Lions FC               34   9  8 17  32-44  35       Relegated\n"
        "17.Legon Cities FC              34   7  4 23  23-53  25       Relegated\n"
        " -.Nsoatreman FC                34   5  6 23  17-64  15  [-6] Relegated\n"
    )
    assert problems == []
    assert [(r.position, r.team_raw, r.goals_for, r.goals_against) for r in rows] == [
        (16, "Accra Lions FC", 32, 44),
        (17, "Legon Cities FC", 23, 53),
        (18, "Nsoatreman FC", 17, 64),
    ]
    assert rows[-1].note == "[-6] Relegated"


def test_row_without_a_number_and_with_other_points_is_not_a_tie():
    # A row without a number and with other points is not a tie. The page
    # does not confirm the place: no numbered row follows, thus the row is
    # not read.
    rows, _ = _page_tables(
        "Final Table:\n"
        " 5.Kenya Breweries        34 14 11  9 45-33  53\n"
        "   Nzoia Sugar (Bungoma)  34 13 10 11 35-32  49\n"
    )
    assert [(r.position, r.team_raw) for r in rows] == [(5, "Kenya Breweries")]


KENYA_1997 = (
    "Final Table:\n"
    " 5.Kenya Breweries        34 14 11  9 45-33  53\n"
    "   Nzoia Sugar (Bungoma)  34 13 10 11 35-32  49\n"
    "   Ulinzi Stars (Thika)   34 12 10 12 34-34  46\n"
    "   Chemelil Sugar         34 10 16  8 31-31  46\n"
    "   Reli                   34 11 13 10 25-26  46\n"
    "   Eldoret KCC            record unknown\n"
    "   Rivatex (Eldoret)      record unknown\n"
    "   Shabana (Kisii)        34 11  8 15 37-47  41\n"
    "   Kisumu Posta           34  9 12 13 23-33  39\n"
    "   Re-Union               34  7 15 12 32-42  36\n"
    "15.Sony Sugar             34  8 11 15 29-40  35\n"
)


def test_run_of_rows_without_a_number_takes_the_order_of_the_page():
    # Kenya 1997: nine lines between the places 5 and 15 fill the places 6
    # to 14. Three teams have 46 points, but they get 7, 8 and 9: a missing
    # number inside a run does not show a tie. A team without data has a
    # place (10, 11), but no row, and it is not a problem.
    rows, problems = _page_tables(KENYA_1997)
    assert problems == []
    assert [(r.position, r.team_raw) for r in rows] == [
        (5, "Kenya Breweries"),
        (6, "Nzoia Sugar (Bungoma)"),
        (7, "Ulinzi Stars (Thika)"),
        (8, "Chemelil Sugar"),
        (9, "Reli"),
        (12, "Shabana (Kisii)"),
        (13, "Kisumu Posta"),
        (14, "Re-Union"),
        (15, "Sony Sugar"),
    ]
    assert [r.row_number for r in rows] == list(range(1, 10))


def test_run_of_rows_without_a_number_that_does_not_fit_is_not_read():
    # The page gives 8 lines for 9 places: the order does not confirm the
    # places. Only a line with the same points as the line above is read.
    text = KENYA_1997.replace("   Rivatex (Eldoret)      record unknown\n", "")
    rows, problems = _page_tables(text)
    assert [(r.position, r.team_raw) for r in rows] == [
        (5, "Kenya Breweries"),
        (15, "Sony Sugar"),
    ]
    assert problems == []


def test_equal_points_inside_a_confirmed_run_still_get_the_next_place():
    rows, _ = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26\n"
        "   Ismaily                 14   8  2  4  27-15  18\n"
        "   Petrojet                14   8  2  4  25-17  18\n"
        "   Tersana                 14   5  3  6  20-20  13\n"
        " 5.Haras                   14   4  3  7  15-22  11\n"
    )
    assert [(r.position, r.team_raw) for r in rows] == [
        (1, "Zamalek"),
        (2, "Ismaily"),
        (3, "Petrojet"),
        (4, "Tersana"),
        (5, "Haras"),
    ]


def test_team_without_data_is_not_a_tie():
    # A team without data has no points. The line after it is not tied with
    # the row above it, even if the points are the same.
    rows, problems = _page_tables(
        "Final Table:\n"
        " 1.Zamalek                 14  12  2  0  34- 9  26\n"
        "   Ismaily                 record unknown\n"
        "   Petrojet                14  12  2  0  30- 9  26\n"
        " 4.Haras                   14   4  3  7  15-22  11\n"
    )
    assert problems == []
    assert [(r.position, r.team_raw) for r in rows] == [
        (1, "Zamalek"),
        (3, "Petrojet"),
        (4, "Haras"),
    ]


def test_first_row_without_a_number_is_not_a_tie():
    # A table has no row above the first row: nothing to tie with.
    rows, _ = _page_tables(
        "Final Table:\n"
        "   Zamalek                 14  12  2  0  34- 9  26\n"
        " 2.Ismaily                 14   8  2  4  27-15  18\n"
    )
    assert [(r.position, r.team_raw) for r in rows] == [(2, "Ismaily")]


def test_tables_that_are_not_final_are_not_read():
    # A plain 'Table:' that is not complete (decision 26), a table before
    # the last round, and a sentence.
    rows, _ = _page_tables(
        "Table:\n"
        " 1.Hearts of Oak     10  7  2  1  20-8  23\n"
        "\n"
        "Table before last round:\n"
        " 1.Hearts of Oak     29 20  5  4  60-20  65\n"
        "\n"
        "Final table missing.\n"
    )
    assert rows == []


def test_groups_in_final_tables():
    rows, _ = _page_tables(
        "Final Tables:\n"
        "\n"
        "Group 1\n"
        " 1.Al-Ahly               2   2  0  0   5-1   4\n"
        " 2.Tersana               2   0  0  2   1-5   0\n"
        "\n"
        "Group 2\n"
        " 1.Zamalek               2   1  1  0   3-1   3\n"
        " 2.Olympic               2   0  1  1   1-3   1\n"
    )
    assert [(r.stage, r.row_number, r.team_raw) for r in rows] == [
        ("Group 1", 1, "Al-Ahly"),
        ("Group 1", 2, "Tersana"),
        ("Group 2", 1, "Zamalek"),
        ("Group 2", 2, "Olympic"),
    ]


def test_short_row_is_a_problem():
    rows, problems = _page_tables(
        "Final Table:\n 1.Hearts      26 54 (+23)  Champions\n"
    )
    assert rows == []
    assert problems == ["table row not read: 1.Hearts      26 54 (+23)  Champions"]


def test_list_of_teams_is_not_a_table():
    # No numbers after the team names: a list of the participants.
    assert _page_tables(
        "Final Table:\n 1.Stationery Stores FC, Lagos;\n 2.Bendel Insurance FC, Benin;\n"
    ) == ([], [])


def test_table_ends_at_other_text():
    rows, _ = _page_tables(
        "Final Table:\n"
        " 1.Hearts of Oak     2  2  0  0  3-1  6\n"
        " 2.Kotoko            2  0  0  2  1-3  0\n"
        "\n"
        "Promoted: Ashanti\n"
        "\n"
        " 1.Not a table row   2  2  0  0  3-1  6\n"
    )
    assert [r.team_raw for r in rows] == ["Hearts of Oak", "Kotoko"]


# ---------------------------------------------------------------------------
# Table headings (decision 26)
# ---------------------------------------------------------------------------


def test_heading_with_a_word_before_final():
    # 'Reported Final Table:'
    rows, problems = _tables("gha62.html")
    assert (len(rows), problems) == (15, [])
    assert {r.stage for r in rows} == {"Ghana 1961/62"}


def test_heading_with_a_note_in_brackets():
    # 'Final(?) Table:'. The table agrees with the 240 matches.
    rows, _ = _tables("gha03.html")
    assert len(rows) == 16
    [check] = _check("gha03.html", 2003, 2003)
    assert check.agrees and check.found_matches == 240


def test_complete_plain_table_is_the_final_table():
    # 'Table:', and each of the 16 teams played 30 = 2 x 15 matches.
    rows, problems = _tables("gha99.html")
    assert (len(rows), problems) == (16, [])
    assert {r.played for r in rows} == {30}
    [check] = _check("gha99.html", 1999, 1999)
    assert check.agrees and check.found_matches == 240


def test_plain_group_tables():
    # 'Tables:', then 'Zone A' and 'Zone B', 8 teams with 14 matches each.
    rows, _ = _tables("gha04.html")
    assert Counter(r.stage for r in rows) == {"Zone A": 8, "Zone B": 8}


def test_plain_table_with_a_note_in_square_brackets():
    # 'Table [from Nando 7/7/00]:', 17 teams with 32 matches each.
    rows, _ = _tables("nig00.html")
    assert len(rows) == 17
    assert (rows[0].team_raw, rows[0].played) == ("Katsina United", 32)


COMPLETE = (
    " 1.Hearts of Oak     4  3  1  0   8-2  10\n"
    " 2.Kotoko            4  1  2  1   5-5   5\n"
    " 3.Ashanti           4  0  1  3   2-8   1\n"
)


@pytest.mark.parametrize(
    "heading",
    [
        "Final Table:",
        "Reported Final Table:",
        "Super Division Final Table:",
        "Final (official) Table:",
        "Final Ranking:",
        "Final Standings:",
        "Official Table from FECAFOOT:",
        "Table:",
        "Reported Table:",
        "Table (Jan 30):",
        "Table [June 89]:",
    ],
)
def test_headings_of_a_final_table(heading):
    # With a result: else the page is a history page (see below).
    rows, _ = _page_tables(
        f"Round 1\nHearts of Oak   1-0 Kotoko\n{heading}\n{COMPLETE}"
    )
    assert len(rows) == 3


@pytest.mark.parametrize(
    "heading",
    [
        # Only the top rows.
        "Top of Final Table:",
        "Top Final Table:",
        # Not final.
        "Halfway Table:",
        "Table at abandonment:",
        # Made from the results: not an independent check.
        "Table (based on known results):",
        # A sentence, not a heading.
        "The final table was not published",
    ],
)
def test_headings_that_are_not_a_final_table(heading):
    # With a result: a page without results and without a table heading is
    # a history page, and its table is final.
    rows, _ = _page_tables(
        f"Round 1\nHearts of Oak   1-0 Kotoko\n{heading}\n{COMPLETE}"
    )
    assert rows == []


def test_group_words_in_final_tables():
    rows, _ = _page_tables(
        "Final Tables:\n"
        "Poule A\n"
        + COMPLETE
        + "Grupo B:\n"
        + COMPLETE
        + "Groupe C (Nord)\n"
        + COMPLETE
    )
    assert Counter(r.stage for r in rows) == {"Poule A": 3, "Grupo B": 3, "Groupe C": 3}


@pytest.mark.parametrize(
    "table",
    [
        # Each team played n - 1 = 2 matches: the half-way table of a double
        # round-robin looks the same.
        " 1.Hearts of Oak     2  2  0  0   4-1   6\n"
        " 2.Kotoko            2  1  0  1   3-3   3\n"
        " 3.Ashanti           2  0  0  2   1-4   0\n",
        # Not all teams played 2(n - 1) matches.
        " 1.Hearts of Oak     4  3  1  0   8-2  10\n"
        " 2.Kotoko            3  1  1  1   5-5   4\n"
        " 3.Ashanti           3  0  0  3   2-8   0\n",
        # A part of a table: the positions are 2, 3 and 6 (Benin 2017).
        " 2.Hearts of Oak     4  3  1  0   8-2  10\n"
        " 3.Kotoko            4  1  2  1   5-5   5\n"
        " 6.Ashanti           4  0  1  3   2-8   1\n",
        # Two teams: a two-leg tie, not a league.
        " 1.Hearts of Oak     2  1  1  0   3-2   4\n"
        " 2.Kotoko            2  0  1  1   2-3   1\n",
        # A row that the reader cannot read: n is not certain.
        COMPLETE + " 4.Aduana            4 points\n",
    ],
)
def test_plain_tables_that_are_not_complete(table):
    rows, problems = _page_tables(f"Table:\n{table}")
    assert (rows, problems) == ([], [])


def test_last_plain_table_of_a_stage_is_used():
    rows, _ = _page_tables(
        "Table:\n"
        " 1.Hearts of Oak     2  2  0  0   4-1   6\n"
        " 2.Kotoko            2  1  0  1   3-3   3\n"
        " 3.Ashanti           2  0  0  2   1-4   0\n"
        "\n"
        "Round 3\n"
        "Hearts of Oak   1-1 Kotoko\n"
        "\n"
        "Table:\n" + COMPLETE
    )
    assert [r.played for r in rows] == [4, 4, 4]


def test_final_table_wins_over_a_plain_table():
    rows, _ = _page_tables(
        "Table:\n"
        + COMPLETE
        + "\nFinal Table:\n"
        + COMPLETE.replace("Hearts of Oak    ", "Hearts           ")
    )
    assert rows[0].team_raw == "Hearts"


# ---------------------------------------------------------------------------
# Row forms (decision 27)
# ---------------------------------------------------------------------------


def test_goals_in_two_columns():
    # ' 1.Union Sportive (Douala)  26 17  4  5  38  17  55  champions'
    rows, problems = _tables("kam2012.html")
    assert (len(rows), problems) == (14, [])
    first = rows[0]
    assert (first.played, first.goals_for, first.goals_against, first.points) == (
        26,
        38,
        17,
        55,
    )
    [check] = _check("kam2012.html", 2011, 2012)
    assert check.agrees and check.found_matches == 182


def test_points_first():
    # Réunion, 4 points for a win: ' 1.USS Tamponnaise  86  26  19  3  4  61-26'
    rows, problems = _tables("reunion99.html")
    assert (len(rows), problems) == (14, [])
    first = rows[0]
    assert (first.points, first.played, first.won, first.goals_for) == (86, 26, 19, 61)
    [check] = _check("reunion99.html", 1999, 1999)
    assert check.agrees and check.found_matches == 182


def test_mark_after_the_points():
    # ' 5.Swazi Rail Hawks   10  2  3  5  11-21   5*    ga 0.524'
    rows, problems = _tables("swaz71.html")
    assert (len(rows), problems) == (6, [])
    [row] = [r for r in rows if r.team_raw == "Swazi Rail Hawks"]
    assert (row.points, row.note) == (5, "* ga 0.524")


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            " 1.Cotonsport Garoua     30 19   4   7  41  17  58  Champions",
            (30, 41, 17, 58),
        ),
        (" 1.JS St Pierroise       65  22  13  4  5  33- 20", (22, 33, 20, 65)),
        (" 1.Hearts of Oak         10  7  2  1  20-8  23*", (10, 20, 8, 23)),
    ],
)
def test_row_forms_of_decision_27(line, expected):
    rows, problems = _page_tables(f"Final Table:\n{line}\n")
    assert problems == []
    [row] = rows
    assert (row.played, row.goals_for, row.goals_against, row.points) == expected


def test_row_in_a_wrong_order_is_a_problem():
    # Seven numbers, but won + drawn + lost is not played in any form.
    rows, problems = _page_tables("Final Table:\n 1.Kotoko   30 19 4 8 41 17 58\n")
    assert rows == []
    assert problems[0].startswith("table row not valid")


# ---------------------------------------------------------------------------
# table_check
# ---------------------------------------------------------------------------


def _match(home: str, away: str, home_goals, away_goals, **changes: Any) -> SourceMatch:
    fields: dict[str, Any] = dict(
        source="rsssf",
        source_match_id=f"{home}-{away}",
        league_code="gh_pl",
        season="2003",
        stage="Ghana 2003",
        match_date=date(2003, 3, 1),
        timezone="Africa/Accra",
        home_team_raw=home,
        away_team_raw=away,
        home_goals=home_goals,
        away_goals=away_goals,
        status=MatchStatus.PLAYED,
    )
    fields.update(changes)
    return SourceMatch(**fields)


TABLE = (
    "Final Table:\n"
    " 1.Hearts of Oak FC (Accra)  2  2  0  0  3-1  6\n"
    " 2.Asante Kotoko (Kumasi)    2  0  0  2  1-3  0\n"
)


def test_check_without_team_names():
    # The table names are not the match names. The check uses only sums.
    rows, _ = _page_tables(TABLE)
    matches = [_match("Hearts", "Kotoko", 2, 1), _match("Kotoko", "Hearts", 0, 1)]
    [check] = table_check(rows, matches)
    assert (check.table_matches, check.found_matches) == (2, 2)
    assert (check.table_goals, check.match_goals) == (4, 4)
    assert check.agrees


def test_check_counts_awarded_matches_with_a_score_only():
    rows, _ = _page_tables(TABLE)
    matches = [
        _match("Hearts", "Kotoko", 2, 1),
        _match("Kotoko", "Hearts", 0, 1, status=MatchStatus.AWARDED),
        _match(
            "Kotoko",
            "Hearts",
            None,
            None,
            source_match_id="x",
            status=MatchStatus.ABANDONED,
        ),
    ]
    [check] = table_check(rows, matches)
    assert check.found_matches == 2
    assert check.agrees


def test_check_finds_a_missing_match():
    rows, _ = _page_tables(TABLE)
    [check] = table_check(rows, [_match("Hearts", "Kotoko", 2, 1)])
    assert (check.table_matches, check.found_matches) == (2, 1)
    assert not check.agrees


def test_check_does_not_count_a_walkover_without_a_score():
    # 'w/o' gives AWARDED without a score: its goals are not known, thus it
    # is not a found match for the goal comparison.
    rows, _ = _page_tables(TABLE)
    matches = [
        _match("Hearts", "Kotoko", 2, 1),
        _match("Kotoko", "Hearts", None, None, status=MatchStatus.AWARDED),
    ]
    [check] = table_check(rows, matches)
    assert check.found_matches == 1


def test_tables_of_the_competition_of_an_anchor_in_a_heading():
    # zaire2022.html: the anchor 'lina' is in the heading of the league.
    rows, _ = _tables("zaire2022.html", anchor="lina")
    assert len(rows) == 20
    assert rows[0].team_raw.startswith("TP Mazembe")
