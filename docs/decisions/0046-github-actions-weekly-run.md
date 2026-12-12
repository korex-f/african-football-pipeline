# 46. A free weekly run on GitHub Actions, with the database on Neon

*Status: accepted (December 2026). Roadmap step 6, part 6 (6.6). [All decisions](README.md)*

- **What:** A workflow `.github/workflows/weekly-pipeline.yml` runs the pipeline each Monday at 02:00 UTC for all the leagues of `config/leagues.yaml`, without the local computer. The database is a free Neon PostgreSQL project; its URL is the repository secret `DATABASE_URL`. After the leagues, the workflow exports the OpenFootball files from the database, uploads them as an artifact, and commits them to the branch `submission-files`.
- **Why:** The goal of the project is a pipeline that runs by itself. The Airflow DAG (decision 43) needs the local computer to be on. GitHub Actions is free for a public repository, and the Neon free plan is permanent and needs no card.
- **How the project did it:** see "How the project did it" below.

## The workflow

```
prepare ──> league (one job for each league, 4 at a time) ──> report
   └──────> keep-cache (Thursday only)
```

- **prepare:** applies the pending migrations, and writes the league codes as a JSON list (the matrix of the next job).
- **league:** for one league: restore its raw store from the Actions cache, run all the steps (`run_one_league()`, the same function as the Airflow task), save the raw store, upload the summary and the log.
- **report:** runs also if a league failed. It exports all the submission files from the database, uploads them (artifact `submission-files`, 90 days), commits them to the branch `submission-files`, and then fails if a league failed. The report is also on the summary page of the run.
- **keep-cache (Thursday):** reads the cache of each league. GitHub removes a cache that nobody reads for 7 days, and the interval of the weekly run is 7 days.
- **Manual run:** "Run workflow" on the Actions page; the input `leagues` chooses leagues (empty: all).

## The decisions

- **All the leagues of `leagues.yaml`.** RSSSF is the fallback (decision 39), thus a league runs also if Soccerway refuses the GitHub computers. A first load of a league can need more than one job: the run step stops after 320 minutes (the job limit is 6 hours), and the next run continues (resume, decision 41).
- **4 leagues at a time.** Each league opens a browser; 4 is polite to the sites. Airflow uses 3 on the local computer.
- **The raw store in the Actions cache.** One cache for each league, with a new key in each run (a cache cannot change). The next run restores the newest cache of the league. A lost cache is not a failure: the seasons that are done are not run again, and the other pages are fetched again.
- **The files from the database, for all the leagues.** The report job exports all the files, thus a manual run of one league does not remove the files of the other leagues from the branch.
- **A separate branch, not `main`.** The weekly commits do not go into the history of the code. The branch has the newest files; each commit message has the link to its run. Only the report job can write (`contents: write`); the other jobs can only read.
- **The same code as Airflow.** `pipeline/scheduled.py` is a small command line over the functions of `pipeline/airflow_tasks.py`. Airflow (local) and GitHub Actions (cloud) run the same steps.

## How the project did it

1. **The command line** (`src/african_football/pipeline/scheduled.py`). Four commands over the task functions of decision 43: `prepare` (`prepare_database()`), `codes` (`league_codes()` as JSON), `league CODE --summary FILE` (`run_one_league()`, the summary as JSON), `report FOLDER --codes JSON` (`summarise()`; exit code 1 if a league failed; the text also goes to `$GITHUB_STEP_SUMMARY`).
2. **The workflow** (`.github/workflows/weekly-pipeline.yml`).
   - `on.schedule`: `0 2 * * 1` (the run) and `0 2 * * 4` (keep the caches); `workflow_dispatch` with the input `leagues`.
   - `permissions: contents: read`; `concurrency` with `cancel-in-progress: false` (one run at a time).
   - `DATABASE_URL: ${{ secrets.DATABASE_URL }}` for all jobs; `prepare` stops with a clear error if it is empty.
   - The league job uses the Playwright container of the CI (the same version as `uv.lock`). `actions/cache/restore` before the run, `actions/cache/save` with `if: always()` after it. The run step has `timeout-minutes: 320`, less than the job (340), thus the save step still runs.
   - The input `leagues` goes into an environment variable, not into the script text (no script injection).
   - The report job: `actions/download-artifact` (pattern `summary-*`), `python -m african_football.pipeline.submission --all`, `actions/upload-artifact`, then a shell step that clones the branch `submission-files` (or makes it), copies the files with `rsync --delete`, and commits and pushes only if a file changed.
3. **The tests** (`tests/unit/test_scheduled.py`): the commands with a fake league run, the report (pass, a missing league, a failed season, the step summary), and the structure of the workflow file (the schedule, the jobs, the permissions, the step timeout). `actionlint` checks the workflow (with shellcheck for the scripts).
4. **Neon** (once, by a person).
   1. Make a free account on neon.com and a project, for example `african-football`, with the newest PostgreSQL version. A region in the USA East is near the GitHub computers.
   2. In the project settings, set the maximum compute size to 0.25 CU. The free plan has 100 CU-hours each month; 0.25 CU is 400 hours.
   3. Copy the connection string (the direct one, not the pooled one). It has `sslmode=require`.
5. **The first load, from the local computer** (once). Copy the local database to Neon with the tools in the database container. Do not write the URL into a file:
   ```
   docker exec -e NEON_URL='<the Neon connection string>' african-football-leagues-pipeline-pipeline-db-1 \
     sh -c 'pg_dump -U pipeline --no-owner --no-privileges football | psql -q "$NEON_URL"'
   ```
6. **The secret.** `gh secret set DATABASE_URL` (paste the string when it asks), or Settings > Secrets and variables > Actions > New repository secret.
7. **The first run.** Actions > Weekly pipeline > Run workflow, with `leagues` = `gh_pl`. Then a run with an empty `leagues` (all the leagues).

## Verification

1. 10 unit tests (`tests/unit/test_scheduled.py`).
2. `actionlint` (with shellcheck): no findings.
3. The commands of the workflow ran on the local computer against a copy of the database, in the sequence of the jobs: `prepare`, `codes --leagues gh_pl`, `league gh_pl --summary …`, `report … --codes '["gh_pl"]'` (see the pull request).
4. The branch script ran three times against a local test repository: the first run made the branch, the second run (no change) made no commit, the third run committed a new file and removed an old file.
5. All CI checks pass.
6. The first run on GitHub (manual, `leagues` = `gh_pl`, run 48915806661): all jobs succeeded in 1 hour 47 minutes. Soccerway answered the GitHub computers: 223 match pages of 2010/2011 with 0 failures, approximately 7 seconds for each page (the cache was empty). The report was the same as the local runs (46 seasons, 0 failed, 22 skipped, 21 files, 1958 and 1971 held back). The branch `submission-files` got 63 files (Ghana 21, Nigeria 17, Egypt 25) and the cache `raw-gh_pl-…` (94 MB) was saved.

## Trade-offs

- **Soccerway can refuse the GitHub computers.** Then the seasons come from RSSSF, which is slower to show the newest matches. The log of each league shows the failed Soccerway pages.
- **The first loads are slow.** A league with many seasons needs some weekly runs. With 4 leagues at a time and 48 leagues, the first runs can take a long time; `concurrency` makes the next run wait.
- **The free limits.** Neon: 1 GB storage (the database is approximately 60 MB), 100 CU-hours, 5 GB of data transfer each month. GitHub: 10 GB of cache for each repository (the raw store is approximately 140 MB for 3 leagues).
- **A cache can be lost.** Then the pages of the seasons that are not done are fetched again.
- **Two places to run.** The Airflow DAG (local) and the workflow (cloud) can both write to a database. Use one database for each: the local database for Airflow, Neon for GitHub Actions.
