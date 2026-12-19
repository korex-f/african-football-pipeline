# 57. Query indexes (migration 007), batched submission counts, and explicit ProjectPaths

*Status: accepted (December 2026). Extends [decision 15](0015-plain-sql-migrations-not-alembic.md), [decision 42](0042-submission-files.md), and [decision 43](0043-airflow-dag.md). [All decisions](README.md)*

- **What:**
  - **Add hot-path database indexes (`007_indexes.sql`).** Added a new migration creating indexes on `source_matches (last_run_id)`, `collection_runs (season_id, source, status, run_id)`, and `raw_documents (season_id, source)`.
  - **Batch submission queries and share one connection.** Collapsed `LAST_RUNS` and per-run `RUN_COUNTS` in `pipeline/submission.py` into a single SQL query per league, and reused one `psycopg.Connection` across all leagues in `submission.main()`.
  - **Replace `os.chdir()` with frozen `ProjectPaths`.** Added `ProjectPaths` (`config/paths.py`) holding explicit paths (`leagues_file`, `canonical_dir`, `raw_root`, `submission_dir`, `log_dir`, `review_dir`), threaded it through `run_league()` and `airflow_tasks.py`, and deleted `project_dir()` (`os.chdir()`).
- **Why:**
  - Every latest-run lookup, coverage refresh, verification pass, and submission export filtered `source_matches` by `last_run_id` and `collection_runs` by `(season_id, source, status)`, causing sequential table scans as the Neon database grew.
  - `submission.py` executed one `RUN_COUNTS` round-trip per `(season, source)` pair (N+1 queries) and opened a new TLS connection for each of the 49 leagues.
  - `airflow_tasks.py` mutated process-global working directory state with `os.chdir()`, which is unsafe under concurrent threads and brittle in tests.
- **How the project did it:** see below.

## The debate

**Edit `001_initial.sql`, or add `007_indexes.sql`.** Editing `001_initial.sql` violates [decision 15](0015-plain-sql-migrations-not-alembic.md): `migrate.py` checks the SHA256 checksum of every applied file and refuses to run against existing databases (such as Neon) if an applied migration changed. Adding `007_indexes.sql` applies cleanly to both new and existing databases.

**Keep `os.chdir()` in Airflow tasks, or pass explicit paths.** Relying on relative paths like `Path("config/leagues.yaml")` forces every caller to run from the repository root. A frozen `ProjectPaths` dataclass with `ProjectPaths.from_root(root)` keeps default CLI behavior unchanged while letting Airflow and tests pass explicit paths without changing process state.

## How the project did it

1. **Migration `007_indexes.sql`.** Added three B-tree indexes matching the exact filter and `max(run_id)` lookup patterns in `coverage.py`, `reader.py`, `teams.py`, `season_links.py`, `match_pairs.py`, `verification.py`, `season_labels.py`, and `submission.py`.
2. **Submission query batching.** Replaced the Python loop of `RUN_COUNTS` calls in `submission_seasons()` with one CTE query joining latest succeeded runs to `source_matches`, and opened one `connect_db()` connection in `submission.main()` passed to each `write_submission()` call.
3. **Explicit paths.** Added `src/african_football/config/paths.py`, accepted optional `paths: ProjectPaths | None = None` in `run_league()`, wired `ProjectPaths.from_root(PROJECT_ROOT)` in `pipeline/airflow_tasks.py`, and removed `project_dir()` and the Airflow DAG's `os.chdir()` dependency.

## Verification

1. `tests/integration/test_migrations.py` verifies `007_indexes.sql` applies cleanly and creates all three indexes; `sqlfluff lint` passes on all 7 migration files.
2. `tests/integration/test_submission.py` verifies the batched query produces identical submission choices and files.
3. `tests/unit/test_airflow_tasks.py` and `tests/unit/test_pipeline_run.py` verify `ProjectPaths` resolution without modifying `os.getcwd()`.

## Trade-offs

- **Slightly higher write cost on `source_matches` and `raw_documents`.** Maintaining three additional B-tree indexes adds minor overhead during inserts, offset by eliminating repeated full-table scans on Neon.
- **One extra configuration object.** Callers running outside the repository root pass a `ProjectPaths` instance instead of relying on current working directory side effects.
