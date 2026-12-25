# 69. Anchor RSSSF dates to round starts and guard Soccerway explicit-year typos

*Status: accepted (December 2026). Extends [decision 29](0029-dates.md), [decision 67](0067-soccerway-stage-window-and-submission-source-date-repair.md), and [decision 68](0068-rsssf-explicit-year-and-long-season-dates.md). [All decisions](README.md)*

- **What:**
  1. Added round-anchor tracking (`start_round()`, `end_round()`, `in_round`, `round_anchor`, and `last_skipped_as_late`) to `_DateResolver` in `src/african_football/sources/rsssf/parser.py`, wired into both `parse_lines()` and `_date_window()`.
  2. Added `fix_stage_explicit_year_typos()` in `src/african_football/sources/soccerway/parser.py` and called it at the end of `SoccerwayAdapter.parse()` in `src/african_football/sources/soccerway/adapter.py`.
- **Why:** Three real South Africa season pages produced wrong years after decisions 67 and 68:
  1. **RSSSF South Africa 2016/17 (`zaf2017.html`, `za_psl` `2016/2017`):** Round 4 opens on `[Sep 23]` to `[Sep 25]` (`2016`) and ends with two postponed matches: `[Feb 14]` (`+142` days) and `[May 4]` (`+79` days). Each step was at most `200` days, so the single-spike guard did not stop them. `last_date` moved to `2017-05-04` and `seen_next_year` became `True`. Round 5 (`[Sep 27]`) stepped back `219` days (`> 183`) and wrapped Rounds 5–13 into `2017`, and `_date_window()` selected `(5, 2016)` (`2016-05-04` to `2017-12-14`, `589` days).
  2. **RSSSF South Africa 2000/01 (`zaf01.html`, `za_psl` `2000/2001`):** Round 5 opens on `[Aug 25]` (`2000`) and appends `[Nov 22]` (`+89` days) and `[May 16]` (`+175` days). The same two-step ladder moved `last_date` to `2001-05-16`, wrapping Rounds 6–12 into `2001` (`2000-08-08` to `2001-12-20`, `499` days).
  3. **Soccerway South Africa 2000/01 (`za_psl` `2000/2001`):** The HTML prints explicit 4-digit dates `17.01.2000` (`Mamelodi Sundowns` v `Kaizer Chiefs`, `1-2`) and `14.02.2000` (`Hellenic FC` v `Cape Town Spurs`, `3-0`) inside Round 3 while the other 304 matches run from `08.08.2000` to `09.06.2001`. Because both rows carry explicit years, `stage_date_window()` returned `None` and `row_datetime()` kept the year `2000`.
- **How the project did it:** see below.

## The debate

**RSSSF round-anchor scope: all lines vs. named rounds opened in `first_year`.** An initial prototype froze `round_anchor` on every stage and every year, which caused two regressions in the 288-file cache sweep:
- In Egypt 2019/20 (`egy2020.html.gz`), Round 18 started on `[Mar 9]` (`2020`, the second year) and resumed after the COVID-19 pause on `[Aug 9]`, `[Sep 14]`, and `[Oct 12]`. Blocking `[Aug 9]` left `last_date` at `2020-03-11`, so `[Oct 12]` stayed in `2019` and rewound `last_date`.
- In DR Congo 2021/22 (`zaire2022.html.gz`), the stage has no `Round N` headers at all. Setting `round_anchor` on the first autumn date froze `last_date` before the new year, so the final `[Jul 2]` match failed to wrap into `2022`.

Restricting `is_late_in_round` to `in_round and round_anchor is not None and round_anchor.year == first_year and (parsed - round_anchor).days > 60` — enabling `in_round` only at `_ROUND` / `_PLAYOFF_STAGE` lines and clearing it at `_STAGE_TAG` lines — fixes both South Africa ladders with zero regressions across all 288 cached pages.

**Window anchor in `_date_window()`.** Skipping all unchanged `last_date` updates for the jump-check `anchor` let wrong candidates hide real backward jumps (for example `(12, 2005)` in Togo 2006/07 and `(1, 2019)` in Egypt 2019/20). Skipping only `resolver.last_skipped_as_late` (plus explicit forward spikes over `200` days) prevented the Round 5 ladder in `zaf01.html` from penalizing `(8, 2000)` without hiding jumps in wrong candidates.

**Soccerway explicit-year guard:** Because Soccerway prints explicit 4-digit years for the two `za_psl 2000/2001` Round 3 typos, only a post-parse stage check can repair them. Guarding on a multi-year season (`start_year < end_year`), a `season_start` median in `start_year` with month `>= 7` from the earliest numbered round with at least 2 dated matches, a `match_date` more than `120` days before `season_start`, and a shifted date inside `[season_start, season_end + 60 days]` leaves single-year seasons and legitimate early July fixtures untouched.

## How the project did it

1. Extended `_DateResolver` in `src/african_football/sources/rsssf/parser.py` with:
   - `start_round()` (`in_round = True`, `round_anchor = None`) and `end_round()` (`in_round = False`, `round_anchor = None`);
   - `is_late_in_round` checking `in_round`, `round_anchor.year == first_year`, and `(parsed - round_anchor).days > 60`;
   - `last_skipped_as_late` so `_date_window()` does not move its jump-check `anchor` on a blocked late-in-round date.
2. Updated `parse_lines()` to call `resolver.end_round()` on `_STAGE_TAG` lines and `resolver.start_round()` on `_ROUND` and `_PLAYOFF_STAGE` lines before resolving the optional date on those lines.
3. Updated `_date_window()` to scan `text.splitlines()`, emit `"stage"` and `"round"` markers in page order, skip dates on `_STAGE_TAG` lines, replay those markers through `_DateResolver`, and skip `anchor` updates when `resolver.last_skipped_as_late` is `True`.
4. Added `fix_stage_explicit_year_typos(matches, season)` in `src/african_football/sources/soccerway/parser.py` and called it in `SoccerwayAdapter.parse()`. It shifts a `start_year` date forward one year only when it sits more than `120` days before `season_start` and the shifted date lands within `[season_start, season_end + 60 days]`, handling leap-day `ValueError` safely.
5. Added offline unit tests in `tests/unit/test_rsssf_parser.py` and `tests/unit/test_soccerway_parser.py`.

## Verification

1. Real RSSSF pages:
   - `zaf2017.html` (`za_psl`, `2016/2017`): `247` matches, `2016-08-23` to `2017-06-17` (`298` days, down from `589` days), Rounds 5–13 Sep–Dec all in `2016`, `year_jumps = 2`.
   - `zaf01.html` (`za_psl`, `2000/2001`): `309` matches, `2000-08-08` to `2001-05-30` (`295` days, down from `499` days, no `2001-12-20`), Round 13 `Sundowns 1-2 Chiefs` = `2001-01-17`, `Hellenic 3-0 Ajax` = `2001-02-14`, `year_jumps = 1`.
   - `maur2020.html.gz` (`mr_l1`, `2019/2020`): `182` matches, `2019-08-30` to `2020-10-28`, `year_jumps = 0`.
   - `leso2021.html` (`ls_pl`, `2021/2022`): `241` matches, `2020-12-12` to `2022-05-08`, `year_jumps = 3`.
   - `togo07.html` (`tg_cn`, `2006/2007`): `242` matches, `2006-09-23` to `2007-09-30`, `year_jumps = 0`.
   - `zaf2020.html.gz` (`za_psl`, `2019/2020`): `246` matches, `2019-08-03` to `2020-09-21`, `year_jumps = 0`.
2. Full cache sweep across all `288` `.html.gz` files in `data/sources/rsssf/` comparing `HEAD` (`23bb66d`) against the working copy via `parse_page()`: `0` files changed (`288/288` identical).
3. Passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

## Trade-offs

- **Sticky round headers:** A round header that remains active across multiple months of `first_year` without new `Round N` headers could stop advancing `last_date` after `60` days. None of the `288` cached RSSSF pages triggered this case.
- **Soccerway `season_end` bound:** `season_end` uses the maximum `end_year` date in the stage. An isolated wrong future date in `end_year` would widen `season_end + 60 days`, though archived Soccerway errors observed so far only shift postponed fixtures backward into `start_year`.
