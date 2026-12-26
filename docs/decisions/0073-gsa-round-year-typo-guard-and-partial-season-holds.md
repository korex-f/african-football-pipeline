# 73. Guard GSA single-match year typos and hold partial or duplicate GSA seasons

*Status: accepted (December 2026). Extends [decision 44](0044-incomplete-seasons.md), [decision 64](0064-global-sports-archive-source-adapter.md), and [decision 69](0069-rsssf-round-anchor-and-soccerway-explicit-year-guard.md). [All decisions](README.md)*

- **What:** Added `fix_round_year_typos()` in `src/african_football/sources/gsa/parser.py` (wired into `GsaAdapter.parse()`) to repair off-by-one explicit year typos on single matches inside a numbered round, and added `7` `incomplete_seasons` entries in `config/leagues.yaml` holding back `4` playoff-only GSA seasons (`bf_pl 2012`, `ly_pl 2005/2006`, `ly_pl 2017/2018`, `sd_pl 2018`) and `3` cross-label duplicate GSA seasons (`ga_d1 2025/2026`, `gh_pl 2015/2016`, `ls_pl 2020`).
- **Why:** Auditing the `42` new season files exported after Wave 2 GSA backfill caught three distinct data issues before submission to `openfootball/world`:
  1. **Single-match GSA year typo (`bf_pl 2005/2006`):** Matchday 20 listed six matches on `May 6–7, 2006` and one match (`Étoile Filante de Ouagadougou v Racing Club Bobo-Dioulasso`) on `May 6, 2007`, inflating the season span to `505` days.
  2. **Playoff-only GSA pages (`bf_pl 2012`, `ly_pl 2005/2006`, `ly_pl 2017/2018`, `sd_pl 2018`):** Each page covers only a final `4`-to-`8`-team playoff or championship group (`12` to `56` matches), which passes the `n * (n - 1)` double round-robin check on its own even though the full league regular season is missing.
  3. **Cross-label duplicates (`ga_d1 2025/2026`, `gh_pl 2015/2016`, `ls_pl 2020`):** GSA uses a different season label from the season already submitted to `openfootball/world` (`2026_ga1.txt`, `2016_gh1.txt`, `2021-22_ls1.txt`), producing identical match sets under a second filename.
- **How the project did it:** see below.

## The debate

**General round-median year-typo guard vs. one-off season override.** A one-off date override in `config/leagues.yaml` fixes only `bf_pl 2005/2006`. A bounded round-median check (`>= 3` dated matches in the same `(stage, round_number)`, outlier `> 240` days from the round median, +/-1 year shifted date inside `[start_year, end_year]` and within `<= 30` days of the round median) mirrors [decision 69](0069-rsssf-round-anchor-and-soccerway-explicit-year-guard.md) and automatically protects future GSA scrapes without touching legitimate postponed matches or COVID-resumed rounds (where every match in the resumed round shares the resumed year).

**Hold partial and cross-label duplicate seasons via `incomplete_seasons`.** Using `incomplete_seasons` in `config/leagues.yaml` follows [decision 44](0044-incomplete-seasons.md) and the existing `mu_sl "2000"` duplicate-label pattern, keeping raw data intact in PostgreSQL while preventing incomplete playoffs and duplicate filenames from reaching `openfootball/world`.

## How the project did it

1. **GSA round year-typo guard (`src/african_football/sources/gsa/parser.py`, `adapter.py`).** Added `fix_round_year_typos(matches, season)` and called it on the deduplicated matches returned by `GsaAdapter.parse()`.
2. **Season holds (`config/leagues.yaml`).** Added `incomplete_seasons` entries with explicit reasons for `bf_pl "2012"`, `ga_d1 "2025/2026"`, `gh_pl "2015/2016"`, `ls_pl "2020"`, `ly_pl "2005/2006"`, `ly_pl "2017/2018"`, and `sd_pl "2018"`.
3. **Unit tests (`tests/unit/test_gsa_parser.py`).** Added tests verifying +/-1 year typo repair in a numbered round while preserving postponed matches (`45` days), COVID-resumed rounds, and rounds with fewer than `3` dated matches.

## Verification

1. Confirmed against PostgreSQL `source_matches` that all `3` cross-label duplicates have identical date ranges to the already-submitted seasons (`ga_d1 2026`, `gh_pl 2016`, `ls_pl 2021/2022`) and that all `4` playoff-only seasons omit the full league regular season.
2. Passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

## Trade-offs

- **Rounds with fewer than `3` dated matches.** A single-match year typo in a 1- or 2-match round is left untouched because two dates do not establish which year is the typo.
- **Holding `ly_pl` / `bf_pl` / `sd_pl` partial seasons.** If a source later publishes the full regular season plus playoff for `bf_pl 2012`, `ly_pl 2005/2006`, `ly_pl 2017/2018`, or `sd_pl 2018`, remove the corresponding `incomplete_seasons` entry and add an `expected_matches` override if needed.
