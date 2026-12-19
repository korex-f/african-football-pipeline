# 55. Short-lived PostgreSQL connections, keepalives, retries, and stale-run cleanup

*Status: accepted (December 2026). Extends [decision 18](0018-loader-records-each-run.md) and [decision 46](0046-github-actions-weekly-run.md). [All decisions](README.md)*

- **What:**
  - **Close the database connection during page fetches.** `collect_season()` opens a short connection for `RunRecorder.start()`, closes it before `await adapter.fetch(...)`, and opens a new connection for `RunRecorder.load()` or `RunRecorder.fail()`.
  - **Connect with TCP keepalives and retries.** A shared helper `connect_db()` in `db/queries.py` sets PostgreSQL TCP keepalives and retries transient `psycopg.OperationalError` failures with delays `(0.0, 2.0, 5.0)` seconds.
  - **Mark stale running rows failed.** `fail_stale_runs()` in `db/loader.py` marks `collection_runs` rows stuck in `'running'` for more than 12 hours as `'failed'`. `prepare_database()` calls it automatically after migrations.
- **Why:** A Soccerway scrape of one season takes 20 to 30 minutes. Holding one open PostgreSQL connection across `fetch()` let Neon (which auto-suspends compute after approximately 5 minutes idle) or NAT gateways drop the connection. When that happened, both `load()` and the `except BaseException` failure handler failed on the dead socket, leaving rows in `collection_runs` stuck as `'running'` forever. Cold starts on Neon also caused transient connection errors before compute woke up.
- **How the project did it:** see below.

## The debate

**Keep one connection with keepalives, or close it during fetch.** Keepalives help detect dead sockets and prevent some NAT drops, but Neon still suspends idle compute and drops idle sessions. Closing the connection before `fetch()` avoids holding an idle connection at all, while keepalives plus retries in `connect_db()` protect active short transactions and Neon cold starts. The project chose both.

**Clean up stale runs by hand, or at pipeline startup.** Manual SQL in `psql` requires someone to notice stuck runs. Running `fail_stale_runs(conn, max_age=timedelta(hours=12))` inside `prepare_database()` cleans up rows left behind by killed processes or timed-out CI jobs without touching an active run, because no single season scrape runs for 12 hours.

## How the project did it

1. **Short-lived connections.** `RunRecorder.load()` and `RunRecorder.fail()` accept an optional `conn` argument so they can finish a run started on an earlier closed connection (`db/loader.py`). `collect_season()` (`pipeline/source_manager.py`) opens one connection for `start()`, closes it before `fetch()`, and opens a fresh connection for `load()` or `_record_failure()`.
2. **Resilient connection helper.** `connect_db()` in `db/queries.py` applies `keepalives=1`, `keepalives_idle=30`, `keepalives_interval=10`, and `keepalives_count=5`, and retries `psycopg.OperationalError` up to three times. `source_manager.py`, `run.py`, `submission.py`, and `airflow_tasks.py` use `connect_db()`.
3. **Stale-run cleanup.** `fail_stale_runs()` updates `collection_runs` rows where `status = 'running'` and `started_at < now() - max_age`, setting `status = 'failed'`, `finished_at = now()`, and an explanatory `error` message.

## Verification

1. `tests/integration/test_loader.py` verifies `test_load_and_fail_accept_a_new_connection`, `test_collect_closes_database_during_fetch` (zero open connections during `fetch()`), `test_collect_records_failure_on_a_new_connection`, and `test_fail_stale_runs_marks_old_running_rows_failed`.
2. `tests/unit/test_db_queries.py` verifies `connect_db()` retry behavior, non-retry on non-operational errors, and keepalive parameters.
3. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, unit and PostgreSQL integration tests).

## Trade-offs

- **Two short connections per season instead of one.** Opening a second connection adds one TLS handshake per season (milliseconds), which is negligible compared to a multi-minute scrape and avoids idle-disconnect failures.
- **Twelve-hour threshold.** A crashed run stays `'running'` in `collection_runs` until 12 hours pass and the next `prepare_database()` call runs.
