"""
Tests for the files of canonical teams (db/teams.py, decision 31).

The tests write small files to a temporary folder. They do not use the
database.
"""

from pathlib import Path

import pytest

from african_football.db.teams import (
    Alias,
    Team,
    TeamsError,
    read_team_files,
    season_start_year,
    team_file,
)
from african_football.models.league_model import LeagueConfig


def _write(folder: Path, league: LeagueConfig, text: str) -> None:
    team_file(league, folder).write_text(text, encoding="utf-8")


def test_file_name_comes_from_the_country_and_the_code(nigeria_npfl, tmp_path):
    assert team_file(nigeria_npfl, tmp_path) == tmp_path / "nigeria_npfl.yaml"


def test_teams_of_a_file(nigeria_npfl, tmp_path):
    _write(
        tmp_path,
        nigeria_npfl,
        "teams:\n"
        "  - canonical: Enyimba FC\n"
        "    slug: enyimba\n"
        "    aliases: [Enyimba, Enyimba International FC]\n"
        "  - canonical: Kano Pillars FC\n"
        "    slug: kano-pillars\n",
    )
    assert read_team_files([nigeria_npfl], tmp_path) == {
        "npfl": [
            Team("enyimba", "Enyimba FC", ("Enyimba", "Enyimba International FC")),
            Team("kano-pillars", "Kano Pillars FC", ()),
        ]
    }


def test_league_without_a_file_is_not_in_the_result(nigeria_npfl, tmp_path):
    assert read_team_files([nigeria_npfl], tmp_path) == {}


@pytest.mark.parametrize(
    "text",
    [
        "something: else\n",
        "teams:\n  - canonical: Enyimba FC\n",
        "teams:\n  - slug: enyimba\n",
        "teams:\n  - canonical: Enyimba FC\n    slug: enyimba\n    aliases: Enyimba\n",
    ],
)
def test_file_that_is_not_correct(nigeria_npfl, tmp_path, text):
    _write(tmp_path, nigeria_npfl, text)
    with pytest.raises(TeamsError):
        read_team_files([nigeria_npfl], tmp_path)


def test_one_slug_with_two_names_in_two_files(nigeria_npfl, tmp_path):
    nnl = LeagueConfig(**{**vars(nigeria_npfl), "code": "nnl"})
    _write(
        tmp_path, nigeria_npfl, "teams:\n  - canonical: Enyimba FC\n    slug: enyimba\n"
    )
    _write(tmp_path, nnl, "teams:\n  - canonical: Enyimba Aba\n    slug: enyimba\n")
    with pytest.raises(TeamsError, match="enyimba"):
        read_team_files([nigeria_npfl, nnl], tmp_path)


def test_alias_with_seasons(nigeria_npfl, tmp_path):
    _write(
        tmp_path,
        nigeria_npfl,
        "teams:\n"
        "  - canonical: Cape Town Spurs\n"
        "    slug: cape-town-spurs\n"
        "    canonical_to: 1998/1999\n"
        "    aliases:\n"
        "      - Spurs\n"
        "      - {name: Old Name, to: 1988}\n"
        "  - canonical: Ajax Cape Town\n"
        "    slug: ajax-cape-town\n"
        "    aliases:\n"
        "      - {name: Cape Town Spurs, from: 2020/2021}\n"
        "      - {name: Ajax, from: '2000', to: 2010/2011}\n",
    )
    teams = read_team_files([nigeria_npfl], tmp_path)["npfl"]
    assert teams == [
        Team(
            "cape-town-spurs",
            "Cape Town Spurs",
            ("Spurs", Alias("Old Name", to_season="1988")),
            canonical_to="1998/1999",
        ),
        Team(
            "ajax-cape-town",
            "Ajax Cape Town",
            (
                Alias("Cape Town Spurs", from_season="2020/2021"),
                Alias("Ajax", "2000", "2010/2011"),
            ),
        ),
    ]


def test_one_name_in_two_teams_with_seasons_apart(nigeria_npfl, tmp_path):
    _write(
        tmp_path,
        nigeria_npfl,
        "teams:\n"
        "  - {canonical: Old, slug: old, canonical_to: 1999, aliases: [X]}\n"
        "  - {canonical: New, slug: new, aliases: [{name: Old, from: 2000}]}\n",
    )
    assert len(read_team_files([nigeria_npfl], tmp_path)["npfl"]) == 2


@pytest.mark.parametrize(
    "text",
    [
        # One name in two teams, and the seasons overlap (also in one year).
        "teams:\n"
        "  - {canonical: Old, slug: old, canonical_to: 2000}\n"
        "  - {canonical: New, slug: new, aliases: [{name: Old, from: 2000}]}\n",
        # One name for all seasons and one name for some seasons.
        "teams:\n"
        "  - {canonical: Old, slug: old}\n"
        "  - {canonical: New, slug: new, aliases: [{name: old, from: 2000}]}\n",
        # The same team with two different seasons that overlap.
        "teams:\n"
        "  - {canonical: Old, slug: old, aliases: [{name: X, to: 2000}, {name: x, to: 2005}]}\n",
        # The first season is after the last season.
        "teams:\n"
        "  - {canonical: Old, slug: old, aliases: [{name: X, from: 2005, to: 2000}]}\n",
        # A label that is not a season, a mapping without a name, a wrong key.
        "teams:\n  - {canonical: Old, slug: old, aliases: [{name: X, from: later}]}\n",
        "teams:\n  - {canonical: Old, slug: old, aliases: [{from: 2000}]}\n",
        "teams:\n  - {canonical: Old, slug: old, aliases: [{name: X, until: 2000}]}\n",
        "teams:\n  - {canonical: Old, slug: old, canonical_to: soon}\n",
    ],
)
def test_seasons_that_are_not_correct(nigeria_npfl, tmp_path, text):
    _write(tmp_path, nigeria_npfl, text)
    with pytest.raises(TeamsError):
        read_team_files([nigeria_npfl], tmp_path)


def test_same_name_and_seasons_twice_in_one_team_is_correct(nigeria_npfl, tmp_path):
    _write(
        tmp_path,
        nigeria_npfl,
        "teams:\n  - {canonical: Old FC, slug: old, aliases: ['old  fc', Old FC]}\n",
    )
    assert len(read_team_files([nigeria_npfl], tmp_path)["npfl"]) == 1


@pytest.mark.parametrize(
    ("label", "year"), [("2020/2021", 2020), ("1999/2000", 1999), ("1987", 1987)]
)
def test_start_year_of_a_label(label, year):
    assert season_start_year(label) == year


def test_real_canonical_team_files_are_valid(tmp_path):
    """Every canonical team YAML file in config/canonical_teams/ parses with zero conflicts."""
    from african_football.config.config_loader import load_leagues
    from african_football.utils.team_normalizer import TeamNormalizer

    repo_root = Path(__file__).resolve().parents[2]
    leagues = load_leagues(repo_root / "config" / "leagues.yaml")
    by_code = {league.code: league for league in leagues}
    canonical_dir = repo_root / "config" / "canonical_teams"

    loaded = read_team_files(leagues, canonical_dir)
    assert len(loaded) >= 48

    # Season-scoped GSA aliases for retroactive club renames.
    na_path = team_file(by_code["na_pl"], canonical_dir)
    review_log = tmp_path / "review.txt"
    assert TeamNormalizer(na_path, review_log, season=2013).resolve("Ongos SC") == (
        "Tura Magic"
    )
    assert TeamNormalizer(na_path, review_log, season=2024).resolve("Ongos SC") == (
        "FC Ongos"
    )
    assert (
        TeamNormalizer(na_path, review_log, season=2013).resolve("Bucks Buccaneers FC")
        == "Civics FC"
    )
    assert (
        TeamNormalizer(na_path, review_log, season=2024).resolve("Bucks Buccaneers FC")
        == "Bucks Buccaneers"
    )

    za_path = team_file(by_code["za_psl"], canonical_dir)
    assert (
        TeamNormalizer(za_path, review_log, season=2016).resolve("Cape Town Spurs FC")
        == "Ajax Cape Town"
    )
    assert (
        TeamNormalizer(za_path, review_log, season=1998)._exact_match(
            "Cape Town Spurs FC"
        )
        is None
    )

    bj_path = team_file(by_code["bj_l1"], canonical_dir)
    assert (
        TeamNormalizer(bj_path, review_log, season=2013).resolve("Loto-Popo FC")
        == "Adjobi de Sakété"
    )
    assert (
        TeamNormalizer(bj_path, review_log, season=2019).resolve("Loto-Popo FC")
        == "ESAE"
    )
    assert (
        TeamNormalizer(bj_path, review_log, season=2020).resolve("Loto-Popo FC")
        == "Loto-Popo FC (Lokossa)"
    )

    gm_path = team_file(by_code["gm_gfa"], canonical_dir)
    assert (
        TeamNormalizer(gm_path, review_log, season=2016).resolve("Serekunda FC")
        == "GAMTEL FC"
    )

    bw_path = team_file(by_code["bw_pl"], canonical_dir)
    assert (
        TeamNormalizer(bw_path, review_log, season=2013).resolve("Gilport Lions SC")
        == "Botswana Meat Commission"
    )
    assert (
        TeamNormalizer(bw_path, review_log, season=2015).resolve("Gilport Lions SC")
        == "Gilport Lions"
    )

    ke_path = team_file(by_code["ke_pl"], canonical_dir)
    assert (
        TeamNormalizer(ke_path, review_log, season=2022).resolve("Wazito FC")
        == "Wazito FC (Nairobi)"
    )
    assert (
        TeamNormalizer(ke_path, review_log, season=2023).resolve("Wazito FC")
        == "Muhoroni Youth (Muhoroni)"
    )

    sc_path = team_file(by_code["sc_pl"], canonical_dir)
    assert (
        TeamNormalizer(sc_path, review_log, season=2006).resolve("Saint Louis FC")
        == "St Louis FC"
    )
    assert (
        TeamNormalizer(sc_path, review_log, season=2014).resolve("Saint Louis FC")
        == "Saint Louis Suns United FC"
    )

    sz_path = team_file(by_code["sz_pl"], canonical_dir)
    assert (
        TeamNormalizer(sz_path, review_log, season=2016).resolve("Denver Sundowns FC")
        == "Manzini Sundowns"
    )
    assert (
        TeamNormalizer(sz_path, review_log, season=2019).resolve("Denver Sundowns FC")
        == "Denver Sundowns"
    )
