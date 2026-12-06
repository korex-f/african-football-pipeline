"""
Tests for db/season_links.py.

The Ghana dates are the dates of the first and the last match in the
database (RSSSF and Soccerway). The tests do not use the database.
"""

from datetime import date

import pytest

from african_football.db.season_links import SAME_SEASON_MIN_RATIO, same_season

GHANA_2016 = (date(2016, 2, 20), date(2016, 9, 18))
GHANA_2017 = (date(2017, 2, 12), date(2017, 10, 22))


def test_same_dates_are_one_season() -> None:
    # Ghana 2017 has the same dates in RSSSF and in Soccerway.
    assert same_season(GHANA_2017, GHANA_2017)


def test_seasons_one_after_the_other_are_two_seasons() -> None:
    assert not same_season(GHANA_2016, GHANA_2017)


def test_a_range_inside_a_range_is_one_season() -> None:
    # The ratio uses the shorter range, so a short season counts in full.
    short = (date(2017, 3, 1), date(2017, 4, 1))
    assert same_season(short, GHANA_2017)
    assert same_season(GHANA_2017, short)


def test_label_mismatch_with_most_days_in_common_is_one_season() -> None:
    # One season with two labels, e.g. RSSSF '2023' and Soccerway '2022/2023'.
    rsssf = (date(2023, 1, 8), date(2023, 7, 2))
    soccerway = (date(2023, 1, 15), date(2023, 7, 30))
    assert same_season(rsssf, soccerway)


def test_one_day_range_does_not_divide_by_zero() -> None:
    day = (date(2017, 3, 1), date(2017, 3, 1))
    assert same_season(day, day)
    assert same_season(day, GHANA_2017)
    assert not same_season(day, GHANA_2016)


def test_ratio_at_the_threshold_is_one_season() -> None:
    # a has 10 days. b shares 5 of them: the ratio is 0.5 exactly.
    a = (date(2017, 1, 1), date(2017, 1, 10))
    b = (date(2017, 1, 6), date(2017, 1, 30))
    assert SAME_SEASON_MIN_RATIO == 0.5
    assert same_season(a, b)


def test_ratio_below_the_threshold_is_two_seasons() -> None:
    # a has 10 days. b shares 4 of them: the ratio is 0.4.
    a = (date(2017, 1, 1), date(2017, 1, 10))
    b = (date(2017, 1, 7), date(2017, 1, 30))
    assert not same_season(a, b)


def test_ranges_that_touch_on_one_day_are_two_seasons() -> None:
    a = (date(2017, 1, 1), date(2017, 6, 30))
    b = (date(2017, 6, 30), date(2017, 12, 31))
    assert not same_season(a, b)


@pytest.mark.parametrize("bad_first", [True, False])
def test_range_that_ends_before_it_starts_raises(bad_first: bool) -> None:
    bad = (date(2017, 3, 2), date(2017, 3, 1))
    with pytest.raises(ValueError):
        if bad_first:
            same_season(bad, GHANA_2017)
        else:
            same_season(GHANA_2017, bad)
