# 72. Expand Global Sports Archive URLs to all 48 top-flight African leagues

*Status: accepted (December 2026). Extends [decision 64](0064-global-sports-archive-source-adapter.md), [decision 66](0066-wire-gsa-into-source-priority.md), [decision 70](0070-za-playoff-overrides-and-gsa-wave-1-rollout.md), and [decision 71](0071-gsa-multi-table-standings-stage-disambiguation.md). [All decisions](README.md)*

- **What:** Added `38` live-verified Global Sports Archive (GSA) `gsa_url` entries to `config/leagues.yaml`, giving all `48` top-flight African leagues in the pipeline GSA coverage (only second-tier `nnl` is excluded). Updated `tests/unit/test_config_loader.py` to enforce canonical format and uniqueness across all `48` leagues.
- **Why:** Wave 1 ([decision 70](0070-za-playoff-overrides-and-gsa-wave-1-rollout.md)) proved `GsaAdapter` end-to-end in production after [decision 71](0071-gsa-multi-table-standings-stage-disambiguation.md): `0` failed runs across all `10` Wave 1 leagues, `6,210` matches loaded and resolved (`0` unmatched teams after alias curation), and `10` new dated seasons exported and submitted to `openfootball/world` (PRs `#100` to `#105`). Enabling GSA on the remaining `38` top-flight leagues gives every top division an independent third source to fill historical gaps, cross-check scores, and repair missing dates.
- **How the project did it:** see below.

## The debate

**Add remaining `gsa_url` entries in small config PRs vs. add all `38` verified top-flight URLs in one config PR and backfill in controlled CI batches.** Every remaining top-flight competition URL was live-verified (`HTTP 200` and `parse_competition_meta()`). Adding all `38` verified URLs in one config PR avoids repeated config churn while `weekly-pipeline.yml`'s `leagues` input still lets manual backfill runs execute in bounded regional batches (`19` North/West/Central leagues, then `19` Central/East/Southern leagues) so canonical team alias curation stays manageable.

**Second-tier Nigeria National League (`nnl`).** Global Sports Archive does not index the second-tier NNL, so `nnl` stays on Soccerway only and omits `gsa_url`.

## How the project did it

1. **Configuration (`config/leagues.yaml`).** Added canonical `https://globalsportsarchive.com/en/soccer/competition/<slug>/<id>` URLs for all `38` remaining top-flight leagues (`ao_girabola`, `bf_pl`, `bi_pl`, `bj_l1`, `bw_pl`, `cd_l1`, `ci_l1`, `cm_e1`, `cv_cn`, `dz_l1`, `et_pl`, `ga_d1`, `gh_pl`, `gm_gfa`, `gn_l1`, `ke_pl`, `lr_fd`, `ls_pl`, `ly_pl`, `ml_pd`, `mr_l1`, `mw_sl`, `mz_mocambola`, `ne_sl`, `npfl`, `rw_pl`, `sc_pl`, `sd_pl`, `sl_pl`, `sn_l1`, `so_nl`, `sz_pl`, `tg_cn`, `tn_l1`, `tz_pl`, `ug_pl`, `zm_sl`, `zw_psl`).
2. **Validation tests (`tests/unit/test_config_loader.py`).** Updated `test_real_config_has_valid_and_unique_gsa_urls` to verify all `48` leagues except `nnl` define a unique canonical English GSA URL.

## Verification

1. Probed all `38` URLs live against `globalsportsarchive.com` (`38 / 38` returned `HTTP 200`), confirmed every HTML `<title>` matches the expected country and men's senior domestic top-flight competition, and confirmed `parse_competition_meta()` succeeds on all `38`.
2. Confirmed `48` distinct canonical `gsa_url` values with zero duplicate URLs or competition IDs across `config/leagues.yaml`.
3. Passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

## Trade-offs

- **Unmatched GSA club spellings during initial backfill.** The first GSA scrape of these `38` leagues will surface new raw club spellings that require canonical alias curation in `config/canonical_teams/*.yaml` before exporting new seasons to `openfootball/world`. Running the backfill in two regional batches keeps each alias review bounded.
- **Older seed seasons on two leagues.** `mz_mocambola` (`2023`) and `mw_sl` (`2025`) use the latest indexed GSA page as seed; `GsaAdapter.discover_seasons()` still discovers every season listed in GSA's competition dropdown.
