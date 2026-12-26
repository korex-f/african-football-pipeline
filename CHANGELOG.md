# Changelog

Each entry records what changed, why, how, the verification and the trade-offs. The newest entry is first.

## Unreleased: Guard GSA single-match year typos and hold partial or duplicate GSA seasons (ADR 73)

**What happened:** Added `fix_round_year_typos()` in `src/african_football/sources/gsa/parser.py` (wired into `GsaAdapter.parse()`), added `7` `incomplete_seasons` holds in `config/leagues.yaml` (`bf_pl 2012`, `ga_d1 2025/2026`, `gh_pl 2015/2016`, `ls_pl 2020`, `ly_pl 2005/2006`, `ly_pl 2017/2018`, `sd_pl 2018`), added unit tests in `tests/unit/test_gsa_parser.py`, and recorded [decision 73](docs/decisions/0073-gsa-round-year-typo-guard-and-partial-season-holds.md).

**Why it was necessary:** Wave 2 submission audit caught one GSA explicit-year typo (`bf_pl 2005/2006` Matchday 20 dated `2007-05-06` instead of `2006-05-06`), `4` playoff-only GSA pages missing their league regular seasons, and `3` cross-label GSA seasons duplicating files already merged in `openfootball/world`.

**How the project did it:** Checked each numbered GSA round with at least `3` dated matches for single-match dates more than `240` days from the round median whose +/-1 year shifted date falls within `[start_year, end_year]` and within `30` days of the round median. Held back the `4` playoff-only and `3` duplicate-label seasons via `incomplete_seasons` in `config/leagues.yaml`.

**Verification:** Verified all `7` held seasons against PostgreSQL `source_matches`, verified `fix_round_year_typos()` repairs +/-1 year typos while preserving postponed and COVID-resumed rounds, and passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Rounds with fewer than `3` dated matches are left unchanged to avoid guessing the year when no majority anchor exists.

## Unreleased: Add Wave 2 Global Sports Archive canonical team aliases (Batches A and B)

**What happened:** Added `437` verified Global Sports Archive (GSA) club-name aliases (`175` in Batch A across `15` North, West, and Central African leagues; `262` in Batch B across `18` Central, East, and Southern African leagues) and `2` new Mozambique canonical club entries (`Estrela Vermelha da Beira` and `Liga Desportiva de Sofala`) across `33` files in `config/canonical_teams/`. Used season-scoped aliases (decision 34) for retroactive GSA club renames in `bj_l1` (`Loto-Popo FC`), `bi_pl` (`Unité New Oil FC`), `bw_pl` (`Gilport Lions SC`), `ke_pl` (`Wazito FC`), `sc_pl` (`Saint Louis FC`), and `sz_pl` (`Denver Sundowns FC`). Extended `test_real_canonical_team_files_are_valid` in `tests/unit/test_teams_files.py`.

**Why it was necessary:** Wave 2 GSA backfill runs (`51960923039` and `51969271050`) loaded `23,439` matches across all `38` remaining top-flight African leagues (`0` failed runs) with `437` unmatched GSA club spellings across `33` leagues (`dz_l1`, `npfl`, and `zm_sl` already had `0` unmatched names). Adding exact aliases lets PostgreSQL resolve `100%` of GSA matches across all `48` top-flight leagues and lets `openfootball/world` submission exports emit canonical club names on all `17` newly generated league branches.

**How the project did it:** Queried every unmatched GSA raw name and season in PostgreSQL, cross-checked clubs against dated Soccerway and RSSSF match rows plus side-by-side season rosters, mapped `435` spellings to existing canonical entries plus `2` distinct Mozambique clubs, and verified zero intra-season collisions across all `128` `(league, season)` GSA rosters.

**Verification:** Verified `read_team_files()` passes across all `49` leagues (`0` conflicts), confirmed `0 / 437` Wave 2 GSA names remain unresolved and `0` intra-season collisions occur across all `128` rosters (`62` Batch A + `66` Batch B), and passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Keeping historical clubs and renamed successors as separate canonical entries with season-scoped GSA aliases (`bj_l1`, `bi_pl`, `bw_pl`, `ke_pl`, `sc_pl`, `sz_pl`) preserves historical club names in earlier seasons and avoids removing existing slugs in PostgreSQL.

## Unreleased: Expand Global Sports Archive URLs to all 48 top-flight leagues (ADR 72)

**What happened:** Added `38` live-verified Global Sports Archive (GSA) `gsa_url` entries to `config/leagues.yaml`, expanding GSA coverage from `10` Wave 1 leagues to all `48` top-flight African leagues (only second-tier `nnl` is excluded). Updated `tests/unit/test_config_loader.py` and recorded [decision 72](docs/decisions/0072-gsa-full-top-flight-rollout.md).

**Why it was necessary:** Wave 1 GSA rollout finished cleanly (`0` failed runs, `6,210 / 6,210` resolved matches, `10` new seasons submitted to `openfootball/world`). Adding GSA to the remaining `38` top-flight leagues provides an independent third source for historical gap-filling, cross-source verification, and missing-date repair across the entire top-flight catalog.

**How the project did it:** Resolved and live-verified all `38` senior men's domestic league URLs against `globalsportsarchive.com` (`HTTP 200` and `parse_competition_meta()`), added canonical `/en/soccer/competition/<slug>/<id>` values to `config/leagues.yaml`, and tightened `test_real_config_has_valid_and_unique_gsa_urls` to assert all `48` top-flight leagues carry unique canonical URLs.

**Verification:** Verified `38 / 38` new URLs live (`HTTP 200`, matching country and competition titles, `parse_competition_meta()` succeeded) and passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Initial GSA collection on these `38` leagues will surface new raw club spellings that need alias review in `config/canonical_teams/*.yaml`, so backfill runs will execute in bounded regional batches via `weekly-pipeline.yml`.

## Unreleased: Add Global Sports Archive Wave 1 canonical team aliases

**What happened:** Added `104` Global Sports Archive (GSA) club-name aliases and `6` newly promoted or missing historical club entries (`Damietta SC` in `eg_pl`, `ES Dominicaine`, `FC Bagatelle`, `FC La Ville`, and `FC Rivière des Galets` in `re_r1`, and `Milford FC` in `za_psl`) across all `10` Wave 1 canonical team files in `config/canonical_teams/`. Added season-scoped aliases for clubs that GSA labels retroactively under newer names (`Ongos SC` → `Tura Magic` through `2022/2023` and `FC Ongos` from `2023/2024`; `Bucks Buccaneers FC` → `Civics FC` through `2023/2024` and `Bucks Buccaneers` from `2024/2025`; `Cape Town Spurs FC` → `Ajax Cape Town` from `1999/2000`).

**Why it was necessary:** Wave 1 GSA collection loaded `7,059` matches across `10` leagues with `104` unmatched GSA club spellings. Without exact aliases in `config/canonical_teams/`, `openfootball/world` submission exports kept raw GSA club names on `10` brand-new seasons across `6` leagues and PostgreSQL left those `source_matches` rows with `NULL` team IDs, blocking cross-source `match_pairs` verification.

**How the project did it:** Queried every unmatched GSA raw name and its seasons in PostgreSQL, verified ambiguous historical clubs and renames against league records, added exact aliases and `6` new canonical club entries across the `10` YAML files, and used decision 34's `from`/`to` season bounds for retroactive club renames.

**Verification:** Verified `read_team_files()` passes across all `49` leagues with `0` alias or slug conflicts, confirmed `0/104` previously unmatched GSA names remain unresolved across all `10` Wave 1 leagues, verified all `10` pending GSA submission files resolve `100%` of clubs with `0` self-matches, and passed `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Keeping `Tura Magic` / `FC Ongos` and `Civics FC` / `Bucks Buccaneers` as separate canonical entries with season-scoped GSA aliases preserves historical club names on `2013/2014` exports and avoids deleting existing team slugs in PostgreSQL.

## Unreleased: Disambiguate multi-table Global Sports Archive standings stages (ADR 71)

**What happened:** Updated `_table_stage()` and `parse_standings()` in `src/african_football/sources/gsa/parser.py` to read per-table `.gsa-match-standing__title` headings first and disambiguate any duplicate stage names on the same page with numeric suffixes (`" (2)"`, ...). Added unit tests in `tests/unit/test_gsa_parser.py` and recorded [decision 71](docs/decisions/0071-gsa-multi-table-standings-stage-disambiguation.md).

**Why it was necessary:** In Wave 1 GSA run `51839190108`, 18 GSA season runs (`eg_pl`: 9, `za_psl`: 6, `re_r1`: 3) crashed in `RunRecorder.load()` with `UniqueViolation` on `source_tables_season_id_source_stage_row_number_key` because multiple `.gsa-comp-table` elements on one page shared `"Regular Season"`.

**How the project did it:** Checked `.gsa-match-standing__title` inside each table's `.gsa-match-standing` parent before `.gsa-widget-match-team-standing__swiper-title` and `default_stage`, and added `_unique_stage()` across non-empty tables on the page.

**Verification:** Verified live Congo `cg_l1` GSA HTML parses into `Zone A` (12 rows) and `Zone B` (6 rows) with 0 duplicate keys, and passed `pytest -q tests/unit/test_gsa_parser.py`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Unnamed secondary tables on a single GSA page receive synthetic suffixes (`"Regular Season (2)"`) so database loading never crashes while keeping the primary table under `"Regular Season"`.

## Unreleased: Add South Africa playoff match overrides and Global Sports Archive Wave 1 URLs (ADR 70)

**What happened:** Added 13 audited `expected_matches` overrides (`2011/2012` to `2023/2024`) for `za_psl` and 10 verified Wave 1 `gsa_url` entries (`ma_botola`, `eg_pl`, `za_psl`, `mu_sl`, `cg_l1`, `dj_pl`, `gw_cn`, `na_pl`, `re_r1`, `znz_pl`) in `config/leagues.yaml`. Added real-config validation tests in `tests/unit/test_config_loader.py` and recorded [decision 70](docs/decisions/0070-za-playoff-overrides-and-gsa-wave-1-rollout.md).

**Why it was necessary:** On RSSSF pages `zaf2012` to `zaf2024`, South Africa's 16-team Premiership (`240` matches) includes a Promotion/Relegation Playoff (`6` matches, or `2` in `2020/2021`) with 2 second-tier clubs, raising the distinct team count to `18` (`18 * 17 = 306` default expected matches) and preventing export of 13 complete seasons. In parallel, `GsaAdapter` was wired into `SOURCE_PRIORITY` in [decision 66](docs/decisions/0066-wire-gsa-into-source-priority.md) with opt-in `gsa_url` discovery, and the 6 non-Soccerway leagues plus 4 priority leagues needed verified live GSA URLs to begin Wave 1 collection.

**How the project did it:** Set `za_psl` `expected_matches` to `246` for `2011/2012`–`2019/2020` and `2021/2022`–`2023/2024` and `242` for `2020/2021` based on the Neon database audit. Added canonical `/en/soccer/competition/<slug>/<id>` `gsa_url` values for the 10 Wave 1 leagues. Added unit tests in `tests/unit/test_config_loader.py` asserting canonical format and uniqueness of all `gsa_url` entries and verifying all 13 `za_psl` overrides.

**Verification:** Verified all 10 GSA URLs return `HTTP 200` and parse cleanly with `parse_competition_meta()`, confirmed all 13 `za_psl` seasons in Neon have exact match counts with 0 unmatched canonical teams, and ran `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Wave 1 enables GSA on 10 of 49 leagues first so canonical team aliases for new GSA club spellings can be reviewed incrementally before rolling out later waves.

## Unreleased: Anchor RSSSF dates to round starts and guard Soccerway explicit-year typos (ADR 69)

**What happened:** Added round-anchor tracking (`start_round()`, `end_round()`, `in_round`, `round_anchor`, `last_skipped_as_late`) to `_DateResolver` in `src/african_football/sources/rsssf/parser.py`, wired it into `parse_lines()` and `_date_window()`, added `fix_stage_explicit_year_typos()` in `src/african_football/sources/soccerway/parser.py`, called it from `SoccerwayAdapter.parse()`, added offline unit tests in `tests/unit/test_rsssf_parser.py` and `tests/unit/test_soccerway_parser.py`, and recorded [decision 69](docs/decisions/0069-rsssf-round-anchor-and-soccerway-explicit-year-guard.md).

**Why it was necessary:** In RSSSF `zaf2017.html` (Round 4: `[Feb 14]`, `[May 4]`) and `zaf01.html` (Round 5: `[Nov 22]`, `[May 16]`), two postponed fixtures appended to one round stepped forward in increments under `200` days, laddering `last_date` into the next year and wrapping subsequent autumn rounds forward (`589` and `499` days). In Soccerway `za_psl 2000/2001`, Round 3 printed explicit `17.01.2000` and `14.02.2000` dates while the rest of the season ran `08.08.2000` to `09.06.2001`.

**How the project did it:** Blocked dates more than `60` days after `round_anchor` from advancing `last_date`, `seen_next_year`, or `_date_window()`'s jump-check `anchor` only inside named rounds or playoff stages opened in `first_year`, leaving headerless stages (`zaire2022.html.gz`) and second-year rounds (`egy2020.html.gz` Round 18) untouched. For Soccerway multi-year seasons (`start_year < end_year`), shifted `start_year` dates more than `120` days before the earliest numbered round median (`>= 2` matches, `month >= 7`) forward one year when the shifted date lands within `[season_start, season_end + 60 days]`.

**Verification:** Verified `zaf2017.html` (`2016-08-23` to `2017-06-17`, Rounds 5–13 Sep–Dec in `2016`), `zaf01.html` (`2000-08-08` to `2001-05-30`, Round 13 `Sundowns` `2001-01-17` and `Hellenic` `2001-02-14`), `maur2020.html.gz`, `leso2021.html`, `togo07.html`, and `zaf2020.html.gz`. Swept all `288` cached `.html.gz` files (`0/288` changed vs. `23bb66d`). Ran `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** A sticky round header spanning multiple months in `first_year` would freeze `last_date` after `60` days, though no cached RSSSF page hits that case. Soccerway's `season_end` bound uses the maximum `end_year` date in the stage.

## Unreleased: Anchor RSSSF date windows with explicit years and shared forward-wrap resolution (ADR 68)

**What happened:** Added `_DateResolver` in `src/african_football/sources/rsssf/parser.py` to share progressive date resolution between `_date_window()` and `parse_lines()`, included explicit-year dates in window jump checks, lowered the backward-wrap limit from `200` to `183` days, and prevented single forward spikes over `200` days from setting `seen_next_year`. Added offline unit tests in `tests/unit/test_rsssf_parser.py` and recorded [decision 68](docs/decisions/0068-rsssf-explicit-year-and-long-season-dates.md).

**Why it was necessary:** Three RSSSF pages inferred wrong years: Lesotho 2020-22 (`leso2021.html`) shifted yearless 2021 dates into 2022 because `_date_window()` ignored explicit 2020 and 2022 anchors; Togo 2006/07 (`togo07.html`, 372 days) picked `(12, 2005)` because `_date_window()` did not simulate forward wrap; and Mauritania 2019/20 (`maur2020.html.gz`) kept post-COVID Rounds 20–26 in 2019 because Round 20 fell 189 days behind `last_date` (below the old 200-day limit).

**How the project did it:** Extracted `_DateResolver` in `parser.py` so both `_date_window()` and `parse_lines()` apply identical wrap and forward-spike guards. Used `back > 183` (half of a leap year) so 182-day backward steps in `egy2019.html.gz` and `zaire2026.html.gz` stay in the first year. Evaluated consecutive backward jumps (>250 days) against an anchor that skips single explicit forward jumps (>200 days) so `soed2020.html.gz` stays on `(8, 2019)`.

**Verification:** Verified `maur2020.html.gz` (`2019-08-30` to `2020-10-28`, `year_jumps = 0`), `leso2021.html` (`2020-12-12` to `2022-05-08`, Round 5–18 yearless dates in 2021, 3 true jumps from explicit 2022 postponed matches), and `togo07.html` (`2006-09-23` to `2007-09-30`, `year_jumps = 0`). Swept all 288 cached `.html.gz` files via `parse_page()` (285 unchanged; 49 matches fixed in `maur2020`, 55 matches fixed in `zaf2020`, and 1 postponed July fixture in `egy04` shifted). Ran `pytest -q tests/unit/`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** In `egy04.html.gz`, simulating forward wrap lets `(7, 2003)` wrap the final two July dates into 2004 and win `wrong_half` (`2` vs. `3`), moving one Round 6 postponed fixture (`[Jul 9]`) from `2004-07-09` to `2003-07-09`.

## Unreleased: Fix Soccerway stage date windows, submission `# Source` fallback, and backward date typos (ADR 67)

**What happened:** Added `stage_date_window()` and an optional `date_window` parameter on `row_datetime()` / `to_source_match()` in `src/african_football/sources/soccerway/parser.py`, wired per-stage window inference into `SoccerwayAdapter.parse()`, added a `source_url` fallback for `# Source` and cross-source repair for severe backward-jumping dates in `src/african_football/pipeline/submission.py`, added four Gambia Soccerway team aliases in `config/canonical_teams/gambia_gm_gfa.yaml`, and recorded [decision 67](docs/decisions/0067-soccerway-stage-window-and-submission-source-date-repair.md).

**Why it was necessary:** Soccerway's newest-first results pages poisoned `near` for `sl_pl 2025/2026` (July 2026 assigned to 2025) and pushed two postponed `za_psl 2000/2001` Round 3 matches into early 2000. In submission exports, 13 seasons without non-match `raw_documents` rows omitted `# Source`, and `gm_gfa 2014` Rounds 21–22 carried RSSSF `Jan` typos for `Jun` with four unpaired Soccerway team names.

**How the project did it:** Reversed each stage into chronological order to choose `(first_month, first_year)` with explicit 4-digit dates and match-page kick-offs as anchors, keeping `row_datetime()` backwards-compatible. Added `sorted({m.source_url for m in matches if m.source_url})` as fallback when `SOURCE_PAGES` is empty. Generalized `PAIRED_DATES` and `backfill_missing_dates()` to repair dates jumping more than 60 days before the highest earlier numbered round median only from a strictly higher-priority source agreeing on `same_status AND same_score`. Added `"Bakau"`, `"Banjul Utd"`, `"Brikama U."`, and `"Gambia Ports"` to `gambia_gm_gfa.yaml`.

**Verification:** Added unit tests in `tests/unit/test_soccerway_parser.py` and `tests/unit/test_submission.py`. Verified with `.venv/bin/pytest -q`, `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `.venv/bin/basedpyright`.

**Trade-offs:** Small typos under 60 days and backward jumps inside unnumbered rounds are left unchanged to avoid altering legitimate rescheduled fixtures.

## December 2026: Wire Global Sports Archive (GSA) into `SOURCE_PRIORITY` and ADR 66

**What happened:** Wired `GsaAdapter` into `src/african_football/pipeline/source_manager.py` and `src/african_football/pipeline/run.py` with `SOURCES = SOURCE_PRIORITY = ("soccerway", "gsa", "rsssf")`, added unit tests across `tests/unit/`, and recorded the change in `docs/decisions/0066-wire-gsa-into-source-priority.md`. Left `config/leagues.yaml` unchanged.

**Why it was necessary:** The GSA adapter landed in [decision 64](docs/decisions/0064-global-sports-archive-source-adapter.md), but the pipeline did not yet include `"gsa"` in source discovery, fallback, or submission selection. Leagues with a configured `gsa_url` now use GSA as an independent third source, while leagues with `gsa_url = None` skip GSA with zero extra HTTP calls.

**How the project did it:** Added `"gsa"` between `"soccerway"` and `"rsssf"` in `SOURCES` and `SOURCE_PRIORITY`, constructed `GsaAdapter` in `collect_season()`, gated `GsaAdapter.discover_seasons()` on `if league.gsa_url:` inside `discover_all()`, and confirmed that `submission.py`, `season_links.py`, `match_pairs.py`, and `verification.py` already handle all three sources dynamically. Added unit tests covering priority order, opt-in discovery and error isolation, `soccerway -> gsa -> rsssf` fallback, adapter construction, and `gsa` over `rsssf` submission selection.

**Verification:** Ran `.venv/bin/pytest tests/unit/ -q`, `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `basedpyright`.

**Trade-offs:** No league scrapes GSA until verified `gsa_url` values and canonical team aliases are added to `config/leagues.yaml` in a separate configuration change.

## December 2026: Add Wikipedia MediaWiki cross-check helper (`tools/wiki_crosscheck.py`) and ADR 65

**What happened:** Added `tools/wiki_crosscheck.py` for on-demand cross-checking of historical African seasons via the `en`/`fr`/`ar` Wikipedia MediaWiki API, added 26 offline unit tests in `tests/unit/test_wiki_crosscheck.py`, and recorded the decision in `docs/decisions/0065-wikipedia-crosscheck-helper-tool.md`.

**Why it was necessary:** Pre-2010 historical seasons on RSSSF occasionally have repeated rounds, wrong team pairings, or swapped home/away legs that require an independent cross-check ([decision 52](docs/decisions/0052-swapped-and-repeated-matches.md)). Wikipedia has strong North and Francophone African season archives via an official anti-bot-free API, but inconsistent templates make it better suited as an on-demand audit tool than a weekly automated adapter.

**How the project did it:** Implemented `--search` and `--page` CLI modes with English, French, and Arabic standings extraction, `N x N` home/away cross-table extraction, explicit circular-sourcing warnings when an article cites `rsssf.org` / `rsssf.com`, and `--json` or human-readable output.

**Verification:** Ran `pytest tests/unit/test_wiki_crosscheck.py -v` (26 passed), `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Keeps Wikipedia out of the automated weekly pipeline to avoid brittle wikitext maintenance while speeding up manual historical audits.

## December 2026: Add Global Sports Archive (GSA) third-source adapter and ADRs 63–64

**What happened:** Added the Global Sports Archive source adapter package (`src/african_football/sources/gsa/`: `http.py`, `parser.py`, `adapter.py`, `__init__.py`), optional `gsa_url` support on `LeagueConfig`, offline unit tests (`tests/unit/test_gsa_*.py`), and ADRs 63 (undated matchdays format rule) and 64 (Global Sports Archive third-source adapter).

**Why it was necessary:** Six leagues in `config/leagues.yaml` have no Soccerway page and several modern seasons (such as Mauritius 2014/15 to 2017/18) miss early rounds on Soccerway. Global Sports Archive (powered by Data Sports Group, independent of Livesport/Soccerway) serves clean HTML and gameweek POST endpoints over plain HTTP without Playwright or Cloudflare.

**How the project did it:** Implemented `GsaHttp` (polite intervals, AJAX POST, retry on transient 429/5xx/network errors, no retry on permanent 4xx), BeautifulSoup parsers for competition metadata, gameweek matches (including safe handling of in-progress `.gsa-match-playing` rows), BEM standings tables, and halftime scores, and `GsaAdapter` implementing `SourceAdapter` with `RawStore` caching. Left `SOURCE_PRIORITY` and `config/leagues.yaml` unchanged so league URLs can be mapped and verified separately.

**Verification:** Verified parsers against live Global Sports Archive HTML responses (Morocco Botola Pro, Egypt Ora League, gameweek POST, and match detail page), and ran `pytest tests/unit/ -q`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** GSA covers modern seasons (~2010s–2026) and requires mapping `gsa_url` values and team aliases per league before wiring into `SOURCE_PRIORITY`.

## December 2026: Mint short-lived GitHub App tokens and split migrator DB secret in CI

**What happened:** Updated `.github/workflows/openfootball-pr.yml` to mint a 1-hour GitHub App installation token scoped to `world` via `actions/create-github-app-token` (`v3.5.0`, pinned by commit SHA) using `vars.OPENFOOTBALL_APP_ID` and `secrets.OPENFOOTBALL_APP_PRIVATE_KEY`, keeping `secrets.OPENFOOTBALL_TOKEN` as an optional fallback. Updated `.github/workflows/weekly-pipeline.yml` to forward `OPENFOOTBALL_APP_PRIVATE_KEY` and use `secrets.MIGRATOR_DATABASE_URL || secrets.DATABASE_URL` in the `prepare` migration job.

**Why it was necessary:** A static PAT (`OPENFOOTBALL_TOKEN`) is a long-lived credential, and running all 49 parallel scraper jobs with the database owner role grants unnecessary DDL privileges. Short-lived GitHub App tokens and a separate migrator connection string reduce blast radius without interrupting scheduled runs.

**How the project did it:** Added a pinned `actions/create-github-app-token` step scoped strictly to `repositories: world`, fell back cleanly to `secrets.OPENFOOTBALL_TOKEN` if App credentials are absent, and wired `secrets.MIGRATOR_DATABASE_URL || secrets.DATABASE_URL` in `prepare` so `league` and `report` jobs can use a least-privilege `DATABASE_URL` role.

**Verification:** Validated both workflow files with YAML parsing and `actionlint`.

**Trade-offs:** Keeping `OPENFOOTBALL_TOKEN` as an optional fallback lets forks continue working until they migrate, and allows removing the old PAT after verifying one workflow run with the GitHub App.

## December 2026: Emit undated matchdays before the first date line in Football.TXT

**What happened:** Updated `render_season()` in `src/african_football/exports/football_txt.py` to write undated matches inside named rounds before the first date line as real match lines. Added two sample files (`1980_mz1.txt` and `1996-97_tn1.txt`) in `scripts/write_football_txt_samples.py`, unit tests in `tests/unit/test_football_txt.py`, and a parser test in `tests/unit/test_football_txt_to_json.py`.

**Why it was necessary:** OpenFootball's `fbtok 0.9.1` parser does not clear the last date on a new round heading, but it parses undated match lines with `date = nil` before the first date line appears. Previously, `render_season()` moved all undated matches into `# No date` header comments, which dropped 100%-undated seasons and leading undated matchdays from the body match count.

**How the project did it:**
- Walked `_stages(matches)` and `_rounds(stage_matches)` in output order while tracking `date_seen`.
- Emitted undated matches without a date line (indented by `TIME_COLUMN` spaces) when `not date_seen` and `round_name is not None`, before any dated matches in that round.
- Kept undated matches in `# No date` header comments when `date_seen` is `True` or `round_name is None`, preserving input order.
- Computed `# Matches`, `# Stages`, `home_width`, and `away_width` from all emitted matches, and omitted `# Date` when no emitted match has a date.

**Verification:** Generated samples with `scripts/write_football_txt_samples.py` and verified all 4 files pass `scripts/check_football_txt.sh` with `fbquick` (`fbtok 0.9.1`, 0 failed). Verified `tests/unit/` (including `test_football_txt_to_json.py`), `ruff check .`, `ruff format --check .`, and `basedpyright`.

**Trade-offs:** Undated matches that appear after the first date line, or without a round name, remain in `# No date` header comments so `fbtok` does not attach an earlier date to them.

## December 2026: Fix RSSSF date ranges, annulled replays, long-season wrapping, multi-year titles, and no-competition index rows

**What happened:** Applied four targeted RSSSF parser fixes in `src/african_football/sources/rsssf/` (`patterns.py`, `parser.py`, `index.py`), with unit tests in `tests/unit/test_rsssf_parser.py` and `tests/unit/test_rsssf_index.py`.

**Why it was necessary:**
- South Africa 1998/99 (`zaf99.html`) left Round 1 matches undated because `_DATE` did not accept hyphen or en-dash date ranges such as `[Jul 31-Aug 2]`.
- Swaziland 2007/08 (`swaz08.html`) and Réunion 2001 (`reunion01.html`) counted an `[annulled]` match in addition to its later replay because `supersede_replayed()` only checked `replay ordered` and replay markers.
- Seasons longer than 12 months such as Morocco 2019/20 (`maro2020.html`) wrapped late rounds back into `first_year`, and Somalia 2025/26 (`soma2026.html`) picked `(8, 2025)` instead of `(12, 2025)` because `_date_window()` only checked consecutive backward jumps. Multi-year page titles such as `Togo 2009-2011` (`togo09.html`) returned `(2011, 2011)` from `title_years()`.
- Mauritius (`maurichamp.html`) emitted `2000` (`no competition`) pointing to `mauri01.html` alongside `2001` (`Olympique de Moka`).

**How the project did it:**
- Added `–` and `-` to the trailing range character class of `_DATE` in `patterns.py`.
- Added `_ANNULLED_NOTE` in `patterns.py` (`\bannulled\b(?!\?)`) and updated `supersede_replayed()` in `parser.py` to cancel an earlier row with an annulled note (excluding `_AWARD_REVOKED`) when a later row of the same `(stage, home, away)` exists.
- Updated `_date_window()` in `parser.py` to count dates more than 250 days before the highest earlier date, and updated `to_date()` in `parse_lines()` to shift dates back in `first_year` forward by one year after the sequence passes through `first_year` and `first_year + 1`, while keeping single forward spikes (>200 days) from moving the anchor date.
- Updated `_TITLE_SEASON` in `patterns.py` to include `-` and `–` so `parse_season_years()` rejects multi-year ranges such as `2009-2011` and `title_years()` returns `None`.
- Added `_NO_COMPETITION` in `index.py` to skip index lines marked `no competition`, `not held`, or `not played` while keeping `abandoned`, `not finished`, and other entries.

**Verification:** Verified on `zaf99.html` (306/306 dated, 0 undated), `swaz08.html` (133 -> 132 played/awarded), `reunion01.html` (183 -> 182 played/awarded), `maro2020.html` (Round 1 Sep 2019, Round 18 Feb 2020, Round 19 Jul/Aug 2020, Round 30 Oct 10-11 2020), `soma2026.html` (Round 1 Dec 31 2025, Round 22 Aug 11-14 2026), `togo09.html` (all 240 dates in 2009), and `maurichamp.html` (`2000` excluded, `2001` kept). Ran `ruff check .` and the full unit test suite.

**Trade-offs:** In `maro2020.html`, the delayed Round 9 match (`2020-07-27`) followed by Round 10 (`2019-12-21`) still emits one `year_jumps` warning because of the legitimate 219-day backward step in page order, while all dates keep their true year.

## December 2026: Add audited expected_matches and incomplete_seasons entries to leagues.yaml

**What happened:** Added `expected_matches` overrides for `ly_pl` (`1972/1973`), `sd_pl` (`2009`), and `sc_pl` (`2000`, `2002`, `2008`) in `config/leagues.yaml`. Added `incomplete_seasons` exclusions for `mu_sl` (`2000`, `2014/2015` to `2017/2018`), `sc_pl` (`1999`, `2001`), `dz_l1` (`1964/1965`, `1966/1967`, `1974/1975`, `1975/1976`, `1981/1982`, `1983/1984`, `1994/1995`), `bw_pl` (`2001/2002`), and `sn_l1` (`1999`).

**Why it was necessary:** The submission audit found three types of non-standard or defective seasons. Complete seasons with playoffs or 3x/4x round-robin schedules (`ly_pl`, `sd_pl`, `sc_pl`) lacked explicit `expected_matches` counts. Partial 3x/4x round-robin seasons (`mu_sl` `2014/2015` to `2017/2018`, `sc_pl` `1999` and `2001`) had enough matches to pass the default `n * (n - 1)` rule. Several RSSSF pages (`mu_sl` `2000`, `dz_l1`, `bw_pl` `2001/2002`, `sn_l1` `1999`) had duplicate index links, repeated rounds, or wrong team pairs.

**How the project did it:** Added the verified `expected_matches` counts and `incomplete_seasons` reasons to `config/leagues.yaml`. Set `sc_pl` `2002` to `143` because `choose_sources()` counts only played and awarded matches, and 1 match of the 144-match 4x round-robin was cancelled. Added a unit test in `tests/unit/test_config_loader.py` to validate all season labels in `expected_matches`, `incomplete_seasons`, and `swapped_matches` of `config/leagues.yaml`.

**Verification:** Checked every season label against the file headers in `origin/submission-files`, verified `load_leagues(Path("config/leagues.yaml"))` for all modified leagues, and ran `ruff` and the unit test suite.

**Trade-offs:** The 16 seasons in `incomplete_seasons` are held back from OpenFootball export until complete or corrected source data is available.

## December 2026: Season-scope St Louis aliases in Seychelles canonical teams

**What happened:** Scoped the `St Louis` and `Saint Louis` aliases in `config/canonical_teams/seychelles_sc_pl.yaml` so seasons up to `2006` resolve to `St Louis FC` (`st-louis-victoria`) and seasons from `2007` onward resolve to `Saint Louis Suns United FC` (`saint-louis-suns-united`).

**Why it was necessary:** St Louis FC and Sunshine SC merged in 2007 to form Saint Louis Suns United FC. Because `St Louis` and `Saint Louis` were previously unscoped on `saint-louis-suns-united`, `seychelles/sc_pl/2000_sc1.txt` matched one Matchday 27 fixture under `Saint Louis Suns United FC` instead of `St Louis FC`, reporting 9 teams instead of an 8-team, 112-match quadruple round-robin.

**How the project did it:** Updated both entries in `config/canonical_teams/seychelles_sc_pl.yaml` using the existing `{name: ..., from: ...}` / `{name: ..., to: ...}` season-scoped alias syntax.

**Verification:** Verified `seychelles_sc_pl.yaml` loads cleanly with `TeamNormalizer` and `db.teams.read_team_files()`, resolving `St Louis` and `Saint Louis` to `St Louis FC` for `2000` and `Saint Louis Suns United FC` for `2007`, and ran the unit test suite.

**Trade-offs:** None. After merging, re-exporting `sc_pl` updates `2000_sc1.txt` to 8 teams.

## December 2026: Backfill missing submission match dates from verified match_pairs

**What happened:** Added `PAIRED_DATES` and `backfill_missing_dates()` in `src/african_football/pipeline/submission.py` so `season_text()` fills missing `match_date` values from a paired match in another source when `match_pairs` reports both `same_status = true` and `same_score = true`, appending the donor match's `source_url` to the `# Source` header lines.

**Why it was necessary:** When the primary source (Soccerway) is incomplete for an older season (for example, Algeria `2010/2011`), the submission export falls back to RSSSF. If RSSSF omits a date or writes an impossible date like `[Nov 31]`, that match moves to `# No date` even though Soccerway already has the exact verified date in PostgreSQL.

**How the project did it:** Checked `all(m.match_date is not None for m in matches)` as a fast path so seasons with complete dates run zero extra queries. Otherwise queried `match_pairs` symmetrically (`UNION ALL` across both `source_match_pk_a` and `source_match_pk_b`), ranked candidates by `SOURCE_PRIORITY`, updated `match_date` via `model_copy(update=...)`, and appended unique donor `source_url` values to `# Source`. Added PostgreSQL integration tests in `tests/integration/test_submission.py`.

**Verification:** `ruff format --check`, `ruff check --no-fix`, `basedpyright`, the full unit test suite, and `tests/integration/test_submission.py` against local PostgreSQL 18 all pass.

**Trade-offs:** Backfilled seasons include the extra donor match `# Source` URL in the Football.TXT header for provenance; matches whose paired score or status disagrees remain in `# No date`.

## December 2026: Parse RSSSF bracketed dates followed by semicolon notes

**What happened:** Updated `_DATE` in `src/african_football/sources/rsssf/patterns.py` to accept `;` in addition to `,` and `/` after the day inside bracketed dates (for example, `[Jun 16; hosted by group winners]`), and added a unit test in `tests/unit/test_rsssf_parser.py`.

**Why it was necessary:** Ghana 2019 (`gha2019.html`) writes `Semifinals [Jun 16; hosted by group winners]`. Because `_DATE` only allowed `,` or `/` after the day, both semifinal matches lost their round name and date and ended up in `# No date` (99 dated matches instead of 101 in `2019_gh1.txt`).

**How the project did it:** Changed `[,/]` to `[,/;]` in `_DATE` in `sources/rsssf/patterns.py` and added `test_round_heading_with_semicolon_note_parses_date()` in `tests/unit/test_rsssf_parser.py`.

**Verification:** Verified `gha2019.html` parses both semifinals with `round_name = 'Semifinals'` and `match_date = 2019-06-16` (0 undated matches), and verified `ruff`, `basedpyright`, and the full unit test suite pass.

**Trade-offs:** None. The trailing text after `;` is ignored in the same way as text after `,` or `/`.

## December 2026: Prevent weekly workflow seasons input from leaking into openfootball-pr.yml

**What happened:** Declared `seasons` (`required: false`, `default: ""`, `type: string`) under `workflow_call.inputs` in `.github/workflows/openfootball-pr.yml`, passed `seasons: ""` explicitly from the `openfootball-prs` job in `.github/workflows/weekly-pipeline.yml`, and updated the workflow tests in `tests/unit/test_scheduled.py`.

**Why it was necessary:** When `weekly-pipeline.yml` ran via `workflow_dispatch` with `seasons: 1969/1970` (season labels), calling `openfootball-pr.yml` without a declared `workflow_call.inputs.seasons` caused GitHub Actions to pass the parent `workflow_dispatch` `inputs.seasons` value into `openfootball-pr.yml`, where `openfootball_prepare --seasons` expects submission filenames (`1969-70_dz1.txt`), resulting in zero branches created.

**How the project did it:** Added `seasons` with empty default to `workflow_call.inputs` in `openfootball-pr.yml`, passed `seasons: ""` in `weekly-pipeline.yml`'s `openfootball-prs` job, and verified both in `tests/unit/test_scheduled.py`.

**Verification:** `actionlint`, `ruff`, `basedpyright`, and `pytest tests/unit/test_scheduled.py` pass.

**Trade-offs:** None. Manual `workflow_dispatch` runs of `openfootball-pr.yml` still accept filename filters in `inputs.seasons`, while `weekly-pipeline.yml` always prepares branches for all new unsubmitted seasons.

## December 2026: Add optional seasons and no_resume inputs to Weekly pipeline workflow

**What happened:** Added optional `--seasons` and `--no-resume` arguments to `scheduled.py league`, optional `labels` and `resume` keyword parameters to `run_one_league()` in `airflow_tasks.py`, and optional `seasons` and `no_resume` `workflow_dispatch` inputs to `.github/workflows/weekly-pipeline.yml`.

**Why it was necessary:** After fixing a parser bug on an already-complete historical season (such as Algeria 1969/70 or Nigeria 2004), normal scheduled resume skips the season. Supporting targeted `seasons` and `no_resume` inputs on `workflow_dispatch` refreshes those seasons directly in Neon via GitHub Actions without storing Neon credentials locally.

**How the project did it:** Threaded `labels` and `resume` from `scheduled.py` through `run_one_league()` into `run_league()`, passed them conditionally in `weekly-pipeline.yml` via a bash argument array, and added unit tests in `tests/unit/test_scheduled.py`.

**Verification:** `actionlint`, `ruff`, `basedpyright`, and the full unit test suite pass.

**Trade-offs:** When `seasons` is provided with multiple leagues in one dispatch, every listed league filters to those same season labels; targeted historical refreshes should normally pass one league at a time.

## December 2026: Drop cross-date repeated result lines inside single RSSSF rounds

**What happened:** Updated `drop_repeated()` and its call order in `src/african_football/sources/rsssf/parser.py` so `supersede_replayed()` runs before `drop_repeated()`, and so a repeated `(stage, round_name, home, away, result)` line under a second date inside a single numbered round (where every team plays only one distinct opponent) drops the duplicate entry.

**Why it was necessary:** RSSSF pages occasionally list the same match twice inside one round under two dates (for example, Algeria 1969/70 Round 10 `USM Bel-Abbès 0-0 NAA Hussein Dey` on Dec 28 and Feb 22, producing 133 matches instead of 132; Nigeria 2001 Round 15 `Katsina 1-0 Sharks`; and Niger 2015/16 Round 26 `Olympic FC 1-1 AS Police`). Because `drop_repeated()` always included `match_date` in its key, it missed these cross-date repeats.

**How the project did it:** Added `_single_fixture_rounds()` in `sources/rsssf/parser.py` to identify numbered rounds (`round_number is not None`) where every team faces only one distinct opponent, separating real single-round blocks from sticky multi-round headers. Updated `drop_repeated()` to omit `match_date` from its deduplication key inside those single-fixture rounds, moved `supersede_replayed()` ahead of `drop_repeated()` in `parse_page()` so annulled+replayed same-score pairs are preserved, and added unit tests in `tests/unit/test_rsssf_parser.py`.

**Verification:** Verified across all 2,319 RSSSF survey pages (drops the 3 real cross-date duplicates with 0 false positives), verified `alg70.html` parses to 132 matches, and ran `ruff`, `basedpyright`, and the full unit test suite.

**Trade-offs:** If a single round also contains a genuine malformed extra match giving a team two distinct opponents, that round falls back to exact-date deduplication rather than risking dropping a real match.

## December 2026: Fix container shell and duplicate Git Authorization header in weekly workflows

**What happened:** Set `defaults.run.shell: bash` on the containerized `league` job in `.github/workflows/weekly-pipeline.yml`, set `persist-credentials: false` on `actions/checkout` in `weekly-pipeline.yml` and `.github/workflows/openfootball-pr.yml`, ran `git ls-remote` outside the checked-out workspace, and checked `git ls-remote --exit-code` exit codes explicitly (`0` vs `2` vs error).

**Why it was necessary:** In GitHub Actions container jobs, the default shell is `sh` (`dash`), not `bash`, so `Hash the raw store` failed on `set -euo pipefail` across all 49 leagues in weekly run `50756314280`. In `report`, `actions/checkout` persisted its own `http.https://github.com/.extraheader` in `.git/config`, which collided with `GIT_CONFIG_KEY_0` during `git ls-remote` and caused GitHub to return HTTP 400 `Duplicate header: "Authorization"`. Treating exit code `128` as a missing branch then ran `git init` and failed `git push` with `(fetch first)`.

**How the project did it:** Added `defaults: run: shell: bash` to `league`, replaced `[ -d "$d" ] && dirs+=("$d")` with an explicit `if` block, added `persist-credentials: false` to `actions/checkout` in both workflows, moved `git ls-remote` out of the workspace repository (`cd "$dir"` in `weekly-pipeline.yml` and `git -C world` in `openfootball-pr.yml`), and handled exit codes `0` (exists), `2` (absent), and non-zero errors explicitly.

**Verification:** `actionlint` passed with zero findings across all workflow files, YAML validation passed, and local bash execution of the raw-store hashing logic passed for both missing and existing source directories.

**Trade-offs:** Setting `persist-credentials: false` means steps after `actions/checkout` in `report` and `prepare` cannot rely on implicit workspace Git credentials; both jobs already pass their scoped tokens explicitly via `GIT_CONFIG_KEY_0`.

## v2.0.0 (December 2026): Retire legacy pipeline, bump version to 2.0.0, and add database ERD

**What happened:** Retired the legacy JSON/TXT export path and interactive CLI (`main.py`, `src/african_football/scraping/scraper.py`, `src/african_football/exports/legacy.py`, `src/african_football/utils/file_saver.py`, `normalise_team_names()`, `export_season()`, and `ProjectPaths.json_dir`), moved single-season collection directly into `collect_season()` in `src/african_football/pipeline/source_manager.py`, bumped the pipeline version to `2.0.0`, and added a Mermaid Entity-Relationship Diagram (ERD) for all PostgreSQL tables in `README.md` and `src/african_football/db/README.md`.

**Why it was necessary:** The codebase maintained two parallel export pipelines and two CLI entrypoints (`main.py` + `FootballScraper` + `exports/legacy.py` + `utils/file_saver.py` alongside `pipeline/run.py` + `pipeline/submission.py` + `exports/football_txt.py`). Retiring the legacy path removes 3,000+ lines of redundant code and tests, makes PostgreSQL plus OpenFootball Football.TXT the single pipeline path, and justifies a major version bump to `2.0.0`. Adding an ERD documents the full 12-table PostgreSQL schema directly in the repository.

**How the project did it:** Moved `collect_season()`, `DEFAULT_RAW_ROOT`, `SOURCES`, and `PIPELINE_VERSION` into `pipeline/source_manager.py`, updated `scrape_season()` to call `collect_season()` directly, moved `build_season_str()` into `pipeline/submission.py`, and removed `export_season()` from `pipeline/run.py` and `json_dir` from `config/paths.py`. Deleted the retired modules and legacy-only tests, migrated the remaining unit and PostgreSQL integration tests to `collect_season()`, bumped the package version to `2.0.0` in `pyproject.toml`, `src/african_football/__init__.py`, and `uv.lock`, and updated `README.md`, `src/african_football/db/README.md`, `docs/database.md`, `docs/development.md`, and `docs/design.md`.

**Verification:** `uv lock --check --offline`, `ruff format --check`, `ruff check`, `basedpyright`, `sqlfluff lint`, the full unit test suite, and the full PostgreSQL integration test suite all pass against local PostgreSQL 18.

**Trade-offs:** Local JSON snapshots (`data/raw/`) and interactive menu scraping (`main.py`) are no longer available; all collection runs go through `af-run` (`african_football.pipeline.run`) into PostgreSQL, and `af-submission` exports OpenFootball Football.TXT files from PostgreSQL.

## December 2026: Add Neon connection resilience, stale run cleanup, and lazy RSSSF discovery

**What happened:** Added `connect_db()` in `src/african_football/db/queries.py` with TCP keepalives and retry on `psycopg.OperationalError`, added `fail_stale_runs()` in `src/african_football/db/loader.py` (called automatically in `prepare_database()`), and added `only_labels` / `done_labels` support to `RsssfAdapter.discover_seasons()` so unrequested or already-done historical seasons skip eager RSSSF title HTTP fetches.

**Why it was necessary:** Neon free-tier compute suspends after ~5 minutes idle, so cold-start connection blips previously failed jobs immediately without retry. Process kills left orphaned `'running'` rows in `collection_runs` indefinitely. On a cold raw-store cache, `RsssfAdapter.discover_seasons()` fetched every historical single-year RSSSF page even during targeted `--season` runs or when old seasons were already complete in PostgreSQL.

**How the project did it:** Wrapped `psycopg.connect()` in `connect_db()` with TCP keepalives and three retry attempts (`(0.0, 2.0, 5.0)` seconds) and wired it into `scraper.py`, `run.py`, `submission.py`, and `airflow_tasks.py`. Added `fail_stale_runs(conn, max_age=timedelta(hours=12))` and ran it after `migrate(conn)` in `prepare_database()`. Threaded `only_labels` and `done_labels` from `run_league()` into `discover_all()` and `RsssfAdapter.discover_seasons()`, guarding `remove_old_rsssf_labels()` when `labels is not None`. Added unit and PostgreSQL integration tests.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`), plus all unit tests and PostgreSQL integration tests against local PostgreSQL 18.

**Trade-offs:** `done_labels` title skipping applies only to past seasons (`end_year < today.year`), so current-year seasons still check their titles fresh on every run.

## December 2026: Remove dead code, validate rsssf_league regexes, and deduplicate DB helpers

**What happened:** Removed unused code (`src/__init__.py`, `SeasonDiscoverer._is_ongoing()`, `url_builder.build_url_split()` / `build_url_single()` / `resolve_url()`, and unused `LeagueConfig.fetch_venue` / `fetch_lineups` / `fetch_scorers` / `fetch_cards`). Added `re.compile()` validation for `rsssf_league` in `config/config_loader.py`, shared `parse_season_label()` with `db/teams.py`, and extracted `require_database_url()` and `LATEST_SUCCEEDED_RUNS_CTE` into `src/african_football/db/queries.py`.

**Why it was necessary:** Dead code obscured the real architecture and lowered test coverage. Invalid `rsssf_league` regexes were only caught mid-scrape instead of during configuration load. Duplicating `DATABASE_URL` checks across seven CLIs and repeating the `latest` succeeded-runs CTE across database modules increased drift risk.

**How the project did it:** Deleted unused modules and attributes and updated affected unit tests. Added `parse_season_label()` and `rsssf_league` regex compilation in `config/config_loader.py`, switched `db/teams.py` to reuse `parse_season_label()`, created `db/queries.py` with `LATEST_SUCCEEDED_RUNS_CTE` (`LiteralString`) and `require_database_url()`, and wired both across `db/` and `pipeline/`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`), plus the full unit test suite and PostgreSQL integration tests for `season_links`, `match_pairs`, `verification`, and `teams`.

**Trade-offs:** `season_start_year()` in `db/teams.py` now requires four-digit split years (`2020/2021`) matching `config_loader.py` and all existing `config/canonical_teams/` files.

## December 2026: Add coverage reporting, CLI scripts, unified version, and Ruby converter test

**What happened:** Added `pytest-cov` and `[tool.coverage.*]` configuration in `pyproject.toml`, enabled `--cov=african_football --cov-report=term-missing` in `.github/workflows/ci.yml`, and added a test for `scripts/football_txt_to_json.rb` in `tests/unit/test_football_txt_to_json.py` (run in CI's `openfootball` job). Added `[project.scripts]` (`af-run`, `af-submission`, `af-scheduled`, `af-migrate`), unified the package version (`1.2.0`) through `src/african_football/__init__.py`, and added `--headless` and `raw_root=DEFAULT_RAW_ROOT` to `main.py`.

**Why it was necessary:** CI previously had no line or branch coverage visibility and no automated test for `scripts/football_txt_to_json.rb`. Version numbers had drifted across `pyproject.toml` (`1.0.0`), `scraper.py` (`1.2.0`), and `rsssf/http.py` (`1.2`), CLI commands required long `python -m` invocations, and `main.py` hardcoded `HEADLESS = False` while omitting `raw_root` during RSSSF discovery.

**How the project did it:** Added `pytest-cov` to `[dependency-groups] dev`, configured coverage and CI steps, created `src/african_football/__init__.py` backed by `importlib.metadata.version()`, exposed a synchronous `main()` wrapper in `pipeline/run.py`, updated `main.py`, and added unit tests in `tests/unit/test_main.py`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `uv lock --check`, and the full unit test suite with `--cov=african_football`).

**Trade-offs:** `tests/unit/test_football_txt_to_json.py` skips locally when the Ruby `fbtok` gem is not installed and runs unconditionally in CI's `openfootball` job where Ruby 3.3 and `fbtok` are installed.

## December 2026: Enable expanded Ruff lint ruleset

**What happened:** Added `[tool.ruff.lint]` in `pyproject.toml` with `select = ["E", "F", "I", "B", "UP", "S", "PT"]` and `[tool.ruff.lint.isort]` (`combine-as-imports = true`). Resolved all findings across `src/`, `tools/`, and `tests/`, replacing 12 production `assert` checks with explicit `RuntimeError`/`ValueError` guards, adding explicit `strict=` arguments to `zip()` calls, fixing `re.split(..., maxsplit=1)` in `tools/format_matches.py`, simplifying a multi-statement `pytest.raises` block, and applying import sorting and Python 3.12 type-union upgrades.

**Why it was necessary:** Without `[tool.ruff.lint]`, CI enforced only Ruff's default `E4`/`E7`/`E9`/`F` checks and missed import drift, bugbear hazards, Bandit security checks, and production `assert` statements that `python -O` strips.

**How the project did it:** Fixed all `B`, `S`, `PT`, and production `S101` findings first, added targeted `# noqa` annotations for the two `LiteralString` SQL builders in `db/loader.py` (`S608`) and the non-cryptographic scrape delay jitter in `sources/soccerway/adapter.py` (`S311`), applied `I` and `UP` autofixes, and enabled the ruleset in `pyproject.toml` with test-only ignores (`S101`, `S603`, `S608`, `PT011`, `PT018`).

**Verification:** All CI checks pass (`ruff format --check .`, `ruff check .`, `basedpyright`, `sqlfluff`, and the full unit test suite).

**Trade-offs:** `E501` stays ignored because `ruff format` manages line wrapping, and `tests/**` ignores pytest/Bandit noise (`S101`, `S603`, `S608`, `PT011`, `PT018`) so production security checks stay strict without noisy test annotations.

## December 2026: Replace os.chdir with explicit ProjectPaths

**What happened:** Added a frozen `ProjectPaths` dataclass in `src/african_football/config/paths.py`, threaded optional `paths: ProjectPaths | None = None` through `pipeline/run.py` and `pipeline/airflow_tasks.py`, and replaced `project_dir()` (`os.chdir`) with `project_paths()` in `airflow/dags/african_football_pipeline.py`.

**Why it was necessary:** Changing the process working directory with `os.chdir()` mutated global state across threads and made Airflow tasks depend on implicit relative paths (`config/`, `data/`). Explicit `ProjectPaths` make `league_codes()`, `run_one_league()`, and `run_league()` safe to invoke from any working directory without mutating `Path.cwd()`.

**How the project did it:** Created `ProjectPaths` with `from_env()` and properties for `leagues_file`, `canonical_teams_dir`, `raw_sources_dir`, `json_dir`, `submission_dir`, and `logs_dir`. Added `canonical_dir` to `sync_league_teams()` and `paths` to `run_league()`, replaced `project_dir()` with `project_paths()` in `airflow_tasks.py` and the DAG, and added CWD-invariance unit tests in `test_airflow_tasks.py` and `test_pipeline_run.py`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest tests/unit/test_airflow_tasks.py`, `pytest tests/unit/test_pipeline_run.py`, and the full unit test suite including the Airflow DagBag parse test).

**Trade-offs:** Callers that omit `paths` continue using the default relative paths so existing CLI commands and tests require no changes.

## December 2026: Share one Playwright browser per league and bound match-page cache

**What happened:** Added an optional `browser: Browser | None = None` parameter to `SeasonDiscoverer`, `SoccerwayAdapter`, `FootballScraper`, `scrape_season()`, and `discover_all()`. Updated `pipeline/run.py` (`run_league()`) to launch one Chromium browser per Soccerway league and share it across discovery and all seasons. Cleared `SoccerwayAdapter._match_pages` at the start of `fetch()` and after `parse()` completes.

**Why it was necessary:** Previously, a multi-season Soccerway league launched a separate Chromium process for `SeasonDiscoverer` and for every season's `FootballScraper`, adding startup overhead and memory churn. `SoccerwayAdapter.discover_seasons()` also spawned a second nested browser, and `SoccerwayAdapter._match_pages` retained parsed match pages indefinitely across seasons.

**How the project did it:** Tracked browser ownership (`_owns_browser`) in `SeasonDiscoverer` and `SoccerwayAdapter` so shared browsers stay open on `__aexit__`. Added a `_shared_browser()` async context manager in `pipeline/run.py` that yields `None` for RSSSF-only leagues or launch failures, and checked `browser.is_connected()` in `scrape_season()` so retries fall back to a fresh browser if Chromium disconnects. Added unit tests in `tests/unit/test_browser_sharing.py`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest tests/unit/test_browser_sharing.py`, and the full unit test suite).

**Trade-offs:** Keeping one Chromium process open across all seasons of a league reduces process churn; if Chromium crashes mid-league, `is_connected()` detects it and falls back to launching a fresh browser for subsequent attempts.

## December 2026: Install locked dependencies in Airflow Docker image and pin workflow actions

**What happened:** Updated `airflow/Dockerfile` to export locked runtime dependencies and hashes from `uv.lock` before installing the package. Pinned every third-party GitHub Action across `.github/workflows/ci.yml`, `.github/workflows/weekly-pipeline.yml`, and `.github/workflows/openfootball-pr.yml` to a 40-character commit SHA. Sanitized `inputs.league` before embedding it in the uploaded artifact name in `openfootball-pr.yml`.

**Why it was necessary:** `airflow/Dockerfile` previously copied `uv.lock` but ran unpinned `pip install --no-cache-dir .`, allowing PyPI upgrades to drift away from tested versions and Playwright browser binaries. Pinning third-party GitHub Actions to commit SHAs protects CI runs if an upstream version tag is moved. Sanitizing `inputs.league` prevents spaces or invalid characters in a manual dispatch from breaking the artifact name.

**How the project did it:** Copied `uv` from `ghcr.io/astral-sh/uv:0.13.12` into `airflow/Dockerfile`, ran `uv export --frozen --no-dev --no-emit-project`, and installed packages with `pip install --no-cache-dir --require-hashes --no-deps` followed by `pip install --no-cache-dir --no-deps .`. Resolved each workflow tag to its commit SHA with an inline version comment, computed a sanitized `artifact_league` output in `openfootball-pr.yml`, and added regression tests in `tests/unit/test_scheduled.py`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest tests/unit/test_scheduled.py`, and the full unit test suite).

**Trade-offs:** Upgrading a GitHub Action now requires updating its commit SHA alongside its comment, and `airflow/Dockerfile` pulls the pinned `uv` binary image during builds.

## December 2026: Fix parser, submission pruning, and match-pairing edge cases

**What happened:** Guarded Soccerway kickoff date and time parsing against `ValueError`, disambiguated duplicate stage names on Soccerway standings pages, gave new bracketed RSSSF result notes priority over unclosed earlier notes, pruned stale local `.txt` files in `write_submission()`, and collapsed `season_links` chains and shared targets in `match_pairs.fixture_rows()`.

**Why it was necessary:** Malformed Soccerway kickoff strings raised unhandled `ValueError` exceptions and aborted season scrapes. Pages with two unnamed `"Team"` standings tables collided on `UNIQUE (season_id, source, stage, row_number)`. An unclosed `[` note on RSSSF could swallow a later `[awarded]` or `[pen]` match note. Local `write_submission()` runs left behind removed or relabeled `.txt` files. Multiple `season_links` rows targeting the same `season_id_b` caused join fan-out in `fixture_rows()`.

**How the project did it:** Wrapped `datetime.strptime()` and `time()` in `sources/soccerway/parser.py`, tracked used stage names in `sources/soccerway/standings.py`, checked `rest.startswith("[")` before `open_note` in `sources/rsssf/parser.py`, unlinked obsolete `*.txt` files after writing in `pipeline/submission.py`, and replaced the direct `LEFT JOIN season_links` in `db/match_pairs.py` with a recursive `link_root` → `canonical_link` CTE. Added unit and PostgreSQL integration tests.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`), plus all unit and PostgreSQL integration tests against local PostgreSQL 18.

**Trade-offs:** Duplicate standings tables on the same page receive a ` (2)` suffix instead of colliding in the database, preserving both tables without dropping rows.

## December 2026: Fix standalone CLI scripts in tools/

**What happened:** Fixed direct CLI imports in `tools/extract_teams.py`, `tools/merge_teams.py`, and `tools/format_matches.py`. Updated `tools/merge_teams.py` to skip its own generated files (`all_teams.txt`, `all_teams_with_stats.txt`), ignore `#` comment lines, and suppress success output on `OSError`. Updated `tools/extract_teams.py` to skip Football.TXT `▪` round headers and keep two-letter club names (`AS`, `US`).

**Why it was necessary:** Running `uv run python tools/<script>.py` failed with `ModuleNotFoundError: No module named 'tools'` because direct script execution puts `tools/` on `sys.path[0]` instead of the repository root. On a second run, `merge_teams.py` read its own `all_teams.txt` and `all_teams_with_stats.txt` outputs back as season inputs and included `#` comment headers as team names. `extract_teams.py` did not skip `▪` headings from Football.TXT exports and dropped valid two-character team names.

**How the project did it:** Inserted the repository root into `sys.path` before importing `tools.shared` in all three scripts. Added `season_team_files()` and `_GENERATED_FILES` in `tools/merge_teams.py`, filtered `#` lines in `read_teams_from_file()`, and moved success prints inside `try:` blocks in `merge_teams.py` and `format_matches.py`. Updated `extract_teams_from_file()` to skip stripped lines starting with `▪` and to keep any non-empty team name. Added unit tests in `tests/unit/test_tools.py`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest tests/unit/test_tools.py`, and the full unit test suite).

**Trade-offs:** The three scripts adjust `sys.path` at import time so both `uv run python tools/<script>.py` and `import tools.<script>` work across Windows, macOS, and Linux without packaging `tools/` into the main wheel.

## December 2026: Split RSSSF parser into patterns, competitions, and parser modules

**What happened:** Split `src/african_football/sources/rsssf/parser.py` (1,494 lines) into three cohesive modules: `patterns.py` (regex constants, text cleaners, and line classifiers), `competitions.py` (competition splitting and top-league selection), and `parser.py` (line parsing, date windows, and `SourceMatch` conversion, ~692 lines). Re-exported the public symbols from `parser.py` for backwards compatibility and updated `tables.py` and `adapter.py` to import directly from `patterns.py` and `competitions.py`.

**Why it was necessary:** At 1,494 lines, `parser.py` combined four distinct concerns in one file, and `tables.py` had to import private regex constants and competition helpers from `parser.py`. Separating the modules establishes a clean dependency order (`patterns` → `competitions` → `tables` and `parser`) with no behavior change.

**How the project did it:** Extracted the regex vocabulary, `_month()`, `_clean()`, `_clean_line()`, and line classifiers into `sources/rsssf/patterns.py`. Extracted `Competition`, `LeagueChoice`, `split_competitions()`, `choose_league()`, and `top_league()` into `sources/rsssf/competitions.py`. Kept public re-exports in `parser.py`, updated imports in `tables.py` and `adapter.py`, and updated `README.md` and `src/african_football/sources/rsssf/README.md`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, and the full unit test suite including all 346 RSSSF tests).

**Trade-offs:** `parser.py` keeps thin re-exports of competition types and functions so existing callers and tests do not need import changes.

## December 2026: Harden GitHub Actions workflows and hash raw-store cache keys

**What happened:** Replaced inline tokens in GitHub remote URLs with scoped `GIT_CONFIG_*` `http.extraheader` credentials in `.github/workflows/weekly-pipeline.yml` and `.github/workflows/openfootball-pr.yml`. Changed the raw-store cache key in `weekly-pipeline.yml` from `github.run_id` to a SHA-256 hash of the league's `manifest.json` files. Scoped `DATABASE_URL` to only the database jobs (`prepare`, `league`, `report`) and hardened shell scripts (`jq --arg`, `set -euo pipefail`, temp-dir cleanup trap).

**Why it was necessary:** Embedding tokens in `https://x-access-token:...@github.com` exposed them in process arguments, error traces, and `.git/config`. Keying caches on `github.run_id` uploaded 49 new caches every week even when no pages changed, accelerating eviction under GitHub's 10 GB cache limit. Top-level `env: DATABASE_URL` also exposed the database secret to `keep-cache`, which never connects to PostgreSQL.

**How the project did it:** Exported `GIT_CONFIG_COUNT=1` with a repo-scoped `http.<url>.extraheader` and `::add-mask::` in both workflows. Added a `Hash the raw store` step before `Save the raw store` in `weekly-pipeline.yml` and skipped cache upload when `cache-matched-key` already matches. Moved `DATABASE_URL` into `prepare`, `league`, and `report`, switched `openfootball-pr.yml` to `jq --arg` and `while IFS= read -r`, and added regression assertions in `tests/unit/test_scheduled.py`.

**Verification:** All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest tests/unit/test_scheduled.py`, and full unit suite).

**Trade-offs:** The first run after this change saves one content-hashed cache per league (restoring seamlessly from the previous `raw-<code>-` cache via `restore-keys`), after which unchanged leagues skip cache uploads entirely.

## December 2026: RawStore hardening, clock-skew-free page counts, and file_saver fixes

**What happened:** Hardened `RawStore` (`sources/raw_store.py`) with strict path containment in `save()` and `load()`, atomic `.gz` writes, and a `pages_saved` counter. Updated `RunRecorder.load()` and `FootballScraper.scrape()` to record `pages_fetched` from `store.pages_saved`. Fixed `file_saver.py` to exclude `scraped_at` and `checksum` from `_compute_checksum()`, sort `None` values and `DD.MM.YYYY` dates safely, avoid mutating caller data, and propagate `OSError`.

**Why it was necessary:** `RawStore.save()` missed backslash and Windows drive paths, `RawStore.load()` did not validate `document.path`, and `.gz` writes were non-atomic. `RunRecorder.load()` previously compared Python `doc.fetched_at` against PostgreSQL `started_at`, which breaks under clock skew between host and Neon. In `file_saver.py`, `scraped_at` changed the CDC checksum on every run, `None` dates caused `TypeError` during sorting, `DD.MM.YYYY` dates sorted alphabetically in `save_txt()`, and `OSError` was swallowed silently.

**How the project did it:** Added `_resolve_safe_path()` and `.tmp` + `replace()` writes in `sources/raw_store.py`, plus `self.pages_saved`. Added optional `pages_fetched: int | None = None` to `RunRecorder.load()` and passed `store.pages_saved` from `FootballScraper.scrape()`. Updated `utils/file_saver.py` to deep-copy data, filter `_VOLATILE_CHECKSUM_KEYS`, sort dates via `_date_sort_key()`, and let `OSError` propagate. Added unit and PostgreSQL integration tests.

**Verification:** Ran `test_raw_store.py`, `test_file_saver.py`, `test_loader.py`, and the full CI suite (`ruff`, `basedpyright`, `sqlfluff`, `pytest`) against local PostgreSQL 18.

**Trade-offs:** Callers of `save_json()` and `save_txt()` now receive `OSError` on failed writes instead of a silent stdout message.

## December 2026: Locale-independent OpenFootball dates and runtime reliability fixes

**What happened:** Replaced locale-dependent `strftime("%a %b")` dates in `exports/football_txt.py` with fixed English abbreviations and allowed Unicode country letters in `_HEADING_STAGE`. Aligned the CLI failure check in `pipeline/run.py` with `airflow_tasks.summarise()` when all seasons were skipped. Stopped `RsssfHttp` from retrying permanent 4xx errors (while keeping retries on 429 and 5xx). Qualified `PipelineLogger` filenames with the process ID and a unique suffix.

**Why it was necessary:** `strftime("%a %b")` produced non-English dates on non-English OS locales, breaking OpenFootball parsing. `_HEADING_STAGE` matched only ASCII letters, missing headings such as `"Côte d'Ivoire 2019/20"`. `pipeline/run.py` exited with status `1` on a partial discovery error even when all seasons from the other source were already skipped. `RsssfHttp` retried permanent 4xx responses for 8 minutes because `HTTPError` inherits from `RequestException`. Concurrent Airflow workers starting in the same second overwrote each other's `PipelineLogger` files.

**How the project did it:** Added English `_WEEKDAYS` and `_MONTHS` tuples and Unicode letter matching to `exports/football_txt.py`. Added `_has_failures()` with `and not r.skipped` in `pipeline/run.py`. Added `RsssfClientError` (parent of `RsssfPageNotFound`) in `sources/rsssf/http.py` so non-429 4xx responses fail fast. Added `os.getpid()` and a 6-character hex suffix to `PipelineLogger.log_file` in `utils/logger.py`. Added unit tests for all four fixes.

**Verification:** Ran targeted unit tests (`test_football_txt.py`, `test_pipeline_run.py`, `test_rsssf_http.py`, `test_logger.py`) and the full CI suite (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** Log filenames in `logs/` now include PID and a 6-character suffix (`pipeline_YYYYMMDD_HHMMSS_<pid>_<hex>.log`), making them slightly longer in exchange for collision-free concurrent runs.

## December 2026: Sync canonical teams once per league and allow safe renames

**What happened:** Moved `sync_teams()` out of per-season `FootballScraper.scrape()` into a once-per-league `sync_league_teams()` call at the start of `run_league()` and before the season loop in `main.py`. Updated `sync_teams()` in `db/teams.py` to update `teams.canonical_name` when no league outside the current sync references that slug in `team_aliases`.

**Why it was necessary:** Running `sync_teams()` inside `FootballScraper.scrape()` replaced all league aliases, re-resolved `source_matches` for every season, and refreshed `season_coverage` for every season on each scraped season and retry (quadratic work across a multi-season league). It also skipped syncing updated canonical files when all seasons of a league were already done. In addition, `sync_teams()` rejected every `canonical_name` change even when no other league used the slug, blocking typo fixes without manual SQL.

**How the project did it:** Added `sync_league_teams()` to `pipeline/run.py`, called it once at the start of `run_league()` and once per selected league in `main.py`, and removed the per-season sync from `scraping/scraper.py`. In `db/teams.py`, added an upfront check that leagues inside one `sync_teams()` call agree on each slug's canonical name, and allowed `UPDATE teams SET canonical_name` only when no league outside the synced set references that `team_id` in `team_aliases`. Added unit and PostgreSQL integration tests and updated decision 31 and `src/african_football/db/README.md`.

**Verification:** Ran `test_scraper_source.py`, `test_pipeline_run.py`, `test_teams.py` (23 passed), and the full test suite against local PostgreSQL 18. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** Callers that invoke `FootballScraper` directly outside `run_league()` or `main.py` must sync team files beforehand if they changed YAML files; `RunRecorder.load()` still resolves team IDs for the newly loaded run.

## December 2026: Hot lookup indexes and batched submission queries

**What happened:** Added migration `007_indexes.sql` with indexes on `source_matches (last_run_id)`, `collection_runs (season_id, source, status, run_id)` and `raw_documents (season_id, source)`. Replaced the per-run `RUN_COUNTS` loop in `submission_seasons()` with one `LAST_RUN_COUNTS` query per league, and updated `submission.main()` to reuse one PostgreSQL connection across all leagues.

**Why it was necessary:** Coverage, verification, reader and submission queries filtered `source_matches.last_run_id`, `collection_runs (season_id, source, status)` and `raw_documents (season_id, source)` without indexes. Also, `submission_seasons()` ran one `RUN_COUNTS` query for every season and source, and `submission.main()` opened a new database connection for each of the 49 leagues.

**How the project did it:** Added `src/african_football/db/migrations/007_indexes.sql` with plain `CREATE INDEX` statements so `migrate.py` applies it inside its migration transaction. Replaced `LAST_RUNS` and the `RUN_COUNTS` loop in `pipeline/submission.py` with `LAST_RUN_COUNTS`, preserving the exact team-id counting rule. Added an optional `conn` parameter to `write_submission()` and opened one shared connection in `submission.main()`. Added database tests in `tests/integration/test_migrate.py` and `tests/integration/test_submission.py`.

**Verification:** Verified `007_indexes.sql` with `sqlfluff` and `test_migrate.py`, and ran `tests/integration/test_submission.py` plus the full test suite against local PostgreSQL 18. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** Adding three B-tree indexes adds minor write overhead during loads and a small amount of storage, in return for faster reads and fewer round trips during exports and verification.

## December 2026: Prevent goal double-counting and handle missing coverage in verification

**What happened:** `source_facts()` in `db/verification.py` now aggregates match counts and goal sums before joining `match_pairs`. `verify_league()` now upserts `season_coverage` with `INSERT ... ON CONFLICT (season_id) DO UPDATE ... WHERE season_coverage.status <> 'verified'`.

**Why it was necessary:** In `source_facts()`, `sum(r.home_goals + r.away_goals)` ran after `LEFT JOIN paired`. If one match appeared in two or more pairs, its goals were counted twice and `table_agrees()` failed falsely. In `verify_league()`, `UPDATE season_coverage` updated zero rows if `season_labels.py` had deleted the `season_coverage` row while keeping another source on that season.

**How the project did it:** Split the `matches` CTE in `source_facts()` into `match_totals` (no pair join) and `pair_counts` (joined to `paired`). Replaced `UPDATE season_coverage` in `verify_league()` with an upsert that keeps `WHERE season_coverage.status <> 'verified'`. Added two database integration tests in `tests/integration/test_verification.py` and updated `src/african_football/db/README.md`.

**Verification:** Ran `tests/integration/test_verification.py` and the full test suite against local PostgreSQL 18. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** None. Existing verified seasons still stay unchanged (`rowcount == 0`), and the `source_tables` join keeps `t.run_id = l.run_id` per decision 37.

## December 2026: Localhost port binding and safe mounts in Airflow Compose

**What happened:** Bound the Airflow API server (`8080`) and Flower (`5555`) ports in `airflow/docker-compose.yaml` to `127.0.0.1`. Mounted `../config` read-only (`:ro`), removed the recursive `chown -R` over `/opt/airflow/` in `airflow-init`, and applied `${AIRFLOW_UID:-50000}:0` to Airflow's shared folders and the top-level `/opt/airflow/project/data` directory.

**Why it was necessary:** Binding `"8080:8080"` and `"5555:5555"` exposed the Airflow UI (default credentials) and unauthenticated Flower on all network interfaces, unlike root `docker-compose.yaml` (`127.0.0.1:5433:5432`). Also, `airflow-init` ran `chown -R "${AIRFLOW_UID}:0" /opt/airflow/` as root. That walked into the mounted host `config/` and `data/` directories and failed to apply the `50000` default when `AIRFLOW_UID` was unset.

**How the project did it:** Prefixed the published ports of `airflow-apiserver` and `flower` with `127.0.0.1:`. Added `:ro` to the `../config` volume mount. Replaced the blanket `chown -R /opt/airflow/` with targeted ownership on `/opt/airflow/{logs,dags,plugins,config}` and non-recursive ownership on `/opt/airflow/project/data` using `${AIRFLOW_UID:-50000}:0`. Added a unit test in `tests/unit/test_airflow_tasks.py`.

**Verification:** `docker compose -f airflow/docker-compose.yaml config --quiet` passed. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** The Airflow UI and Flower are reachable only on localhost, matching the local Postgres container. Fresh clones without `data/` or `airflow/.env` still start cleanly because `airflow-init` sets the top-level `/opt/airflow/project/data` owner to `${AIRFLOW_UID:-50000}:0`.

## December 2026: Exact-only team matching in exports and same-team guard

**What happened:** `TeamNormalizer` now resolves team names by exact alias only, with the same key rule as PostgreSQL (`name_key()`). Unmatched names stay unchanged and go once per run to the review log with a case-insensitive suggestion. `canonical_matches()` and `normalise_team_names()` in `pipeline/submission.py` now raise `ValueError` if both sides of a match resolve to the same team.

**Why it was necessary:** [Decision 31](docs/decisions/0031-canonical-teams-in-the-database.md) stopped fuzzy matching in PostgreSQL because similar names belong to different clubs (`Jigawa` vs `Giwa`, `Jasper United` vs `Kwara United`). `TeamNormalizer.resolve()` still applied fuzzy matches down to `0.70` similarity during OpenFootball and JSON exports. Also, `canonical_matches()` used `model_copy(update=...)`, which skipped the Pydantic check that home and away teams differ. A collision could write `Team X v Team X` into a submission file. `TeamNormalizer` also ignored whitespace normalisation, kept inactive season-scoped teams as candidates, searched candidates with case sensitivity, logged repeated names on every match, and kept an unused `load_canonical_teams()` method.

**How the project did it:** Exported `name_key()` from `db/teams.py` and used it in `TeamNormalizer` for exact lookup, log deduplication, and case-insensitive suggestions. Removed automatic fuzzy substitution, `AUTO_APPLY_THRESHOLD`, and unused `load_canonical_teams()` from `utils/team_normalizer.py`. Excluded teams without active entries for the season from review suggestions. Added a `name_key(home) == name_key(away)` check that raises `ValueError` in `canonical_matches()` and `normalise_team_names()`. Updated unit tests, `README.md`, and decision 31.

**Verification:** Added unit tests in `tests/unit/test_team_normalizer.py` and `tests/unit/test_submission.py`. The tests cover whitespace exact matching, non-substitution of similar names, case-insensitive suggestions, log deduplication, season filtering, and `ValueError` on same-team collisions. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** Spelling variants not yet in `config/canonical_teams/` now stay as raw source names in exports instead of automatic rewrites. This matches the database rule and prevents silent wrong-club rewrites until a person adds the alias.

## December 2026: Expected match counts for twelve Covid-19 2019/2020 seasons

**What happened:** Added `expected_matches` for `"2019/2020"` to 12 leagues in `config/leagues.yaml`: `bw_pl` (160), `cm_e1` (253), `cg_l1` (156), `ls_pl` (129), `sc_pl` (133), `tg_cn` (140), `zm_sl` (243), `gn_l1` (94), `sz_pl` (125), `ci_l1` (140), `dz_l1` (172) and `ke_pl` (192).

**Why it was necessary:** Under [decision 44](docs/decisions/0044-incomplete-seasons.md), a season shortened by an official decision with a declared champion is complete when its matches agree with the final table. Without `expected_matches`, the pipeline expects `n × (n − 1)` matches and does not write submission files for these 12 seasons.

**How the project did it:** Verified each of the 12 RSSSF 2019/2020 pages against its table. Seven parsed final tables agreed directly (`cg_l1` and `sc_pl` include 2 and 1 promotion/relegation playoff matches). Five pages used the heading `Table at abandonment:` and were summed by hand: `gn_l1`, `sz_pl` and `ci_l1` agreed exactly; `dz_l1` (172 table vs 173 RSSSF after CAS overturned round 4) and `ke_pl` (192 table vs 203 RSSSF with expelled SoNy Sugar and playoff) use the table counts so Soccerway wins when complete and RSSSF still qualifies as fallback. Three seasons whose tables disagree (`rw_pl`, `ug_pl`, `cd_l1`) stay held back.

**Verification:** `load_leagues("config/leagues.yaml")` validates all 49 leagues with the 12 new overrides. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, `pytest`).

**Trade-offs:** `dz_l1` and `ke_pl` rely on `found >= expected` for submission when RSSSF is the chosen source (their RSSSF counts exceed the table counts because of the CAS-overturned match and expelled club). On `sc_pl` and `zm_sl`, RSSSF dates in June to August 2020 wrap into 2019 because the season crossed 12 months; Soccerway takes priority where complete.

## December 2026: Close the database connection during page fetches

**What happened:** `FootballScraper.scrape()` now closes its PostgreSQL connection before `source.fetch()` starts, and opens a new connection after `parse_tables()` finishes (or when a failure occurs). `RunRecorder.load()` and `RunRecorder.fail()` accept an optional `conn` argument.

**Why it was necessary:** A Soccerway scrape with halftime scores can run for 20 to 30 minutes. Before this change, `FootballScraper.scrape()` held one idle PostgreSQL connection open for the whole scrape. Neon suspends idle compute after 5 minutes, and firewalls drop idle TCP sockets. When `fetch()` ended, `recorder.load()` failed on the closed socket, and `_record_failure()` failed on the same closed socket, which left `collection_runs` in status `'running'`.

**How the project did it:** Added an optional `conn` keyword argument to `RunRecorder.load()` and `RunRecorder.fail()` in `db/loader.py`, with `self.conn` as the default so existing callers still work. Split `FootballScraper.scrape()` in `scraping/scraper.py` into two short connections: one for `sync_teams()` and `RunRecorder.start()`, and one after `parse_tables()` for `recorder.load()` and `read_season_matches()`. `_record_failure()` now opens a new connection for `recorder.fail()`.

**Verification:** Added 3 unit tests in `tests/unit/test_scraper_source.py` and 3 database integration tests in `tests/integration/test_loader.py` that verify zero open connections during `fetch()`, failure recording on a new connection, and `RunRecorder` reuse across connections. Ruff, basedpyright and pytest pass.

**Trade-offs:** Each season scrape opens two short database connections in place of one long connection. One extra handshake per season takes a few milliseconds and removes idle-disconnect failures on Neon.

## December 2026: Current architecture, clone URL and CI jobs in the documentation

**What happened:** Updated `README.md` with the current repository URL (`korex-f/african-football-pipeline`), the full Architecture tree and the current Data Flow diagram. Added the `openfootball` CI job and the `fbtok` version rule to `docs/development.md`.

**Why it was necessary:** The clone URL in `README.md` still showed an old GitHub account (`idrisakorede`). The Architecture tree and Data Flow diagram in `README.md` did not show `sources/soccerway/standings.py`, `airflow/.env.example`, `data/submission/`, migrations `003` to `006`, or most modules of `db/` and `pipeline/`. `docs/development.md` listed only two CI jobs (`lint` and `test`) and omitted `openfootball`.

**How the project did it:** Corrected the `git clone` URL in `README.md`, added the missing modules, migrations and data folders to the Architecture tree, and updated the Data Flow diagram to show discovery, `SourceManager`, PostgreSQL, checks and exports. Updated the CI table, explanation and version rules in `docs/development.md`.

**Verification:** Checked every path in the Architecture tree against the repository files. Verified all pre-commit hooks pass.

**Trade-offs:** None. The change is documentation only.

## December 2026: Canonical teams file for the Nigeria National League

**What happened:** Added `config/canonical_teams/nigeria_nnl.yaml` with an empty `teams` list. All 49 leagues in `config/leagues.yaml` now have a canonical teams file.

**Why it was necessary:** The Nigeria National League (`nnl`) was the only league of 49 without a file in `config/canonical_teams/`. The NNL has no RSSSF data yet, thus no scraped team names are in the database yet.

**How the project did it:** Added `config/canonical_teams/nigeria_nnl.yaml` with `teams: []` and instructions to add clubs after NNL runs with `python -m african_football.db.teams review nnl`. Clubs that also played in the NPFL must use the exact slug and canonical name from `config/canonical_teams/nigeria_npfl.yaml`.

**Verification:** `read_team_files(load_leagues("config/leagues.yaml"))` reads all 49 canonical teams files without errors. `tests/unit/test_teams_files.py`, `tests/unit/test_team_normalizer.py` and all pre-commit checks pass.

**Trade-offs:** The file starts empty so the repository has no unverified club names or slugs. Teams go into the file from real scraped data.

## December 2026: Example settings file and environment fix for Airflow

**What happened:** `airflow/.env.example` gives the local settings for Airflow. In `airflow/docker-compose.yaml`, `AIRFLOW__API_AUTH__JWT_SECRET` and `AIRFLOW__API_AUTH__JWT_ISSUER` now have the correct spelling (`L`, not `l`), and `AIRFLOW__CORE__FERNET_KEY` reads `FERNET_KEY`.

**Why it was necessary:** `airflow/docker-compose.yaml` reads settings from `airflow/.env`, but the repository had no example file for it. Two lines in `airflow/docker-compose.yaml` had `AIRFlOW` (with a lower-case `l`) in place of `AIRFLOW`. `AIRFLOW__CORE__FERNET_KEY` had a fixed empty value `''`. Thus, Airflow ignored those three variables in `airflow/.env` and used the default values.

**How the project did it:** Added `airflow/.env.example` with the local settings for `airflow/docker-compose.yaml`. Corrected the two JWT variable names in `airflow/docker-compose.yaml`, and set `AIRFLOW__CORE__FERNET_KEY` to `${FERNET_KEY:-}`.

**Verification:** PyYAML reads `airflow/docker-compose.yaml` without errors. `tests/unit/test_airflow_tasks.py` (13 tests) and all pre-commit checks pass.

**Trade-offs:** None. Without `airflow/.env`, Airflow keeps the same default values. With `airflow/.env`, Airflow now reads the values in the file.

## December 2026: The Neon database in the documentation

**What happened:** The README names Neon in the Tech Stack, and links to a new section "The Neon database" in `docs/database.md`.

**Why it was necessary:** The weekly run writes to a Neon database, but the README gave Neon only in two sentences. The documentation did not tell how to see the Neon data, or how to keep the tests away from Neon.

**How the project did it:** A Tech Stack row for Neon; a section in `docs/database.md` with what, why and how: the setup (decision 46), one database for each place, the connection string out of files, `psql` from the database container, and a copy of the Neon data to the local database.

**Verification:** The links and the anchors open the correct sections. All CI checks pass.

**Trade-offs:** None. The change is documentation only.

## December 2026: The RSSSF page title gives the label of a season over two years

**What happened:** The RSSSF discovery reads the title of each season page with one year. If the title gives the year before and the year of the label ('2018' and "Botswana 2017/18"), the label becomes '2017/2018'. After the discovery, the run removes the RSSSF data of the old label from the database. See [decision 54](docs/decisions/0054-rsssf-labels-from-the-page-title.md).

**Why it was necessary:** 344 seasons of 29 leagues had a label of one year for a season over two years. Their files had the wrong names (`2018_bw1.txt` for the season 2017/18), and one season could get two files (Uganda `2022-23_ug1.txt` and `2023_ug1.txt`).

**How the project did it:** `_needs_title()` and `_title_record()` in the RSSSF adapter; the raw store keeps the pages that the discovery reads. `remove_old_labels()` in `db/season_labels.py`, called by `run_league()`. Two keys of the configuration moved to the new labels (NPFL `expected_matches`, an Ivory Coast alias).

**Verification:** All 47 lists of champions, before and after: 344 labels changed, no season lost, no two seasons with one label. A local run of NPFL 2022/2023: the old row was removed, RSSSF and Soccerway are in one season row, and the file is `2022-23_ng1.txt`. New unit and database tests. All CI checks pass.

**Trade-offs:** The first weekly run after the change runs the seasons with a new label again. The branches of the fork with old file names must be deleted by hand.

## December 2026: DR Congo Linafoot

**What happened:** A new league, DR Congo Linafoot (`cd_l1`, `cd1`), with RSSSF and Soccerway. 6 seasons get a submission file. `leagues.yaml` has `rsssf_labels`: the label of a season when the RSSSF list gives another label. The RSSSF parser reads an anchor in a competition heading. See [decision 53](docs/decisions/0053-dr-congo-linafoot.md).

**Why it was necessary:** Roadmap step 7. The DR Congo list gives the seasons from 2014 by their last year, and links each season page with an anchor in the heading of the league. Without the changes, DR Congo gave 1 complete season, with a wrong file name.

**How the project did it:** `rsssf_labels` in the model, the config loader and the RSSSF adapter; `anchored_page()` in the parser; the country spelling in `heading_title()`; a team file of 69 clubs from the names of the two sources, paired by match date and score. A season that the league shortened by an official decision, with a champion, gets a file (decision 44).

**Verification:** The 205 anchored pages of the RSSSF survey, before and after: in `leagues.yaml`, only Djibouti 2017 to 2019 changed, and these seasons are now in `incomplete_seasons`. The headings of all 49 leagues: only DR Congo changed. A local run: 2,337 match pairs, 2020/21 verified, the 6 files pass fbquick. All CI checks pass.

**Trade-offs:** 2019/20 (COVID-19, a champion) has no file yet: RSSSF has 182 results, the final table 176 matches. `rsssf_labels` needs a new line each year.

## December 2026: RSSSF season links with the season in bold

**What happened:** The reader of the RSSSF lists of champions (`sources/rsssf/index.py`) reads a season link with the season in bold: `<a href="zaire98.html"><b>1998</b></a>`. See [decision 28](docs/decisions/0028-index-line-forms.md).

**Why it was necessary:** Roadmap step 7 adds DR Congo Linafoot. Its list of champions gives this form from 1998. The reader found 15 seasons (1964–1997), not 45 (1964–2026).

**How the project did it:** The pattern of a season line accepts `<b>` and `</b>` around the text of the link.

**Verification:** All 47 index pages of `leagues.yaml`, before and after: the same entries. The DR Congo page is a new fixture: 45 seasons, 1964 to 2026. 3 new unit tests. All CI checks pass.

**Trade-offs:** None.

## December 2026: Branch names keep the letters with an accent

**What happened:** `branch_name()` of `pipeline/openfootball_prepare.py` changes a letter with an accent to the letter without the accent. "Moçambola" gives `add-mocambola-…`, not `add-mo-ambola-…`. See [decision 51](docs/decisions/0051-openfootball-auto-prepare.md).

**Why it was necessary:** The weekly run of 15 December 2026 prepared 59 branches. The names of three branches had a hyphen in place of a letter: `add-mali-premi-re-division-2004-2026`, `add-mo-ambola-1980-2015` and `add-mo-ambola-2016-2024`.

**How the project did it:** Unicode NFKD splits a letter with an accent into the letter and a combining mark. The ASCII encoding with `ignore` removes the mark. Then the old rule changes each other character to a hyphen.

**Verification:** 3 new unit tests (Moçambola, Mali Première Division, Ghana Premier League). All CI checks pass.

**Trade-offs:** The three old branches stay in the fork until a person deletes them. Then the next run prepares them again with the correct names.

## December 2026: The export reads the team files with the reader of the database

**What happened:** `TeamNormalizer` now reads a file of canonical teams with `parse_team_file()` of `db/teams.py`, and gets the start year of the season. See [decision 34](docs/decisions/0034-season-scoped-aliases.md).

**Why it was necessary:** The weekly run of 14 December 2026 failed for 6 leagues (Ivory Coast, Malawi, Mozambique, South Africa, Zambia, Zimbabwe). Their files have an empty `aliases` or an alias for some seasons only. The database sync accepted the files, but the export had its own reader, and it stopped after the seasons were loaded.

**How the project did it:** `TeamNormalizer._load()` uses `parse_team_file()` and `alias_rows()`. With a season, a name for other seasons is not used. `normalise_team_names()` and `canonical_matches()` give the season.

**Verification:** All 47 team files load (no season, 1985, 2020). 2 new unit tests: an empty alias list, and a dated alias that gives the club of the season. All CI checks pass.

**Trade-offs:** None. The two readers cannot disagree again.

## December 2026: Wrong home teams and repeated lines of RSSSF

**What happened:** `leagues.yaml` has `swapped_matches`: the matches that RSSSF gives with the wrong home team. The first is NPFL 2020/2021, 9 May 2021: now Enugu Rangers 2-0 Enyimba. A result line that a page gives two times is now one match: Nigeria 2004 has 306 matches, not 308. See [decision 52](docs/decisions/0052-swapped-and-repeated-matches.md).

**Why it was necessary:** A team is at home one time against each opponent in a double round-robin. RSSSF had Enyimba at home two times against Enugu Rangers.

**How the project did it:** `swap_teams()` and `drop_repeated()` in `sources/rsssf/parser.py`. An entry needs a reason, and an entry that finds no match gives a warning.

**Verification:** The 99 stored RSSSF pages, before and after: only these two seasons changed. 7 new unit tests. All CI checks pass.

**Trade-offs:** The swap is not automatic: a double home fixture does not show which of the two matches is wrong.

## December 2026: "Regular Season" for a stage with the name of the RSSSF page

**What happened:** A stage with the name of the RSSSF page heading (a country and a season, for example `Egypt 2008/09`) is now `Regular Season` in the submission files. See [decision 47](docs/decisions/0047-openfootball-format.md).

**Why it was necessary:** In a season with more than one stage, the round lines show the stage name. Egypt 2008/2009 had `▪ Egypt 2008/09, Matchday 1`: the stage name was the page heading, not a stage.

**How the project did it:** `stage_name()` in `exports/football_txt.py` with a regular expression, applied when the writer puts the matches into stages.

**Verification:** 2 new unit tests. The 63 files of the three leagues, written again from the local database: only Egypt 2008/2009 changed, and all pass `fbquick`. All CI checks pass.

**Trade-offs:** The rule uses the form of the name, not the page. A real stage with the name of a country and a year would also change; no stage of the three leagues has such a name.

## December 2026: The weekly run prepares the OpenFootball branches

**What happened:** After each good weekly run, the workflow `Prepare OpenFootball PR` makes a branch in the fork of openfootball/world for each league with NEW seasons, at most 15 seasons for each branch. A season in an open pull request of the owner, or on a branch `add-*` of the fork, is not taken again. Without the secret `OPENFOOTBALL_TOKEN`, the workflow does nothing. A person still opens each pull request. See [decision 51](docs/decisions/0051-openfootball-auto-prepare.md).

**Why it was necessary:** The comparison knows only the merged files of openfootball/world. A season in an open pull request was still NEW, and a second preparation could send it again. A manual start for each league was work that the pipeline can do.

**How the project did it:** The workflow reads the open pull requests and the branches of the fork with `gh api` and gives their files to `openfootball_prepare.py` (`--pending`, `--max`). It loops over the leagues and parts. The weekly run calls it with `workflow_call`.

**Verification:** With the real submitted files (43), no branch; with none, 4 branches (Egypt divided into 15 and 8). 4 new unit tests. `actionlint` is clean. All CI checks pass.

Also: the description of a pull request lists the stages of each season with more than one stage (Egypt 2013/2014: 22 teams in two groups, thus 227 matches and not 462).

**Trade-offs:** A branch of a closed pull request keeps its seasons "submitted" until it is deleted.

## December 2026: An awarded Soccerway match keeps its date

**What happened:** A Soccerway results row without the year (`03.04. 15:00`, the form of the rows of the current season) now gives a date and a time. The year comes from the season label; in a season over two years, it is the year that puts the date nearest to the row above.

**Why it was necessary:** The pipeline gets the date from the match page, and an awarded match has no match page. The fallback read only `dd.mm.yyyy`. Thus the 7 awarded matches against Hohoe United (Ghana 2025/2026, 3-0 each, from round 28) had no date, and the submission file had them only as `# No date` comment lines: OpenFootball would not read them.

**How the project did it:** `row_datetime()` in `sources/soccerway/parser.py` reads both forms. `to_source_match()` uses it if there is no kick-off from a match page, with the new argument `near`. The adapter gives the date of the row above.

**Verification:** The stored results page of Ghana 2025/2026 gives 306 matches with a date (before: 299); the 7 awarded matches get 3 April to 23 May 2026, the same dates as RSSSF (round 34: RSSSF 24 May). 10 new unit tests. All CI checks pass.

**Trade-offs:** The year of a short date is a calculation; RSSSF and the comparison of decision 49 show a wrong year.

**The rule for a date that is not the same in two sources:** the date of Soccerway. A season file has the matches of one source, the first complete source in `SOURCE_PRIORITY` (decisions 39 and 42), and Soccerway is first. Thus a file of a season with a complete Soccerway source has only Soccerway dates (Ghana 2025/2026, round 34: 23 May, not the 24 May of RSSSF). RSSSF dates are only in the files of seasons without a complete Soccerway source. A correction to openfootball/world for a date difference (decision 49) uses the Soccerway date.

## December 2026: A workflow prepares the OpenFootball pull request

**What happened:** The manual workflow `Prepare OpenFootball PR` puts the NEW seasons of one league on a branch of the fork of openfootball/world, and shows the link, the title and the description of the pull request. A person examines the branch and opens the pull request. See [decision 50](docs/decisions/0050-openfootball-pr-workflow.md).

**Why it was necessary:** The submission must need no hand work, but a pull request to a project of other people needs a person to examine it.

**How the project did it:** `pipeline/openfootball_prepare.py` takes the NEW seasons from `COMPARISON.json` (now also written by the weekly comparison), copies the files and writes the texts in the form of the earlier pull requests. The workflow clones openfootball/world, commits, and pushes to the fork with the secret `OPENFOOTBALL_TOKEN`.

**Verification:** The live data gives Ghana 15, NPFL 5 and Egypt 23 NEW seasons with their texts. The push commands ran against a local fork. 8 new unit tests. `actionlint` is clean. All CI checks pass.

**Trade-offs:** The setup needs a token, which expires. A large pull request can be divided with the input `seasons`.

## December 2026: The weekly run compares the files with openfootball/world

**What happened:** Each weekly run writes `COMPARISON.md` to the branch `submission-files`. It gives a status for each season: NEW (not in openfootball/world), SAME, DIFFERENT (with the numbers and examples of the differences), or ONLY OPENFOOTBALL. A season with another file name in openfootball/world (`2015_ng1.txt` and `2014-15_ng1.txt`) is paired, and the report gives the OpenFootball name. See [decision 49](docs/decisions/0049-openfootball-comparison.md).

**Why it was necessary:** A submission must send only new seasons, with the file names of openfootball/world. A difference can show an error on one of the two sides.

**How the project did it:** `scripts/football_txt_to_json.rb` reads both sides with the parser of OpenFootball. `pipeline/openfootball_compare.py` finds the team names of the other side from the results, pairs the matches, and writes the report.

**Verification:** The live data: 44 NEW, 8 SAME, 12 DIFFERENT, 4 ONLY OPENFOOTBALL; five NPFL seasons pair with another file name. 11 new unit tests. `actionlint` is clean. All CI checks pass.

**Trade-offs:** The thresholds are a choice. The report does not decide which side is correct. `COMPARISON.md` changes when openfootball/world changes.

## December 2026: The parser of OpenFootball checks the files automatically

**What happened:** The CI checks sample Football.TXT files with the parser of OpenFootball (`fbtok` 0.9.1). The weekly run checks all the real submission files before the commit to the branch `submission-files`; a failed file stops the commit and fails the run. See [decision 48](docs/decisions/0048-openfootball-parser-check.md).

**Why it was necessary:** OpenFootball reads the files with this parser. The first manual check found 5 files with parse errors; a manual check is easy to forget.

**How the project did it:** `scripts/check_football_txt.sh` runs `fbquick` on each file and compares its match count with `# Matches`. `scripts/write_football_txt_samples.py` writes samples with each form for the CI. Both workflows install Ruby and the gem.

**Verification:** The samples pass, a broken sample fails, and the 63 real files pass. `actionlint` is clean. 2 new unit tests. All CI checks pass.

**Trade-offs:** The gem version is fixed. A failed check holds back all the files of the run from the branch. Ruby adds approximately 1 minute.

## December 2026: The submission files have the OpenFootball format

**What happened:** The submission files have the form of the files in openfootball/world: `= Ghana | Premier League 2017`, a `# Date` and `# Source` header, `▪ Matchday 1`, date lines as `Sun Feb 12 2017`, `[awarded]`, and aligned columns. A match without a date is a `# No date` comment line. A team name has no brackets (`Olympic Club Alexandria`). See [decision 47](docs/decisions/0047-openfootball-format.md).

**Why it was necessary:** The submission goes to openfootball/world, and files in another form need a maintainer to change each file. The old form also sorted the dates of a round as text (01.03 before 12.02) and always reversed the stages (Egypt 2024/2025 started with the relegation playoff).

**How the project did it:** A new writer, `exports/football_txt.py`, reads the `SourceMatch` records and gives the text of a season. `pipeline/submission.py` adds the canonical team names and the source pages, and writes the text.

**Verification:** 13 new unit tests. An export from a copy of the live database gave 63 files; Ghana 2017 has the same header as the file in openfootball/world. The OpenFootball parser (`fbtok`) reads all 63 files without errors, with the same match counts and dates. All CI checks pass.

**Trade-offs:** 10 old matches without a date are only comments. The stage names come from the source. The parser check is manual (the CI has no Ruby).

## December 2026: A free weekly run on GitHub Actions

**What happened:** A new workflow `weekly-pipeline.yml` runs all the leagues of `leagues.yaml` each Monday on GitHub Actions, with a free Neon PostgreSQL database (the secret `DATABASE_URL`). It exports the submission files from the database to an artifact and to the branch `submission-files`, and fails if a league failed. A manual run can choose leagues. See [decision 46](docs/decisions/0046-github-actions-weekly-run.md).

**Why it was necessary:** The goal is a pipeline that runs by itself. The Airflow DAG needs the local computer.

**How the project did it:** `pipeline/scheduled.py` is a command line over the Airflow task functions (`prepare`, `codes`, `league`, `report`). The workflow has a job for each league (4 at a time), keeps the raw store of each league in the Actions cache (a Thursday job keeps the caches), and commits the files only if they changed.

**Verification:** 10 unit tests; `actionlint` with shellcheck; the four commands ran against a copy of the database; the branch script ran against a test repository. All CI checks pass.

**Trade-offs:** Soccerway can refuse the GitHub computers (then RSSSF is used). The first loads of the 45 new leagues take some weekly runs. The free limits of Neon and of the GitHub cache apply.

## December 2026: The submission lines show only what the source gives

**What happened:** A match without a kick-off time from the source has no time in its TXT line (before: `15.00`). A submission file has only the played and awarded matches; each other match is a `# Left out` comment line in the header, with its date and reason. The halftime score has no spaces (`2-1 (1-0)`). See [decision 45](docs/decisions/0045-submission-match-lines.md).

**Why it was necessary:** Each RSSSF match had an invented time of 15.00. Abandoned, cancelled and replayed fixtures were extra lines without a score, and `# Matches` counted them (NPFL 2007/2008: 382, but 379 were played). The halftime kept the spaces of the legacy JSON format.

**How the project did it:** `split_matches()` in `pipeline/submission.py` keeps the played and awarded matches and gives the others to `left_out`. `save_txt()` writes the time only if the source gives it, and writes the `left_out` lines. `_format_score()` removes the spaces of the halftime score.

**Verification:** 5 new unit tests. An export from the live database: NPFL 17, Ghana 21, Egypt 25 files; no `15.00`, no `vs` line, 56 left-out lines. All CI checks pass.

**Trade-offs:** The fixtures of a current season are left out of a submission file; the exports of `main.py` keep them.

## December 2026: An incomplete season gets no submission file

**What happened:** A season with a complete count of matches can now be held back: it gets no TXT file. The pipeline holds back a season in the new list `incomplete_seasons` of `config/leagues.yaml` (with the reason), and a season with fewer than 4 teams or fewer than half the median of the league (if it has no `expected_matches` value). The run report shows each held-back season with its reason. See [decision 44](docs/decisions/0044-incomplete-seasons.md).

**Why it was necessary:** An incomplete season must never get a submission file. A page with only the final has 2 teams and 2 matches: a complete count. Ghana 1958 and 1971 and Egypt 1991/92 got files for this reason, and Egypt 2013 (abandoned) got one through its override. The RSSSF survey of 56 countries has 44 such small seasons, thus a list by hand is not sufficient.

**How the project did it:** `hold_back()` in `pipeline/submission.py` runs after `choose_sources()`. `write_submission()` returns the files and the held-back seasons. `LeagueConfig` has `incomplete_seasons`; the loader checks it.

**Verification:** 4 unit tests of the rule, 7 loader tests, report and database tests. All 44 small seasons of the survey are held back. An export from the live database: NPFL 17, Ghana 21, Egypt 25 files; 4 seasons held back. NPFL 2007/2008 (Wikki Tourists against Nasarawa United not played, Kano Pillars champions) gets the override 379 and its file. All CI checks pass.

**Trade-offs:** A real small season (a first league of 6 teams) is held back too, until it gets an `expected_matches` value. A season that stopped after most of its matches needs the list.

## December 2026: The Airflow DAG calls the library

**What happened:** A new DAG `african_football_pipeline` runs each Monday at 03:00: it applies the migrations, runs each league (3 at a time) with `run_league()`, and prints a report that fails if a league failed. A manual run can choose leagues with the parameter `leagues`. The old DAG, the test DAG and `airflow/plugins/pipeline_tasks.py` are removed. `main.py` uses the shared team-name code. A Soccerway match page that loaded is complete also without a halftime score, the halftime score gets 5 seconds after the kick-off time (measured: 0.9 to 2.0 seconds), and a season without halftime scores waits only for the kick-off time. See [decision 43](docs/decisions/0043-airflow-dag.md).

**Why it was necessary:** The old DAG had a copy of the pipeline from before step 6 (Soccerway only, no checks, no resume, its own team-name code). The first test run of the DAG showed that each old match page without a halftime score took 17.5 seconds in each of 3 passes, in each run: approximately 3 hours for Ghana 2010/11 only.

**How the project did it:** The task code is in `pipeline/airflow_tasks.py`; the DAG file only connects four tasks. The Dockerfile installs the project before Chromium, thus the browser matches the Playwright version. `DATABASE_URL` of the Airflow stack can be changed with `PIPELINE_DATABASE_URL`, and the pipeline log is in `data/logs/pipeline/`.

**Verification:** 13 new unit tests (the task functions, and the DAG file through `DagBag`). 4 adapter tests for the halftime wait, and a measurement on 50 real match pages. A real run in the Airflow containers. All CI checks pass.

**Trade-offs:** A change of `src/` needs a new image. The migrations run without a person. Airflow runs on the local computer until step 6.6.

## December 2026: Season count leftovers

**What happened:** Three rules of the RSSSF reader change, and two seasons get an `expected_matches` value. A replayed match replaces the match that it repeats. A play-off heading with a colon is a stage. A final-table row with ` -.` in place of the position is read if the team has a full record.

**Why it was necessary:** 15 seasons of Nigeria, Ghana and Egypt were 'complete_single_source' but not 'verified'. For each one, the project compared the matches in the database with the stored RSSSF page. Five seasons had a cause in the reader or in the expected count, and the other seasons have a cause in the source page (see the list below).

**How the project did it:**

- `parser.supersede_replayed()`: a row in `Replay Round N`, a row with a note that starts with `replay`, or a row before a match with the note `replay ordered`, gives the result `ann` (CANCELLED) to the match that the replay repeats. Nigeria 2005 (seven matches of week 20 that the league cancelled), Nigeria 2007/08 (an award that a replay replaced), Nigeria 2008/09 (`[annulled?!]` and then `[replay?!]`).
- `_PLAYOFF_STAGE` accepts a colon after the name (`Relegation Playoff:`). Egypt 1997/98 had its play-off match in the last round of the league.
- `tables.py`: a row ` -.Team` is read if the team played as many matches as the row above, and takes the next place. Ghana 2024/25: Nsoatreman withdrew and lost its last matches by awards, and its row was lost. A team with fewer matches (Uganda 1996, Arua) is not read, as before.
- `leagues.yaml`: `expected_matches` 241 for Egypt 1997/1998 and 2008/2009 (240 league matches and 1 play-off match each; the play-off stages count, as in the other overrides).

**Source errors, not changed:** Nigeria 2004 has two lines two times in round 34 (`Pillars 7-1 Gombe`, `Wikki 3-0 Gabros`). Egypt 1997/98 names its last round `Round 20`. Ghana 2008/09 has the row `13.AshantiGold SC  30 10 10 13` (10 + 10 + 13 is not 30). The final tables of Ghana 2015 (Kotoko), Nigeria 2023/24 (Gombe United), 2024/25 (Plateau United) and 2025/26 (Kano Pillars, Kwara United) have goals that the league deducted, and the page says it. Ghana 1958 and 1971 and Egypt 1991/92 have only the known results (two matches).

**Verification:** Unit tests with the lines of the pages. A reload of the 99 seasons of the three leagues from the raw store on a copy of the database, then `season_links`, `match_pairs` and `verification`.

**Trade-offs:** A replay is found by words (`Replay Round`, `replay`, `replay ordered`). A page with another word is not found.

## December 2026: The submission files

**What happened:** A new module `pipeline/submission.py` writes the OpenFootball TXT file of each complete season to one folder, `data/submission/{country}/{league_code}/`. `pipeline.run` calls it after the checks of each league, and `python -m african_football.pipeline.submission --all` writes the files without a run. See [decision 42](docs/decisions/0042-submission-files.md).

**Why it was necessary:** The TXT files are the goal of the project. Before, each run wrote its TXT file in a folder for each source, also for incomplete seasons.

**How the project did it:** The source of a season is the first source (Soccerway, then RSSSF) whose last succeeded run is complete, with the rule of the Source Manager. The matches come from the database. A season without a complete source gets no file. `select_leagues()` moved to `config_loader`, and `normalise_team_names()` moved to `pipeline/submission.py`.

**Verification:** 6 new tests (5 unit, 1 database). A real export: 17 NPFL, 23 Ghana and 27 Egypt files, the same seasons that resume finds done. All CI checks pass.

**Trade-offs:** The module computes the counts of each run again, with one small query for each season.

## December 2026: Resume

**What happened:** `pipeline.run` skips each season that is done before the run: verified, or complete (with the override of `leagues.yaml`) and not in this year. `--no-resume` runs all the seasons. See [decision 41](docs/decisions/0041-pipeline-resume.md).

**Why it was necessary:** A scheduled run of all the leagues loads each season again without resume. That is many hours of work that changes nothing.

**How the project did it:** `load_done_labels()` reads the coverage rows of the league, `done_labels()` applies the rule, and `is_done()` decides for each season plan. A season with an override is done when its matches reach the override, because the coverage row uses n × (n − 1).

**Verification:** 7 new unit tests and 1 database test. A real run on a copy of the database skipped Ghana 2016, 2017 and 2023/2024, and ran only 2018. All CI checks pass.

**Trade-offs:** A skipped season gets no new files until step 6.4 makes the files from the database. A season runs until the end of the year in which it ends.

## December 2026: The pipeline run: one command, no questions

**What happened:** A new command `uv run --env-file .env python -m african_football.pipeline.run --all` (or `--league CODE`, `--season LABEL`) runs all the steps without questions: discovery of the two sources, each season with fallback, the season links, the match pairs, the verification, the files and a report. See [decision 40](docs/decisions/0040-pipeline-run.md).

**Why it was necessary:** Roadmap step 6 is a pipeline that runs without a person. `main.py` asks questions, runs one source, and does not run the checks.

**How the project did it:** `pipeline/run.py` has `discover_all()`, `run_checks()`, `export_season()`, `run_league()` and `format_report()`. A complete season gets its JSON and TXT files, an incomplete season only its JSON file. The exit code is 1 if a season failed in all its sources.

**Verification:** 10 new tests (9 unit, 1 database). A real run of Ghana 2016, 2017 and 2023/2024 on a copy of the database: 3 complete seasons (RSSSF, Soccerway, Soccerway), 546 pairs, exit code 0. All CI checks pass.

**Trade-offs:** `main.py` and the Airflow tasks keep their own logic until step 6.5. The RSSSF files are still in a subfolder until step 6.4. A full run loads each season again until step 6.3.

## December 2026: The Source Manager

**What happened:** A new module `pipeline/source_manager.py` gets each season from Soccerway, and from RSSSF only when Soccerway has no page for the season, fails, or gives fewer matches than expected. `LoadSummary` has the counts of the run (`run_id`, `run_teams`, `run_found`). `coverage.expected_matches()` is the one rule for the expected number. See [decision 39](docs/decisions/0039-source-manager.md).

**Why it was necessary:** Roadmap step 6 is a pipeline that runs without a person. A person chose the source of each run, and nothing chose the data of a season.

**How the project did it:** `plan_seasons()` puts the seasons of the sources together. `run_season()` runs the sources in order and stops at the first complete source. `judge()` compares the matches of the run with the expected number (the override of `leagues.yaml`, or n × (n − 1)). `choose()` gives the first complete source, or the source with the most matches. `scrape_season()` runs `FootballScraper` with three attempts.

**Verification:** 19 new tests (18 unit, 1 database). A real run on a copy of the database: Ghana 2017 from Soccerway (complete), Ghana 2016 from RSSSF (no Soccerway season). All CI checks pass.

**Trade-offs:** Two seasons with other labels and other years are two plans. A short source is still loaded. A permanent error is tried three times.

## December 2026: Soccerway standings

**What happened:** `SoccerwayAdapter` gets the standings page of each season and `SoccerwayAdapter.parse_tables` gives the final table. `parse_tables` is now in the `SourceAdapter` Protocol, and the scraper loads the tables of any source. See [decision 38](docs/decisions/0038-soccerway-standings.md).

**Why it was necessary:** Decision 37 verifies a season with the table of the same source. Only RSSSF gave tables. Now the matches of each source are compared with its own table.

**How the project did it:**

- `sources/soccerway/standings.py`: `standings_url()` and `parse_standings_page()` (groups are stages, a table with no name has the league name as stage, the note has the qualification and points-deduction titles).
- `SoccerwayAdapter.fetch` keeps the page under `standings_url(season.url)`. A missing table gives a warning and does not fail the run.
- `SoccerwayAdapter.parse_tables` gives an empty list, and a warning, if a row is not readable: a partial table is never loaded.
- The scraper calls `parse_tables` for every source, with no `isinstance` check.

**Verification:** 22 unit tests in `test_soccerway_standings.py` (3 for `parse_tables`) and 1 extended database test. A real run of Ghana 2017 and 2023/2024 on a copy of the database loaded 16 and 18 Soccerway rows that agree with the RSSSF tables, and `verification` then verified Ghana 2017 by the Soccerway table. All CI checks pass.

**Trade-offs:** The parser depends on the Soccerway class names. Only the Overall table is collected.

## December 2026: Verified seasons

**What happened:** A new module `db/verification.py` and a new optional key `expected_matches` in `leagues.yaml`. The command `uv run --env-file .env python -m african_football.db.verification` changes a season to 'verified' when the rule of decision 7 is true. See [decision 37](docs/decisions/0037-verified-seasons.md).

**Why it was necessary:** 'complete_single_source' was the best status: the count of one source. Decision 7 needs a proof from a second source or from the final table.

**How the project did it:**

- `source_facts()` gives the facts of each season and source of a league, from the last succeeded run: the teams, the matches that count, their goals, the matches with an equal pair or a different pair, and the sums of the final table.
- `is_verified()` is true when the count is exactly the expected number (the override, or n × (n − 1)) and a second source agrees with each match, or the table has one stage and its goals are the goals of the matches.
- `verify_league()` changes the coverage row to 'verified'. It never changes a verified row.
- `LeagueConfig.expected_matches` holds the overrides. The config loader refuses a value that is not a whole number of 0 or more, and a label two times.

**Verification:** 33 new tests (24 unit, 9 database). On a copy of the real database: 45 seasons verified (npfl 8, gh_pl 16, eg_pl 21), and a second run verified 0. All CI checks pass.

**Trade-offs:** The table proof is a sum of goals. The override is only for 'verified'. A verified season stays verified.

## December 2026: Match pairs: the two rows of one match in two sources

**What happened:** A new table `match_pairs` (migration 006) and new functions in `db/match_pairs.py`. A match row of one source and a match row of another source are a pair when they have the same season, home team and away team. Each pair keeps `days_apart`, `same_status` and `same_score`. The command `uv run --env-file .env python -m african_football.db.match_pairs` writes the pairs of all the leagues again. See [decision 36](docs/decisions/0036-match-pairs.md).

**Why it was necessary:** The rules of roadmap step 5.4 choose the correct data when the sources do not agree. They need the pairs and the differences.

**How the project did it:**

- `compare_matches()` gives the three differences of two rows.
- `pair_fixture()` pairs the rows of one fixture: the nearest dates first, each row in one pair at most. An abandoned match that only one source gives stays without a pair.
- `fixture_rows()` reads the rows of the last runs of a league, with a season key that is the same for one season row and for two linked season rows (`LEFT JOIN season_links` and `coalesce()`).
- `group_fixtures()` and `pair_rows()` put the rows in fixtures and pair each two sources. `write_pairs()` deletes the pairs of the league and writes them again.

**Verification:** 33 new tests (21 unit, 12 database). On a copy of the real database: 546 pairs in Ghana, one for each Soccerway row. Two pairs have a difference: a played and awarded match, and a date one day apart. All CI checks pass.

**Trade-offs:** The nearest-first rule is not a full assignment. A match without team ids is not paired. Only one level of season links is used.

## December 2026: Season links: one season with two labels

**What happened:** A new table `season_links` (migration 005) and a new module `db/season_links.py`. Two season rows of one league get a link when their match dates overlap, or when `leagues.yaml` names the pair (`season_links`). The command `uv run --env-file .env python -m african_football.db.season_links` writes the links of all the leagues again. See [decision 35](docs/decisions/0035-season-links.md).

**Why it was necessary:** The sources share a season row only when their labels are the same. RSSSF '2023' and Soccerway '2022/2023' are two rows for one season, and the comparison of the sources (roadmap step 5.3) must know that they are one season.

**How the project did it:**

- `same_season()` compares two date ranges: the days in both ranges, divided by the days of the shorter range, must be 0.5 or more.
- `season_ranges()` gives the first and the last match date of each season and source, from the last succeeded run only.
- `link_seasons()` deletes the 'dates' links of the league, compares each pair of ranges of two sources and two season rows, and writes the links.
- `link_overrides()` deletes the 'override' links of the league and writes one link for each pair of labels. An override replaces a 'dates' link of the same pair.
- `LeagueConfig.season_links` holds the pairs. The config loader refuses a pair without 2 different labels.

**Verification:** 34 new tests (unit and database). On a copy of the real database: 0 links in 48 leagues, which is correct (only Ghana has two sources, with the same labels). All CI checks pass.

**Trade-offs:** No real case of two labels is in the database yet. A range ignores a break inside a season. There is no override that removes a wrong 'dates' link.

## December 2026: A cup heading of any form starts a competition

**What happened:** `split_one_block()` now splits at a cup heading in many forms, not only 'Cup  1994/95'. The cups that followed a league on the same page are no longer league matches. The scan of the 2,226 league seasons found 25 seasons with leaked cup matches. 312 matches leave the leagues.

**Why it was necessary:** The rule `_CUP_SEASON_HEADING` knew one form: a cup word, a season and a wide gap. The pages have other forms: 'Cup Final:' and 'Cup Final [Aug 9]' (Djibouti 1991, Cameroon 1981), '"Tafel Lager" NFA Cup' (Namibia 2001/02 and 2002/03), 'Liberia FA Knock-Out Competition' (Liberia 2007, 2009), 'Supercup ("Charity Shield") 1998 [played Jan 30, 1999]' (Kenya 1998), 'Castle Challenge Cup:' and '1990 JPS Knockout Cup' (South Africa 1989 to 1991), 'Coupe du Congo 2008' (Congo 2008), 'Coupe de l'Assemblée Nationale 2017' (Burkina Faso 2017). Their lines were read as league matches. In Congo 2008, 83 of the 116 matches were cup matches.

**How the project did it:**

- `_is_cup_heading()` is true for a line if all these are true: the line has a cup word (`_CUP_HEADING_WORD`: cup, coupe, copa, taça, coppa, supercup, supercoupe, shield, knock-out, challenge); it has at most 8 words and starts with a capital letter, a digit or a quote; it does not end with '.'; it has no ':' with text after it, no '|', no score and no gap of two spaces; neither the line nor the next line with text has the word 'Championship', 'Championnat', 'Campeonato' or 'Playoff'; the line before it is empty; and a result is in the 10 lines after it.
- The empty line before stops a wrapped note ('... the FIFA Under-17' / 'World Cup' in Nigeria 2009/10 took all 380 matches in a first test). The result after it stops a note and a list ('Cup Winners: Benfica'). '|' stops a line of links ('Campeonato | Taça' of Cape Verde).
- The `<pre>` blocks of structure A (`<h4>`) use `split_one_block(..., cup_only=True)`: only this rule splits them. A block without a cup heading is not changed.

**Verification:**

1. Nine new tests, with real RSSSF lines of each form, and tests for the notes that must not split.
2. A dump of all matches and problems of the 2,226 league seasons, before and after: 24 seasons changed, no match added and no match changed in place. All 312 removed matches are cup matches. The league choice changed in 14 seasons without a league result (the cup final was the only result), and in Uganda 1968 to 1991 (the cup 'UFA Cup 1925' was the league, now the league '1960').
3. All tests pass, with the database tests.

**Trade-offs:** Some pages have a cup and no league results: the league choice is now 'tables only' or none (Cameroon 1981, Mauritania 1998, Niger 2000, Zambia 1970, Zanzibar 2012, Cape Verde Santiago 2026/27). This is correct: the matches were cups. A cup heading with a ':' and text, or a 'Championship' word, still stays in the league ('Ethiopian Super League Championship Cup' 1996 can be the decider of the league). 'Independence Cup [Oct 1999]' (Lesotho 1999) stays in the league: the line '(Championship Playoff)' after it and its final table decide the champion. A cup match with no heading, and no empty line before the heading, can still leak.

## December 2026: A run of rows without a number takes the order of the page

**What happened:** `parse_tables()` now reads a run of rows without a position number when the page confirms the places. A run is the lines between two numbered rows. If the number of lines is the number of places between the two rows, each line takes the next place. A line without data (`Eldoret KCC   record unknown`) has a place but gives no row, and it is not a problem. Kenya 1997 gains 7 rows (places 6 to 14, with 10 and 11 for the two teams without data).

**Why it was necessary:** RSSSF gives no numbers for the places 6 to 14 of Kenya 1997. The rows had other points than the row above, thus the tie rule of the previous change did not read them. The table had 9 rows for 18 teams.

**How the project did it:**

- `parse_tables()` keeps the lines without a number after a numbered row in a run (`run`, `run_base`). Each line is a row (it has the numbers of a row form), a team without data (`_NO_DATA`), or a note.
- `flush_run()` reads the run when the next numbered row, a heading or the end of the table closes it. If the count of row lines and no-data lines is `next position - base position - 1`, the run is confirmed. Each line takes the place `base + its index`, with no tie inference: inside a run every line has no number, thus a missing number does not show a tie, and equal points are not equal places (the goal difference can decide). A note line in the run is not counted. One case keeps the tie rule: all lines are rows with the points of the numbered row above (Egypt 2008/09, 1, 1, 3). Order by place would give a wrong place there.
- If the count does not fit, the rule of the previous change stays: only a line with the same points as the line above is read, and only if no note, no unread line and no team without data is between them.
- `row_number` counts the rows that are read, thus the numbered rows after a run have a higher `row_number`.

**Verification:**

1. Four new tests (the Kenya 1997 run, a run with a wrong count, a tie inside a run, a team without data). The test of a row with other points now has no numbered row after it.
2. A dump of the rows of the 2,226 league seasons, before and after: one season changed (ke_pl 1997), 7 rows added, no row lost. The `position` and the values of the existing rows are the same. The `row_number` of 4 existing rows (Sony Sugar and the three after it) is higher by 7.

**Trade-offs:** The places of teams after a team without data depend on the order of the page: a team without data can be tied with a neighbour, and the page does not show this. Teams with equal points in a confirmed run get different places (Kenya 1997: three teams with 46 points get 7, 8 and 9, in the order of the page). A run with a wrong count (a missing line, a note read as a team) is not read, and the parser does not report it.

## December 2026: An alias can be for some seasons only

**What happened:** An alias in `config/canonical_teams/*.yaml` can have a first season (`from`) and a last season (`to`), for example `{name: Cape Town Spurs, from: 2020/2021}`. The canonical name has `canonical_from` and `canonical_to`. Migration 004 adds `from_start_year` and `to_start_year` to `team_aliases`. `resolve_team_ids()` gives a match the team whose alias contains the season of the match. [Decision 34](docs/decisions/0034-season-scoped-aliases.md).

**Why it was necessary:** An alias was for the whole league. Two names went to the wrong club: "Cape Town Spurs" (34 matches of Ajax Cape Town in 2022/2023 and 2023/2024 went to the old Cape Town Spurs) and "Bouaké" in 1987 and 1988 (3 matches of ASC Bouaké went to Bouaké FC).

**How the project did it:**

- `Team` has `canonical_from` and `canonical_to`, and its `aliases` are text or `Alias(name, from_season, to_season)`. `read_team_files()` reads the new form and refuses a label that is not a season, a key that is not known, and a first season after the last season.
- `check_aliases()` refuses the same name in two teams of a league when their seasons overlap. This replaces the error "one alias for two teams" for the case of seasons that are apart. `sync_teams()` calls it before the first write.
- Migration 004 drops `UNIQUE (league_code, alias_key)` and adds an exclusion constraint on the league, the key and the range of years (extension `btree_gist`). The columns are start years, thus the join with `seasons.start_year` is a comparison of two numbers.
- `sync_teams()` writes the years. The coverage refresh needs no change.
- The files of South Africa and the Ivory Coast use the new form, and the comments about the limit are removed.

**Verification:**

1. Tests of the reader, and database tests: one name with two ranges gives two teams by season, both ends are included, a season outside all ranges has no team, a plain alias is for all seasons, an overlap writes nothing, and the database refuses an overlap that does not come from `sync_teams()`.
2. The research script `check` gives the same result for `za_psl` and `ci_l1` before and after (0 names without a team, 0 matches with one team on both sides), with a copy of the script that uses the seasons of the aliases.
3. All tests pass, with the database tests.

**Trade-offs:** The database needs the extension `btree_gist`. A limit of an alias is a start year, thus two seasons of a league with the same start year are one year for an alias. A name that a person forgot to limit is found only when a second team has it.
||||||| parent of 164a576 (fix: give positions to a run of unnumbered table rows by order)
||||||| parent of 0a68846 (wip)

## December 2026: Text that is not a club is not a team

**What happened:** `parse_lines()` and `_result_parts()` do not read a match from a line when a "team" is text that is not a club. Seven forms are now handled with general rules, not a list of names. A cup heading with a season and a wide gap ('Cup  1994/95') now starts a new competition. The scan of the 47 leagues found 13 seasons with these lines.

**Why it was necessary:** The match names without a team (research script `check`) had notes read as clubs: 'Liverpool lost', 'In round', 'Nampula champions', '(replay)', 'and 1-0', '14 Relegated'. Each name is a team that cannot get a team id, and each such match is a wrong match.

**How the project did it:**

- `_not_a_club()` rejects a result line if the home team is 'In round' (the start of a sentence; 'Go Round' is a club), the away team starts a date range ('27-29 November 1992'), a team ends with `champions`, `runners-up` or `winners` (a role, not a club), the away team starts with a word of a sentence in lower case (`at`, `to`, `or`, `and`, ...), or the away team is a result word (`lt`, `ann (0-0)`). A line with a result word is still reported as a problem. A heading or a date range is not.
- `or 2-1` after the first score is removed when a team follows it (`Civics 1-0 or 2-1 Life Fighters`). The match has the first score. A line with `and 1-0` and no away team is not a match (it is counted as a grid line).
- An away team that starts with `(` is a note, not a team ('A-B 1-1, 5-1 (replay)' has two matches and is not read).
- `_CUP_SEASON_HEADING`: 'Cup  1994/95' (a cup word, a season, a wide gap) starts a new competition in `split_one_block()`. The wide gap hid it from the heading rule. Before this rule, the cup of Tunisia 1994/95 (with the penalty lines '(6-7 pen)') and of Botswana 1994 were read as league matches.
- `_COLUMNS_ROW`: a line with 3 or more number columns and a score ('13 Sp. Bafatá  24 2 10 12 23-43 14 Relegated') is a table row. It is not a match and not a problem.
- `_is_two_leg()` also counts '4-0  lt  AD Pemba'.
- `config/canonical_teams/tunisia_tn_l1.yaml` loses four aliases ('AS Marsa(1)', 'CS Sfaxien Sfax(1)', 'Esperance Tunis(1)', 'Olympique Beja(1)'). '(1)' is the division mark of the cup page ('1 = 1st Division'), not a part of a name. Only the cup lines used these aliases.

**Verification:**

1. Ten new tests, with the real RSSSF lines of each form (one test for the cup heading).
2. A dump of all matches and problems of the 2,226 league seasons, before and after: 13 seasons changed (35 matches removed, 4 added, no match changed in place). The changes are the lines of these forms and no other: 7 cup matches of Tunisia 1994/95 and 3 of Botswana 1994 leave the league.
3. The research script `check` gives 0 names without a team for na_pl, tn_l1, eg_pl, mz_mocambola, sl_pl, za_psl, gw_cn and bw_pl.
4. 606 tests pass, with the database tests.

**Trade-offs:** Some real matches are no longer matches, and the parser reports them: the matches against an unnamed champion of a region (Mozambique 1976, Namibia 2001/02), a line with a replay (South Africa 1989) and a line with a second leg that is annulled (Egypt 1965/66). The page does not give the club or the order of the legs, thus the project does not guess. A team in lower case that starts with `at`, `to`, `in`, `on`, `of`, `for`, `and`, `or`, `after`, `because`, `due`, `but`, `with`, `from` or `by` would be lost: no such team exists in the survey. The cup heading rule knows four words (Cup, Coupe, Copa, Taça) and needs a season on the heading; a cup heading of another form can still leak into the league.

## December 2026: A tied team in a final table is a row

**What happened:** `parse_tables()` now reads a team that RSSSF prints without a position number. The team is tied with the team above it. The new row has the position of the row above.

**Why it was necessary:** RSSSF prints the second of two tied teams with spaces in place of the number (Egypt 2008/09: ` 1.Al-Ahly ... 63` and then `   Ismaily ... 63`). `_POSITION_TEAM` needs `\d+\.`, and `_IN_TABLE` takes an indented line as the next line of a note. Thus the row was lost and no problem was reported. A table with a lost row has too few teams.

**How the project did it:**

- `_NO_POSITION_TEAM` is a new start of a row: spaces, and then a team name that does not start with a digit or a `-`. The three row forms are now built from their column parts (`_COLUMN_FORMS`). `_TIE_FORMS` are the same forms with the new start.
- A line is a tied row only if all these are true: the table has a row, the last line with text gave a row (a blank line or a separator line between is allowed, a note line is not), the line has the full numbers of a row form, and its points are the points of the row above.
- The tied row has the position of the row above. `row_number` stays unique and in order.
- Plain tables (`Table:`) do not change.

**Verification:**

1. Seven new tests: the Egypt 2008/09 rows; a tied row after a separator line; a note line is not a row; a record line after a note is not a row; a row with other points is not a tie; the first row of a table is not a tie; a team with `-.` has no position and is not a tie.
2. A run of `parse_tables()` on the 2,562 survey pages before and after the change: 13 pages changed, 13 rows added, no row changed or lost. The run with the arguments of the pipeline (2,226 seasons) gives 11 pages and 11 rows.

**Trade-offs:** Some rows without a number stay unread, as before. A row with other points than the row above is not a tie: the page does not give its position (Kenya 1997 has no numbers for the places 6 to 14). A row that starts with `-.` (` -.Arua FC`, a team that withdrew) has no position. A tied row in a plain `Table:` is not read (Mauritius 2003). A later change can read these rows with their own rules.

## December 2026: A sync of the teams writes the coverage again

**What happened:** `sync_teams()` writes the coverage of each season of the league again, after it gives the matches their team ids. A new module, `db/coverage.py`, has the SQL of the coverage and the new function `refresh_coverage()`.

**Why it was necessary:** The coverage counts the teams of a season by their team id (decision 31). Before this change, only a load of a run wrote the coverage. A sync that made two names one team did not change the expected number of matches until the next run of each season. Step 5, part 4 (the status rules) reads the coverage, thus the old numbers give wrong statuses.

**How the project did it:**

- The SQL of the coverage moved from `loader.py` to `coverage.py`, with no change. `loader.py` imports `teams.py` (`resolve_team_ids`). If `teams.py` imported `loader.py`, the import would be circular. Thus both modules import from `coverage.py`, and `coverage.py` imports neither of them.
- `refresh_coverage(conn, league_code)` finds the coverage rows of the league with their last run, and runs the same SQL for each row. It gives the number of seasons that changed.
- `sync_teams()` calls it after `resolve_team_ids()`, in the same transaction.
- A 'verified' season does not change: the `WHERE` of the upsert keeps it. A 'failed' season does not change: its run has no matches, and a new count makes it 'incomplete' and hides the failure.

**Verification:**

1. Four new tests: a sync makes 4 teams 3 (12 expected matches become 6); the count of the changed seasons, and 0 for a league without coverage; a 'verified' season stays; a 'failed' season stays.
2. A deliberate break of each new line (the call in `sync_teams()`, the 'failed' filter, the `if` of the count, the league filter) makes a test fail.
3. 589 tests pass, with the database tests.

**Trade-offs:** The coverage of a season uses its last run, also when that run is old. A sync writes the coverage of all the seasons of a league, also when the sync changed no alias. This is fast (183 seasons in the database today) and is simpler than finding the changed seasons.

**After the merge:** Run `uv run --env-file .env python -m african_football.db.teams sync` once. Then the coverage of the three loaded leagues uses their team files.

## December 2026: The canonical teams of all African leagues

**What happened:** Each of the 44 leagues of decision 32 has a file of canonical teams. `config/canonical_teams/` has 47 files, with 3,217 teams and 5,878 aliases. Decision 33.

**Why it was necessary:** Without a file, each spelling of a club in the RSSSF matches is a separate team. The later steps need one id for each club.

**How the project did it:**

- Worker agents wrote the files by region (eight regions, PRs #38 to #46), from the RSSSF survey pages on disk.
- A shared research script gave each worker the same data and checks (`names`, `met`, `suggest`, `check`, `audit`, `near`).
- Two names that played each other are two clubs. Spellings and short forms of one club are one team. A purchase, a change of name or a move is one club; a re-founded club is one club; a merger makes a new club. Different names without a source stay two teams.
- The owner researched each open question of club identity. Each PR records the answers as "owner decisions".

**Verification:**

1. For each league: no names without a team, except text that is not a club; no match with one team on both sides; no slug or alias clash.
2. `audit` and `near` give 0, or each case is explained in the PR.
3. One slug is one club in all files (Al-Hilal and Al-Merreikh of Omdurman have the same slug in the Sudan, Rwanda and Mauritania files).
4. 585 tests pass, with the database tests.

**Trade-offs:** An alias is for the whole league, not for one season. Thus a name of two clubs gives the matches of one club to the other ("Cape Town Spurs" after 2020; "Bouaké" in 1987/88). Some names from the parser are not clubs (Namibia, Tunisia 1994/95); a later fix of the parser removes them. No Codex draft passed the review; Sonnet agents fixed them.

## December 2026: The canonical teams of the Egypt Premier League

**What happened:** A new file, `config/canonical_teams/egypt_eg_pl.yaml`, has 58 teams of the Egypt Premier League with their aliases. The 69 RSSSF seasons of Egypt are in the pipeline database (31 seasons with matches; 6,396 matches).

**Why it was necessary:** Egypt had no file of canonical teams. Thus the 92 names of the Egypt matches had no team, and the seasons counted each spelling as a team.

**How the project did it:**

- The names were put in groups by club with the final table of the same RSSSF season, then with sources for the changes of name.
- Two names of one team must never play each other: FC Masr played Misr Lel Makkasa, Suez played Ghazl El Suez, and Ittihad (Alexandria) played Ittihad El Shorta. Thus each pair is two clubs.
- A club with a new name keeps its id: Farouk Club is Zamalek SC (1952); Al Ittihad Othman is Dina Farms SC (1997/98); El Maaden is Goldi SC (2001); Al Assiouty Sport was bought in 2018 and renamed Pyramids FC; Future FC (2021) and Modern Future FC (2023) are Modern Sport FC (2024).
- `Mehalla F` (2000/01, `Al Mehalla Fillery` in the table) is Ghazl El Mahalla: "ghazl" means spinning, and the club was in the league in 2000/01 only under this name.

**Verification:**

1. 69 of 69 RSSSF seasons loaded.
2. Names without a team: 12,792 name slots → 7. The 7 are not clubs: on the pages of 1965/66 and 1990/91, a list of the results of one club has no opponent (`Sekka 2-1 and 1-0`), and the parser reads `and 1-0` as the away team.
3. No match has the same team on both sides.
4. Seasons with a final table where the teams of the matches are the table rows: 15 of 30 → 24 of 30. The other 6 have a known cause: 1948/49 to 1991/92 have only some results; the table of 2008/09 has no row for Ismaily, because the row ends with the word `Playoff`.

**Trade-offs:** The 7 rows of the result lists stay in the database. A later fix of the parser removes them, and reads table rows with a note at the end.

## December 2026: The national leagues of 44 more African countries

**What happened:** `config/leagues.yaml` has 44 more national leagues (48 in total): each African country with 1,000 matches or more in the RSSSF survey. `rsssf_section` can be a list of headings. A Soccerway run of a league without a Soccerway page stops in discovery. Decision 32.

**Why it was necessary:** The project writes canonical teams for each of these leagues. `db/teams.py` reads the file of a league only if the league is in `leagues.yaml`.

**How the project did it:**

- The RSSSF list of champions and its headings come from the survey (`data/survey/rsssf_africa_report.md`, section 4).
- The Soccerway slugs come from the country pages of Soccerway. Six leagues have no Soccerway page (`slug: ""`).
- `select_section()` accepts a tuple of headings, for leagues that are in more than one list of a page that also has other lists (Malawi, Namibia, Sierra Leone, Somalia, South Africa, Tanzania).
- `test_real_config_has_valid_timezones` accepts the `Indian/` and `Atlantic/` zones of the island countries.

**Verification:**

1. 585 tests pass, with the database tests. New tests: a YAML list of headings loads as a tuple; a tuple of headings gives the entries of each list; an empty tuple gives all entries; a Soccerway discovery without a slug stops.
2. `discover_seasons()` on the live index of each new league gives the number of seasons of the survey, less the season without a champion. Congo, South Africa and Somalia were different because the index parser changed after the survey; South Africa and Somalia now have their correct headings.

**Trade-offs:** No Soccerway run was done for the new leagues. `rsssf_league` is not set: the survey found some pages where `choose_league()` chooses the wrong competition, and a later fix can set it.

## December 2026: The canonical teams of the Ghana Premier League

**What happened:** A new file, `config/canonical_teams/ghana_gh_pl.yaml`, has 68 teams of the Ghana Premier League with their aliases. The 65 RSSSF seasons of Ghana are in the pipeline database. Each name of the Ghana matches has a team.

**Why it was necessary:** Ghana had no file of canonical teams. Thus the 139 names of the Ghana matches (RSSSF and Soccerway) had no team, and the seasons counted each spelling as a team.

**How the project did it:**

- The names were put in groups by club with the final table of the same RSSSF season, then with sources for the changes of name.
- The matches checked the groups: two names of one team must never play each other. `Hearts` played `Heart of Lions` (2005), thus `Hearts` is Hearts of Oak; Soccerway's `Ashanti` played Asante Kotoko (2017), thus it is Ashanti Gold; `WAFA` played `Wa All Stars`, thus they are two clubs.
- A club with a new name keeps its id: Goldfields is Ashanti Gold SC (2004); Wa All Stars is Legon Cities FC (2019); Feyenoord Academy is the West African Football Academy (2014); Mysterious Dwarfs is Cape Coast Ebusua Dwarfs; Gamba All Blacks is Swedru All Blacks; Kessben FC was bought in 2010 and renamed Medeama SC. `Adona Swedru Professionals` is a spelling error for Agona Swedru Professionals: Swedru Professionals FC, a club of a lower level, not Swedru All Blacks.
- Slugs are unique in all files: the Accra club is `mighty-jets-accra`, because `mighty-jets` is the Jos club of the NPFL.

**Verification:**

1. 65 of 65 RSSSF seasons loaded; 6,136 matches.
2. Names without a team: 13,364 of 13,364 → 0.
3. No match has the same team on both sides.
4. Seasons with a final table where the teams of the matches are the table rows: 15 of 34 → 23 of 34. The other 11 have a known cause: the seasons from 1958 to 1974 have only some results; the tables of 2008/09 (AshantiGold) and 2024/25 (Nsoatreman) have no row for one club; 2004/05 has one match of Prestea Mine Stars; 2017 has one match of Swedru Professionals FC (a club of a lower level) and Venomous Vipers: neither club is in the table of that season, thus it is probably not a league match.

**Trade-offs:** The match of Swedru Professionals FC and Venomous Vipers (2017) stays in the season; the parser can find later why the line is in the league part of the page.

## December 2026: The NPFL names of RSSSF in the canonical teams

**What happened:** `config/canonical_teams/nigeria_npfl.yaml` has the 79 NPFL names of RSSSF that had no team: 56 new aliases of 29 teams in the file, and 21 new teams (69 teams). Each name of the NPFL matches in the database now has a team.

**Why it was necessary:** The file had the long names of Soccerway (`Enyimba International FC`). RSSSF writes short names (`Pillars`, `Berger`, `Nationale`) and the clubs of earlier decades. With exact aliases only (decision 31), these names had no team, and the seasons counted too many teams (NPFL 1998: 31 for 18 clubs).

**How the project did it:**

- The evidence for each name, the strongest first: the final table of the same RSSSF season (`Nationale` in the results, `Iwuanyanwu Nationale (Owerri)` in the table of 1998); then sources for the changes of name.
- A club with a new name keeps its team id (decision 31), and its old names are aliases: Spartans FC and Iwuanyanwu Nationale are Heartland FC; Eagle Cement is Dolphins FC; Gabros International is Ifeanyi Ubah FC; Julius Berger FC is Bridge FC (the current name is the canonical name).
- A merger or a purchase of a place in the league is not a change of name: Rivers United (2016) and Kwara United (the place of Delta Force, 2019) keep their own ids. Bendel United FC (earlier Flash Flamingoes) is not Bendel FC.
- A comment in the file shows each change of name.

**Verification:**

1. NPFL database: names without a team 4,313 of 15,966 → 0. Seasons with a final table where the number of teams in the matches is the number of table rows: 11 of 24 → 20 of 24. The other 4 have a known cause: a club that left the season (1999: El-Kanemi has results but no table row; 2016: Giwa FC left after 20 matches), and seasons with more than one table (2019, 2023).
2. `sync` refused no alias: no name is an alias of two teams.

**Trade-offs:** `season_coverage` changes only when a run loads a season; `sync` does not compute it again. The stored coverage of the NPFL seasons uses the old team counts until their next run.

## December 2026: Canonical teams in the database (roadmap step 5, part 1)

**What happened:** Migration 003 adds the tables `teams` and `team_aliases`, and the team ids of each match. `db/teams.py` writes the files of `config/canonical_teams/` to the database and gives a review list of the names without a team. The loader gives each match its team ids, and the coverage counts teams by their id.

**Why it was necessary:** The coverage counted each name of a source as a team. RSSSF writes one club in different forms, thus NPFL 1998 had 31 "teams". The comparison of two sources (step 5, part 3) needs one id for one club.

**How the project did it** ([decision 31](docs/decisions/0031-canonical-teams-in-the-database.md)):

- The choices: the database, exact aliases only, and one id for each club in all leagues.
- The key of a name is a generated column: one rule for the aliases and the matches ([db README](src/african_football/db/README.md) section 17).
- `sync_teams()` refuses a slug with two canonical names and an alias of two teams, and then writes nothing (section 18).
- The scraper writes the file of its league before each run.

**Verification:**

1. **The NPFL database:** 48 teams; 43 of 122 names have a team (73 % of the names in the matches). The review list gives the other 79, with suggestions. Three suggestions are wrong clubs (`Jigawa` → Giwa, `Jasper United` → Kwara United, `Udoji United` → Doma United): an automatic match would have put them in the database.
2. 18 new tests (8 without the database, 10 with it). 10 deliberate breaks, each caught; the break "a canonical name is not an alias" needed a new test.

**Trade-offs:** A name without an alias has no team until a person adds it. The exported files still use `TeamNormalizer`, with similar names.

## December 2026: A match without a final score is not missing data

**What happened:** `FootballScraper.validate_data()` checks the `SourceMatch` records of the season, not the export dictionaries. It does not report a missing score for a match that was postponed, cancelled or abandoned.

**Why it was necessary:** On the NPFL pages, `validate_data()` reported 105 matches. 53 of them were matches without a final score by their nature: 31 abandoned, 13 postponed and 10 cancelled (one of them also has no date). These reports were noise, and noise hides the real problems. The export dictionaries have no status, thus `validate_data()` could not know why a score was missing.

**How the project did it:**

- `validate_data()` gets the `SourceMatch` records of `scrape()` (not a status in the export: the exported files do not change).
- `_NO_SCORE_EXPECTED`: the statuses POSTPONED, CANCELLED and ABANDONED. For these matches, the scores are not checked; the date, the round and the stage are still checked.
- The checked fields are the `SourceMatch` fields: `home_goals`, `away_goals`, `match_date`, `round_name`, `stage`. The model already makes sure that each match has its two teams, thus the teams are not checked. The reports use these names (`home_goals`, not `home_score`).

**Verification:**

1. NPFL pages: 52 reports (105 before): 12 matches with an UNKNOWN result, 32 without a date, 9 without a round.
2. Seven tests in `tests/unit/test_validate_data.py`, written before the change. The tests of a postponed, a cancelled and an abandoned match failed before it; the test of an UNKNOWN result makes sure that a lost score is still reported. A wrong version (the statuses in place of the score field names) failed the three tests.

**Trade-offs:** An UNKNOWN result is reported each time, also when the source can never give the score. An AWARDED match without a score (a walkover) is reported.

## November 2026: A score of 0 is not a missing value

**What happened:** `FootballScraper.validate_data()` does not report a score of 0 as a missing value. A new helper, `_is_missing()`, decides if a field has no value.

**Why it was necessary:** The check used `not m.get(field)`. In Python, `not 0` is True, thus a score of 0 was a missing value. Today the exports give each score as text (`"0"`), and `not "0"` is False. Thus no match was reported: on the stored NPFL pages, 5,443 of 8,466 matches have a score of 0, and none was reported. The error was hidden: a source that gives the scores as numbers makes it active.

**How the project did it:** `_is_missing()` gives True for None and for text that is empty or that has only spaces. `validate_data()` gives it the value of each field (`m.get(field)`), not the name of the field.

**Verification:**

1. Five tests in `tests/unit/test_validate_data.py`, written before the change. The test with a score as the number 0 failed before the change. Two tests make sure that a value that is really missing (None, empty text) is still reported.
2. The two wrong versions were tested: the old check fails the test of the number 0, and a check of the field name fails the two tests of missing values.

**Trade-offs:** A match that was not played (postponed, cancelled) has no score, and `validate_data()` reports it as missing data (65 NPFL matches). The next change decides how `validate_data()` knows that a match was not played.

## November 2026: RSSSF in the pipeline (roadmap step 4, part 4)

**What happened:** `main.py --source rsssf` runs the pipeline with RSSSF: discovery, pages, matches, final tables, database, files. The RSSSF files are in a subfolder `rsssf/`. `main.py` stops before the menus if the database does not have all the migrations. The RSSSF client waits longer before its retries. Roadmap step 4 is done.

**Why it was necessary:** No part of the pipeline used the RSSSF adapter. The first live run of the NPFL also found that the pipeline database of the project did not have migration 002: each season with a final table failed three times with an SQL error.

**How the project did it** ([decision 30](docs/decisions/0030-rsssf-in-the-pipeline.md)):

- `FootballScraper(source=...)` and `SOURCES`: the RSSSF adapter needs no browser, loads the final tables, and has no halftime scores.
- `parse_args()` and `discover()` in `main.py`: a `--source` option.
- `_source_dir()` in `utils/file_saver.py`: a subfolder for RSSSF only.
- `pending()` in `db/migrate.py` ([db README](src/african_football/db/README.md) section 16).
- `RETRY_WAITS` of the RSSSF client: 5, 15, 45, 120 and 300 seconds.

**Verification:**

1. **Live run of the NPFL:** 49 of 49 seasons succeeded, 7,983 matches. Coverage: 9 seasons `complete_single_source`. 31 seasons with a final table; 15 of 35 table checks agree. The differences have known causes: team names in different forms (step 5), goal deductions, and seasons without results.
2. 11 new tests, also two database tests of an RSSSF run with a real page (381 matches and a table of 20 rows; a second run changes nothing) and two of `pending()`. 8 deliberate breaks, each caught.

**Trade-offs:** The migration check is in `main.py` only. The Soccerway and RSSSF file paths do not have the same form. Running both sources for a league is two runs until step 6.

## November 2026: Dates on RSSSF pages

**What happened:** The parser takes the years of a season from the page title for its dates, chooses the window of 12 months by a search, reads French and Portuguese month names and dates on group headings, and reports a season of more than 12 months.

**Why it was necessary:** The survey found 703 year-size jumps in 298 seasons. The list of champions gives one year for 375 seasons over two years (`2019` = `Angola 2018/19`), and the first month on a page is not always the first month of the season.

**How the project did it** ([decision 29](docs/decisions/0029-dates.md)): `title_years()`, `_date_window()`, `_month()`, `_ZONE` with group words, and `ParseResult.year_jumps`. The title gives the years of the dates only; the season labels do not change. Module README sections 28 and 29.

**Verification:**

1. **All survey seasons**, compared with `main`: year-size jumps 20 in 18 seasons (703 in 298). Dates outside the years of the page title: 3 (243). Matches with a date: 232,663 (232,195).
2. **Nigeria, Ghana and Egypt:** 10 seasons with other dates; 21,149 matches with a date (21,099). Nigeria 2001 now starts in November 2000.
3. 33 new tests, with 3 survey pages as fixtures. 10 deliberate breaks, each caught. Two rules were first tested with made-up data and the survey showed the error: the date with its year (Eritrea 2009) and the lower limit of the problem (Egypt 2019/20).

**Trade-offs:** A season of more than 12 months (Namibia 1997/98, the seasons of 2019/20 that stopped for COVID-19) has dates with a wrong year; 51 seasons show the problem. The season labels stay from the list, thus Angola `2019` has dates from 2018.
## November 2026: Season lines in the lists of champions

**What happened:** `parse_index()` reads season lines with a row number or italics before the link, seasons with `-` (`2021-22`), and a heading with a column label before it (`year    <b>PSL</b>`).

**Why it was necessary:** The survey found season links that the index did not read: all the seasons of Congo from 1979 to 1994 were missing, and South Africa's 30 PSL seasons were in the wrong list.

**How the project did it** ([decision 28](docs/decisions/0028-index-line-forms.md)): `_SEASON_LINE`, `_LABEL` and `_BOLD_LINE`. A script compared every link with a year in the 55 lists with the entries (module README section 27).

**Verification:**

1. **55 lists of the survey**, compared with `main`: 22 new entries, 30 entries in the correct section, 0 entries lost. Links not read: 11 of 2,762 (33), each with a reason. Nigeria, Ghana and Egypt do not change.
2. 14 new tests, with 2 lists of champions as fixtures (Congo, South Africa). 5 deliberate breaks, each caught.

**Trade-offs:** `1974,1`, `1966-68` and the typo `1990/00` are not read. A line with several columns keeps all of them in its champion text.

## November 2026: Table row forms on RSSSF pages

**What happened:** The table reader reads two more forms of a full row (goals in two columns, points first) and a mark after the points.

**Why it was necessary:** After decision 26, the survey had 1,180 table rows reported as "not read". About 280 of them are full rows in another order.

**How the project did it** ([decision 27](docs/decisions/0027-table-row-forms.md)): `_ROW_GOAL_COLUMNS`, `_ROW_POINTS_FIRST` and `_ROW_FORMS`, tried in sequence by `_table_row()`. The model refuses a row read in a wrong order. Module README section 26.

**Verification:**

1. **All survey seasons**, compared with `main`: 21,310 table rows (21,079) in 1,468 seasons (1,449). Problems: 975 (1,243). Table checks that agree: 903 (896). No season has fewer rows; no check is worse.
2. 7 new tests, with 3 survey pages as fixtures. 5 deliberate breaks, each caught.

**Trade-offs:** About 900 short rows (points only, played and points) stay problems: they need a model and database change (the project chose full forms only).

## November 2026: Final tables on RSSSF pages of all African countries

**What happened:** The table reader accepts more headings of a final table (`Reported Final Table:`, `Final(?) Table:`, `Final Ranking:`, `Official Table ...:`) and the group words `Poule`, `Groupe` and `Grupo`. A plain table (`Table:`, `Reported Table:`, or a group outside a final block) is the final table of its stage if its numbers show a complete double round-robin.

**Why it was necessary:** The survey of 56 countries found 500 seasons with a table that the reader did not read. Decision 24 corrected the largest cause. The other causes were the headings.

**How the project did it** ([decision 26](docs/decisions/0026-table-headings.md)):

- `_FINAL_HEADING`: up to 3 words before `Final`, a note in brackets, `Ranking`, `Standings`, `Official Table`. Not `Top ...`. A heading ends with `:`.
- `_PLAIN_HEADING` and the last plain table of each stage as a candidate. `_complete_double_round_robin()`: 3 or more teams, positions 1 to n, 2(n − 1) matches for each team. Not a table "based on known results".
- `_table_row()`: one function for a table row, for final and plain tables.
- The techniques are in the [module README](src/african_football/sources/rsssf/README.md), sections 24 and 25.

**Verification:**

1. **All survey seasons**, compared with `main`: 21,079 table rows (19,622 before) in 1,449 seasons (1,373). Table checks that agree: 896 (870). No season has fewer rows. One check that agreed does not agree now (Namibia 1993): it shows a wrong league choice (decision 26).
2. **Nigeria, Ghana and Egypt:** 2,481 table rows (2,305). Table checks that agree: 59 (57). Ghana 1999 and Ghana 2003 now agree with all 240 matches.
3. 30 new tests, with 5 pages of Ghana and Nigeria as fixtures. 1 page test has a new number (Niger 2003: two groups, `Poule A` and `Poule B`).
4. 18 deliberate breaks, each caught. One rule (`Final table missing`) did nothing that the heading form does not do: the survey has no such heading with `:`. It was removed.

**Trade-offs:**

- A single round-robin league with only a plain `Table:` has no table: it looks the same as a table at half-way.
- About 1,000 table rows in 108 seasons have another row form (points only, goals without `-`). They are reported, and they are the next fix.
## November 2026: Result lines on RSSSF pages of all African countries

**What happened:** The RSSSF parser reads more forms of result lines, and new guards stop lines that are not results. A note that continues on the next lines is now complete. An award that the note revokes does not count.

**Why it was necessary:** The survey of 56 countries (the entry below) showed result lines that the parser did not read, for example scores with an en dash (`1–1`): Algeria 1972/73 gave 1 match of 248. It also showed lines that the parser read as matches but that are not matches: rows of a results grid, two-leg ties, and parts of sentences and notes. Both errors were silent.

**How the project did it** ([decision 25](docs/decisions/0025-result-line-forms.md)):

- New forms: en and em dashes, `3-0*`, `3-?`, `?-?`, teams first (`COD Meknes  - SA Sale  5-2`), and the words `tie`, `---`, `ppd`, `ann`, `n/p`, in upper or lower case. `ppd` is POSTPONED; `ann` and `n/p` are CANCELLED, or AWARDED if the note gives an award.
- New guards: grid rows (3 scores or `xxx` before the note), two-leg lines (reported as a problem), parts of sentences (a lower-case team with one space before the score), and scores in a note.
- A numbered round with a line of `=` under it is a part of the league.
- `_result_parts()`: one function for "is this a result line" and its parts.
- The next parts of a note join the note of their row (`note_row` in `parse_lines()`). `_AWARD_REVOKED` finds an award that the note revokes.
- The techniques are in the [module README](src/african_football/sources/rsssf/README.md), sections 11, 14 and 21 to 23.

**Verification:**

1. **All 2,446 survey seasons**, compared with `main`: 237,900 matches (235,078 before). Table checks that agree: 870 of 1,500 (837 before). 349 seasons have more matches; 52 have fewer, and each lost row was a wrong read. 3 seasons agreed with their table before and do not agree now: in each, a wrong read gave the correct sum by chance (decision 25).
2. **Nigeria, Ghana and Egypt:** 21,256 matches (21,201 before). Table checks that agree: 57 (53 before). Egypt 2004/05 now has its 26 rounds of 7 matches.
3. 31 new tests, with 9 survey pages as fixtures (their authors are in `tests/fixtures/rsssf/README.md`). 6 page tests have new numbers, each checked against the lines that it added: for example `ppd` and `n/p` lines.
4. 28 deliberate breaks, each caught. Two rules that no test could prove were measured on all seasons: one changed nothing and was removed; the other changed one season, and its line became the test.

**Trade-offs:**

- Two-leg lines are not read. The problems show them.
- The revocation rule reads English words only.
- An abandoned match whose result stood has no score. The table check shows these seasons.
- São Tomé 1999 now gives an island league (1 match) and not the national final (1 match). `rsssf_league` corrects it when the project adds São Tomé.
- The other findings of the survey (table headings, the index, dates) come in their own changes. The dates of a round with the date on a group heading (`Group A [Aug 13]`) are one of them.

## November 2026: The national league on RSSSF pages of all African countries

**What happened:** The RSSSF parser and the table reader choose the national league of a page with new rules (`choose_league()`), not with "the first competition with results". `leagues.yaml` can correct a league (`rsssf_league`). The log shows each choice, its reason and the other competitions.

**Why it was necessary:** A survey ran the RSSSF code on all African countries: 2,321 season pages of 56 countries (54 CAF members, Zanzibar and Réunion), downloaded politely into `data/survey/` (not in the repository). The code did not crash on any page. But it chose a cup as the national league in 208 seasons, a sentence in 26, a play-off in 16, and an island league in 17, without a problem in the report.

**Correction of part 2:** The old rule also chose a cup in 22 seasons of Nigeria, Ghana and Egypt. Part 2 reported 21,334 matches for these leagues; 133 of them were cup matches (for example 31 matches of the Egypt Cup in 2010/11). The new number is 21,201. The tests of part 2 did not show it, because no fixture had a cup before a league without results.

**How the project did it:**

- `choose_league()`, `competition_kind()` and `LeagueChoice` in `sources/rsssf/parser.py` ([decision 24](docs/decisions/0024-choosing-the-national-league-on-a-page.md)): cups, lower levels, play-offs and sentences are not the league; a page of regional leagues only has no league; a national name replaces a first candidate without a league word.
- Words in English, French and Portuguese, also for the headings of structure B.
- `rsssf_league` in `LeagueConfig` and `leagues.yaml`. If it does not match a competition of the page, the page has no league.
- `RsssfAdapter.league_choice`, and the choice in the log.
- Each rule came from a comparison of all 2,448 seasons with the version before ([module README](src/african_football/sources/rsssf/README.md) section 19).

**Verification:**

1. **All 2,448 seasons:** a cup is chosen in 0 seasons (208 before). 427 seasons have a different choice. Table rows: 20,182 (18,480 before). Table checks that agree: 901 (899 before). No season that agreed with its table before is worse.
2. **Nigeria, Ghana and Egypt:** each of the 22 changes is a cup that is no longer the league; 231 more league table rows.
3. 61 new tests, with 12 survey pages as fixtures (their authors are in `tests/fixtures/rsssf/README.md`).
4. 10 deliberate breaks, each caught. Break 7 (text in brackets counts) needed a test with a real name of 10 words (Rwanda 2005).

**Trade-offs:**

- The rules are words. A league with an unknown name needs `rsssf_league`.
- A page with only lower or regional competitions gives one of them as a fallback, with its reason in the log.
- The other findings of the survey (result forms such as `n/p` and `1–1`, table headings, the index, dates) come in their own changes.

## November 2026: Final tables and the table check (roadmap step 4, part 3)

**What happened:** The RSSSF adapter now reads the final tables of the top league (`RsssfAdapter.parse_tables`). The loader writes them to the new table `source_tables` (migration 002). `table_check()` compares a table with the matches. The pipeline does not use RSSSF yet (part 4).

**Why it was necessary:** Decision 7: a season is verified when the number of matches is correct **and** an independent source agrees **or** the goals agree with a final table. The tables give the second test.

**How the project did it:**

- `models/source_table.py`: `SourceTableRow` (Pydantic). Won + drawn + lost must be played.
- `sources/rsssf/tables.py`: finds the `Final Table(s)` blocks of the top league and reads the rows. Rows in other forms are problems ([decision 23](docs/decisions/0023-final-tables-and-the-table-check.md)).
- `table_check()`: compares the number of matches and the goals by sums, without team names.
- `db/migrations/002_source_tables.sql`, `RunRecorder.load(..., tables)` and `read_season_tables()`. A run with table rows replaces the table of the season and the source; a run without table rows does not change it.
- The techniques are in the module READMEs: [rsssf](src/african_football/sources/rsssf/README.md) sections 16 to 18, [db](src/african_football/db/README.md) section 14.

**Verification:**

1. **All 187 pages:** 2,074 table rows of 131 seasons. 37 problems, each real: 26 rows in two short forms, 9 rows where won + drawn + lost is not played (typos on the pages), 2 pages with two different final tables.
2. **The check:** 53 of 86 tables agree exactly with the matches. Ghana 2023/24 agrees (306 matches, 628 goals), and Soccerway agrees with RSSSF for the same season: the two tests of decision 7. The other tables show real properties of the seasons: missing results, deductions of goals, replays, typos.
3. 28 new tests. The database tests check the replacement of a table, a run without a table, the table of a different source, and the `CHECK` constraint.
4. 12 deliberate breaks, each caught. Break 11 (a walkover without a score counted as a found match) needed a new test.
5. 369 tests pass. basedpyright gives 0 errors.

**Trade-offs:**

- The check uses sums, thus it does not show which team is wrong.
- Rows in other forms are not read.
- `parse_tables` is not in the `SourceAdapter` Protocol: only RSSSF gives tables.

## November 2026: RSSSF parser (roadmap step 4, part 2)

**What happened:** `RsssfAdapter.parse` now reads the matches of the top league from an RSSSF season page. The pipeline does not use RSSSF yet (part 4).

**Why it was necessary:** RSSSF has results for seasons that Soccerway does not have. The pages are hand-written by many authors, in many forms.

**How the project did it:**

- The adapter of part 1 got all 187 season pages of the NPFL, Ghana and Egypt into `data/sources/rsssf/`: 190 requests in 10.6 minutes, 0 failures.
- `sources/rsssf/parser.py`: finds the competitions of the page (two structures), takes the first with results, and reads its lines with rules for rounds, dates, stages, results and notes ([decision 22](docs/decisions/0022-rsssf-parser.md)).
- A report for each of the 187 seasons showed each new form of the pages. Examples: a note that continues in a column at the right of the next results, tables in the middle of a league, dates of two days, a page for 11 seasons with anchors.
- Lines that look like a result but were not read are problems: in `RsssfAdapter.problems` and in the log. They are not ignored, and they do not stop the season.
- The techniques are in [src/african_football/sources/rsssf/README.md](src/african_football/sources/rsssf/README.md), sections 10 to 15.

**Verification:**

1. **All 187 pages:** 21,334 matches. 0 dates outside the years of their season. 20 problems, each a real limit (an unknown opponent, or a results grid that the parser does not read).
2. **Two sources, one season.** Ghana 2023/24: all 306 Soccerway matches are in the RSSSF output with the same date and score; RSSSF also has an abandoned match before its replay. Ghana 2017: 238 of 240 agree; the 2 others differ between the sources.
3. 47 new tests. The page tests use 14 unchanged RSSSF season pages, one for each form; their README names the authors.
4. 10 deliberate breaks, each caught. Three were caught only after new tests: other rules hid them (layered defences, module README section 12).
5. 341 tests pass. basedpyright gives 0 errors.

**Trade-offs:**

- Results grids and crosstables are not read.
- Team names are raw; one page can write one club in four ways.
- The first competition with results is the league. A page with the cup first would give the cup.

## November 2026: RSSSF adapter, discovery and fetch (roadmap step 4, part 1)

**What happened:** The project added the second source adapter, for RSSSF. It finds the seasons of a league in the RSSSF list of champions, and gets the season pages into the raw store. The parser comes in part 2. The pipeline does not use RSSSF yet.

**Why it was necessary:** RSSSF has results for old seasons that Soccerway does not have, and final tables that can verify a season (decision 7).

**How the project did it:**

- A survey of 15 RSSSF pages of 6 countries, from 1990 to 2024, before the design ([decision 21](docs/decisions/0021-rsssf-adapter-discovery-and-fetch.md)).
- `sources/rsssf/index.py`: reads a list of champions. The season comes from the text of the link, not from the file name. Each entry has the heading of its list.
- `sources/rsssf/http.py`: one request at a time, 3 seconds between requests, retries after 5, 15 and 45 seconds, no retry for a 404. Pages without a declared character set are decoded as UTF-8, Windows-1252 or Latin-1.
- `sources/rsssf/adapter.py`: `RsssfAdapter` with `discover_seasons` and `fetch`. The labels come from `season_label()` (decision 20).
- `leagues.yaml`: `rsssf_index` and `rsssf_section` for the NPFL, Ghana and Egypt.
- The techniques are in [src/african_football/sources/rsssf/README.md](src/african_football/sources/rsssf/README.md).

**Verification:**

1. 37 new tests, without the network. The fixtures are the real lists of champions of Nigeria, Ghana and Egypt, without changes. Their README names the authors, as the licence of the pages requires.
2. Deliberate breaks. Each break made the correct tests fail:

   | Break | Tests that failed |
   |---|---|
   | The section is ignored | 7, for example the Egypt 1948/49 champion |
   | A 404 is retried | `test_404_is_not_retried` |
   | No interval between requests | `test_interval_between_two_requests` |
   | The anchor stays in the page URL | `test_fetch_stores_the_page_without_the_anchor` |
   | `abandoned` is a champion | `test_abandoned_season_has_no_winner`, `test_not_finished_season_has_no_winner` |
   | `1999/00` read as 1999 to 1900 | `test_season_years[1999/00]` |
   | `fetch` without its `store` parameter | basedpyright: `"RsssfAdapter" is not assignable to declared type "SourceAdapter"` |

3. A live check: discovery for the three leagues and one page for each, 6 requests in 18 seconds. NPFL 51 seasons (1972 to 2025/26), Ghana 67 (1956 to 2025/26), Egypt 69 (1948/49 to 2025/26). Each has 2 seasons without a winner. For each league, the label `2023/2024` gave the correct page.

**Trade-offs:**

- A season without a winner is not scraped. Some of these pages have results.
- The Nigeria National League has no list of champions on RSSSF.
- The pages are hand-written. A new format can break the parser of part 2.

## November 2026: Correct labels for calendar-year seasons (version 1.2.0)

**What happened:** The Soccerway discoverer gave a calendar-year season a label with two years. For example, the NPFL 2019 season (January to July 2019) had the label `2018/2019`. Now it has the label `2019`, and its files are `2019.json` and `2019_ng1.txt`. `PIPELINE_VERSION` is now `1.2.0`.

**Why it was necessary:** The RSSSF adapter (roadmap step 4) must give each season the same label as Soccerway ([decision 20](docs/decisions/0020-one-season-label-style-for-all-sources.md)). RSSSF calls this season `2019`.

**How the project did it:**

- `season_label()` in `models/season_model.py` makes all season labels.
- `SeasonDiscoverer._parse_years_from_href()` gives `(2019, 2019)` for `npfl-2019`, not `(2018, 2019)`.
- `build_season_str()` (before: `_build_season_str()`) gives `2019` for a calendar-year season. `main.py` and the Airflow tasks use it, not their own copy of the rule.

**Verification:**

1. The discoverer ran on the live Soccerway archive. Before the change: 12 NPFL seasons and 2 Ghana seasons had a wrong label. After the change: NPFL `2019`, `2018`, ..., `2012`, `2007`, `2006`, `2005` and Ghana `2018`, `2017`. These are the same labels as on RSSSF.
2. The old unit test expected the wrong rule (`2018` gave `2017` as its start year). The test now expects `(2018, 2018)`. With the old rule put back on purpose, the two single-year tests failed.
3. New tests for `season_label()` and for the file names of a calendar-year season. 248 tests pass.

**Trade-offs:**

- The 14 seasons get new file names. Files from before version 1.2.0 keep their old names.
- Soccerway `npfl-2022-2023` and RSSSF `2023` are the same season with different labels. Step 5 must connect them.

## November 2026: The exports read from the database (roadmap step 3, part 3)

**What happened:** The JSON and TXT exports now use the matches from the database. `FootballScraper` writes the run, reads the matches back, and makes the files from them. Each run also writes the coverage of the season. The pipeline needs the database now. The output did not change. Roadmap step 3 is complete.

**Why it was necessary:** [Decision 5](docs/decisions/0005-postgresql-after-source-neutral-model.md) makes PostgreSQL the single source of truth. Before this change, the files came from the data in memory, thus they could show data that the database did not have.

**How the project did it:**

- `db/reader.py`: `read_season_matches()` gives the matches of the latest succeeded run, in the sequence of the results page, as `SourceMatch` records ([decision 19](docs/decisions/0019-exports-read-from-the-database.md)).
- `db/loader.py`: `load()` writes `season_coverage` in its transaction: expected = n × (n − 1) for n teams, found = the played and awarded matches. `fail()` writes `failed` only for a season without coverage. A `verified` season does not change.
- `FootballScraper`: the database URL is necessary. The export uses the matches from `read_season_matches()`.
- `main.py` stops before its menus if `DATABASE_URL` is not set.
- The new SQL techniques are in [src/african_football/db/README.md](src/african_football/db/README.md): the correlated subquery for the latest run, a CTE with `UNION`, and the conditional upsert (`DO UPDATE ... WHERE`).

**Verification:**

1. **Live run (the baseline).** The code of part 2 scraped Ghana 2023/24 into `data/sources/` and into the database: 306 matches, 305 halftime scores (the other match is awarded), 0 network errors, 1,304 seconds. This was also the first live run of the loader: 306 new matches and 306 new pages. The output is the baseline (`data/baselines/gh_pl_2023-24_v1.1.0.json`).
2. **Database round trip.** The reader read the 306 matches of the live run from the database. The legacy exporter made the stages. Comparison with the baseline: 306 matches, 4,590 fields, **0 differences**.
3. **The comparison can fail.** With one halftime score changed, the comparison found exactly 1 difference.
4. **The new scraper, offline.** The new `FootballScraper` ran on the raw store into a new empty database: 0 pages from the network, 51 seconds, 4,590 fields, **0 differences**. The coverage: 306 expected, `complete_single_source`.
5. 15 new tests (`tests/integration/test_reader.py`, and changed tests in `test_loader.py` and `test_soccerway_adapter.py`). The adapter test now goes from the fixture pages through the database to the output.
6. Deliberate breaks. Each break made the correct test fail:

   | Break | Test that failed |
   |---|---|
   | Export the parsed matches, not the matches from the database | `test_scraper_exports_the_matches_from_the_database` |
   | No `last_run_id` filter in the reader | `test_read_gives_only_the_matches_of_the_latest_run` |
   | No `status = 'succeeded'` in the reader | `test_failed_run_does_not_change_the_export` |
   | No `page_position` in `ORDER BY` | `test_read_keeps_the_page_sequence` |
   | No `WHERE` in the coverage upsert | `test_single_source_never_replaces_verified` |
   | `DO UPDATE` in place of `DO NOTHING` in `fail()` | `test_failed_run_keeps_the_coverage_of_an_earlier_run` |
   | Postponed matches counted as found | `test_coverage_does_not_count_a_postponed_match` |

7. 242 tests pass. basedpyright gives 0 errors.

**Trade-offs:**

- The pipeline needs Docker and the database, also for one season.
- The coverage rule *n × (n − 1)* is correct only for a double round-robin league. Other formats show `incomplete` until the value for each season comes into the configuration (roadmap step 5).
- The matches that a later run did not find are not exported. A person must examine them in the database (the query is in `docs/database.md`).

## November 2026: The loader writes each run to the database (roadmap step 3, part 2)

**What happened:** When `DATABASE_URL` is set, `FootballScraper` now writes each scrape to the pipeline database: the league, the season, the run, the stored pages and the matches. A new scrape updates the matches. The JSON and TXT exports did not change. They still come from the scraper output.

**Why it was necessary:** Part 3 makes the exports from the database. The database must first have the matches, and a record of each run. The run record also shows the runs that failed or stopped, which the log files showed before.

**How the project did it:**

- `db/loader.py`: `RunRecorder` with `start()`, `load()` and `fail()`, and `LoadSummary` ([decision 18](docs/decisions/0018-loader-records-each-run.md)). Three transactions for each run.
- `FootballScraper` has a new parameter `database_url`. `main.py` and the Airflow task give it `DATABASE_URL`. Without it, the scraper logs a warning and works as before.
- `page_position` records the sequence of each match on the results page. The exports of part 3 need it.
- The log shows what the run wrote: new and changed matches, new pages, and the matches that the source does not show now.
- The techniques are in [src/african_football/db/README.md](src/african_football/db/README.md): the upsert, `xmax = 0`, `IS DISTINCT FROM`, `now()` and `clock_timestamp()`, `LiteralString`.
- `docs/database.md`: how runs are recorded, and four queries for the runs and the matches.

**Verification:**

1. 16 new tests (`tests/integration/test_loader.py`) on a new database for each test. The scraper tests use a fake adapter, thus they do not need a browser.
2. Deliberate breaks. Each break made exactly one test fail:

   | Break | Test that failed |
   |---|---|
   | `load()` without its transaction | `test_failed_load_writes_nothing` |
   | `updated_at = now()` on each run | `test_second_run_with_the_same_data_changes_nothing` |
   | `<>` in place of `IS DISTINCT FROM` | `test_changed_match_is_updated` |
   | `except Exception` in place of `BaseException` | `test_scraper_marks_a_cancelled_run` |
   | `pages_fetched` counts all pages | `test_pages_fetched_counts_only_the_pages_of_this_run` |

3. The SQL facts in the module README were checked in `psql`: the `NULL` comparisons, `xmax` after an insert and after an update, and `now()` after a 0.2 second wait.
4. A load of 306 matches (the size of a Ghana season) takes 0.5 seconds.
5. The four queries in `docs/database.md` gave the expected rows on a database with a succeeded, a changed, a failed and a running run.
6. 227 tests pass. basedpyright gives 0 errors, without `# pyright: ignore`.

**Trade-offs:**

- The database is optional until part 3. A run without `DATABASE_URL` is not in the database.
- The matches that the source does not show again stay in the database. A person must examine them (the query is in `docs/database.md`).
- The scraper uses a synchronous connection in an async method. For one season at a time, this is sufficient.

## November 2026: The pipeline database and the migration runner (roadmap step 3, part 1)

**What happened:** The project added the pipeline database, its first schema and a migration runner. CI now runs the database tests against PostgreSQL 18. The pipeline does not write to the database yet, thus the output did not change.

**Why it was necessary:** Roadmap step 3 makes PostgreSQL the single source of truth ([decision 5](docs/decisions/0005-postgresql-after-source-neutral-model.md)). The loader (part 2) and the exports from the database (part 3) need the tables, a way to change them, and tests against a real database.

**How the project did it:**

- `docker-compose.yaml`: the `pipeline-db` container ([decision 14](docs/decisions/0014-separate-postgresql-18-container.md)). `.env.example` gives `DATABASE_URL`.
- `db/migrations/001_initial.sql`: six tables with constraints ([decision 16](docs/decisions/0016-database-repeats-sourcematch-rules.md)).
- `db/migrate.py`: the migration runner ([decision 15](docs/decisions/0015-plain-sql-migrations-not-alembic.md)). Run it with `uv run --env-file .env python -m african_football.db.migrate`.
- `tests/conftest.py`: the fixture `empty_database` makes a new database for each test and deletes it after the test. The `db` marker shows the tests that need PostgreSQL.
- CI: a PostgreSQL 18 service in the `test` job, and a step that applies the migrations. `sqlfluff lint` in the `lint` job ([decision 17](docs/decisions/0017-sqlfluff-formats-sql.md)).
- `airflow/docker-compose.yaml` includes the root Compose file, and gives `DATABASE_URL` to the Airflow tasks.
- New dependencies: `psycopg[binary]` (the PostgreSQL driver) and `sqlfluff` (dev).

**Verification:**

1. The container is healthy, and the port is open only on `127.0.0.1`. The data stays after `docker compose down` and `up`.
2. 15 inserts of bad data: each one stopped at the correct constraint. The correct inserts passed.
3. The runner applies `001` on an empty database. A second run applies nothing. The checksum in `schema_migrations` is the same as the `sha256sum` of the file.
4. 19 runner tests pass. With the transaction removed, `test_file_and_its_record_are_one_transaction` fails ([decision 15](docs/decisions/0015-plain-sql-migrations-not-alembic.md)).
5. With `CI=true` and no `DATABASE_URL`, the 11 database tests fail. They do not skip.
6. `docker compose -f airflow/docker-compose.yaml config` shows `pipeline-db` and the volume `african-football-pipeline-db`.

**Trade-offs:**

- Docker is necessary for the database tests and for the pipeline database.
- The `test` job in CI starts a PostgreSQL container. This adds some seconds to each run.
- The migration files are now history. A change to an applied file stops the runner. A schema change needs a new file.

## November 2026: Soccerway adapter and the switch (roadmap step 2, part 3b)

**What happened:** `FootballScraper` now uses the new parts of step 2. The pipeline gets the pages into the raw store, parses the stored pages in Python, and makes the JSON with the legacy exporter. The output did not change. Roadmap step 2 is complete. `PIPELINE_VERSION` is now `1.1.0`.

**Why it was necessary:** Before, the scraper read the pages in the browser and made the output in one step. A parser repair needed a new scrape of approximately 30 minutes for each season. An interrupted run started again from the beginning.

**How the project did it:**

- `sources/soccerway/adapter.py`: `SoccerwayAdapter` with `discover_seasons`, `fetch` and `parse`. The adapter starts and stops the browser.
- `fetch` keeps each page that it loads. A match page is *complete* when the store has it in the league timezone **and** the parser finds a halftime score in it. Only incomplete pages are loaded again. The adapter keeps a page without a halftime score, because the page can contain the kick-off time.
- `parse` reads the stored pages. It does not use a browser or the network.
- `FootballScraper` is now a short wrapper: fetch, parse, legacy exporter, statistics. Its public methods did not change. Thus, `main.py` and the Airflow tasks did not change, but Airflow now puts the raw store in the mounted `data/` folder.
- `FootballScraper` assigns the adapter to a variable of the type `SourceAdapter`. Thus, basedpyright compares the adapter with the Protocol ([decision 11](docs/decisions/0011-adapter-interface-is-a-protocol.md)).
- The project removed the old code: the JavaScript parser, `parse_match_row`, the halftime loop and the parity tests (approximately 450 lines).
- The adapter keeps the parsed match pages by sha256. Thus, `fetch` and `parse` do not parse the same page two times.

**A bug that the new code corrected:** In the old scraper, a page that loaded without a halftime score was tried again only after pass 1. In pass 2, the scraper did not record it, thus pass 3 did not try it, and the log showed "0 failed". The baseline run showed this: pass 3 reported 0 failures, but two matches had no halftime score. The adapter tries such a page in each pass, and again in the next run.

**Verification:**

1. **Baseline.** The old scraper (version 1.0.1) scraped Ghana 2023/24 in Africa/Accra time: 306 matches. Two halftime scores were missing because of slow pages. A manual check of the two pages gave the values (0 - 1 and 0 - 0). The project added the two values to the baseline and kept the original file.
2. **Live run of the new code:** 306 matches, 305 halftime scores, 0 network errors, 1,236 seconds. The new code found the two halftime scores itself. They agree with the manual check.
3. **Comparison:** 306 matches, 4,590 match fields: **0 differences**. To make sure that the comparison can fail, the project compared the new output with the original baseline. The comparison found exactly the two missing halftime scores.
4. **Run again from the raw store:** no requests to Soccerway, the same output. 92 seconds. With the cache of parsed pages: 47 seconds, 26 times faster than the live run.
5. **Tests that were broken on purpose:**
   - A wrong return type in `SoccerwayAdapter.parse`: basedpyright gave an error at the `SourceAdapter` variable.
   - The old retry rule: the retry test failed (2 passes instead of 3).
6. **Offline tests of `fetch`** (`test_soccerway_adapter.py`): Playwright answers each request with a fixture page. A second fetch sends no request. A damaged page is loaded again, and only that page.
7. 192 tests pass. basedpyright gives 0 errors.

**Trade-offs:**

- The raw store uses disk space: 24 MB for this season.
- A run from the raw store is not instant. Most of the 47 seconds is the parse of 305 large pages.
- The adapter loads each match page in the browser, also for a page that the store has but that is not complete. For a season with many slow pages, a run can take some minutes.
- `FootballScraper` stays until the Source Manager (roadmap step 6).

## November 2026: Legacy exporter (roadmap step 2, part 3a)

**What happened:** The project added `exports/legacy.py`. It makes the current JSON match format from `SourceMatch` records. The pipeline does not use it yet. Thus, the output did not change.

**Why it was necessary:** `SourceMatch` keeps goals and penalty goals in different fields, and it uses numbers and dates. The current JSON and TXT files use a different format. The exporter keeps the special rules of this format in one location:

- For a penalty shootout, `home_score` and `away_score` contain the shootout score, and `full_time_score` contains the score before the shootout (`0-0`, without spaces).
- All scores are text. The halftime score has spaces (`2 - 1`).
- The date is `DD.MM.YYYY`, or `DD.MM.YYYY HH:MM` if the kick-off time is known.
- An awarded match always has the `awarded_reason` `walkover`.
- The keys have the same sequence as before. The checksum of `file_saver` sorts the keys, but the JSON files show the keys in their sequence.

**How:** `to_legacy_match` changes one `SourceMatch` into one dictionary. `to_legacy_stages` puts the dictionaries into stages, with `total_rounds` and `total_matches`. See [decision 13](docs/decisions/0013-build-new-code-next-to-old-code.md) for the parity tests.

**Verification:**

- Parity tests on the league fixture and the cup fixture: all dictionaries are equal to the output of `parse_match_row`, also in key sequence. A third test adds the match page (kick-off time and halftime score).
- The project broke the exporter two times on purpose: spaces in `full_time_score`, and two keys in a different sequence. The tests failed with the exact differences.
- 10 new tests. All 209 tests pass. basedpyright gives 0 errors.

**Trade-offs:** The exporter keeps the special rules of the legacy format alive. New outputs, for example the database in roadmap step 3, must use `SourceMatch` directly, not this format.

## November 2026: Type checking in CI

**What happened:** The `lint` job in CI now runs `basedpyright`.

**Why:** [Decision 11](docs/decisions/0011-adapter-interface-is-a-protocol.md) showed a gap. Only a type checker examines the `SourceAdapter` Protocol, but no type checker ran automatically.

**How:** See [decision 12](docs/decisions/0012-basedpyright-in-standard-mode.md) and [Code Checks](docs/development.md#code-checks). The project corrected the 21 errors before it added the check. Thus, the check started with no errors.

**Trade-offs:** The `lint` job takes approximately 4 seconds more. The type checker is not in the pre-commit hook, because it takes approximately 9 seconds on a laptop.

## November 2026: Source-neutral model and Python parser (roadmap step 2, parts 1 and 2)

**What happened:** The project added the first parts of the multi-source structure. The pipeline does not use them yet. Thus, the output did not change.

- Part 1: the `SourceMatch` model, the `SourceAdapter` interface, and the raw page store (`RawStore`). See decisions 8, 10 and 11.
- Part 2: a Python parser for the stored Soccerway pages, with a parity test against the JavaScript parser. See [decision 9](docs/decisions/0009-parse-in-python-not-in-browser.md).

**Why it was necessary:** The old scraper reads the page in the browser and makes the output in one step. Thus, a parser repair needed a new scrape, and the data format followed the Soccerway page. The new parts keep the raw pages, parse them in Python, and make records that do not depend on the source.

**How the project did it:**

- `models/source_match.py`: `SourceMatch` and `MatchStatus`. Goals and penalty goals are in different fields. `MatchStatus` replaces the `awarded` and `penalty_shootout` flags.
- `sources/base.py`: `SourceAdapter` and `RawDocument`.
- `sources/raw_store.py`: `RawStore`.
- `sources/soccerway/parser.py`: the parser. The functions `parse_round` and `parse_kickoff` moved here from the old scraper. The old scraper imports them, thus each function exists one time only.

**Verification:**

- 20 tests for `RawStore` and 22 tests for `SourceMatch`.
- 18 parser tests without a browser, and 2 parity tests with Chromium.
- All 199 tests pass.

**Next (part 3):** the legacy JSON exporter (part 3a), then the Soccerway adapter (`fetch` and `parse`) and the change from the old scraper to the adapter (part 3b). The project will verify the change against a saved live scrape of Ghana 2023/24. The JSON output must be the same.

## November 2026: Faster CI and a pre-commit hook

**What happened:** CI took 7–9 minutes for each run. Now it takes less than 1 minute.

**Why:** The step that installs the system packages for Chromium used `apt-get`. The Ubuntu package server was slow (64 kB/s). Each check, also the format check, waited for this step.

**How:** See [Code Checks](docs/development.md#code-checks). The `lint` job does not install a browser. The `test` job runs in the Playwright Docker image, which contains the system packages. A pre-commit hook runs Ruff and file checks before each commit.

**Trade-offs:**

- The tag of the Docker image must agree with the Playwright version in `uv.lock`. A person must change the two together.
- The Docker image download takes approximately 20 seconds of each run.
- Each clone must run `uv run pre-commit install` one time.

## November 2026: Kick-off times in local league time

**What happened:** After the Soccerway repair, the results page showed only the match date (`15.09.2023`). The kick-off time was not in the data.

**Why it was necessary:** The kick-off time is useful data. During this work, the project also found a larger problem: Soccerway shows all dates and times in the timezone of the browser. Thus, the data changed with the computer that ran the scraper. For example, the same match showed 16:00 in Lagos, 15:00 in Accra and 18:00 in Cairo. All earlier data used West Africa Time (WAT), also for Ghana and Egypt. In a Docker container, the timezone is usually UTC, so Airflow runs gave different times again.

**How the project changed it:**

- Each league in `leagues.yaml` now has a necessary `timezone` field. The configuration loader stops if the field is missing or not known.
- The scraper sets the browser timezone to the league timezone. Thus, all dates and kick-off times are in local league time on all computers.
- The scraper reads the kick-off from the match page (`15.09.2023 18:30`). It uses the same page load as the halftime score, so there are no extra page loads.
- The Airflow tasks now use `dataclasses.asdict()` for the league configuration. Before, a manual list of fields would lose new fields, for example `timezone`.

**Limits:**

- The scraper gets the kick-off time only for leagues with `fetch_halftime: true`. For other leagues, the data has the date only.
- Awarded matches have the date only, because the scraper does not open their match pages.
- The earlier JSON files contain WAT times. For Ghana and Egypt, these times are not local times. Scrape these seasons again to get the correct times.

**Verification:** A live check used the scraper code and the league configuration. For Ghana, the kick-off times were one hour earlier than the earlier WAT data (for example 19:30 WAT became 18:30 Africa/Accra). This is correct. For Nigeria, the time did not change (16:00 Africa/Lagos), because WAT is the local time.

## November 2026: Soccerway scraper repair

**What happened:** Soccerway changed the structure of its pages. The scraper then gave incomplete data and did not show an error. Season discovery continued to work. But on the results pages, these problems occurred:

| Problem | Old selector | Result |
|---|---|---|
| The "Show more matches" button moved to a new element | `a.wclButtonLink` | Only the first 100 matches of a season loaded |
| The match date element has a new name | `div.event__time` | Each row had a timeout on the date, and the scraper lost the matches |
| The awarded and penalty indicator moved into the date cell | `.event__stage--block` | The scraper did not mark awarded matches |
| The score layout changed (penalties now show as `0(3)`) | `.event__part` | Penalty matches lost their full-time score |
| The halftime score structure changed | `1st Half` → `span//div` | The scraper found no halftime scores |

**Why it occurred:** Soccerway now uses the Flashscore frontend. Its class names contain a build hash, and the hash changes at each release. Some selectors used these names, or used elements that the site removed.

**How the project repaired it:**

- All selectors are now in one block in `scraper.py`. They use only stable attributes. Refer to [Design Decisions](docs/design.md).
- The scraper reads each match row in one JavaScript pass in the page. Before, it used approximately seven browser calls for each row. Thus, scraping is also faster.
- A pure function, `parse_match_row`, parses each row. Unit tests test this function.
- The project saved fixtures from the live site: a league round, an awarded match, a cup penalty shootout, a cup walkover, and the halftime block of a match page. Tests run the selectors on these fixtures without the network.
- If a "Show more" click loads no new matches, the scraper stops. This prevents an infinite loop.
- The halftime step writes a progress line to the log after each 15 match pages. Before, the log showed nothing during this step, and the step can take 40 minutes.
- On a match page, the scraper now waits only for the halftime score, not for the full page load. Before, ads and trackers kept some pages busy for more than 30 seconds, and the halftime step took more than one hour for one season. Now most pages take 3 to 5 seconds.
- The JSON output format did not change. Thus, the TXT export did not need changes.

The repair also corrected these bugs:

- The scraper compared penalty scores as text. Thus, `"10"` was less than `"9"`. Now the scraper compares the scores as numbers.
- A walkover row with no score (`-`) showed as `- - - (awarded)` in the export. Now it shows as `awarded`.
- Before, the scraper marked as a penalty shootout each match that had an indicator and partial scores. This gave an incorrect result for some matches that ended after extra time. Now the scraper finds a shootout only from the penalty score.

**Verification:** On 2026-11-17, the repaired scraper did a live scrape of Ghana Premier League 2023/2024. The project compared the result with an earlier scrape of the same season, match by match:

- The scraper found 306 matches. The earlier scrape also had 306 matches, with the same match IDs.
- The scraper found 305 halftime scores. The one match without a halftime score is an awarded match.
- All fields are the same, except the date format. Soccerway now shows `15.09.2023` (with the year, without the kick-off time). Before, it showed `15.09. 19:30`.
- The full run took 40 minutes. In the first halftime pass, 8 of 305 match pages failed. All 8 were successful in the second pass.
