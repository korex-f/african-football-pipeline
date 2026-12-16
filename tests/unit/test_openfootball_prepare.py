"""Tests of the preparation of an OpenFootball pull request (decision 50)."""

from dataclasses import replace
from pathlib import Path

import pytest

from african_football.models.league_model import LeagueConfig
from african_football.pipeline.openfootball_prepare import (
    branch_name,
    new_seasons,
    prepare,
    season_label,
)

HEADER = (
    "= Ghana | Premier League {label}\n\n"
    "# Date       Sun Feb 12 2017 - Sun Oct 22 2017 (252d)\n"
    "# Teams      16\n"
    "# Matches    240\n"
    "# Source     https://www.rsssf.org/tablesg/gha2017.html\n\n\n"
    "▪ Matchday 1\n"
)


@pytest.fixture
def league(ghana_pl: LeagueConfig) -> LeagueConfig:
    return replace(ghana_pl, name="Ghana Premier League", submission_code="gh1")


def _submission(tmp_path: Path, names: list[str]) -> Path:
    folder = tmp_path / "submission" / "ghana" / "gh_pl"
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_text(HEADER.format(label=name[:7]), encoding="utf-8")
    return tmp_path / "submission"


def _entry(name: str, status: str, country: str = "ghana") -> dict[str, str]:
    return {"country": country, "name": name, "status": status}


COMPARISON = [
    _entry("2016_gh1.txt", "NEW"),
    _entry("2021-22_gh1.txt", "NEW"),
    _entry("2017_gh1.txt", "DIFFERENT"),
    _entry("2020-21_gh1.txt", "SAME"),
    _entry("2019_ng1.txt", "NEW", "nigeria"),
]


def test_the_season_label_of_a_file_name() -> None:
    assert season_label("2016_gh1.txt") == "2016"
    assert season_label("1999-00_eg1.txt") == "1999/00"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Moçambola", "add-mocambola-2016"),
        ("Mali Première Division", "add-mali-premiere-division-2016"),
        ("Ghana Premier League", "add-ghana-premier-league-2016"),
    ],
)
def test_a_letter_with_an_accent_stays_in_the_branch_name(
    league, tmp_path, name: str, expected: str
) -> None:
    seasons = new_seasons(
        league, COMPARISON, _submission(tmp_path, ["2016_gh1.txt", "2021-22_gh1.txt"])
    )
    assert branch_name(replace(league, name=name), seasons[:1]) == expected


def test_only_the_new_seasons_of_the_league_are_taken(league, tmp_path) -> None:
    submission = _submission(
        tmp_path, ["2016_gh1.txt", "2021-22_gh1.txt", "2017_gh1.txt"]
    )
    seasons = new_seasons(league, COMPARISON, submission)
    assert [s.name for s in seasons] == ["2016_gh1.txt", "2021-22_gh1.txt"]
    assert seasons[0].header["Matches"] == "240"
    assert seasons[0].sources == ("https://www.rsssf.org/tablesg/gha2017.html",)


def test_a_season_that_is_not_new_is_refused(league, tmp_path) -> None:
    submission = _submission(tmp_path, ["2016_gh1.txt", "2017_gh1.txt"])
    with pytest.raises(ValueError, match="2017_gh1.txt"):
        new_seasons(league, COMPARISON, submission, ["2017_gh1.txt"])


def test_prepare_copies_the_files_and_writes_the_pr_text(league, tmp_path) -> None:
    submission = _submission(tmp_path, ["2016_gh1.txt", "2021-22_gh1.txt"])
    world, out = tmp_path / "world", tmp_path / "out"
    branch = prepare(league, COMPARISON, submission, world, out)

    assert branch == "add-ghana-premier-league-2016-2022"
    assert sorted(p.name for p in (world / "africa" / "ghana").iterdir()) == [
        "2016_gh1.txt",
        "2021-22_gh1.txt",
    ]
    assert (out / "title.txt").read_text() == (
        "Add Ghana Premier League seasons 2016-2022\n"
    )
    body = (out / "body.md").read_text()
    assert "| 2016 | `africa/ghana/2016_gh1.txt` | 16 | 240 |" in body
    assert "<https://www.rsssf.org/tablesg/gha2017.html>" in body


def test_one_season_has_a_singular_title(league, tmp_path) -> None:
    submission = _submission(tmp_path, ["1999-00_gh1.txt"])
    comparison = [_entry("1999-00_gh1.txt", "NEW")]
    prepare(league, comparison, submission, tmp_path / "w", tmp_path / "o")
    assert (tmp_path / "o" / "title.txt").read_text() == (
        "Add Ghana Premier League season 1999-2000\n"
    )


def test_a_league_without_new_seasons_gives_no_branch(league, tmp_path) -> None:
    submission = _submission(tmp_path, ["2017_gh1.txt"])
    comparison = [_entry("2017_gh1.txt", "SAME")]
    assert (
        prepare(league, comparison, submission, tmp_path / "w", tmp_path / "o") is None
    )
    assert not (tmp_path / "w").exists()


def test_submitted_seasons_are_not_taken_again(league, tmp_path) -> None:
    # Decision 51: 2016 is in an open pull request (or a branch of the fork).
    submission = _submission(tmp_path, ["2016_gh1.txt", "2021-22_gh1.txt"])
    pending = {"africa/ghana/2016_gh1.txt", "africa/nigeria/2019_ng1.txt"}
    seasons = new_seasons(league, COMPARISON, submission, pending=pending)
    assert [s.name for s in seasons] == ["2021-22_gh1.txt"]
    with pytest.raises(ValueError, match="Submitted already"):
        new_seasons(league, COMPARISON, submission, ["2016_gh1.txt"], pending)


def test_a_maximum_divides_the_seasons(league, tmp_path) -> None:
    submission = _submission(tmp_path, ["2016_gh1.txt", "2021-22_gh1.txt"])
    world, out = tmp_path / "world", tmp_path / "out"
    first = prepare(league, COMPARISON, submission, world, out, max_files=1)
    assert first == "add-ghana-premier-league-2016"
    assert (out / "files.txt").read_text() == "africa/ghana/2016_gh1.txt\n"

    # The next call gets the files of the first call as pending.
    pending = set((out / "files.txt").read_text().split())
    second = prepare(
        league, COMPARISON, submission, world, tmp_path / "out2", (), pending, 1
    )
    assert second == "add-ghana-premier-league-2021-2022"
    third = prepare(
        league,
        COMPARISON,
        submission,
        world,
        tmp_path / "out3",
        (),
        pending | {"africa/ghana/2021-22_gh1.txt"},
        1,
    )
    assert third is None


def test_the_body_gives_the_stages_of_a_season_with_groups(league, tmp_path) -> None:
    # Egypt 2013/2014: 22 teams in two groups, 227 matches.
    submission = _submission(tmp_path, ["2016_gh1.txt", "2021-22_gh1.txt"])
    path = submission / "ghana" / "gh_pl" / "2016_gh1.txt"
    path.write_text(
        path.read_text().replace(
            "# Matches    240\n",
            "# Matches    227\n# Stages     Group B (110)  Group A (110)  "
            "Championship Playoff (6)  Relegation Playoff (1)\n",
        ),
        encoding="utf-8",
    )
    prepare(league, COMPARISON, submission, tmp_path / "w", tmp_path / "o")
    body = (tmp_path / "o" / "body.md").read_text()
    assert (
        "- 2016: Group B (110), Group A (110), Championship Playoff (6), "
        "Relegation Playoff (1)\n"
    ) in body
    assert "- 2021/22" not in body
