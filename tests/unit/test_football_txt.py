"""Tests of the Football.TXT writer of the submission files (decision 47)."""

from datetime import date, time

from african_football.exports.football_txt import (
    _date_line,
    _long_date,
    heading_title,
    match_score,
    render_season,
    round_label,
    stage_name,
    team_name,
)
from african_football.models.source_match import MatchStatus, SourceMatch


def _match(
    n: int,
    day: date | None,
    home: str = "Aduana FC",
    away: str = "Medeama SC",
    *,
    goals: tuple[int | None, int | None] = (1, 0),
    halftime: tuple[int, int] | None = None,
    penalties: tuple[int, int] | None = None,
    kickoff: time | None = None,
    stage: str | None = "Premier League",
    round_name: str | None = "Round 1",
    round_number: int | None = 1,
    status: MatchStatus = MatchStatus.PLAYED,
) -> SourceMatch:
    return SourceMatch(
        source="rsssf",
        source_match_id=f"m{n}",
        league_code="gh_pl",
        season="2017",
        stage=stage,
        round_name=round_name,
        round_number=round_number,
        timezone="Africa/Accra",
        match_date=day,
        kickoff_local=kickoff,
        home_team_raw=home,
        away_team_raw=away,
        home_goals=goals[0],
        away_goals=goals[1],
        ht_home=halftime[0] if halftime else None,
        ht_away=halftime[1] if halftime else None,
        pen_home=penalties[0] if penalties else None,
        pen_away=penalties[1] if penalties else None,
        status=status,
    )


# --------------------------- heading and scores ------------------------------


def test_the_league_name_gives_the_spelling_of_the_country() -> None:
    assert heading_title("DR Congo Linafoot", "dr-congo", "2021/2022") == (
        "DR Congo | Linafoot 2021/2022"
    )


def test_the_heading_has_the_country_in_front() -> None:
    assert heading_title("Ghana Premier League", "ghana", "2017") == (
        "Ghana | Premier League 2017"
    )
    assert heading_title("Botola Pro", "morocco", "2020/2021") == (
        "Morocco | Botola Pro 2020/2021"
    )
    assert heading_title("PSL", "south-africa", "2019/2020") == (
        "South Africa | PSL 2019/2020"
    )


def test_the_scores_have_the_openfootball_form() -> None:
    assert match_score(_match(1, None, halftime=(1, 0), goals=(2, 1))) == "2-1 (1-0)"
    assert match_score(_match(1, None, goals=(2, 1))) == "2-1"
    awarded = _match(1, None, goals=(3, 0), status=MatchStatus.AWARDED)
    assert match_score(awarded) == "3-0 [awarded]"
    no_score = _match(1, None, goals=(None, None), status=MatchStatus.AWARDED)
    assert match_score(no_score) == "[awarded]"
    assert match_score(_match(1, None, goals=(1, 1), penalties=(4, 5))) == (
        "1-1, 4-5 pen"
    )


def test_a_numbered_round_is_a_matchday() -> None:
    assert round_label("Round 12") == "Matchday 12"
    assert round_label("Final") == "Final"
    assert round_label(None) is None


# --------------------------------- the file ----------------------------------


def test_a_season_file_has_the_openfootball_header_and_lines() -> None:
    matches = [
        _match(1, date(2017, 2, 12), kickoff=time(15, 0), halftime=(0, 0)),
        _match(2, date(2017, 2, 13), "Great Olympics FC", "Tema Youth FC"),
    ]
    text = render_season(
        "Ghana | Premier League 2017",
        matches,
        sources=["https://www.rsssf.org/tablesg/gha2017.html"],
    )
    assert text == (
        "= Ghana | Premier League 2017\n"
        "\n"
        "# Date       Sun Feb 12 2017 - Mon Feb 13 2017 (1d)\n"
        "# Teams      4\n"
        "# Matches    2\n"
        "# Source     https://www.rsssf.org/tablesg/gha2017.html\n"
        "\n"
        "\n"
        "▪ Matchday 1\n"
        "  Sun Feb 12 2017\n"
        "    15:00  Aduana FC         v Medeama SC     1-0 (0-0)\n"
        "  Mon Feb 13\n"
        "           Great Olympics FC v Tema Youth FC  1-0\n"
    )


def test_the_dates_are_in_calendar_sequence() -> None:
    # As text, 01.03.2017 is before 12.02.2017. The file must not use that order.
    matches = [
        _match(1, date(2017, 3, 1), "Late FC", "B"),
        _match(2, date(2017, 2, 12), "Early FC", "B"),
    ]
    text = render_season("T", matches)
    assert text.index("Early FC") < text.index("Late FC")
    assert text.index("Sun Feb 12 2017") < text.index("Wed Mar 1")


def test_the_year_is_on_the_date_line_where_it_changes() -> None:
    matches = [
        _match(1, date(2024, 12, 30), round_name="Round 1"),
        _match(2, date(2025, 1, 4), round_name="Round 2", round_number=2),
        _match(3, date(2025, 1, 11), round_name="Round 3", round_number=3),
    ]
    text = render_season("T", matches)
    assert "  Mon Dec 30 2024\n" in text
    assert "  Sat Jan 4 2025\n" in text
    assert "  Sat Jan 11\n" in text


def test_the_rounds_are_in_number_sequence() -> None:
    matches = [
        _match(1, date(2017, 3, 5), round_name="Round 2", round_number=2),
        _match(2, date(2017, 3, 1), round_name="Round 10", round_number=10),
        _match(3, date(2017, 2, 12), round_name="Round 1", round_number=1),
    ]
    text = render_season("T", matches)
    assert text.index("Matchday 1\n") < text.index("Matchday 2\n")
    assert text.index("Matchday 2\n") < text.index("Matchday 10\n")


def test_the_stages_are_in_date_sequence_with_the_stage_in_the_round() -> None:
    # Soccerway gives the last stage first. The file has the first stage first.
    matches = [
        _match(1, date(2025, 5, 1), stage="Championship Playoff"),
        _match(2, date(2024, 10, 30), stage="Regular Stage"),
    ]
    text = render_season("T", matches)
    assert "# Stages     Regular Stage (1)  Championship Playoff (1)\n" in text
    assert text.index("▪ Regular Stage, Matchday 1") < text.index(
        "▪ Championship Playoff, Matchday 1"
    )


def test_a_stage_without_rounds_has_its_name_as_the_round() -> None:
    matches = [
        _match(1, date(2019, 5, 1), stage="Group A"),
        _match(2, date(2019, 7, 1), stage="Final", round_name=None, round_number=None),
    ]
    text = render_season("T", matches)
    assert "▪ Final\n" in text


def test_a_match_without_a_date_is_a_comment_line() -> None:
    # A match line after a date line gets that date. Thus an undated match
    # after a dated round is a '# No date' comment line.
    matches = [
        _match(1, date(2017, 2, 12)),
        _match(
            2,
            None,
            "Hearts of Oak",
            "Asante Kotoko",
            goals=(1, 1),
            round_name="Round 2",
            round_number=2,
        ),
    ]
    text = render_season("T", matches)
    assert "# Matches    1\n" in text
    assert "# Teams      4\n" in text
    assert "# No date    Hearts of Oak v Asante Kotoko  1-1\n" in text
    assert "\n           Hearts of Oak" not in text


def test_a_season_without_dates_emits_matchdays() -> None:
    matches = [
        _match(
            1,
            None,
            "Costa do Sol",
            "Ferroviario Maputo",
            goals=(2, 1),
            round_name="Round 1",
            round_number=1,
        ),
        _match(
            2,
            None,
            "Maxaquene",
            "Matchedje",
            goals=(1, 1),
            round_name="Round 1",
            round_number=1,
        ),
        _match(
            3,
            None,
            "Ferroviario Maputo",
            "Maxaquene",
            goals=(0, 0),
            round_name="Round 2",
            round_number=2,
        ),
        _match(
            4,
            None,
            "Matchedje",
            "Costa do Sol",
            goals=(1, 2),
            round_name="Round 2",
            round_number=2,
        ),
    ]
    text = render_season("Mozambique | Mocambola 1980", matches)
    assert text == (
        "= Mozambique | Mocambola 1980\n"
        "\n"
        "# Teams      4\n"
        "# Matches    4\n"
        "\n"
        "\n"
        "▪ Matchday 1\n"
        "           Costa do Sol       v Ferroviario Maputo  2-1\n"
        "           Maxaquene          v Matchedje           1-1\n"
        "\n"
        "▪ Matchday 2\n"
        "           Ferroviario Maputo v Maxaquene           0-0\n"
        "           Matchedje          v Costa do Sol        1-2\n"
    )
    assert "# Date" not in text
    assert "# No date" not in text


def test_leading_undated_matchday_emits_before_first_date_and_trailing_goes_to_header() -> (
    None
):
    matches = [
        _match(
            1,
            None,
            "Esperance de Tunis",
            "Club Africain",
            goals=(2, 0),
            round_name="Round 1",
            round_number=1,
        ),
        _match(
            2,
            date(1997, 2, 16),
            "Etoile du Sahel",
            "CS Sfaxien",
            goals=(1, 0),
            round_name="Round 2",
            round_number=2,
        ),
        _match(
            3,
            None,
            "Club Africain",
            "Etoile du Sahel",
            goals=(0, 1),
            round_name="Round 3",
            round_number=3,
        ),
    ]
    text = render_season("Tunisia | Ligue 1 1996/1997", matches)
    assert text == (
        "= Tunisia | Ligue 1 1996/1997\n"
        "\n"
        "# Date       Sun Feb 16 1997 - Sun Feb 16 1997 (0d)\n"
        "# Teams      4\n"
        "# Matches    2\n"
        "# No date    Club Africain v Etoile du Sahel  0-1\n"
        "\n"
        "\n"
        "▪ Matchday 1\n"
        "           Esperance de Tunis v Club Africain  2-0\n"
        "\n"
        "▪ Matchday 2\n"
        "  Sun Feb 16 1997\n"
        "           Etoile du Sahel    v CS Sfaxien     1-0\n"
    )


def test_undated_match_without_round_name_goes_to_header() -> None:
    matches = [
        _match(
            1,
            None,
            "Hearts of Oak",
            "Asante Kotoko",
            goals=(1, 1),
            round_name=None,
            round_number=None,
        ),
    ]
    text = render_season("T", matches)
    assert "# Date" not in text
    assert "# Matches    0\n" in text
    assert "# Teams      2\n" in text
    assert "# No date    Hearts of Oak v Asante Kotoko  1-1\n" in text
    assert "\n           Hearts of Oak" not in text


def test_mixed_round_before_first_date_emits_undated_match_first() -> None:
    matches = [
        _match(
            1,
            date(2017, 2, 12),
            "Aduana FC",
            "Medeama SC",
            kickoff=time(15, 0),
        ),
        _match(
            2,
            None,
            "Hearts of Oak",
            "Asante Kotoko",
            goals=(1, 1),
        ),
    ]
    text = render_season("T", matches)
    assert "# Matches    2\n" in text
    assert "# No date" not in text
    body = text.split("\n\n\n", 1)[1]
    assert body.index("Hearts of Oak") < body.index("Sun Feb 12 2017")
    assert "           Hearts of Oak v Asante Kotoko  1-1\n" in body
    assert "    15:00  Aduana FC     v Medeama SC     1-0\n" in body


def test_dated_stage_before_undated_stage_omits_empty_stage_from_header() -> None:
    matches = [
        _match(1, date(2019, 5, 1), stage="Group A"),
        _match(2, None, "Hearts", "Kotoko", stage="Group B"),
    ]
    text = render_season("T", matches)
    assert "# Stages" not in text
    assert "# Matches    1\n" in text
    assert "# No date    Hearts v Kotoko  1-0\n" in text
    assert "▪ Matchday 1\n" in text
    assert "Group B" not in text


def test_a_left_out_match_is_a_comment_line() -> None:
    left_out = [
        _match(
            3,
            date(2017, 3, 1),
            "Hearts",
            "Kotoko",
            goals=(None, None),
            status=MatchStatus.CANCELLED,
        )
    ]
    text = render_season("T", [_match(1, date(2017, 2, 12))], left_out)
    assert "# Left out   Hearts v Kotoko  2017-03-01 (cancelled)\n" in text


def test_a_team_name_has_no_brackets() -> None:
    # The parser of OpenFootball reads brackets after a team as goal scorers.
    assert team_name("Olympic Club (Alexandria)") == "Olympic Club Alexandria"
    assert team_name("El Raja SC (Marsa Matruh)") == "El Raja SC Marsa Matruh"
    assert team_name("Aduana FC") == "Aduana FC"
    text = render_season(
        "T", [_match(1, date(2007, 8, 3), "Olympic Club (Alexandria)", "ENPPI SC")]
    )
    assert "Olympic Club Alexandria v ENPPI SC" in text
    assert "(" not in text.split("\n\n\n", 1)[1]


def test_a_stage_named_as_the_page_heading_is_the_regular_season() -> None:
    assert stage_name("Egypt 2008/09") == "Regular Season"
    assert stage_name("Egypt 1999/2000") == "Regular Season"
    assert stage_name("Ghana 2017") == "Regular Season"
    assert stage_name("Côte d'Ivoire 2019/20") == "Regular Season"
    assert stage_name("São Tomé e Príncipe 2018") == "Regular Season"
    assert stage_name("Réunion 2019") == "Regular Season"
    assert stage_name("Éthiopie 2019") == "Regular Season"
    assert stage_name("relegation 2019") == "relegation 2019"
    assert stage_name("Championship Playoff") == "Championship Playoff"
    assert stage_name("Group A") == "Group A"
    assert stage_name(None) is None


def test_dates_use_english_names_without_locale_strftime() -> None:
    assert _long_date(date(2017, 2, 5)) == "Sun Feb 05 2017"
    assert _long_date(date(2024, 12, 25)) == "Wed Dec 25 2024"
    assert _date_line(date(2017, 2, 5), with_year=True) == "  Sun Feb 5 2017"
    assert _date_line(date(2017, 2, 6), with_year=False) == "  Mon Feb 6"


def test_the_file_uses_regular_season_for_a_heading_stage() -> None:
    # Egypt 2008/2009 of RSSSF: the main stage has the name of the page.
    league = [_match(1, date(2008, 8, 1), stage="Egypt 2008/09")]
    playoff = [
        _match(
            2,
            date(2009, 6, 1),
            stage="Championship Playoff",
            round_name=None,
            round_number=None,
        )
    ]
    text = render_season("Egypt | Premier League 2008/09", league + playoff)
    assert "# Stages     Regular Season (1)  Championship Playoff (1)" in text
    assert "▪ Regular Season, Matchday 1" in text
    assert "Egypt 2008/09," not in text
