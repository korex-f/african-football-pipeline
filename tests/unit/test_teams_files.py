"""
Tests for the files of canonical teams (db/teams.py, decision 31).

The tests write small files to a temporary folder. They do not use the
database.
"""

from pathlib import Path

import pytest

from african_football.db.teams import Team, TeamsError, read_team_files, team_file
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
