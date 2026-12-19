# The Pipeline Database

The pipeline database is a PostgreSQL 18 container with the name `pipeline-db`. The root `docker-compose.yaml` defines it. It is not the Airflow metadata database.

| Item | Value |
|---|---|
| Address from your computer | `localhost:5433` (only `127.0.0.1`, not the network) |
| Address from a container in the same Compose project | `pipeline-db:5432` |
| Database, user, password | `football`, `pipeline`, `pipeline` (local development values, not secrets) |
| Data | The Docker volume `african-football-pipeline-db` |

`DATABASE_URL` in `.env` gives the connection to the Python code. Commands that need the database use `uv run --env-file .env ...`.

```bash
# Open a SQL prompt
psql postgresql://pipeline:pipeline@localhost:5433/football

# Stop the container. The data stays in the volume.
docker compose down
```

Do not use `docker compose down -v`. The `-v` option deletes the volume and all the data.

**Migrations.** The schema is in SQL files in `src/african_football/db/migrations/`. The runner applies the new files in the sequence of their versions, and records each file in the table `schema_migrations`. To change the schema:

1. Add a new file with the next version, for example `002_add_teams.sql`. Do not put `BEGIN` or `COMMIT` in the file. The runner applies each file in one transaction.
2. Run `uv run --env-file .env python -m african_football.db.migrate`.

Do not change a file after the runner applied it. The runner records the sha256 of each file. If an applied file changes, the runner stops with an error.

**Airflow.** `airflow/docker-compose.yaml` includes the root `docker-compose.yaml`. Thus, `docker compose up` in `airflow/` also starts `pipeline-db`, and the Airflow tasks get `DATABASE_URL`. The two Compose projects use the same volume. Run only one `pipeline-db` at a time: do `docker compose down` in the root folder before you start Airflow.

**Collection runs.** `collect_season()` (`src/african_football/pipeline/source_manager.py`) writes each scrape to the database ([decision 18](decisions/0018-loader-records-each-run.md)). For the full table diagram (ERD), refer to [db/README.md](../src/african_football/db/README.md#database-schema-erd):

- `collection_runs`: one row for each run, with the status `running`, `succeeded` or `failed`.
- `raw_documents`: one row for each stored page (the HTML stays in `data/sources/`).
- `source_matches`: one row for each match. A new run updates the row.
- `source_tables`: the final table of each season and source ([decision 23](decisions/0023-final-tables-and-the-table-check.md)). A run with table rows replaces the table; a run without table rows does not change it.
- `season_coverage`: one row for each season: the expected matches (n × (n − 1) for n teams), the found matches, and a status.

The OpenFootball Football.TXT submission files read the matches of the latest succeeded run, in the sequence of the results page ([decision 19](decisions/0019-exports-read-from-the-database.md)). Thus the pipeline needs the database. Run the CLI with the settings file:

```bash
uv run --env-file .env af-run --league gh_pl
```

Useful queries:

```sql
-- The last 10 runs, with their duration and errors
SELECT r.run_id, s.league_code, s.label, r.source, r.status,
       r.started_at, r.finished_at - r.started_at AS duration,
       r.pages_fetched, r.matches_parsed, r.error
FROM collection_runs r JOIN seasons s USING (season_id)
ORDER BY r.run_id DESC LIMIT 10;

-- Runs that stopped without a status (a crash or a killed process)
SELECT run_id, started_at FROM collection_runs
WHERE status = 'running' AND started_at < now() - interval '2 hours';

-- Matches that the last successful run of the season did not find
SELECT m.source_match_id, m.home_team_raw, m.away_team_raw, m.last_run_id
FROM source_matches m
JOIN seasons s USING (season_id)
WHERE s.league_code = 'gh_pl' AND s.label = '2023/2024'
  AND m.last_run_id <> (
      SELECT max(run_id) FROM collection_runs r
      WHERE r.season_id = m.season_id AND r.source = m.source AND r.status = 'succeeded');

-- Matches whose data changed after the first scrape
SELECT source_match_id, home_team_raw, away_team_raw, ht_home, ht_away, updated_at
FROM source_matches
WHERE updated_at > first_seen_at
ORDER BY updated_at DESC;
```

For the SQL techniques of the loader (the upsert, `xmax = 0`, `IS DISTINCT FROM`), refer to the [db module README](../src/african_football/db/README.md).

```sql
-- The coverage of each season
SELECT s.league_code, s.label, c.expected_matches, c.found_matches, c.status, c.updated_at
FROM season_coverage c JOIN seasons s USING (season_id)
ORDER BY s.league_code, s.label;
```

```sql
-- The final table of a season from RSSSF
SELECT t.stage, t.position, t.team_raw, t.played, t.won, t.drawn, t.lost,
       t.goals_for, t.goals_against, t.points, t.note
FROM source_tables t JOIN seasons s USING (season_id)
WHERE s.league_code = 'gh_pl' AND s.label = '2023/2024' AND t.source = 'rsssf'
ORDER BY t.source_table_pk;
```

## The Neon database

**What.** The weekly run on GitHub Actions does not use the local container. It uses a free [Neon](https://neon.com) PostgreSQL database. The repository secret `DATABASE_URL` gives its connection string to the workflow. The Neon database has the same schema and the same migrations as the local database. The weekly run applies the new migrations before the leagues.

**Why.** The goal of the project is a pipeline that runs by itself. The local container runs only when the local computer is on. The Neon free plan needs no card and does not stop. For the options and the free limits, refer to [decision 46](decisions/0046-github-actions-weekly-run.md).

**How.**

- **The setup** (one time): make the Neon project, copy the local database to Neon, and set the secret. The steps are in [decision 46](decisions/0046-github-actions-weekly-run.md#how-the-project-did-it).
- **Use one database for each place.** The local database is for the local runs, Airflow and the tests. Neon is for GitHub Actions. Do not run the tests against Neon: each database test makes and deletes a database.
- **Keep the connection string out of files.** Do not write it into `.env` as `DATABASE_URL`, and do not commit it. Before you run the tests, make sure that `DATABASE_URL` in `.env` is `localhost:5433`.
- **See the Neon data from your computer.** Use the `psql` of the database container, and type the connection string only in the command:

  ```bash
  docker exec -it -e NEON_URL='<the Neon connection string>' \
    african-football-leagues-pipeline-pipeline-db-1 sh -c 'psql "$NEON_URL"'
  ```

  Any PostgreSQL client can also connect with the connection string. The queries in this document work on both databases. You can also use the SQL Editor of the Neon console.
- **Copy the Neon data to the local database** (for example, to see the result of a weekly run in the local database). This replaces the local data:

  ```bash
  docker exec -e NEON_URL='<the Neon connection string>' \
    african-football-leagues-pipeline-pipeline-db-1 sh -c \
    'pg_dump --no-owner --no-privileges --clean --if-exists "$NEON_URL" | psql -q -U pipeline football'
  ```
