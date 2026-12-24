"""Write sample Football.TXT files for the parser check of the CI.

The CI has no database data, thus it checks these samples: each form that
render_season() can write (decision 47) is in a sample. The CI job
'openfootball' runs scripts/check_football_txt.sh on the folder.

Usage: uv run python scripts/write_football_txt_samples.py FOLDER
"""

import sys
from datetime import date, time
from pathlib import Path

from african_football.exports.football_txt import heading_title, render_season
from african_football.models.source_match import MatchStatus, SourceMatch


def _match(
    n: int,
    day: date | None,
    home: str,
    away: str,
    goals: tuple[int | None, int | None] = (1, 0),
    **fields: object,
) -> SourceMatch:
    values: dict[str, object] = dict(
        source="rsssf",
        source_match_id=f"m{n}",
        league_code="eg_pl",
        season="2024/2025",
        stage="Regular Stage",
        round_name="Round 1",
        round_number=1,
        timezone="Africa/Cairo",
        match_date=day,
        home_team_raw=home,
        away_team_raw=away,
        home_goals=goals[0],
        away_goals=goals[1],
        status=MatchStatus.PLAYED,
    )
    values.update(fields)
    return SourceMatch.model_validate(values)


def league_season() -> str:
    """A season over the new year with times, halftime scores, an awarded
    match, a team name with brackets, a match without a date and a
    left-out match."""
    matches = [
        _match(
            1,
            date(2024, 12, 30),
            "Al Ahly SC",
            "Zamalek SC",
            (2, 1),
            kickoff_local=time(19, 0),
            ht_home=1,
            ht_away=0,
        ),
        _match(2, date(2024, 12, 30), "Olympic Club (Alexandria)", "ENPPI SC"),
        _match(
            3,
            date(2025, 1, 4),
            "Zamalek SC",
            "Al Ahly SC",
            (3, 0),
            round_name="Round 2",
            round_number=2,
            status=MatchStatus.AWARDED,
        ),
        _match(
            4,
            date(2025, 1, 4),
            "ENPPI SC",
            "Olympic Club (Alexandria)",
            (0, 0),
            round_name="Round 2",
            round_number=2,
            ht_home=0,
            ht_away=0,
        ),
        _match(
            5,
            None,
            "Al Ahly SC",
            "ENPPI SC",
            (1, 1),
            round_name="Round 3",
            round_number=3,
        ),
    ]
    left_out = [
        _match(
            6,
            date(2025, 1, 11),
            "Zamalek SC",
            "ENPPI SC",
            (None, None),
            round_name="Round 3",
            round_number=3,
            status=MatchStatus.CANCELLED,
        ),
    ]
    title = heading_title("Egypt Premier League", "egypt", "2024/2025")
    return render_season(
        title, matches, left_out, ["https://www.rsssf.org/tablese/egy2025.html"]
    )


def stages_season() -> str:
    """A season with group stages, a final with a penalty shootout and
    stage names with brackets."""
    matches = [
        _match(
            1,
            date(2019, 5, 1),
            "Hearts of Oak",
            "Asante Kotoko",
            stage="Group A (North)",
        ),
        _match(
            2, date(2019, 5, 2), "Aduana Stars", "Medeama SC", stage="Group B (South)"
        ),
        _match(
            3,
            date(2019, 7, 1),
            "Hearts of Oak",
            "Medeama SC",
            (1, 1),
            stage="Playoff Stage",
            round_name="Final",
            round_number=None,
            pen_home=4,
            pen_away=5,
        ),
    ]
    return render_season(
        heading_title("Ghana Premier League", "ghana", "2019"), matches
    )


def undated_season() -> str:
    """A season with no dates, grouped by matchdays."""
    matches = [
        _match(
            1,
            None,
            "Costa do Sol",
            "Ferroviario Maputo",
            (2, 1),
            league_code="mz_mocambola",
            season="1980",
            timezone="Africa/Maputo",
            round_name="Round 1",
            round_number=1,
        ),
        _match(
            2,
            None,
            "Maxaquene",
            "Matchedje",
            (1, 1),
            league_code="mz_mocambola",
            season="1980",
            timezone="Africa/Maputo",
            round_name="Round 1",
            round_number=1,
        ),
        _match(
            3,
            None,
            "Ferroviario Maputo",
            "Maxaquene",
            (0, 0),
            league_code="mz_mocambola",
            season="1980",
            timezone="Africa/Maputo",
            round_name="Round 2",
            round_number=2,
        ),
        _match(
            4,
            None,
            "Matchedje",
            "Costa do Sol",
            (1, 2),
            league_code="mz_mocambola",
            season="1980",
            timezone="Africa/Maputo",
            round_name="Round 2",
            round_number=2,
        ),
    ]
    return render_season(
        heading_title("Mozambique Mocambola", "mozambique", "1980"), matches
    )


def leading_undated_season() -> str:
    """A season with an undated Matchday 1 before a dated Matchday 2 and a
    trailing undated Matchday 3."""
    matches = [
        _match(
            1,
            None,
            "Esperance de Tunis",
            "Club Africain",
            (2, 0),
            league_code="tn_l1",
            season="1996/1997",
            timezone="Africa/Tunis",
            round_name="Round 1",
            round_number=1,
        ),
        _match(
            2,
            date(1997, 2, 16),
            "Etoile du Sahel",
            "CS Sfaxien",
            (1, 0),
            league_code="tn_l1",
            season="1996/1997",
            timezone="Africa/Tunis",
            round_name="Round 2",
            round_number=2,
        ),
        _match(
            3,
            None,
            "Club Africain",
            "Etoile du Sahel",
            (0, 1),
            league_code="tn_l1",
            season="1996/1997",
            timezone="Africa/Tunis",
            round_name="Round 3",
            round_number=3,
        ),
    ]
    return render_season(
        heading_title("Tunisia Ligue 1", "tunisia", "1996/1997"), matches
    )


def main(argv: list[str]) -> int:
    """Write the samples to the folder of the first argument."""
    if len(argv) != 2:
        print(__doc__)
        return 2
    folder = Path(argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "2024-25_eg1.txt").write_text(league_season(), encoding="utf-8")
    (folder / "2019_gh1.txt").write_text(stages_season(), encoding="utf-8")
    (folder / "1980_mz1.txt").write_text(undated_season(), encoding="utf-8")
    (folder / "1996-97_tn1.txt").write_text(leading_undated_season(), encoding="utf-8")
    print(f"Wrote 4 sample files to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
