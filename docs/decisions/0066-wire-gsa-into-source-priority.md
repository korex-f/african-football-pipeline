# 66. Wire Global Sports Archive into SOURCE_PRIORITY with opt-in discovery

*Status: accepted (December 2026). Extends [decision 2](0002-multiple-sources-with-fallback.md), [decision 39](0039-source-manager.md), [decision 40](0040-pipeline-run.md), [decision 42](0042-submission-files.md), and [decision 64](0064-global-sports-archive-source-adapter.md). [All decisions](README.md)*

- **What:** Added `"gsa"` between `"soccerway"` and `"rsssf"` in `SOURCES` and `SOURCE_PRIORITY` in `src/african_football/pipeline/source_manager.py`, constructed `GsaAdapter` in `collect_season()`, and wired `GsaAdapter.discover_seasons()` into `discover_all()` in `src/african_football/pipeline/run.py` only when `league.gsa_url` is set. Left `config/leagues.yaml` unchanged.
- **Why:** [Decision 64](0064-global-sports-archive-source-adapter.md) added the tested `GsaAdapter` package, but the pipeline did not yet know about `"gsa"`. Leagues with a verified `gsa_url` need Global Sports Archive to act as an independent third source for fallback, cross-source pairing, verification, and missing-date backfill. Leagues without `gsa_url` must not incur extra HTTP requests or discovery errors.
- **How the project did it:** see below.

## The debate

**`("soccerway", "gsa", "rsssf")` vs. `("soccerway", "rsssf", "gsa")`.** Soccerway remains first because it provides live modern fixtures, kickoff times, and halftime scores. Placing Global Sports Archive before RSSSF prefers structured modern gameweek data over prose archives for non-Soccerway leagues and early-round gaps, while RSSSF remains the fallback and primary source for pre-2010 history and final tables.

**Always instantiate GSA discovery vs. gate on `league.gsa_url`.** Checking `if league.gsa_url:` in `discover_all()` avoids instantiating `GsaAdapter`, making network requests, or logging errors for leagues without a mapped GSA URL.

## How the project did it

1. **Source Manager (`pipeline/source_manager.py`).** Set `SOURCES = ("soccerway", "gsa", "rsssf")` and `SOURCE_PRIORITY = ("soccerway", "gsa", "rsssf")`. Added an explicit `elif source == "gsa":` branch constructing `GsaAdapter(logger)` and an explicit `elif source == "soccerway":` branch with a `ValueError` fallback in `collect_season()`.
2. **Pipeline discovery (`pipeline/run.py`).** Called `GsaAdapter(logger).discover_seasons(league)` inside `discover_all()` only when `league.gsa_url` is truthy, recording any exception in `errors["gsa"]` so the other sources continue.
3. **Downstream modules.** Excluded `gameweeks/%%` AJAX widget fragments from `SOURCE_PAGES` in `pipeline/submission.py` so OpenFootball `# Source` lines list only the top-level competition page URL. Confirmed that `plan_seasons()`, `run_season()`, `submission.choose_sources()`, `submission.backfill_missing_dates()`, `season_links.link_seasons()`, `match_pairs.pair_rows()`, and `verification.verify_league()` already operate dynamically across all sources in `SOURCE_PRIORITY` and the database.
4. **Tests.** Added unit tests in `tests/unit/test_source_manager.py`, `tests/unit/test_pipeline_run.py`, `tests/unit/test_submission.py`, and `tests/unit/test_scraper_source.py` covering source priority order, opt-in discovery and error isolation, `soccerway -> gsa -> rsssf` fallback, adapter construction, and `gsa` preference over `rsssf` in submission selection.

## Verification

1. Ran `.venv/bin/pytest tests/unit/ -q` (all unit tests pass).
2. Ran `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `basedpyright` (zero errors).
3. Checked `git diff` to confirm `config/leagues.yaml` is unchanged.

## Trade-offs

- **No active GSA leagues yet.** Because `config/leagues.yaml` is unchanged in this change, no league scrapes Global Sports Archive until verified `gsa_url` entries and canonical team aliases are added in a separate configuration change.
- **Extra source slot in `SeasonOutcome.attempts`.** Seasons without a GSA page record an `AttemptStatus.NO_SEASON` entry for `"gsa"` in `outcome.attempts`; `format_report()` already hides `NO_SEASON` entries from the summary line.
