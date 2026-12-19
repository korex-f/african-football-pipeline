# 61. Retire the legacy JSON/TXT pipeline, main.py, and federation scrapers (v2.0.0)

*Status: accepted (December 2026). Supersedes the legacy export and `main.py` paths of [decision 19](0019-exports-read-from-the-database.md), [decision 30](0030-rsssf-in-the-pipeline.md), [decision 40](0040-pipeline-run.md), [decision 42](0042-submission-files.md), [decision 43](0043-airflow-dag.md), and [decision 47](0047-openfootball-format.md). [All decisions](README.md)*

- **What:**
  - **Move season collection into `source_manager.py`.** Replaced `FootballScraper` with `collect_season()` directly in `src/african_football/pipeline/source_manager.py`, writing fetched pages, parsed matches, and final tables straight to PostgreSQL via `RunRecorder`.
  - **Delete the retired legacy pipeline and interactive CLI.** Removed `main.py`, `src/african_football/scraping/scraper.py`, `src/african_football/exports/legacy.py`, `src/african_football/utils/file_saver.py`, `normalise_team_names()`, `export_season()`, `ProjectPaths.json_dir`, and their legacy-only tests.
  - **Retire federation scrapers from Roadmap Step 7.** Kept Soccerway and RSSSF as the two supported sources across all 49 African leagues and closed Roadmap Step 7 without building bespoke per-country federation scrapers.
  - **Bump the pipeline version to `2.0.0` and document the schema with an ERD.** Updated `pyproject.toml`, `src/african_football/__init__.py`, and `uv.lock` to `2.0.0`, and added a Mermaid Entity-Relationship Diagram (ERD) of all 12 PostgreSQL tables in `README.md` and `src/african_football/db/README.md`.
- **Why:**
  - After Step 6 (`af-run`, `af-submission`, PostgreSQL as single source of truth, and OpenFootball Football.TXT submission files), keeping `main.py`, `FootballScraper`, `exports/legacy.py`, and `utils/file_saver.py` maintained two parallel export pipelines, two retry loops, and over 3,000 lines of redundant code and tests.
  - Adding custom scrapers for dozens of African football federation websites carries high maintenance cost for minimal gain now that 49 leagues are already covered by Soccerway and RSSSF.
  - Removing the legacy CLI and JSON export path is a breaking interface change that justifies a clean `2.0.0` major release.
- **How the project did it:** see below.

## The debate

**Keep `main.py` as a thin wrapper around `pipeline/run.py`, or retire it completely.** `af-run --league CODE --season LABEL` already supports single-league and single-season runs without menus, and `af-submission` exports Football.TXT files directly from PostgreSQL. Keeping an interactive menu script and legacy JSON/TXT snapshot layer only duplicated maintenance with no active consumers.

**Keep Roadmap Step 7 federation scrapers open, or retire them.** Federation sites change layout frequently and rarely publish consistent historical archives. Closing Step 7 focuses maintenance on the two proven sources (Soccerway and RSSSF) and the 49 configured leagues.

## How the project did it

1. **Direct collection.** Moved `DEFAULT_RAW_ROOT`, `SOURCES`, `PIPELINE_VERSION`, `_record_failure()`, `_log_load_summary()`, and `collect_season()` into `pipeline/source_manager.py`. Updated `scrape_season()` to call `collect_season()` directly and removed `Attempt.data` and `LeagueReport.files`.
2. **Clean removal.** Moved `build_season_str()` into `pipeline/submission.py`, deleted `main.py`, `scraping/scraper.py`, `exports/legacy.py`, `utils/file_saver.py`, and 5 legacy-only test files, and migrated the remaining unit and PostgreSQL integration tests to `collect_season()`.
3. **Version `2.0.0` and ERD.** Bumped version to `2.0.0`, refreshed `README.md`, `src/african_football/db/README.md`, `docs/database.md`, `docs/development.md`, `docs/design.md`, and `CHANGELOG.md`, and added a Mermaid `erDiagram` showing all 12 tables and their foreign keys.

## Verification

1. `uv lock --check --offline`, `ruff format --check .`, `ruff check --no-fix .`, `basedpyright` (`0 errors, 0 warnings, 0 notes`), and `sqlfluff lint` all pass.
2. Full unit suite (`762 passed, 1 skipped`) and full PostgreSQL 18 integration suite (`157 passed`) pass on PR #111.
3. Confirmed `african_football.__version__ == "2.0.0"`, `PIPELINE_VERSION == "2.0.0"`, and `USER_AGENT` contains `african-football-pipeline/2.0.0`.

## Trade-offs

- **No local JSON snapshots (`data/raw/`) or interactive menu CLI (`main.py`).** All runs now write to PostgreSQL via `af-run` and export OpenFootball Football.TXT via `af-submission`. Anyone needing JSON can query PostgreSQL directly or run `scripts/football_txt_to_json.rb` on submission files.
- **No third source beyond Soccerway and RSSSF.** Leagues absent from both sources remain out of scope unless a stable multi-league source is added later.
