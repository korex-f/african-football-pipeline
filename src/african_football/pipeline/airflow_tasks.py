"""
airflow_tasks.py: the functions of the Airflow tasks (roadmap step 6.5,
decision 43).

The DAG file (airflow/dags/african_football_pipeline.py) only connects
these functions. Thus the tests can run them without Airflow, and the DAG
and the command line (pipeline/run.py) use the same code.

The tasks:
    prepare_database()  apply the migrations that the database does not have.
    league_codes()      the codes of the leagues in leagues.yaml.
    run_one_league()    all the steps for one league (run_league()), and a
                        small summary for the next task.
    summarise()         the report of the run. It fails if a league failed.

The functions accept explicit ProjectPaths derived from project_paths() so
Airflow tasks read config/ and write data/ without changing the working
directory.
"""

import asyncio
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from african_football.config.config_loader import load_leagues, select_leagues
from african_football.config.paths import ProjectPaths
from african_football.db.loader import fail_stale_runs
from african_football.db.migrate import migrate
from african_football.db.queries import connect_db
from african_football.db.teams import LEAGUES_FILE
from african_football.pipeline.run import LeagueReport, format_report, run_league
from african_football.utils.logger import PipelineLogger

# The project folder in the Airflow image (airflow/Dockerfile). The
# PROJECT_DIR environment variable changes it.
DEFAULT_PROJECT_DIR = "/opt/airflow/project"


class PipelineRunFailed(RuntimeError):
    """A league failed: the Airflow run must show the failure."""


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set in the Airflow environment")
    return url


def project_paths(folder: str | Path | None = None) -> ProjectPaths:
    """Build ProjectPaths from folder, PROJECT_DIR, or DEFAULT_PROJECT_DIR."""
    return ProjectPaths.from_env(folder, default=DEFAULT_PROJECT_DIR)


def prepare_database(database_url: str | None = None) -> list[str]:
    """Apply the migrations that the database does not have.

    The pipeline runs without a person, thus it applies the migrations
    itself (decision 43). Each migration has its own transaction, and the
    runner stops if an applied file changed (the checksum).

    Returns:
        The versions that this task applied. [] if the database is current.
    """
    with connect_db(database_url or _database_url(), autocommit=True) as conn:
        applied = migrate(conn)
        fail_stale_runs(conn)
        return applied


def league_codes(
    selected: Sequence[str] | None = None,
    leagues_file: Path | None = None,
    paths: ProjectPaths | None = None,
) -> list[str]:
    """Give the codes of the leagues of the run, in the order of leagues.yaml.

    Args:
        selected: The codes of the DAG parameter 'leagues'. None or []: all
            the leagues.
        leagues_file: Explicit leagues.yaml path. Overrides paths.leagues_file.
        paths: Optional ProjectPaths for locating config/leagues.yaml.

    Raises:
        ValueError: A selected code is not in leagues.yaml.
    """
    config_file = (
        leagues_file
        if leagues_file is not None
        else (paths.leagues_file if paths is not None else LEAGUES_FILE)
    )
    leagues = select_leagues(
        load_leagues(config_file), list(selected) if selected else None
    )
    return [league.code for league in leagues]


def league_summary(report: LeagueReport) -> dict[str, Any]:
    """Give the summary of one league for the next task.

    Airflow stores the value of a task in its database (XCom), thus the
    summary has only small values that JSON can hold.
    """
    return {
        "league": report.league.code,
        "seasons": len(report.outcomes),
        "complete": sum(1 for o in report.outcomes if o.complete),
        "failed": [o.label for o in report.failed],
        "skipped": len(report.skipped),
        "discovery_errors": dict(report.discovery_errors),
        "submission_files": len(report.submission),
        "held_back": dict(report.held_back),
        "checks": dict(report.checks),
        "report": format_report([report]),
    }


def run_one_league(
    code: str,
    database_url: str | None = None,
    leagues_file: Path | None = None,
    paths: ProjectPaths | None = None,
) -> dict[str, Any]:
    """Run all the steps for one league, and give its summary.

    A failed season does not stop the task: the other seasons continue, and
    summarise() shows the failure. An error outside a season (for example
    the database is not available) stops the task, and Airflow retries it.
    """
    config_file = (
        leagues_file
        if leagues_file is not None
        else (paths.leagues_file if paths is not None else LEAGUES_FILE)
    )
    (league,) = select_leagues(load_leagues(config_file), [code])
    # In data/: the folder is mounted, thus the log stays after the task.
    logs_dir = paths.logs_dir if paths is not None else Path("data/logs/pipeline")
    logger = PipelineLogger(logs_dir)
    if paths is not None:
        report = asyncio.run(
            run_league(
                league,
                database_url=database_url or _database_url(),
                logger=logger,
                paths=paths,
            )
        )
    else:
        report = asyncio.run(
            run_league(
                league,
                database_url=database_url or _database_url(),
                logger=logger,
            )
        )
    return league_summary(report)


def summarise(
    summaries: Sequence[dict[str, Any]], expected: Sequence[str] | None = None
) -> str:
    """Give the report of the run, and fail if a league failed.

    A league failed if a season failed in all its sources, if the discovery
    failed in all its sources and no season ran, or if its task gave no
    summary (the task stopped with an error). A season that is not complete
    is not a failure: its data is loaded, and it gets no submission file.

    Args:
        summaries: The summaries of the league tasks that finished.
        expected: The codes of all the leagues of the run. A code without a
            summary is a failed league.

    Raises:
        PipelineRunFailed: A league failed. The message has the report.
    """
    totals = (
        f"TOTAL: {len(summaries)} league(s), "
        f"{sum(s['seasons'] for s in summaries)} season(s) run, "
        f"{sum(s['complete'] for s in summaries)} complete, "
        f"{sum(s['skipped'] for s in summaries)} skipped, "
        f"{sum(s['submission_files'] for s in summaries)} submission file(s)"
    )
    text = "\n".join([*(s["report"] for s in summaries), totals])
    failed = [
        s["league"]
        for s in summaries
        if s["failed"]
        or (s["discovery_errors"] and not s["seasons"] and not s["skipped"])
    ]
    done = {s["league"] for s in summaries}
    failed += [code for code in expected or [] if code not in done]
    if failed:
        raise PipelineRunFailed(f"League(s) with failures: {', '.join(failed)}\n{text}")
    return text
