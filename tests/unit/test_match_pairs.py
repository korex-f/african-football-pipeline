"""
Tests for db/match_pairs.py.

The matches are real Ghana Premier League matches from RSSSF (a) and
Soccerway (b). The tests do not use the database.
"""

from datetime import date

from african_football.db.match_pairs import (
    Comparison,
    FixtureRow,
    MatchFacts,
    Pair,
    compare_matches,
    group_fixtures,
    pair_fixture,
    pair_rows,
)

# Great Olympics v Aduana, 2017. The match on 9 April was abandoned and
# played again on 10 April.
OLYMPICS_ADUANA_ABANDONED = MatchFacts(date(2017, 4, 9), None, None, "abandoned")
OLYMPICS_ADUANA_PLAYED = MatchFacts(date(2017, 4, 10), 1, 2, "played")


def test_same_match_in_two_sources() -> None:
    result = compare_matches(OLYMPICS_ADUANA_PLAYED, OLYMPICS_ADUANA_PLAYED)
    assert result == Comparison(days_apart=0, same_status=True, same_score=True)


def test_played_and_awarded_have_different_status() -> None:
    # Great Olympics v Hearts of Oak, 27 August 2017: Soccerway gives
    # 3-0 awarded.
    rsssf = MatchFacts(date(2017, 8, 27), 3, 0, "played")
    soccerway = MatchFacts(date(2017, 8, 27), 3, 0, "awarded")
    result = compare_matches(rsssf, soccerway)
    assert result == Comparison(days_apart=0, same_status=False, same_score=True)


def test_days_apart_is_negative_if_a_is_later() -> None:
    a = MatchFacts(date(2017, 4, 10), 1, 1, "played")
    b = MatchFacts(date(2017, 4, 9), 1, 1, "played")
    assert compare_matches(a, b).days_apart == -1
    assert compare_matches(b, a).days_apart == 1


def test_days_apart_is_none_without_a_date() -> None:
    # Venomous Vipers v Swedru, 2017: RSSSF gives no date.
    no_date = MatchFacts(None, 2, 0, "played")
    dated = MatchFacts(date(2017, 5, 1), 2, 0, "played")
    assert compare_matches(no_date, dated).days_apart is None
    assert compare_matches(dated, no_date).days_apart is None


def test_abandoned_and_replay() -> None:
    result = compare_matches(OLYMPICS_ADUANA_ABANDONED, OLYMPICS_ADUANA_PLAYED)
    assert result == Comparison(days_apart=1, same_status=False, same_score=False)


def test_two_rows_without_a_score_do_not_have_the_same_score() -> None:
    # No score is not a score: the status tells that the two rows agree.
    result = compare_matches(OLYMPICS_ADUANA_ABANDONED, OLYMPICS_ADUANA_ABANDONED)
    assert result == Comparison(days_apart=0, same_status=True, same_score=False)


def test_a_score_and_no_score_are_different() -> None:
    no_score = MatchFacts(date(2017, 4, 10), None, None, "played")
    assert not compare_matches(OLYMPICS_ADUANA_PLAYED, no_score).same_score
    assert not compare_matches(no_score, OLYMPICS_ADUANA_PLAYED).same_score


def test_half_a_score_is_not_a_score() -> None:
    half = MatchFacts(date(2017, 4, 10), 1, None, "played")
    assert not compare_matches(half, half).same_score


def test_different_scores() -> None:
    other = MatchFacts(date(2017, 4, 10), 2, 1, "played")
    assert not compare_matches(OLYMPICS_ADUANA_PLAYED, other).same_score


def _pks(pairs: list[Pair]) -> list[tuple[int, int]]:
    return [(p.pk_a, p.pk_b) for p in pairs]


def test_one_row_in_each_source_is_a_pair() -> None:
    # Great Olympics v Hearts of Oak, 2017: played in RSSSF, awarded in
    # Soccerway.
    rsssf = {1: MatchFacts(date(2017, 8, 27), 3, 0, "played")}
    soccerway = {10: MatchFacts(date(2017, 8, 27), 3, 0, "awarded")}
    pairs = pair_fixture(rsssf, soccerway)
    assert pairs == [
        Pair(1, 10, Comparison(days_apart=0, same_status=False, same_score=True))
    ]


def test_the_abandoned_match_stays_unpaired() -> None:
    # RSSSF gives the abandoned match and the replay. Soccerway gives only
    # the replay.
    rsssf = {1: OLYMPICS_ADUANA_ABANDONED, 2: OLYMPICS_ADUANA_PLAYED}
    soccerway = {10: OLYMPICS_ADUANA_PLAYED}
    assert _pks(pair_fixture(rsssf, soccerway)) == [(2, 10)]


def test_the_order_of_the_rows_has_no_effect() -> None:
    # The abandoned row is first in one dict and last in the other.
    first = {1: OLYMPICS_ADUANA_ABANDONED, 2: OLYMPICS_ADUANA_PLAYED}
    last = {2: OLYMPICS_ADUANA_PLAYED, 1: OLYMPICS_ADUANA_ABANDONED}
    soccerway = {10: OLYMPICS_ADUANA_PLAYED}
    assert pair_fixture(first, soccerway) == pair_fixture(last, soccerway)
    assert _pks(pair_fixture(soccerway, first)) == [(10, 2)]


def test_a_row_in_one_source_only_gives_no_pair() -> None:
    # Venomous Vipers v Swedru, 2017: only RSSSF gives the match.
    rsssf = {5: MatchFacts(None, 2, 0, "played")}
    assert pair_fixture(rsssf, {}) == []
    assert pair_fixture({}, rsssf) == []


def test_two_meetings_pair_by_the_nearest_date() -> None:
    a = {
        1: MatchFacts(date(2017, 3, 1), 1, 0, "played"),
        2: MatchFacts(date(2017, 6, 1), 0, 0, "played"),
    }
    b = {
        11: MatchFacts(date(2017, 6, 2), 0, 0, "played"),
        12: MatchFacts(date(2017, 3, 1), 1, 0, "played"),
    }
    assert _pks(pair_fixture(a, b)) == [(1, 12), (2, 11)]


def test_rows_without_a_date_are_a_pair() -> None:
    a = {1: MatchFacts(None, 1, 1, "played")}
    b = {2: MatchFacts(date(2017, 3, 1), 1, 1, "played")}
    pairs = pair_fixture(a, b)
    assert _pks(pairs) == [(1, 2)]
    assert pairs[0].comparison.days_apart is None


def test_a_date_wins_over_no_date() -> None:
    # A row without a date has an unknown distance: it is the last choice.
    a = {
        1: MatchFacts(None, 1, 1, "played"),
        2: MatchFacts(date(2017, 3, 5), 1, 1, "played"),
    }
    b = {3: MatchFacts(date(2017, 3, 1), 1, 1, "played")}
    assert _pks(pair_fixture(a, b)) == [(2, 3)]


def test_rows_far_apart_are_still_a_pair() -> None:
    # The fixture is the same, thus the rows are a pair. days_apart keeps
    # the difference for step 5.4.
    a = {1: MatchFacts(date(2017, 3, 1), 1, 1, "played")}
    b = {2: MatchFacts(date(2017, 6, 9), 1, 1, "played")}
    assert pair_fixture(a, b)[0].comparison.days_apart == 100


def _row(
    source: str,
    pk: int,
    match_date: date | None,
    home: str = "great-olympics",
    away: str = "aduana",
    season_key: int = 7,
    status: str = "played",
) -> FixtureRow:
    home_goals, away_goals = (None, None) if status == "abandoned" else (1, 2)
    return (
        season_key,
        source,
        home,
        away,
        pk,
        match_date,
        home_goals,
        away_goals,
        status,
    )


def test_group_fixtures_by_season_teams_and_source() -> None:
    rows = [
        _row("rsssf", 1, date(2017, 4, 9), status="abandoned"),
        _row("rsssf", 2, date(2017, 4, 10)),
        _row("soccerway", 10, date(2017, 4, 10)),
        _row("rsssf", 3, date(2017, 5, 1), home="aduana", away="great-olympics"),
    ]
    fixtures = group_fixtures(rows)
    assert set(fixtures) == {
        (7, "great-olympics", "aduana"),
        (7, "aduana", "great-olympics"),
    }
    olympics_home = fixtures[(7, "great-olympics", "aduana")]
    assert set(olympics_home["rsssf"]) == {1, 2}
    assert olympics_home["soccerway"] == {
        10: MatchFacts(date(2017, 4, 10), 1, 2, "played")
    }


def test_pair_rows_of_each_fixture() -> None:
    rows = [
        _row("rsssf", 1, date(2017, 4, 9), status="abandoned"),
        _row("rsssf", 2, date(2017, 4, 10)),
        _row("soccerway", 10, date(2017, 4, 10)),
        # The other fixture has a row in one source only.
        _row("rsssf", 3, date(2017, 5, 1), home="aduana", away="great-olympics"),
    ]
    assert _pks(pair_rows(rows)) == [(2, 10)]


def test_the_source_first_in_alphabetical_order_is_a() -> None:
    # The order of the rows has no effect: rsssf comes before soccerway.
    rows = [
        _row("soccerway", 10, date(2017, 4, 11)),
        _row("rsssf", 2, date(2017, 4, 10)),
    ]
    pairs = pair_rows(rows)
    assert _pks(pairs) == [(2, 10)]
    assert pairs[0].comparison.days_apart == 1


def test_seasons_are_different_fixtures() -> None:
    rows = [
        _row("rsssf", 1, date(2017, 4, 10)),
        _row("soccerway", 10, date(2017, 4, 10), season_key=8),
    ]
    assert pair_rows(rows) == []
