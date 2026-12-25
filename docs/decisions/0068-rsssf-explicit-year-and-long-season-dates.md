# 68. Anchor RSSSF date windows with explicit years and shared forward-wrap resolution

*Status: accepted (December 2026). Extends [decision 29](0029-dates.md). [All decisions](README.md)*

- **What:** Added `_DateResolver` in `src/african_football/sources/rsssf/parser.py` so `_date_window()` and `parse_lines()` share the same progressive date-resolution logic. Included explicit-year dates in `_date_window()` jump checks (ignoring one explicit forward jump over 200 days when advancing the anchor), lowered the backward-wrap limit from `200` to `183` days (half of a leap year), and kept single forward spikes over 200 days from setting `seen_next_year`.
- **Why:** Three real RSSSF season pages produced wrong years:
  1. **Lesotho 2020-22 (`leso2021.html`, `ls_pl` `2021/2022`):** Rounds 1–4 have explicit `[Dec 12, 2020]` to `[Dec 23, 2020]`, Rounds 5–18 have yearless `[May 15]` to `[Dec 22]` (all in 2021), and Rounds 19–30 have explicit `[Jan 29, 2022]` to `[May 8, 2022]`. Because `_date_window()` skipped explicit-year dates, `wrong_half` put May–July 2021 into 2022 and caused 5 wrong year jumps.
  2. **Togo 2006/07 (`togo07.html`, `tg_cn` `2006/2007`):** A 372-day season from September 2006 to September 2007. Because `_date_window()` did not simulate the forward-wrap rule of `parse_lines()`, `(9, 2006)` received fake backward jumps on Rounds 23–30 (`[Sep 2]` to `[Sep 30]`) and lost to `(12, 2005)`, which placed all 30 rounds in 2006.
  3. **Mauritania 2019/20 (`maur2020.html.gz`, `mr_l1` `2019/2020`):** After the COVID-19 pause, Round 19 (`2020-03-11`) resumed at Round 20 (`[Sep 4]`). The gap behind `2019-09-04` was 189 days, which missed the `back > 200` limit by 11 days and left Rounds 20–26 in 2019.
- **How the project did it:** see below.

## The debate

**Backward-wrap limit: `180` vs. `183` days.** A sweep of all 288 cached `.html.gz` RSSSF pages showed that `back > 180` falsely wrapped two real seasons where a postponed fixture or group transition stepped back exactly 182 days: Egypt 2018/19 (`egy2019.html.gz`, Round 10 `[Apr 18]` to Round 11 `[Oct 18]`) and DR Congo 2025/26 (`zaire2026.html.gz`, Group 1 `[Apr 22]` to Group 2 `[Oct 22]`). Shifting a date forward by one year only moves it strictly closer to `last_date` when `back > 182.5` (365-day year) or `back > 183` (leap year). Setting the limit to `183` wraps Mauritania 2019/20 (`189` days) and South Africa 2019/20 (`197` days) while keeping both 182-day cases in the first year.

**Jump check in `_date_window()`: `running_max` vs. consecutive anchor.** Using `running_max` across explicit and forward-wrapped dates caused single explicit postponed fixtures such as Sudan 2019/20 (`soed2020.html.gz`, `[Oct 18, 2020]` in Round 9) to penalize all 69 subsequent 2019/20 dates, pushing the window to `(8, 2020)`. Comparing each resolved date against the previous anchor date — and not advancing the anchor on one explicit forward jump over 200 days — prevents that poisoning while keeping Somalia 2025/26, Eritrea 2009, Burkina Faso 2001, Namibia 1992, Chad 2008, Lesotho 2020-22, and Togo 2006/07 exact.

**Scoring tuple:** The project kept the four-part score `(jumps, outside, wrong_half, distance)` with `month >= 7` for `wrong_half`. Changing `month >= 7` to `8` shifted Ghana 2005 (`gha05.html.gz`) from 2005 to 2006, and placing a wrap count before `wrong_half` caused Togo 2006/07 to choose `(10, 2006)`.

## How the project did it

1. Added `_DateResolver` in `src/african_football/sources/rsssf/parser.py` to hold `first_month`, `first_year`, `last_date`, `season_start`, `seen_first_year`, and `seen_next_year`.
2. Updated `_DateResolver.resolve()` to:
   - keep explicit-year dates fixed without changing resolver state;
   - wrap yearless dates in `first_year` forward by one year when both years have been seen and `back > 183` or `(back > 120 and parsed < season_start)`;
   - ignore single forward spikes over 200 days when updating `seen_first_year`, `seen_next_year`, and `last_date`.
3. Updated `parse_lines()` to use `_DateResolver` via `to_date()`.
4. Updated `_date_window()` to parse `(month, min(day, 28), explicit_year)` tokens, keep `page_first` from the first yearless date, evaluate each `(first_year, first_month)` window through `_DateResolver`, and count jumps of more than 250 days behind the anchor date without advancing the anchor on explicit forward jumps over 200 days.
5. Added six offline unit tests in `tests/unit/test_rsssf_parser.py` covering Lesotho 2020-22, Togo 2006/07, Mauritania 2019/20, the 182-day boundary, explicit forward spikes, and early forward spikes.

## Verification

1. Real failing RSSSF pages:
   - `maur2020.html.gz` (`mr_l1`, `2019/2020`): `2019-08-30` to `2020-10-28`, Round 20 starts `2020-09-04`, Round 2 stays `2019-09-11`, `year_jumps = 0`.
   - `leso2021.html` (`ls_pl`, `2021/2022`): `2020-12-12` to `2022-05-08`, Round 5 starts `2021-05-15`, Round 18 December dates stay in `2021-12-*`, Round 19 starts `2022-01-29`. Reports `year_jumps = 3` from the three real explicit postponed 2022 fixtures in Rounds 8 (`2022-01-15`), 9 (`2022-01-23`), and 16 (`2022-04-09`).
   - `togo07.html` (`tg_cn`, `2006/2007`): `2006-09-23` to `2007-09-30`, Round 1 replay is `2007-02-18`, Round 2 stays `2006-10-01`, Round 11 is `2007-02-25`, Round 30 is `2007-09-30`, `year_jumps = 0`.
2. Full cache sweep across all 288 `.html.gz` files in `data/sources/rsssf/` comparing `HEAD` with this change via `parse_page()`: 285 files are identical and 3 files changed (`mr_l1/2020/maur2020.html.gz` fixed 49 matches to `2019-08-30..2020-10-28` with `problems = []`; `za_psl/2019-2020/zaf2020.html.gz` fixed 55 post-COVID matches to `2019-08-03..2020-09-21` with `year_jumps` `1 -> 0`; `eg_pl/2003-2004/egy04.html.gz` changed 1 Round 6 fixture `[Jul 9]` from `2004-07-09` to `2003-07-09` with `year_jumps` `1 -> 0`).
3. Passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

## Trade-offs

- **Egypt 2003/04 (`egy04.html.gz`), 1 fixture:** With forward wrap simulated inside `_date_window()`, candidate `(7, 2003)` wraps the final two July dates (`[Jul 12]`, `[Jul 16]`) into 2004, leaving both `(7, 2003)` and `(8, 2003)` with 0 jumps. Because `wrong_half` counts July in `start_year`, `(7, 2003)` wins (`2` vs. `3`) and places Round 6's postponed `[Jul 9]` fixture at `2003-07-09` instead of `2004-07-09`.
- **Lesotho 2020-22 `year_jumps = 3`:** Those three jumps are real backward steps in page order caused by explicit 2022 postponed dates in Rounds 8, 9, and 16. The parser keeps the warning because consecutive dates genuinely move back more than 200 days.
