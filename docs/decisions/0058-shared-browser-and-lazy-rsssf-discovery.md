# 58. Shared Playwright browser per league and lazy RSSSF title discovery

*Status: accepted (December 2026). Extends [decision 39](0039-source-manager.md), [decision 41](0041-pipeline-resume.md), and [decision 54](0054-rsssf-labels-from-the-page-title.md). [All decisions](README.md)*

- **What:**
  - **Share one Playwright Chromium browser per league.** `run_league()` opens a single Chromium browser when a league uses Soccerway and passes it into both `SeasonDiscoverer` and each `SoccerwayAdapter` season fetch, falling back cleanly if the shared browser disconnects. `SoccerwayAdapter._match_pages` is cleared between seasons so parsed HTML does not accumulate in memory.
  - **Skip eager RSSSF title fetches for unrequested or already-done past seasons.** `RsssfAdapter.discover_seasons()` accepts optional `only_labels` (from `--season`) and `done_labels` (from `done_seasons()` in PostgreSQL). It skips reading the RSSSF page title for past seasons (`end_year < today.year`) that are not requested or already done, and `run_league()` guards `remove_old_labels()` when `labels` is a partial filter.
- **Why:**
  - Previously, each league launched a fresh Chromium process for discovery and another fresh Chromium process for every single Soccerway season scraped, wasting memory and startup time across 49 leagues. `SoccerwayAdapter._match_pages` also grew unbounded when an adapter was reused.
  - [Decision 54](0054-rsssf-labels-from-the-page-title.md) made RSSSF discovery fetch every single-year season page to check its title. On a cold raw-store cache (such as a new runner or evicted GitHub Actions cache), even a targeted `--season 2023/2024` run or a resume run where historical seasons were already verified in PostgreSQL fetched dozens of old RSSSF pages at 3 seconds each.
- **How the project did it:** see below.

## The debate

**Share one browser across all 49 leagues, or one browser per league.** Sharing one browser for an entire multi-hour run increases the risk of Chromium memory leaks or stale browser state across unrelated leagues. Sharing one browser per league eliminates 20+ restarts within a league while still giving each league a clean Chromium process.

**Skip RSSSF title checks for all done seasons, or only past done seasons.** Current-year seasons (`end_year >= today.year`) can still be active or change title/label between runs. Restricting `done_labels` skipping to past seasons (`end_year < today.year`) keeps current seasons fresh while avoiding redundant HTTP fetches for completed history.

**Run `remove_old_labels()` during `--season` runs, or only on full discovery.** `old_labels()` compares discovered labels to find single-year labels replaced by split-year labels. With `--season`, discovery only inspects requested labels, so running `remove_old_labels()` could misread the partial list. Guarding `remove_old_labels()` when `labels is not None` keeps partial runs safe.

## How the project did it

1. **Browser lifecycle.** `SeasonDiscoverer` (`scraping/season_discoverer.py`) and `SoccerwayAdapter` (`sources/soccerway/adapter.py`) accept an optional `browser: Browser | None = None`. When supplied and `browser.is_connected()` is true, they reuse it and do not close it on `__aexit__`. `SoccerwayAdapter.fetch()` clears `self._match_pages` at the start of each season. `run_league()` opens one shared browser per Soccerway league via `AsyncExitStack`.
2. **Lazy RSSSF discovery.** `RsssfAdapter.discover_seasons()` checks `only_labels` and `done_labels` before calling `_title_record()`. A past single-year season whose label `Y` (or split label `Y-1/Y`) is already in `done_labels`, or does not match `only_labels`, skips the HTTP title request.

## Verification

1. `tests/unit/test_browser_sharing.py` verifies browser reuse across discovery and multiple season scrapes, fallback when a shared browser disconnects, and `_match_pages` clearing between seasons.
2. `tests/unit/test_rsssf_adapter.py` and `tests/unit/test_pipeline_run.py` verify `only_labels` and `done_labels` skip HTTP title fetches for past seasons, keep current-year seasons checked, and guard `remove_old_labels()` on `--season` runs.
3. All CI checks pass (`ruff`, `basedpyright`, unit and PostgreSQL integration tests).

## Trade-offs

- **A single-year season already done in PostgreSQL keeps its existing label until `--no-resume`.** Because `done_labels` skips title checks for past seasons already marked done, forcing a fresh title check on old done seasons requires `--no-resume`.
- **Browser reuse is scoped to one league.** Leagues without Soccerway (`slug == ""`) never launch Playwright at all.
