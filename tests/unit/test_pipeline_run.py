"""
Tests for pipeline/run.py (decision 40).

The discovery and the runner are fakes. The checks (run_checks) are in
tests/integration/test_pipeline_run.py: they need the database.
"""

import asyncio
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from african_football.config.paths import ProjectPaths
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.pipeline import run as run_module
from african_football.pipeline.run import (
    LeagueReport,
    _has_failures,
    discover_all,
    done_labels,
    format_report,
    is_done,
    parse_args,
    run_league,
    select_leagues,
)
from african_football.pipeline.source_manager import (
    Attempt,
    AttemptStatus,
    SeasonOutcome,
    SeasonPlan,
)
from african_football.pipeline.submission import SubmissionResult
from african_football.utils.logger import PipelineLogger


def _season(label: str, start: int, end: int) -> SeasonRecord:
    return SeasonRecord(
        season=label,
        start_year=start,
        end_year=end,
        status=SeasonStatus.COMPLETED,
        url=f"https://example.com/{start}-{end}/results/",
    )


@pytest.fixture
def logger(tmp_path: Path) -> PipelineLogger:
    return PipelineLogger(tmp_path / "logs")


class _FakeRunner:
    def __init__(self, results: dict[tuple[str, str], AttemptStatus]) -> None:
        self.results = results
        self.calls: list[tuple[str, str]] = []

    async def __call__(
        self, league: LeagueConfig, season: SeasonRecord, source: str
    ) -> Attempt:
        self.calls.append((source, season.season))
        status = self.results[(source, season.season)]
        found = 240 if status is AttemptStatus.COMPLETE else 100
        return Attempt(source, season, status, found=found, expected=240)


def _patch_discovery(
    monkeypatch,
    seasons: dict[str, list[SeasonRecord]],
    done: set[str] | None = None,
) -> None:
    async def fake(league, logger, headless=True, raw_root=None, **_kwargs):
        return seasons, {}

    monkeypatch.setattr(run_module, "discover_all", fake)
    monkeypatch.setattr(run_module, "sync_league_teams", lambda url, league: None)
    monkeypatch.setattr(
        run_module, "load_done_labels", lambda url, league: done or set()
    )
    monkeypatch.setattr(
        run_module, "remove_old_rsssf_labels", lambda url, league, seasons: []
    )
    monkeypatch.setattr(
        run_module,
        "write_submission",
        lambda url, league, out_dir: SubmissionResult([], {}),
    )
    monkeypatch.setattr(
        run_module,
        "run_checks",
        lambda url, league: {"links": 0, "pairs": 0, "verified": 0},
    )


def test_run_league_runs_each_season_with_fallback(
    monkeypatch, ghana_pl, logger
) -> None:
    _patch_discovery(
        monkeypatch,
        {
            "soccerway": [_season("2017", 2017, 2017)],
            "rsssf": [_season("2016", 2016, 2016), _season("2017", 2017, 2017)],
        },
    )
    runner = _FakeRunner(
        {
            ("soccerway", "2017"): AttemptStatus.SHORT,
            ("rsssf", "2017"): AttemptStatus.COMPLETE,
            ("rsssf", "2016"): AttemptStatus.COMPLETE,
        }
    )
    report = asyncio.run(
        run_league(
            ghana_pl, database_url="x", logger=logger, runner=runner, export=False
        )
    )
    assert runner.calls == [("rsssf", "2016"), ("soccerway", "2017"), ("rsssf", "2017")]
    assert [(o.label, o.complete) for o in report.outcomes] == [
        ("2016", True),
        ("2017", True),
    ]
    assert report.checks == {"links": 0, "pairs": 0, "verified": 0}


def test_run_league_runs_only_the_chosen_labels(monkeypatch, ghana_pl, logger) -> None:
    _patch_discovery(
        monkeypatch,
        {"rsssf": [_season("2016", 2016, 2016), _season("2017", 2017, 2017)]},
    )
    runner = _FakeRunner({("rsssf", "2017"): AttemptStatus.COMPLETE})
    report = asyncio.run(
        run_league(
            ghana_pl,
            database_url="x",
            logger=logger,
            labels={"2017"},
            runner=runner,
            export=False,
        )
    )
    assert runner.calls == [("rsssf", "2017")]
    assert len(report.outcomes) == 1


def test_run_league_without_loaded_data_runs_no_checks(
    monkeypatch, ghana_pl, logger
) -> None:
    _patch_discovery(monkeypatch, {"rsssf": [_season("2016", 2016, 2016)]})
    runner = _FakeRunner({("rsssf", "2016"): AttemptStatus.FAILED})
    report = asyncio.run(
        run_league(
            ghana_pl, database_url="x", logger=logger, runner=runner, export=False
        )
    )
    assert report.checks == {}
    assert len(report.failed) == 1


def _outcome(status: AttemptStatus) -> SeasonOutcome:
    attempt = Attempt(
        "rsssf", _season("2017", 2017, 2017), status, found=240, expected=240
    )
    return SeasonOutcome("gh_pl", "2017", (attempt,), attempt)


def test_report_has_a_line_for_each_season(ghana_pl) -> None:
    short = Attempt("soccerway", None, AttemptStatus.SHORT, found=200, expected=240)
    complete = _outcome(AttemptStatus.COMPLETE)
    outcome = SeasonOutcome(
        "gh_pl", "2017", (short, *complete.attempts), complete.chosen
    )
    report = LeagueReport(
        ghana_pl,
        outcomes=[outcome],
        checks={"links": 0, "pairs": 240, "verified": 1},
    )
    text = format_report([report])
    assert "gh_pl: 1 season(s), 1 complete, 0 failed, 0 skipped (done before)" in text
    assert "2017" in text and "chosen: rsssf" in text
    assert "soccerway short 200/240, rsssf complete 240/240" in text
    assert "240 match pairs, 1 new verified season(s)" in text


def test_report_shows_the_held_back_seasons(ghana_pl) -> None:
    report = LeagueReport(ghana_pl, held_back={"1958": "only the known results"})
    text = format_report([report])
    assert "held back (no file): 1958 (only the known results)" in text


def test_parse_args_needs_all_or_a_league() -> None:
    with pytest.raises(SystemExit):
        parse_args([])
    args = parse_args(["--league", "gh_pl", "--season", "2017", "--season", "2016"])
    assert (args.league, args.season, args.all) == (["gh_pl"], ["2017", "2016"], False)
    assert parse_args(["--all"]).league is None


def test_select_leagues(nigeria_npfl, ghana_pl) -> None:
    leagues = [nigeria_npfl, ghana_pl]
    assert select_leagues(leagues, None) == leagues
    assert select_leagues(leagues, ["gh_pl"]) == [ghana_pl]
    with pytest.raises(ValueError, match="xx"):
        select_leagues(leagues, ["xx"])


# resume (decision 41) ---------------------------------------------------------


def test_done_labels() -> None:
    rows = [
        ("2016", "verified", 240),
        ("2017", "complete_single_source", 240),
        ("2018", "incomplete", 100),
        # npfl 2019: 279 of the override; the coverage row says incomplete.
        ("2019", "incomplete", 279),
        # The override is more than n x (n - 1): the override decides.
        ("2020", "complete_single_source", 240),
    ]
    assert done_labels(rows, {"2019": 279, "2020": 250}) == {"2016", "2017", "2019"}


TODAY = date(2026, 12, 9)


def test_is_done_skips_a_done_season_of_an_earlier_year() -> None:
    plan = SeasonPlan("2017", {"rsssf": _season("2017", 2017, 2017)})
    assert is_done(plan, {"2017"}, TODAY)
    assert not is_done(plan, set(), TODAY)


def test_is_done_never_skips_a_season_of_this_year() -> None:
    plan = SeasonPlan("2025/2026", {"soccerway": _season("2025/2026", 2025, 2026)})
    assert not is_done(plan, {"2025/2026"}, TODAY)


def test_is_done_uses_the_label_of_each_source() -> None:
    plan = SeasonPlan(
        "2023/2024",
        {
            "soccerway": _season("2023/2024", 2023, 2024),
            "rsssf": _season("2023-24", 2023, 2024),
        },
    )
    assert is_done(plan, {"2023-24"}, TODAY)


def test_run_league_skips_the_done_seasons(monkeypatch, ghana_pl, logger) -> None:
    _patch_discovery(
        monkeypatch,
        {"rsssf": [_season("2016", 2016, 2016), _season("2017", 2017, 2017)]},
        done={"2016"},
    )
    runner = _FakeRunner({("rsssf", "2017"): AttemptStatus.COMPLETE})
    report = asyncio.run(
        run_league(
            ghana_pl, database_url="x", logger=logger, runner=runner, export=False
        )
    )
    assert runner.calls == [("rsssf", "2017")]
    assert report.skipped == ["2016"]
    assert "1 skipped (done before)" in format_report([report])


def test_run_league_without_resume_runs_all(monkeypatch, ghana_pl, logger) -> None:
    _patch_discovery(
        monkeypatch, {"rsssf": [_season("2016", 2016, 2016)]}, done={"2016"}
    )
    runner = _FakeRunner({("rsssf", "2016"): AttemptStatus.COMPLETE})
    report = asyncio.run(
        run_league(
            ghana_pl,
            database_url="x",
            logger=logger,
            runner=runner,
            export=False,
            resume=False,
        )
    )
    assert runner.calls == [("rsssf", "2016")]
    assert report.skipped == []


def test_parse_args_no_resume() -> None:
    assert parse_args(["--all"]).no_resume is False
    assert parse_args(["--all", "--no-resume"]).no_resume is True


def test_run_league_syncs_teams_once_per_league(monkeypatch, ghana_pl, logger) -> None:
    _patch_discovery(
        monkeypatch,
        {
            "rsssf": [
                _season("2016", 2016, 2016),
                _season("2017", 2017, 2017),
            ],
        },
    )
    synced: list[str] = []
    monkeypatch.setattr(
        run_module, "sync_league_teams", lambda url, league: synced.append(league.code)
    )
    runner = _FakeRunner(
        {
            ("rsssf", "2016"): AttemptStatus.COMPLETE,
            ("rsssf", "2017"): AttemptStatus.COMPLETE,
        }
    )

    asyncio.run(
        run_league(
            ghana_pl, database_url="x", logger=logger, runner=runner, export=False
        )
    )

    assert synced == ["gh_pl"]
    assert len(runner.calls) == 2


def test_has_failures_matches_airflow_rule_for_skipped_seasons(ghana_pl) -> None:
    # Partial discovery error while all seasons from the other source were skipped.
    skipped_report = LeagueReport(
        ghana_pl,
        skipped=["2016", "2017"],
        discovery_errors={"soccerway": "timeout"},
    )
    assert _has_failures([skipped_report]) is False

    # Discovery failed and nothing ran or was skipped.
    empty_report = LeagueReport(
        ghana_pl,
        discovery_errors={"rsssf": "timeout"},
    )
    assert _has_failures([empty_report]) is True


def test_run_league_threads_project_paths(
    monkeypatch, ghana_pl, logger, tmp_path
) -> None:
    paths = ProjectPaths(tmp_path / "project")
    recorded: dict[str, Path | None] = {}

    async def fake_discover(league, logger, headless=True, raw_root=None):
        recorded["raw_root"] = raw_root
        return {"rsssf": [_season("2016", 2016, 2016)]}, {}

    def fake_sync(url, league, *, canonical_dir):
        recorded["sync_canonical_dir"] = canonical_dir

    def fake_submission(url, league, out_dir, *, canonical_dir):
        recorded["submission_dir"] = out_dir
        recorded["submission_canonical_dir"] = canonical_dir
        return SubmissionResult([], {})

    monkeypatch.setattr(run_module, "discover_all", fake_discover)
    monkeypatch.setattr(run_module, "sync_league_teams", fake_sync)
    monkeypatch.setattr(run_module, "load_done_labels", lambda url, league: set())
    monkeypatch.setattr(
        run_module, "remove_old_rsssf_labels", lambda url, league, seasons: []
    )
    monkeypatch.setattr(run_module, "write_submission", fake_submission)
    monkeypatch.setattr(
        run_module,
        "run_checks",
        lambda url, league: {"links": 0, "pairs": 0, "verified": 0},
    )
    runner = _FakeRunner({("rsssf", "2016"): AttemptStatus.COMPLETE})

    asyncio.run(
        run_league(
            ghana_pl,
            database_url="x",
            logger=logger,
            runner=runner,
            export=True,
            paths=paths,
        )
    )

    assert recorded == {
        "raw_root": paths.raw_sources_dir,
        "sync_canonical_dir": paths.canonical_teams_dir,
        "submission_dir": paths.submission_dir,
        "submission_canonical_dir": paths.canonical_teams_dir,
    }


def test_discover_all_skips_gsa_when_gsa_url_is_none(
    monkeypatch, ghana_pl, logger
) -> None:
    league = replace(ghana_pl, slug=None, rsssf_index=None, gsa_url=None)

    class _FailGsaAdapter:
        def __init__(self, _logger) -> None:
            raise AssertionError("GsaAdapter must not run when gsa_url is None")

    monkeypatch.setattr(run_module, "GsaAdapter", _FailGsaAdapter)
    seasons, errors = asyncio.run(discover_all(league, logger))
    assert seasons == {}
    assert errors == {}


def test_discover_all_calls_gsa_when_gsa_url_is_set(
    monkeypatch, ghana_pl, logger
) -> None:
    gsa_url = "https://globalsportsarchive.com/en/soccer/league/example/123"
    league = replace(ghana_pl, slug=None, rsssf_index=None, gsa_url=gsa_url)
    called_with: list[str] = []
    completed = _season("2023/2024", 2023, 2024)
    ongoing = SeasonRecord(
        season="2026/2027",
        start_year=2026,
        end_year=2027,
        status=SeasonStatus.ONGOING,
        url=gsa_url,
    )

    class _FakeGsaAdapter:
        def __init__(self, _logger) -> None:
            pass

        async def discover_seasons(self, cfg: LeagueConfig) -> list[SeasonRecord]:
            called_with.append(cfg.gsa_url or "")
            return [completed, ongoing]

    monkeypatch.setattr(run_module, "GsaAdapter", _FakeGsaAdapter)
    seasons, errors = asyncio.run(discover_all(league, logger))
    assert called_with == [gsa_url]
    assert seasons == {"gsa": [completed]}
    assert errors == {}


def test_discover_all_records_gsa_error(monkeypatch, ghana_pl, logger) -> None:
    gsa_url = "https://globalsportsarchive.com/en/soccer/league/example/123"
    league = replace(ghana_pl, slug=None, rsssf_index=None, gsa_url=gsa_url)

    class _FailingGsaAdapter:
        def __init__(self, _logger) -> None:
            pass

        async def discover_seasons(self, cfg: LeagueConfig) -> list[SeasonRecord]:
            raise RuntimeError("gsa timeout")

    monkeypatch.setattr(run_module, "GsaAdapter", _FailingGsaAdapter)
    seasons, errors = asyncio.run(discover_all(league, logger))
    assert seasons == {}
    assert errors == {"gsa": "gsa timeout"}
