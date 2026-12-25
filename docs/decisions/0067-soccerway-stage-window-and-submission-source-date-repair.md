# 67. Soccerway stage date window and submission source and date repair

*Status: accepted (December 2026). Extends [decision 29](0029-dates.md), [decision 36](0036-match-pairs.md), [decision 42](0042-submission-files.md), and [decision 47](0047-openfootball-format.md). [All decisions](README.md)*

- **What:** Added `stage_date_window()` and an optional `date_window` argument on `row_datetime()` and `to_source_match()` in `src/african_football/sources/soccerway/parser.py`, wired per-stage window inference into `SoccerwayAdapter.parse()`, added a `source_url` fallback for `# Source` and cross-source repair for severe backward-jumping dates in `src/african_football/pipeline/submission.py`, and added four missing Gambia aliases in `config/canonical_teams/gambia_gm_gfa.yaml`.
- **Why:** Live data checks found four defects:
  1. **Sierra Leone `2025/2026` (`sl_pl`):** Soccerway lists rounds newest-first. Round 34 (`18.07.`) had no year and started with `near=None`, so `row_datetime()` picked `2025-07-18`. That poisoned `near` down to Round 9 (`02.01.`) and assigned `2025` to the entire January–July 2026 half.
  2. **South Africa `2000/2001` (`za_psl`):** Round 3 (August 2000) held two postponed matches played on `17.01.` and `14.02.` (2001). Because `near` was `2000-08-12`, `abs(2000-02-14 - 2000-08-12)` (180 days) beat `abs(2001-02-14 - 2000-08-12)` (186 days), placing both matches in early 2000 before the season started.
  3. **Mauritius `2000/2001` (`mu_sl`):** 13 seasons in PostgreSQL had valid `source_matches.source_url` values but zero non-match `raw_documents` rows, so `SOURCE_PAGES` returned an empty list and omitted `# Source` from the exported Football.TXT file.
  4. **Gambia `2014` (`gm_gfa`):** RSSSF wrote `Jan` instead of `Jun` on Rounds 21–22 (`2014-01-25/26/28/29`) immediately after Round 20 (`2014-06-21/22`), while Soccerway had the exact June dates (`2014-06-25/26/28`) with identical scores. Four missing Soccerway team aliases prevented all 12 fixtures from pairing in `match_pairs`.
- **How the project did it:** see below.

## Debate

**Row-by-row `near` heuristic vs. stage-level window.** A single-row `near` rule fails whenever the top row on a newest-first page is in July of the end year or when a postponed match crosses the 183-day midpoint. Evaluating each stage in chronological order with explicit 4-digit dates and match-page kick-offs as anchors matches the proven RSSSF `_date_window()` design from [decision 29](0029-dates.md) while keeping `row_datetime()` backwards-compatible when `date_window` is omitted.

**Blanket date overwrite vs. backward-outlier guard.** Replacing every differing date from another source could disturb legitimate postponed matches or timezone differences. Restricting repairs to matches that jump more than 60 days before the highest earlier numbered round median in the same stage—and only from a strictly higher-priority source in `SOURCE_PRIORITY` whose date agrees on `same_status AND same_score`, differs by more than 60 days, and does not itself jump backward more than 60 days—repairs month typos such as `Jan` for `Jun` without touching postponed matches or higher-priority sources.

## How

1. **Soccerway stage window (`sources/soccerway/parser.py`, `adapter.py`).** Added `stage_date_window(rows, season, *, kickoffs=None)` to reverse each stage into chronological order (sorting by `round_number` ascending when all rows have a round number) and pick `(first_month, first_year)` by minimizing backward jumps greater than 200 days below the running maximum, inferred dates outside `[start_year, end_year]`, dates in the wrong half (`month >= 7` in `start_year`, `month < 7` in `end_year`), and distance from the first chronological yearless month. Kept `row_datetime(text, season, near=None, *, date_window=None)` backwards-compatible with a safe fallback for 29 February in leap-year seasons. Updated `SoccerwayAdapter.parse()` to compute one window per stage using known `MatchPage.kickoff` dates as fixed anchors.
2. **Submission `# Source` fallback (`pipeline/submission.py`).** When `SOURCE_PAGES` returns no rows, `season_text()` falls back to `sorted({m.source_url for m in matches if m.source_url})` before appending donor `extra_sources`.
3. **Cross-source anomalous date repair (`pipeline/submission.py`).** Generalized `PAIRED_DATES` and `backfill_missing_dates()` with `ANOMALOUS_BACKWARD_DAYS = 60` and `_earlier_round_medians()`. Preserved the zero-query fast path when all matches are dated and no backward outlier exists.
4. **Gambia canonical aliases (`config/canonical_teams/gambia_gm_gfa.yaml`).** Added `"Bakau"` to `bakau-united`, `"Banjul Utd"` to `banjul-united`, `"Brikama U."` to `brikama-united`, and `"Gambia Ports"` to `ports-authority-banjul`.

## Verification

1. Added unit tests in `tests/unit/test_soccerway_parser.py` covering `sl_pl 2025/2026`, `za_psl 2000/2001`, kick-off anchors, leap-day fallback, and `SoccerwayAdapter.parse()`.
2. Added unit tests in `tests/unit/test_submission.py` covering the `# Source` fallback, fast path, missing-date backfill, anomalous backward-date repair, lower-priority non-replacement, and postponed/backward-donor guards.
3. Ran `.venv/bin/pytest -q`, `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `.venv/bin/basedpyright`.

## Trade-offs

- **60-day threshold.** Small typos (for example, a 1-month shift such as `May` for `Jun`) are not repaired automatically; only severe backward jumps are changed.
- **Unnumbered rounds.** `_earlier_round_medians()` skips rounds without `round_number`, so backward typos inside unnumbered cup stages are left unchanged.
