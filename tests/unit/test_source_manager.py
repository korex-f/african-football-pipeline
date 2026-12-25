"""
Tests for pipeline/source_manager.py (decision 39).

A fake runner gives the result of each source. The tests do not use the
network or the database.
"""

import asyncio

import pytest

from african_football.db.loader import LoadSummary
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.pipeline.source_manager import (
    SOURCE_PRIORITY,
    SOURCES,
    Attempt,
    AttemptStatus,
    SeasonPlan,
    choose,
    judge,
    plan_seasons,
    run_season,
)


def _season(label: str, start: int, end: int, url: str | None = "u") -> SeasonRecord:
    return SeasonRecord(
        season=label,
        start_year=start,
        end_year=end,
        status=SeasonStatus.COMPLETED,
        url=url,
    )


SW_2023 = _season("2023/2024", 2023, 2024, "https://sw/2023-2024/results/")
GSA_2023 = _season("2023/2024", 2023, 2024, "https://gsa/2023-2024/")
RS_2023 = _season("2023/2024", 2023, 2024, "https://rsssf/gha2024.html")


def _summary(teams: int, found: int) -> LoadSummary:
    return LoadSummary(
        pages_fetched=1,
        documents_new=1,
        matches_parsed=found,
        matches_new=found,
        matches_changed=0,
        matches_not_seen=0,
        expected_matches=teams * (teams - 1),
        coverage_status="incomplete",
        run_id=1,
        run_teams=teams,
        run_found=found,
    )


class _FakeRunner:
    """Gives a fixed attempt for each source, and records the calls."""

    def __init__(self, results: dict[str, tuple[AttemptStatus, int]]) -> None:
        self.results = results
        self.calls: list[str] = []

    async def __call__(
        self, league: LeagueConfig, season: SeasonRecord, source: str
    ) -> Attempt:
        self.calls.append(source)
        status, found = self.results[source]
        return Attempt(source, season, status, found=found, expected=306)


def _run(league: LeagueConfig, runner: _FakeRunner, plan: SeasonPlan):
    return asyncio.run(run_season(league, plan, runner))


BOTH = SeasonPlan("2023/2024", {"soccerway": SW_2023, "rsssf": RS_2023})
ALL_THREE = SeasonPlan(
    "2023/2024",
    {"soccerway": SW_2023, "gsa": GSA_2023, "rsssf": RS_2023},
)


def test_source_priority_includes_gsa_between_soccerway_and_rsssf() -> None:
    assert SOURCES == ("soccerway", "gsa", "rsssf")
    assert SOURCE_PRIORITY == ("soccerway", "gsa", "rsssf")


# plan_seasons ---------------------------------------------------------------


def test_plan_puts_the_same_label_together() -> None:
    plans = plan_seasons({"soccerway": [SW_2023], "rsssf": [RS_2023]})
    assert plans == [BOTH]


def test_plan_puts_the_same_years_together() -> None:
    rsssf = _season("2023-24", 2023, 2024)
    (plan,) = plan_seasons({"soccerway": [SW_2023], "rsssf": [rsssf]})
    assert plan.label == "2023/2024"
    assert plan.seasons == {"soccerway": SW_2023, "rsssf": rsssf}


def test_plan_keeps_seasons_of_one_source_and_sorts_them() -> None:
    old = _season("1999", 1999, 1999)
    plans = plan_seasons({"soccerway": [SW_2023], "rsssf": [RS_2023, old]})
    assert [p.label for p in plans] == ["1999", "2023/2024"]
    assert plans[0].seasons == {"rsssf": old}


def test_plan_does_not_put_other_years_together() -> None:
    # RSSSF '2023' and Soccerway '2022/2023': the season links join them
    # after the load (decision 35), not the plan.
    sw = _season("2022/2023", 2022, 2023)
    rs = _season("2023", 2023, 2023)
    assert len(plan_seasons({"soccerway": [sw], "rsssf": [rs]})) == 2


def test_plan_ignores_a_season_without_a_url() -> None:
    ongoing = _season("2025/2026", 2025, 2026, url=None)
    assert plan_seasons({"soccerway": [ongoing]}) == []


# judge ----------------------------------------------------------------------


def test_judge_complete_when_found_reaches_expected() -> None:
    attempt = judge("rsssf", RS_2023, _summary(18, 306), {})
    assert (attempt.status, attempt.found, attempt.expected) == (
        AttemptStatus.COMPLETE,
        306,
        306,
    )


def test_judge_short_when_found_is_below_expected() -> None:
    assert judge("rsssf", RS_2023, _summary(18, 305), {}).status is AttemptStatus.SHORT


def test_judge_uses_the_override() -> None:
    # npfl 2019: 24 teams in groups and a playoff, 279 matches.
    season = _season("2019", 2019, 2019)
    attempt = judge("rsssf", season, _summary(24, 279), {"2019": 279})
    assert attempt.status is AttemptStatus.COMPLETE
    assert judge("rsssf", season, _summary(24, 279), {}).status is AttemptStatus.SHORT


def test_judge_no_matches_is_short() -> None:
    attempt = judge("rsssf", RS_2023, _summary(0, 0), {"2023/2024": 0})
    assert attempt.status is AttemptStatus.SHORT


# choose ---------------------------------------------------------------------


def test_choose_the_first_complete_attempt() -> None:
    attempts = [
        Attempt("soccerway", SW_2023, AttemptStatus.SHORT, found=300),
        Attempt("rsssf", RS_2023, AttemptStatus.COMPLETE, found=306),
    ]
    assert choose(attempts) is attempts[1]


def test_choose_the_most_matches_if_none_is_complete() -> None:
    attempts = [
        Attempt("soccerway", SW_2023, AttemptStatus.SHORT, found=200),
        Attempt("rsssf", RS_2023, AttemptStatus.SHORT, found=250),
    ]
    assert choose(attempts) is attempts[1]


def test_choose_the_first_source_if_the_counts_are_equal() -> None:
    attempts = [
        Attempt("soccerway", SW_2023, AttemptStatus.SHORT, found=250),
        Attempt("rsssf", RS_2023, AttemptStatus.SHORT, found=250),
    ]
    assert choose(attempts) is attempts[0]


def test_choose_nothing_if_no_source_loaded_matches() -> None:
    attempts = [
        Attempt("soccerway", SW_2023, AttemptStatus.FAILED, error="timeout"),
        Attempt("rsssf", None, AttemptStatus.NO_SEASON),
    ]
    assert choose(attempts) is None


# run_season -----------------------------------------------------------------


@pytest.fixture
def league(nigeria_npfl: LeagueConfig) -> LeagueConfig:
    return nigeria_npfl


def test_a_complete_first_source_stops_the_fallback(league) -> None:
    runner = _FakeRunner({"soccerway": (AttemptStatus.COMPLETE, 306)})
    outcome = _run(league, runner, BOTH)
    assert runner.calls == ["soccerway"]
    assert outcome.complete
    assert outcome.chosen is not None and outcome.chosen.source == "soccerway"


def test_a_short_first_source_falls_back(league) -> None:
    runner = _FakeRunner(
        {
            "soccerway": (AttemptStatus.SHORT, 280),
            "rsssf": (AttemptStatus.COMPLETE, 306),
        }
    )
    outcome = _run(league, runner, BOTH)
    assert runner.calls == ["soccerway", "rsssf"]
    assert outcome.chosen is not None and outcome.chosen.source == "rsssf"


def test_a_failed_first_source_falls_back(league) -> None:
    runner = _FakeRunner(
        {
            "soccerway": (AttemptStatus.FAILED, 0),
            "rsssf": (AttemptStatus.COMPLETE, 306),
        }
    )
    outcome = _run(league, runner, BOTH)
    assert [a.status for a in outcome.attempts] == [
        AttemptStatus.FAILED,
        AttemptStatus.NO_SEASON,
        AttemptStatus.COMPLETE,
    ]
    assert outcome.complete


def test_a_season_only_in_rsssf_runs_rsssf(league) -> None:
    runner = _FakeRunner({"rsssf": (AttemptStatus.COMPLETE, 240)})
    outcome = _run(league, runner, SeasonPlan("1999", {"rsssf": RS_2023}))
    assert runner.calls == ["rsssf"]
    assert outcome.attempts[0].status is AttemptStatus.NO_SEASON
    assert outcome.complete


def test_no_complete_source_keeps_the_best_and_is_not_complete(league) -> None:
    runner = _FakeRunner(
        {
            "soccerway": (AttemptStatus.SHORT, 120),
            "rsssf": (AttemptStatus.SHORT, 200),
        }
    )
    outcome = _run(league, runner, BOTH)
    assert not outcome.complete
    assert outcome.chosen is not None and outcome.chosen.source == "rsssf"


def test_run_season_falls_back_to_gsa_and_stops_when_complete(league) -> None:
    runner = _FakeRunner(
        {
            "soccerway": (AttemptStatus.SHORT, 250),
            "gsa": (AttemptStatus.COMPLETE, 306),
            "rsssf": (AttemptStatus.COMPLETE, 306),
        }
    )
    outcome = _run(league, runner, ALL_THREE)
    assert runner.calls == ["soccerway", "gsa"]
    assert outcome.complete
    assert outcome.chosen is not None and outcome.chosen.source == "gsa"


def test_run_season_falls_back_across_all_three_sources(league) -> None:
    runner = _FakeRunner(
        {
            "soccerway": (AttemptStatus.SHORT, 200),
            "gsa": (AttemptStatus.SHORT, 280),
            "rsssf": (AttemptStatus.COMPLETE, 306),
        }
    )
    outcome = _run(league, runner, ALL_THREE)
    assert runner.calls == ["soccerway", "gsa", "rsssf"]
    assert outcome.complete
    assert outcome.chosen is not None and outcome.chosen.source == "rsssf"
