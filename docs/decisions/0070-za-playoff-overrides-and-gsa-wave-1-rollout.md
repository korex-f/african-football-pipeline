# 70. Add South Africa playoff match overrides and Global Sports Archive Wave 1 URLs

*Status: accepted (December 2026). Extends [decision 37](0037-verified-seasons.md), [decision 42](0042-submission-files.md), [decision 64](0064-global-sports-archive-source-adapter.md), and [decision 66](0066-wire-gsa-into-source-priority.md). [All decisions](README.md)*

- **What:** Added 13 audited `expected_matches` entries (`2011/2012` to `2023/2024`) for South Africa (`za_psl`) and 10 verified Wave 1 `gsa_url` entries (`ma_botola`, `eg_pl`, `za_psl`, `mu_sl`, `cg_l1`, `dj_pl`, `gw_cn`, `na_pl`, `re_r1`, `znz_pl`) in `config/leagues.yaml`, with validation tests in `tests/unit/test_config_loader.py`.
- **Why:**
  - **South Africa playoff team count:** Each `za_psl` RSSSF season from `2011/2012` to `2023/2024` has a complete 16-team double round-robin Premiership (`240` matches) plus a Promotion/Relegation Playoff (`6` matches, or `2` in `2020/2021`). The playoff adds 2 second-tier clubs and raises the distinct team count from `16` to `18`. Without an override, `choose_sources()` computes `18 * 17 = 306` expected matches and skips all 13 complete seasons.
  - **Global Sports Archive Wave 1 rollout:** [Decision 66](0066-wire-gsa-into-source-priority.md) added `"gsa"` to `SOURCE_PRIORITY` behind opt-in `gsa_url` discovery, but left `config/leagues.yaml` without URLs. Wave 1 enables GSA on the 6 non-Soccerway leagues (which had no second independent source) and on 4 priority leagues with deep histories or known Soccerway gaps.
- **How the project did it:** see below.

## The debate

**Enable GSA on all 49 leagues at once vs. roll out Wave 1 (10 leagues) first.** Enabling all 49 leagues in one change increases weekly scrape volume and unmatched team-alias noise before GSA runs in production. Starting with 10 leagues covers the highest-need gaps first while keeping canonical team review small:
- **6 non-Soccerway leagues (`cg_l1`, `dj_pl`, `gw_cn`, `na_pl`, `re_r1`, `znz_pl`):** These leagues relied on RSSSF alone. Adding GSA gives them an independent second source for modern seasons, cross-source pairing, and missing-date backfill.
- **4 high-value leagues (`ma_botola`, `eg_pl`, `za_psl`, `mu_sl`):** `mu_sl` recovers early matchdays (`2014/2015` to `2017/2018`) that Soccerway omits and RSSSF lacks. `ma_botola` (27 GSA seasons), `eg_pl` (38 seasons), and `za_psl` (31 seasons) provide multi-decade third-source coverage for verification and date repair.

**Filter promotion/relegation playoffs in the RSSSF parser vs. declare `expected_matches` overrides.** On RSSSF pages `zaf2012` to `zaf2024`, the Promotion/Relegation Playoff is an official stage of the top-division season and resolves all clubs cleanly against `south-africa_za_psl.yaml`. Dropping playoff stages in the parser would discard real matches. Declaring `expected_matches` in `config/leagues.yaml` follows [decision 37](0037-verified-seasons.md) (the same pattern used for `eg_pl`, `ly_pl`, and `sd_pl` playoffs) and keeps the full season intact.

## How the project did it

1. **South Africa overrides (`config/leagues.yaml`).** Audited `za_psl` in the Neon database across `2011/2012` to `2023/2024` (0 unmatched canonical teams on all 13 seasons). Set `expected_matches` to `246` (`240` Premiership + `6` Promotion/Relegation Playoff) for `2011/2012`–`2019/2020` and `2021/2022`–`2023/2024`, and to `242` (`240` Premiership + `2` Promotion/Relegation Playoff) for `2020/2021`.
2. **Wave 1 GSA URLs (`config/leagues.yaml`).** Added canonical `https://globalsportsarchive.com/en/soccer/competition/<slug>/<id>` URLs for `ma_botola`, `eg_pl`, `za_psl`, `mu_sl`, `cg_l1`, `dj_pl`, `gw_cn`, `na_pl`, `re_r1`, and `znz_pl`.
3. **Configuration tests (`tests/unit/test_config_loader.py`).** Added unit tests checking that every configured `gsa_url` in `config/leagues.yaml` uses the canonical English `/en/soccer/competition/<slug>/<id>` format without trailing slashes or duplicates, and that `za_psl` loads all 13 playoff overrides.

## Verification

1. Probed all 10 Wave 1 URLs live (`HTTP 200`) and parsed each response through `parse_competition_meta()`, confirming competition IDs, round keys, gameweek maps, and season dropdowns (`ma_botola`: 27 seasons, `eg_pl`: 38, `za_psl`: 31, `mu_sl`: 11, `cg_l1`: 8+, `dj_pl`: 16, `gw_cn`: 7, `na_pl`: 10, `re_r1`: 28, `znz_pl`: 7).
2. Confirmed in the Neon database that `za_psl` `2011/2012`–`2023/2024` has exact played/awarded counts (`246` for twelve seasons, `242` for `2020/2021`) and 0 unmatched teams.
3. Ran `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

## Trade-offs

- **Remaining 39 leagues stay on Soccerway + RSSSF for now.** Later waves can add `gsa_url` entries after Wave 1 runs cleanly in the weekly pipeline.
- **New GSA club spellings.** The first GSA scrape of these 10 leagues may surface raw club spellings that are not yet in `config/canonical_teams/*.yaml`; unmatched names go to `data/logs/unmatched_teams/` for alias addition without failing the run.
- **Future `za_psl` playoff seasons.** If RSSSF adds a Promotion/Relegation Playoff to `2024/2025` or later seasons and Soccerway or GSA is not already selected first, that season will need a new `expected_matches` entry.
