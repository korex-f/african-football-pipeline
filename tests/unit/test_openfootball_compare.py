"""Tests of the comparison with openfootball/world (decision 49)."""

from typing import Any

from african_football.pipeline.openfootball_compare import (
    compare,
    compare_season,
    file_code,
    file_key,
    normalise,
    render_report,
    team_map,
)

TEAMS = ["Aduana FC", "Medeama SC", "Hearts of Oak", "Asante Kotoko"]


def _m(day: str, home: str, away: str, score: tuple[int, int]) -> dict[str, Any]:
    return {"date": day, "team1": home, "team2": away, "score": list(score)}


def _season(year: int = 2017, names: list[str] = TEAMS) -> list[dict[str, Any]]:
    """A double round robin of 4 teams: 12 matches, each on its own day."""
    matches = []
    day = 0
    for i, home in enumerate(names):
        for j, away in enumerate(names):
            if i != j:
                day += 1
                matches.append(_m(f"{year}-03-{day:02d}", home, away, (i % 3, j % 2)))
    return matches


def test_the_simple_name_has_no_club_words() -> None:
    assert normalise("Medeama S.C.") == "medeama"
    assert normalise("Aduana FC") == normalise("Aduana")
    assert normalise("FC") == "fc"


def test_the_file_key_and_code() -> None:
    assert file_key("ghana/gh_pl/2017_gh1.txt") == ("ghana", "2017_gh1.txt")
    assert file_key("ghana/2017_gh1.txt") == ("ghana", "2017_gh1.txt")
    assert file_code("2017-18_ng2.txt") == "ng2"


def test_teams_with_other_names_are_found_by_their_results() -> None:
    theirs = _season(names=["Aduana", "Medeama", "Accra Hearts", "Kotoko FC"])
    mapping = team_map(_season(), theirs)
    assert mapping == {
        "Aduana FC": "Aduana",
        "Medeama SC": "Medeama",
        "Hearts of Oak": "Accra Hearts",
        "Asante Kotoko": "Kotoko FC",
    }


def test_equal_seasons_are_the_same() -> None:
    result = compare_season("ghana", "2017_gh1.txt", _season(), _season())
    assert result.status == "SAME"
    assert result.same == 12


def test_the_kinds_of_differences_are_counted() -> None:
    theirs = _season()
    theirs[0] = {**theirs[0], "score": [5, 5]}
    theirs[1] = {**theirs[1], "date": "2017-04-20"}
    theirs[2] = {**theirs[2], "date": "2016" + theirs[2]["date"][4:]}
    removed = theirs.pop()
    result = compare_season("ghana", "2017_gh1.txt", _season(), theirs)
    assert result.status == "DIFFERENT"
    assert result.counts == {
        "score": 1,
        "date": 1,
        "year only": 1,
        "only ours": 1,
    }
    assert result.only_ours == [
        f"{removed['date']} Asante Kotoko v Hearts of Oak "
        f"{removed['score'][0]}-{removed['score'][1]}"
    ]


def test_a_cancelled_line_without_a_score_is_not_compared() -> None:
    theirs = _season() + [
        {"date": "2017-05-01", "team1": "A", "team2": "B", "score": None}
    ]
    assert compare_season("g", "f", _season(), theirs).status == "SAME"


def test_the_files_get_their_status() -> None:
    ours = {
        "ghana/gh_pl/2017_gh1.txt": _season(),
        "ghana/gh_pl/1999_gh1.txt": _season(1999),
    }
    theirs = {
        "ghana/2017_gh1.txt": _season(),
        "ghana/2010-11_gh1.txt": _season(2010, ["W", "X", "Y", "Z"]),
        # Another league of the country: not in the report.
        "ghana/2017_gh2.txt": _season(),
    }
    results = {r.name: r.status for r in compare(ours, theirs)}
    assert results == {
        "1999_gh1.txt": "NEW",
        "2017_gh1.txt": "SAME",
        "2010-11_gh1.txt": "ONLY OPENFOOTBALL",
    }


def test_a_season_with_another_file_name_is_paired() -> None:
    # NPFL 2015 is 2015_ng1.txt in the pipeline and 2014-15_ng1.txt in
    # openfootball/world. The parser gives some of their dates the year 2014.
    ours = {"nigeria/npfl/2015_ng1.txt": _season(2015)}
    theirs_season = _season(2015)
    for match in theirs_season[:4]:
        match["date"] = "2014" + match["date"][4:]
    theirs = {
        "nigeria/2014-15_ng1.txt": theirs_season,
        "nigeria/2015-16_ng1.txt": _season(2016, ["A", "B", "C", "D"]),
    }
    results = compare(ours, theirs)
    paired = next(r for r in results if r.name == "2015_ng1.txt")
    assert paired.their_name == "2014-15_ng1.txt"
    assert paired.counts == {"year only": 4}
    assert [(r.name, r.status) for r in results if r.name != "2015_ng1.txt"] == [
        ("2015-16_ng1.txt", "ONLY OPENFOOTBALL")
    ]


def test_another_season_with_the_same_clubs_and_days_is_not_paired() -> None:
    # The same clubs on the same days, but other matches: not the same season.
    ours = {"nigeria/npfl/2005_ng1.txt": _season(2005)}
    other = [
        _m(m["date"].replace("2005", "2015"), m["team2"], m["team1"], (0, 0))
        for m in _season(2005)
    ]
    # Each pair of teams plays once more on the other side: only a part of
    # the pairs agree.
    theirs = {"nigeria/2015-16_ng1.txt": other[:3]}
    statuses = sorted(r.status for r in compare(ours, theirs))
    assert statuses == ["NEW", "ONLY OPENFOOTBALL"]


def test_the_report_has_the_summary_the_table_and_the_details() -> None:
    theirs = _season()
    theirs[0] = {**theirs[0], "score": [5, 5]}
    report = render_report(
        compare({"ghana/gh_pl/2017_gh1.txt": _season()}, {"ghana/2017_gh1.txt": theirs})
    )
    assert "| DIFFERENT | 1 |" in report
    assert "| ghana | 2017_gh1.txt | 12 | 12 | DIFFERENT | 1 score |" in report
    assert "### ghana/2017_gh1.txt" in report
    assert "(OpenFootball: 2017-03-01 Aduana FC v Medeama SC 5-5)" in report
