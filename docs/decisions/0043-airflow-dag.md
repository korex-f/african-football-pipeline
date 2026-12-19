# 43. The Airflow DAG calls the library: one task for each league

*Status: accepted (December 2026). Roadmap step 6, part 5 (6.5). Path handling extended by [decision 57](0057-indexes-batched-submission-and-explicit-paths.md), security hardened by [decision 59](0059-security-and-supply-chain-hardening.md), and `main.py` superseded by [decision 61](0061-retire-legacy-pipeline-v2.md). [All decisions](README.md)*

- **What:** A new DAG `african_football_pipeline` runs the pipeline each Monday at 03:00 (Africa/Lagos): the migrations, then each league (both sources, the checks, the submission files), then a report. The old DAG and its task code (`airflow/plugins/pipeline_tasks.py`) are removed.
- **Why:** The old DAG had a copy of the pipeline from before step 6: Soccerway only, no checks, no resume, a TXT file for each season, and its own team-name code. A pipeline that runs without a person must use the same code as the command line.
- **How the project did it:** The task code is in the package (`pipeline/airflow_tasks.py`), thus the tests run it without Airflow. The DAG file only connects four tasks. Each league task calls `run_league()` of `pipeline/run.py`, the function of the command line.

## The DAG

```
prepare_database ──► league_codes ──► run_league × N (3 at a time) ──► report
```

| Task | Function | What it does |
|---|---|---|
| `prepare_database` | `prepare_database()` | Applies the migrations that the database does not have (`db.migrate.migrate()`). |
| `league_codes` | `league_codes(selected)` | The codes of `leagues.yaml`, or the codes of the parameter `leagues`. |
| `run_league` | `run_one_league(code)` | `run_league()` for one league; gives a small summary (XCom). Mapped: one task for each code. |
| `report` | `summarise(summaries, expected)` | Prints the report; fails if a league failed. |

## The decisions

- **Weekly, Monday 03:00.** Resume (decision 41) skips the seasons that are done, thus a weekly run checks mostly the current seasons.
- **One task for each league, 3 at a time.** The checks and the resume are for each league, and a failure stays in its league. A retry (1, after 10 minutes) is cheap: the done seasons are skipped. Each Soccerway league opens a browser; 3 is polite to the sites and light on the computer.
- **The DAG applies the migrations.** A pipeline that runs without a person cannot stop for a missing table. Each migration has its own transaction, and the runner stops if an applied file changed (the checksum). Each migration came to `main` in a reviewed pull request.
- **The report fails if a league failed.** A league failed if a season failed in all its sources, if the discovery failed and no season ran, or if its task stopped with an error (no summary). The report runs also when a league task failed (`trigger_rule="all_done"`), and it compares the summaries with the league codes. Without this, the run is green: the last task decides the state of a DAG run.
- **A short season is not a failure.** Its data loads, and it gets no submission file.
- **A match page that loaded is complete, also without a halftime score.** A page loaded if it has a halftime score or a kick-off time. Only a page that did not load is tried again (3 passes, and again in the next run). Before this change, a page without a halftime score was tried 3 times in each run, with a wait of 15 seconds each time. Soccerway has no halftime scores for most old seasons: the first test run of the DAG needed approximately 3 hours for Ghana 2010/11 only (216 pages × 17.5 seconds × 3 passes), and the next weekly run would do it again.
- **The halftime score gets 5 seconds after the kick-off time.** The adapter waits for the kick-off time (it shows that the page loaded), then for the halftime score for 5 more seconds, not 15. A measurement on 50 real match pages (Ghana 2023/24 and 2010/11) found the halftime score 0.9 to 2.0 seconds after the kick-off time (median 1.1). 5 seconds is 2.5 times the maximum. A page without a halftime score now takes approximately 6.5 seconds, not 17.5. If the page shows no kick-off time, the adapter waits 15 seconds for the halftime score, as before.
- **A season without halftime scores waits only for the kick-off.** If the first 20 loaded pages of a season have no halftime score, the adapter waits for the kick-off time on the other pages (approximately 3 seconds for each page, not 17), and the log says so.
- **`main.py` keeps its menus.** It is for the work on one season and one source. Its copy of the team-name code is removed; it uses `pipeline/submission.py`.

## How the project did it

1. **The task functions** (`src/african_football/pipeline/airflow_tasks.py`). Write plain functions that the DAG can call:
   - `prepare_database()`: connect with `autocommit=True` and call `db.migrate.migrate(conn)`.
   - `league_codes(selected)`: `select_leagues(load_leagues(LEAGUES_FILE), selected or None)`, then the codes.
   - `run_one_league(code)`: find the league, `asyncio.run(run_league(league, database_url=..., logger=...))`, then return a dict with only JSON values (Airflow stores it in its database).
   - `summarise(summaries, expected)`: join the report texts, and raise an error if a league failed or has no summary.
   - `project_dir()`: a context manager that changes to the project folder (`PROJECT_DIR`, default `/opt/airflow/project`), because the pipeline reads `config/` and writes `data/` with relative paths.
2. **The DAG file** (`airflow/dags/african_football_pipeline.py`). Use `airflow.sdk.DAG` and `@task`. Import the package inside each task function, not at the top: the DAG processor parses the file often, and a light file parses fast.
   - `schedule="0 3 * * 1"`, `catchup=False`, `max_active_runs=1`.
   - `params=ParamsDict({"leagues": Param([], type="array")})`: a manual run can choose leagues. (`ParamsDict` from `airflow.sdk.definitions.param`; a plain dict also works, but the type checker refuses it.)
   - `run_league.expand(code=codes)` makes one task for each code; `max_active_tis_per_dag=3` limits them.
   - `@task(trigger_rule="all_done")` on the report; give it the codes too.
   - `codes.set_upstream(prepare_database())` puts the migrations first.
3. **The image** (`airflow/Dockerfile`). Copy `pyproject.toml`, `uv.lock`, `README.md`, `src/` and `config/` to `/opt/airflow/project`, run `pip install .`, then `playwright install chromium` (after the project, thus the browser matches the Playwright version).
4. **Compose** (`airflow/docker-compose.yaml`). Mount `../config` and `../data` to `/opt/airflow/project/`. Set `DATABASE_URL` (here `${PIPELINE_DATABASE_URL:-…}`, thus a test can use a copy of the database) and `PROJECT_DIR`.
5. **The halftime wait** (`src/african_football/sources/soccerway/adapter.py`).
   - `_is_complete()`: return True if the stored page has a halftime score or a kick-off time (from `parse_match_page`).
   - `_fetch_match_pages()`: after the wait, parse the saved page. A halftime score: count it. A kick-off time only: add the URL to a list of pages without a halftime score. Neither: add the target to `pending` (the next pass tries it again).
   - `_wait_for_page()`: wait for `KICKOFF_TIME` (15 seconds), then for `HALFTIME_SCORE` for `HALFTIME_AFTER_KICKOFF_MS` (5 seconds). If the kick-off time does not come, wait 15 seconds for `HALFTIME_SCORE`. To choose the value, measure first: load real pages, and write down the time from the kick-off time to the halftime score.
   - `_season_has_no_halftime()`: no page with a halftime score, and at least `NO_HALFTIME_SAMPLE` (20) pages without one. Then wait for `KICKOFF_TIME` in place of `HALFTIME_SCORE`.
   - Reset the counts at the start of `fetch()`. `missing_halftime` is the pages without a halftime score plus the pages that did not load.
6. **The tests** (`tests/unit/test_airflow_tasks.py`). Test the functions with a fake `run_league`. Load the DAG file with `DagBag(dag_folder=…)`: no import errors, the four tasks, the dependencies, the trigger rule, the limit and the parameter. Use `bag.dags[...]`, not `bag.get_dag()`, which reads the Airflow database.
   For the adapter (`tests/integration/test_soccerway_adapter.py`): a loaded page without a halftime score has 1 request and is not fetched again; an empty page has 3 requests and is fetched again; with `NO_HALFTIME_SAMPLE = 1`, the second page does not wait for the halftime score; a page without a halftime score waits only the short time after the kick-off.
7. **Run it.** `cd airflow && docker compose build && docker compose up -d`, open `http://localhost:8080`, unpause the DAG, and trigger it with `{"leagues": ["gh_pl"]}`. Or without the UI: `docker compose run --rm airflow-cli airflow dags test african_football_pipeline -c '{"leagues": ["gh_pl"]}'`.

## Verification

1. 13 unit tests: the task functions with fakes, and the DAG file through `DagBag`.
2. `main.py` tests use the shared team-name code.
3. 4 adapter tests for the halftime wait (fake Soccerway pages in a real browser).
4. A measurement of the halftime wait on 50 real match pages (see the 5-second decision).
5. A real run in the Airflow containers on a copy of the database: `airflow dags test african_football_pipeline -c '{"leagues": ["gh_pl"]}'`. The 4 tasks succeeded. The report: 46 seasons, 1 complete, 0 failed, 22 skipped, 23 submission files (the same number as a run without Airflow). The new match pages took approximately 3.5 seconds each, and the stored pages without a halftime score were not fetched again.
6. All CI checks pass.

## Trade-offs

- **A change of `src/` needs a new image** (`docker compose build`). The config and the data are mounted.
- **The first run of a league is long.** A league with many seasons can take hours; the timeout of a league task is 8 hours.
- **A halftime score that comes more than 5 seconds after the kick-off time is lost.** The measurement used 24 pages with a halftime score, all from one league and one season. The page has the kick-off time, thus it is complete, and the next run does not get it again. To get such pages again, call `fetch(refresh=True)` or delete the season folder in `data/sources/`.
- **The migrations run without a person.** A wrong migration that passed the review goes to the database at the next run.
- **Airflow runs on the local computer.** Step 6.6 adds a free scheduled run without the computer (GitHub Actions).
