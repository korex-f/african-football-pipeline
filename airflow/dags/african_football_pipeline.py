"""
african_football_pipeline.py: the Airflow DAG of the pipeline (roadmap step
6.5, decision 43).

The DAG only connects the tasks. The code of each task is in the package:
african_football.pipeline.airflow_tasks. The command line
(python -m african_football.pipeline.run) uses the same code.

Flow:
    prepare_database >> league_codes >> run_league (one task for each
    league, 3 at a time) >> report

- Schedule: each Monday at 03:00 (Africa/Lagos). A second run skips the
  seasons that are done (decision 41), thus a weekly run is short.
- The parameter 'leagues' of a manual run chooses leagues (all if []).
- prepare_database applies the migrations that the database does not have.
- run_league runs discovery, the Source Manager, the checks and the
  submission files for one league. A retry is cheap: the seasons that are
  done are skipped.
- report fails if a league failed. Then the run shows the failure.
"""

import pendulum
from airflow.sdk import DAG, Param, task
from airflow.sdk.definitions.param import ParamsDict

DEFAULT_ARGS = {
    "owner": "african-football",
    "retries": 1,
    "retry_delay": pendulum.duration(minutes=10),
}

with DAG(
    dag_id="african_football_pipeline",
    description="All leagues: both sources, checks, and the OpenFootball files",
    default_args=DEFAULT_ARGS,
    start_date=pendulum.datetime(2026, 12, 1, tz="Africa/Lagos"),
    schedule="0 3 * * 1",
    catchup=False,
    max_active_runs=1,
    # A manual run can choose leagues, for example {"leagues": ["gh_pl"]}.
    # [] (the scheduled run): all the leagues.
    params=ParamsDict({"leagues": Param([], type="array", items={"type": "string"})}),
    tags=["football", "africa"],
) as dag:

    @task()
    def prepare_database() -> list[str]:
        from african_football.pipeline.airflow_tasks import prepare_database

        return prepare_database()

    @task()
    def league_codes(params: dict | None = None) -> list[str]:
        from african_football.pipeline.airflow_tasks import league_codes, project_paths

        return league_codes(
            selected=(params or {}).get("leagues"), paths=project_paths()
        )

    # A first run of a league with many seasons is long. Later runs are short.
    @task(max_active_tis_per_dag=3, execution_timeout=pendulum.duration(hours=8))
    def run_league(code: str) -> dict:
        from african_football.pipeline.airflow_tasks import (
            project_paths,
            run_one_league,
        )

        return run_one_league(code, paths=project_paths())

    # all_done: the report runs also if a league task failed.
    # A league task that failed after its retry gives no summary: summarise()
    # then fails with the code of that league.
    @task(trigger_rule="all_done")
    def report(summaries: list[dict], codes: list[str]) -> str:
        from african_football.pipeline.airflow_tasks import summarise

        text = summarise([s for s in summaries if s], expected=codes)
        print(text)
        return text

    codes = league_codes()
    codes.set_upstream(prepare_database())
    summaries = run_league.expand(code=codes)
    report(summaries, codes)  # type: ignore[arg-type]
