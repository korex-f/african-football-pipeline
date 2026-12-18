"""
Tests for the Airflow tasks (pipeline/airflow_tasks.py) and the DAG file
(airflow/dags/african_football_pipeline.py), decision 43.
"""

import os
from pathlib import Path

import pytest
import yaml

from african_football.pipeline import airflow_tasks
from african_football.pipeline.airflow_tasks import (
    PipelineRunFailed,
    league_codes,
    league_summary,
    project_dir,
    run_one_league,
    summarise,
)
from african_football.pipeline.run import LeagueReport
from african_football.pipeline.source_manager import (
    Attempt,
    AttemptStatus,
    SeasonOutcome,
)

DAG_FILE = (
    Path(__file__).parents[2] / "airflow" / "dags" / "african_football_pipeline.py"
)
COMPOSE_FILE = Path(__file__).parents[2] / "airflow" / "docker-compose.yaml"


def _summary(league: str, **changes) -> dict:
    summary = {
        "league": league,
        "seasons": 1,
        "complete": 1,
        "failed": [],
        "skipped": 2,
        "discovery_errors": {},
        "submission_files": 3,
        "checks": {},
        "report": f"{league}: report",
    }
    summary.update(changes)
    return summary


def test_project_dir_changes_the_folder_and_goes_back(tmp_path) -> None:
    before = Path.cwd()
    with project_dir(tmp_path) as folder:
        assert Path.cwd() == tmp_path == folder
    assert Path.cwd() == before


def test_project_dir_uses_the_environment(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
    with project_dir():
        assert Path.cwd() == tmp_path


def test_league_codes_in_the_file_order() -> None:
    codes = league_codes()
    assert codes[0] == "npfl"
    assert len(codes) == len(set(codes))


def test_league_codes_only_the_chosen_leagues() -> None:
    assert league_codes(selected=["gh_pl", "npfl"]) == ["npfl", "gh_pl"]
    assert league_codes(selected=[]) == league_codes()
    with pytest.raises(ValueError, match="xx"):
        league_codes(selected=["xx"])


def test_league_summary_has_only_json_values(ghana_pl) -> None:
    failed = Attempt("rsssf", None, AttemptStatus.FAILED, error="timeout")
    complete = Attempt("rsssf", None, AttemptStatus.COMPLETE, found=240, expected=240)
    report = LeagueReport(
        ghana_pl,
        outcomes=[
            SeasonOutcome("gh_pl", "2016", (complete,), complete),
            SeasonOutcome("gh_pl", "2018", (failed,), None),
        ],
        skipped=["2017"],
        submission=[Path("data/submission/ghana/gh_pl/2016_gh1.txt")],
        held_back={"1958": "only the known results"},
    )
    summary = league_summary(report)
    assert {k: v for k, v in summary.items() if k != "report"} == {
        "league": "gh_pl",
        "seasons": 2,
        "complete": 1,
        "failed": ["2018"],
        "skipped": 1,
        "discovery_errors": {},
        "submission_files": 1,
        "held_back": {"1958": "only the known results"},
        "checks": {},
    }
    assert "gh_pl: 2 season(s)" in summary["report"]


def test_run_one_league_runs_the_league_of_the_code(monkeypatch, ghana_pl) -> None:
    calls = []

    async def fake_run_league(league, *, database_url, logger):
        calls.append((league.code, database_url))
        return LeagueReport(league)

    monkeypatch.setattr(airflow_tasks, "run_league", fake_run_league)
    summary = run_one_league("gh_pl", database_url="postgresql://x")
    assert calls == [("gh_pl", "postgresql://x")]
    assert summary["league"] == "gh_pl"


def test_run_one_league_refuses_an_unknown_code() -> None:
    with pytest.raises(ValueError, match="xx"):
        run_one_league("xx", database_url="postgresql://x")


def test_summarise_gives_the_report_and_the_totals() -> None:
    text = summarise([_summary("npfl"), _summary("gh_pl")], expected=["npfl", "gh_pl"])
    assert "npfl: report" in text and "gh_pl: report" in text
    assert "TOTAL: 2 league(s), 2 season(s) run, 2 complete, 4 skipped" in text


def test_summarise_fails_if_a_season_failed() -> None:
    with pytest.raises(PipelineRunFailed, match="gh_pl"):
        summarise([_summary("npfl"), _summary("gh_pl", failed=["2018"])])


def test_summarise_fails_if_the_discovery_failed_and_nothing_ran() -> None:
    broken = _summary("gh_pl", seasons=0, skipped=0, discovery_errors={"rsssf": "x"})
    with pytest.raises(PipelineRunFailed, match="gh_pl"):
        summarise([broken])


def test_summarise_fails_if_a_league_task_gave_no_summary() -> None:
    with pytest.raises(PipelineRunFailed, match="eg_pl"):
        summarise([_summary("npfl")], expected=["npfl", "eg_pl"])


def test_a_short_season_is_not_a_failure() -> None:
    summarise([_summary("npfl", complete=0)], expected=["npfl"])


def test_the_dag_file_loads_with_its_tasks_in_order(tmp_path, monkeypatch) -> None:
    # Airflow reads its settings from AIRFLOW_HOME: use an empty folder.
    monkeypatch.setenv("AIRFLOW_HOME", str(tmp_path))
    from airflow.models.dagbag import DagBag

    bag = DagBag(dag_folder=str(DAG_FILE), include_examples=False)
    assert bag.import_errors == {}
    # bag.dags, not bag.get_dag(): get_dag() reads the Airflow database.
    dag = bag.dags["african_football_pipeline"]
    assert set(dag.task_ids) == {
        "prepare_database",
        "league_codes",
        "run_league",
        "report",
    }
    assert dag.get_task("league_codes").upstream_task_ids == {"prepare_database"}
    assert dag.get_task("run_league").upstream_task_ids == {"league_codes"}
    assert dag.get_task("report").upstream_task_ids == {"run_league", "league_codes"}
    assert dag.get_task("report").trigger_rule == "all_done"
    assert dag.get_task("run_league").max_active_tis_per_dag == 3
    assert dag.params["leagues"] == []
    assert os.path.basename(dag.fileloc) == DAG_FILE.name


def test_compose_binds_web_ports_to_localhost_and_protects_project_config() -> None:
    compose = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    services = compose["services"]

    assert services["airflow-apiserver"]["ports"] == ["127.0.0.1:8080:8080"]
    assert services["flower"]["ports"] == ["127.0.0.1:5555:5555"]

    volumes = compose["x-airflow-common"]["volumes"]
    assert "../config:/opt/airflow/project/config:ro" in volumes

    init_script = "\n".join(services["airflow-init"]["command"])
    assert 'chown -R "${AIRFLOW_UID}:0" /opt/airflow/' not in init_script
    assert (
        'chown -v -R "${AIRFLOW_UID:-50000}:0" /opt/airflow/{logs,dags,plugins,config}'
        in init_script
    )
    assert 'chown "${AIRFLOW_UID:-50000}:0" /opt/airflow/project/data' in init_script
