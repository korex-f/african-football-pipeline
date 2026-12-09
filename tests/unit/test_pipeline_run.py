"""
Tests for pipeline/run.py (decision 40).

The discovery and the runner are fakes. The checks (run_checks) are in
tests/integration/test_pipeline_run.py: they need the database.
"""

import asyncio
from pathlib import Path

import pytest

from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.pipeline import run as run_module
from african_football.pipeline.run import (
    LeagueReport,
    export_season,
    format_report,
    parse_args,
    run_league,
    select_leagues,
)
from african_football.pipeline.source_manager import (
    Attempt,
    AttemptStatus,
    SeasonOutcome,
)
from african_football.utils.logger import PipelineLogger


def _season(label: str, start: int, end: int) -> SeasonRecord:
    return SeasonRecord(
        season=label,
        start_year=start,
        end_year=end,
        status=SeasonStatus.COMPLETED,
        url=f"https://example.com/{start}-{end}/results/",
    )


# The form of the output of FootballScraper.scrape() (the keys that the
# exports read).
DATA = {
    "league": "gh_pl",
    "league_name": "Ghana Premier League",
    "country": "ghana",
    "season": "2017",
    "start_year": 2017,
    "end_year": 2017,
    "source": "rsssf",
    "stages": [
        {
            "stage_name": "Premier League",
            "matches": [
                {
                    "date": "2023-09-15",
                    "kickoff": None,
                    "round": "Round 1",
                    "home_team": "Home",
                    "away_team": "Away",
                    "home_score": "1",
                    "away_score": "0",
                    "halftime_home": None,
                    "halftime_away": None,
                    "penalties_home": None,
                    "penalties_away": None,
                    "status": "played",
                    "is_awarded": False,
                }
            ],
            "total_matches": 1,
        }
    ],
    "total_matches": 1,
}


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
        return Attempt(source, season, status, found=found, expected=240, data=DATA)


def _patch_discovery(monkeypatch, seasons: dict[str, list[SeasonRecord]]) -> None:
    async def fake(league, logger, headless=True):
        return seasons, {}

    monkeypatch.setattr(run_module, "discover_all", fake)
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
        "rsssf", _season("2017", 2017, 2017), status, found=240, expected=240, data=DATA
    )
    return SeasonOutcome("gh_pl", "2017", (attempt,), attempt)


def test_a_complete_season_gets_json_and_txt(ghana_pl, tmp_path) -> None:
    files = export_season(
        _outcome(AttemptStatus.COMPLETE),
        ghana_pl,
        canonical_dir=tmp_path / "none",
        json_dir=tmp_path / "json",
        txt_dir=tmp_path / "txt",
    )
    assert [f.suffix for f in files] == [".json", ".txt"]
    assert all(f.exists() for f in files)


def test_an_incomplete_season_gets_only_json(ghana_pl, tmp_path) -> None:
    files = export_season(
        _outcome(AttemptStatus.SHORT),
        ghana_pl,
        canonical_dir=tmp_path / "none",
        json_dir=tmp_path / "json",
        txt_dir=tmp_path / "txt",
    )
    assert [f.suffix for f in files] == [".json"]
    assert not (tmp_path / "txt").exists()


def test_a_season_without_data_gets_no_file(ghana_pl, tmp_path) -> None:
    failed = Attempt("rsssf", _season("2017", 2017, 2017), AttemptStatus.FAILED)
    outcome = SeasonOutcome("gh_pl", "2017", (failed,), None)
    assert export_season(outcome, ghana_pl, json_dir=tmp_path, txt_dir=tmp_path) == []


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
    assert "gh_pl: 1 season(s), 1 complete, 0 failed" in text
    assert "2017" in text and "chosen: rsssf" in text
    assert "soccerway short 200/240, rsssf complete 240/240" in text
    assert "240 match pairs, 1 new verified season(s)" in text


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
