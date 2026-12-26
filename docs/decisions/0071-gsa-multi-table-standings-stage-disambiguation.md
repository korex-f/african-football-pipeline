# 71. Disambiguate multi-table Global Sports Archive standings stages

*Status: accepted (December 2026). Extends [decision 64](0064-global-sports-archive-source-adapter.md) and [decision 70](0070-za-playoff-overrides-and-gsa-wave-1-rollout.md). [All decisions](README.md)*

- **What:** Updated `_table_stage()` and `parse_standings()` in `src/african_football/sources/gsa/parser.py` to read per-table `.gsa-match-standing__title` headings inside `.gsa-match-standing` containers before falling back to widget headings or `default_stage`, and to append numeric suffixes (`" (2)"`, `" (3)"`, ...) when multiple non-empty tables on one page still resolve to the same stage name.
- **Why:** During the first live Wave 1 Global Sports Archive CI run (`51839190108`), 18 GSA season runs (`eg_pl`: 9, `za_psl`: 6, `re_r1`: 3) failed inside `RunRecorder.load()` with `UniqueViolation` on `source_tables_season_id_source_stage_row_number_key`. Multi-zone and multi-stage GSA competition pages (such as Congo `cg_l1` `Zone A` / `Zone B`) render several `.gsa-comp-table` blocks under one outer `.gsa-widget-match-team-standing` container. Because `_table_stage()` inspected only the outer widget title, every table received the same `stage` (`"Regular Season"`) and `row_number = 1..N`.
- **How the project did it:** see below.

## The debate

**Drop secondary standings tables vs. read per-table titles and disambiguate.** Dropping tables after the first would lose valid group or zone tables (such as `Zone B` in Congo Ligue 1 or split-group seasons in Egypt). Reading `.gsa-match-standing__title` first preserves real zone/group names, and adding a deterministic `seen_stages` suffix guard (`_unique_stage()`) guarantees that even two unnamed tables on one page can never violate `UNIQUE (season_id, source, stage, row_number)`—matching the existing Soccerway standings parser guard.

## How the project did it

1. Updated `_table_stage()` in `src/african_football/sources/gsa/parser.py` to look up `table.find_parent(class_="gsa-match-standing")` and read `.gsa-match-standing__title` (ignoring generic titles such as `"Standings"`) before checking `.gsa-widget-match-team-standing__swiper-title` and `default_stage`.
2. Added `_unique_stage()` and a `seen_stages` counter in `parse_standings()` so each non-empty `.gsa-comp-table` receives a unique stage label on the page.
3. Added unit tests in `tests/unit/test_gsa_parser.py` covering multi-zone `.gsa-match-standing__title` extraction (`Zone A` / `Zone B`) and duplicate unnamed table disambiguation (`Regular Season` / `Regular Season (2)`).

## Verification

1. Tested `parse_standings()` against the live downloaded Congo `cg_l1` GSA page: 18 rows parsed cleanly into `Zone A` (12 rows) and `Zone B` (6 rows) with 0 duplicate `(stage, row_number)` keys.
2. Ran `.venv/bin/pytest -q tests/unit/test_gsa_parser.py`, `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `.venv/bin/basedpyright`.

## Trade-offs

- **Synthetic suffixes on unnamed secondary tables.** When a GSA page renders two tables without `.gsa-match-standing__title` headings (for example, an overall table plus a secondary table), the second table receives `"Regular Season (2)"`. That prevents database constraint crashes while keeping the primary table under `"Regular Season"` for table verification.
