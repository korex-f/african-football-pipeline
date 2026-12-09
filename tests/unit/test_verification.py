"""
Tests for the rule of db/verification.py (decision 7, decision 37).

The facts of the first tests are the real facts of Ghana 2023/2024 and
Ghana 2017 in the database. The tests do not use the database.
"""

from dataclasses import replace

from african_football.db.verification import (
    SourceFacts,
    expected_matches,
    is_verified,
    source_agrees,
    table_agrees,
)

GHANA_2023_RSSSF = SourceFacts(
    season_id=1,
    label="2023/2024",
    source="rsssf",
    run_id=180,
    teams=18,
    found=306,
    goals=628,
    equal_pairs=306,
    unequal_pairs=0,
    table_stages=1,
    table_goals_for=628,
    table_goals_against=628,
)

# Soccerway has the 16 teams of 2017 and no table. One pair has a
# different status (Great Olympics v Hearts of Oak: played or awarded).
GHANA_2017_SOCCERWAY = SourceFacts(
    season_id=2,
    label="2017",
    source="soccerway",
    run_id=3,
    teams=16,
    found=240,
    goals=530,
    equal_pairs=239,
    unequal_pairs=1,
    table_stages=0,
    table_goals_for=None,
    table_goals_against=None,
)

# A single source with a table and no pairs.
TABLE_ONLY = replace(GHANA_2023_RSSSF, equal_pairs=0)
# A single source without a table and without pairs.
NO_PROOF = replace(
    TABLE_ONLY, table_stages=0, table_goals_for=None, table_goals_against=None
)


def test_a_double_round_robin_expects_n_times_n_minus_1() -> None:
    assert expected_matches(GHANA_2023_RSSSF, {}) == 18 * 17


def test_the_override_wins() -> None:
    assert expected_matches(GHANA_2023_RSSSF, {"2023/2024": 300}) == 300
    assert expected_matches(GHANA_2023_RSSSF, {"2017": 240}) == 306


def test_two_sources_and_a_table_agree() -> None:
    assert source_agrees(GHANA_2023_RSSSF)
    assert table_agrees(GHANA_2023_RSSSF)
    assert is_verified(GHANA_2023_RSSSF, {})


def test_one_different_pair_is_not_agreement() -> None:
    assert not source_agrees(GHANA_2017_SOCCERWAY)
    assert not is_verified(GHANA_2017_SOCCERWAY, {})


def test_a_match_without_a_pair_is_not_agreement() -> None:
    assert not source_agrees(replace(GHANA_2023_RSSSF, equal_pairs=305))


def test_the_table_alone_is_a_proof() -> None:
    assert not source_agrees(TABLE_ONLY)
    assert is_verified(TABLE_ONLY, {})


def test_the_second_source_alone_is_a_proof() -> None:
    no_table = replace(
        GHANA_2023_RSSSF, table_stages=0, table_goals_for=None, table_goals_against=None
    )
    assert is_verified(no_table, {})


def test_no_second_source_and_no_table_is_not_verified() -> None:
    assert not is_verified(NO_PROOF, {})


def test_a_table_with_other_goals_does_not_agree() -> None:
    assert not table_agrees(
        replace(TABLE_ONLY, table_goals_for=627, table_goals_against=627)
    )


def test_a_table_with_different_sums_does_not_agree() -> None:
    # goals_for and goals_against of a correct table are the same.
    assert not table_agrees(replace(TABLE_ONLY, table_goals_against=630))


def test_a_table_with_two_stages_does_not_agree() -> None:
    assert not table_agrees(replace(TABLE_ONLY, table_stages=2))


def test_the_count_must_be_exact() -> None:
    # One match more than n * (n - 1) is an error in the data too.
    assert not is_verified(replace(GHANA_2023_RSSSF, found=307, equal_pairs=307), {})
    assert not is_verified(replace(GHANA_2023_RSSSF, found=305, equal_pairs=305), {})


def test_the_override_can_make_a_count_exact() -> None:
    short = replace(GHANA_2023_RSSSF, found=300, equal_pairs=300)
    assert not is_verified(short, {})
    assert is_verified(short, {"2023/2024": 300})


def test_a_season_without_matches_is_not_verified() -> None:
    empty = replace(NO_PROOF, found=0, goals=0, teams=0, equal_pairs=0)
    assert not is_verified(empty, {"2023/2024": 0})
