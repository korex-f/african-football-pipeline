# African Football Data Pipeline

This pipeline collects historical football data for African domestic leagues. It collects match results and final tables from Soccerway and RSSSF, stores them in PostgreSQL, reconciles and verifies them across sources, normalises team names, and exports complete seasons as OpenFootball Football.TXT files.

The pipeline uses Python, Playwright, Airflow, and PostgreSQL. PostgreSQL is the central store of the pipeline data. It runs on a local computer (the Airflow DAG), and each week by itself on GitHub Actions with a free Neon PostgreSQL database ([decision 46](docs/decisions/0046-github-actions-weekly-run.md)). Paid cloud platforms (S3, Snowflake, Databricks) are not in the scope of the project. For the reasons, refer to [decision 1](docs/decisions/0001-no-cloud-platforms.md).

The code uses typed Python, automated tests, and conventional commits. The tests include regression tests that use saved copies of web pages.

## Table of Contents

- [Architecture](#architecture)
- [Data Flow](#data-flow)
- [Database Schema](#database-schema)
- [Getting Started](#getting-started)
- [Data Quality](#data-quality)
- [Retry Logic](#retry-logic)
- [Currently Supported Leagues](#currently-supported-leagues)
- [Documentation](#documentation)
- [Roadmap](#roadmap)
- [Tech Stack](#tech-stack)

## Architecture

```
config/
├── leagues.yaml                  ← League definitions (add a league = add a YAML block)
└── canonical_teams/              ← Per-league team name files (one YAML file for each league)
    ├── nigeria_npfl.yaml
    └── ...

src/african_football/
├── __init__.py                   ← Package version (__version__ = 2.0.0)
├── models/
│   ├── league_model.py           ← LeagueConfig dataclass with capability flags and overrides
│   ├── season_model.py           ← SeasonStatus enum + SeasonRecord
│   ├── source_match.py           ← SourceMatch: the match record of one source (Pydantic)
│   └── source_table.py           ← SourceTableRow: one row of a final table (Pydantic)
├── config/
│   ├── config_loader.py          ← YAML → validated LeagueConfig objects
│   └── paths.py                  ← ProjectPaths dataclass for explicit repository paths
├── scraping/
│   ├── url_builder.py            ← Soccerway archive URL builder
│   └── season_discoverer.py      ← Discovers seasons + champions from Soccerway archive pages
├── sources/
│   ├── base.py                   ← SourceAdapter Protocol + RawDocument
│   ├── raw_store.py              ← RawStore: stored pages + manifest.json (atomic writes, path checks)
│   ├── soccerway/
│   │   ├── adapter.py            ← SoccerwayAdapter: fetch with Playwright, parse matches and tables
│   │   ├── parser.py             ← Reads stored HTML with BeautifulSoup
│   │   └── standings.py          ← Reads stored standings pages into SourceTableRow records
│   └── rsssf/
│       ├── README.md             ← The techniques of the module
│       ├── adapter.py            ← RsssfAdapter: discover seasons, fetch pages (plain HTTP)
│       ├── index.py              ← Reads an RSSSF list of champions
│       ├── patterns.py           ← Regex vocabulary, text cleaners and result-line classifiers
│       ├── competitions.py       ← Splits a season page into competitions and chooses the top league
│       ├── parser.py             ← Reads the matches of the top league from a season page
│       ├── tables.py             ← Reads the final tables, and compares them with the matches
│       └── http.py               ← One request at a time, with an interval and retries
├── db/
│   ├── README.md                 ← Database ERD and SQL techniques (upsert, xmax, IS DISTINCT FROM)
│   ├── migrate.py                ← Migration runner (af-migrate)
│   ├── queries.py                ← connect_db() with keepalives/retry, require_database_url(), shared CTE
│   ├── loader.py                 ← RunRecorder: writes each run, pages, matches, tables; fails stale runs
│   ├── reader.py                 ← Reads the latest matches and final tables from PostgreSQL
│   ├── coverage.py               ← Calculates expected matches, found matches and season coverage
│   ├── teams.py                  ← Writes canonical teams and aliases to the database; sets match team IDs
│   ├── season_labels.py          ← Removes old RSSSF season data after a title changes a season label
│   ├── season_links.py           ← Links equivalent seasons of two sources by match dates or overrides
│   ├── match_pairs.py            ← Pairs equivalent matches of two sources
│   ├── verification.py           ← Sets seasons to verified when a second source or a final table agrees
│   └── migrations/
│       ├── 001_initial.sql       ← The first schema: leagues, seasons, runs, raw_documents, matches, coverage
│       ├── 002_source_tables.sql ← The final tables of the seasons
│       ├── 003_teams.sql         ← Canonical teams, aliases and match team IDs
│       ├── 004_season_scoped_aliases.sql ← Season-scoped aliases with a btree_gist exclusion constraint
│       ├── 005_season_links.sql  ← Season links between sources
│       ├── 006_match_pairs.sql   ← Match pairs and comparison flags
│       └── 007_indexes.sql       ← Indexes for latest-run, match and document lookups
├── pipeline/
│   ├── source_manager.py         ← collect_season() + fallback (Soccerway → RSSSF) and retries
│   ├── run.py                    ← CLI (af-run): discover → collect → check → export
│   ├── submission.py             ← CLI (af-submission): exports complete seasons to OpenFootball TXT
│   ├── airflow_tasks.py          ← Task functions that the Airflow DAG and scheduled.py call
│   ├── scheduled.py              ← CLI (af-scheduled) for the weekly run on GitHub Actions
│   ├── openfootball_compare.py   ← Compares the submission files with openfootball/world
│   └── openfootball_prepare.py   ← Prepares branches and pull request texts for NEW OpenFootball seasons
├── exports/
│   └── football_txt.py           ← SourceMatch → the Football.TXT text of OpenFootball
└── utils/
    ├── logger.py                 ← PipelineLogger (console + PID-qualified file)
    └── team_normalizer.py        ← Exact alias matching with review log

tools/                            ← Standalone utilities (extract, merge, format teams)

airflow/
├── dags/african_football_pipeline.py ← Thin DAG: migrations → league codes → run_league (3 at a time) → report
├── Dockerfile                    ← Airflow image with the project and Chromium
├── docker-compose.yaml           ← Local Airflow stack (includes the root docker-compose.yaml)
└── .env.example                  ← Example file for the local Airflow settings (copy to airflow/.env)

.github/workflows/
├── ci.yml                        ← Tests, code checks and OpenFootball parser check for each pull request
├── openfootball-pr.yml           ← After the weekly run, or by hand: NEW seasons not submitted → branches of the fork of openfootball/world
└── weekly-pipeline.yml           ← The weekly run on GitHub Actions: all leagues → files to the branch submission-files

scripts/
├── check_football_txt.sh         ← Checks Football.TXT files with the parser of OpenFootball (fbtok)
├── football_txt_to_json.rb       ← Football.TXT files → JSON with the parser of OpenFootball (for the comparison)
└── write_football_txt_samples.py ← Sample files with each form, for the check in the CI

docker-compose.yaml               ← The pipeline database (pipeline-db, PostgreSQL 18)
.env.example                      ← DATABASE_URL for local work (copy to .env)

tests/
├── unit/                         ← Pure-function tests (no browser, no network)
├── integration/                  ← Component wiring, database and saved-page regression tests
├── fixtures/soccerway/           ← Trimmed copies of real Soccerway pages
└── fixtures/rsssf/               ← Unchanged RSSSF pages: lists of champions, and season pages
                                    in each form (authors in its README)

data/
├── sources/{source}/{league}/{season}/ ← Raw pages (.html.gz) + manifest.json
├── submission/{country}/{league}/      ← OpenFootball Football.TXT submission files
└── logs/unmatched_teams/               ← Flagged names for manual curation
```

> **Why are the modules separate?** The models, config, scraping, and utils modules are independent. Thus, the CLI and Airflow use the same library code. The Airflow tasks call `pipeline/airflow_tasks.py`, which calls `run_league()` of `pipeline/run.py`, the function of the command line. The DAG file does not contain pipeline logic ([decision 43](docs/decisions/0043-airflow-dag.md)).

For the early design choices (config-driven leagues, two-phase season records, capability flags, stable selectors), refer to [Design Notes](docs/design.md).

## Data Flow

```
leagues.yaml + canonical_teams/*.yaml
    │
    ▼
pipeline/run.py (discovery)
    ├──→ SeasonDiscoverer             ──→ Soccerway archive seasons
    └──→ RsssfAdapter.discover_seasons ──→ RSSSF list of champions
    │
    ▼
SourceManager (fallback: Soccerway → RSSSF; resume skips done seasons)
    │
    ├──→ Adapter.fetch ──→ RawStore (data/sources/{source}/{league}/{season}/)
    ├──→ Adapter.parse + parse_tables ──→ SourceMatch & SourceTableRow (Pydantic)
    └──→ RunRecorder.load ──→ PostgreSQL (collection_runs, raw_documents,
                               source_matches, source_tables, season_coverage)
    │
    ▼
Checks in PostgreSQL
    ├──→ db/teams.py         (canonical team IDs + season-scoped aliases)
    ├──→ db/season_links.py  (link seasons across sources by match dates)
    ├──→ db/match_pairs.py   (pair matches across sources)
    └──→ db/verification.py  (set verified via second source or final table)
    │
    ▼
Exports (read from PostgreSQL via db/reader.py)
    └──→ pipeline/submission.py + exports/football_txt.py
             ──→ data/submission/{country}/{league}/{season}_{code}.txt (OpenFootball)
```

## Database Schema

PostgreSQL 18 stores all collection metadata, matches, final tables, canonical teams, and cross-source reconciliation records. For SQL conventions and migration details, refer to [db/README.md](src/african_football/db/README.md) and [The Pipeline Database](docs/database.md).

```mermaid
erDiagram
    leagues {
        text league_code PK
        text name
        text country
        text timezone
    }

    seasons {
        bigint season_id PK
        text league_code FK,UK
        text label UK
        int start_year
        int end_year
    }

    collection_runs {
        bigint run_id PK
        bigint season_id FK
        text source
        text pipeline_version
        timestamptz started_at
        timestamptz finished_at
        text status
        int pages_fetched
        int matches_parsed
        text error
    }

    raw_documents {
        bigint raw_document_id PK
        bigint season_id FK
        bigint first_run_id FK
        text source
        text url UK
        text path
        text timezone
        text sha256 UK
        timestamptz fetched_at
    }

    source_matches {
        bigint source_match_pk PK
        bigint season_id FK
        bigint last_run_id FK
        text source UK
        text source_match_id UK
        int page_position
        text stage
        text round_name
        int round_number
        date match_date
        time kickoff_local
        text timezone
        text home_team_raw
        text away_team_raw
        text home_team_key
        text away_team_key
        text home_team_id FK
        text away_team_id FK
        smallint home_goals
        smallint away_goals
        smallint ht_home
        smallint ht_away
        smallint pen_home
        smallint pen_away
        text status
        text_array raw_documents
        timestamptz first_seen_at
        timestamptz updated_at
    }

    source_tables {
        bigint source_table_pk PK
        bigint season_id FK
        bigint run_id FK
        text source
        text stage
        smallint row_number
        smallint position
        text team_raw
        smallint played
        smallint won
        smallint drawn
        smallint lost
        smallint goals_for
        smallint goals_against
        smallint points
        text note
    }

    season_coverage {
        bigint season_id PK,FK
        int expected_matches
        int found_matches
        text status
        bigint last_run_id FK
        timestamptz updated_at
    }

    teams {
        text team_id PK
        text canonical_name
    }

    team_aliases {
        text league_code
        text alias
        text alias_key
        text team_id FK
        int from_start_year
        int to_start_year
    }

    season_links {
        bigint season_id_a PK,FK
        bigint season_id_b PK,FK
        text method
        timestamptz created_at
    }

    match_pairs {
        bigint source_match_pk_a PK,FK
        bigint source_match_pk_b PK,FK
        int days_apart
        boolean same_status
        boolean same_score
        timestamptz created_at
    }

    schema_migrations {
        text version PK
        text name
        text checksum
        timestamptz applied_at
    }

    leagues ||--o{ seasons : "has"
    seasons ||--o{ collection_runs : "recorded by"
    seasons ||--o{ raw_documents : "stores"
    collection_runs ||--o{ raw_documents : "first fetched"
    seasons ||--o{ source_matches : "contains"
    collection_runs ||--o{ source_matches : "last seen in"
    seasons ||--o{ source_tables : "has table"
    collection_runs ||--o{ source_tables : "written by"
    seasons ||--o| season_coverage : "tracked by"
    collection_runs ||--o{ season_coverage : "last run"
    teams ||--o{ team_aliases : "known as"
    teams ||--o{ source_matches : "home team"
    teams ||--o{ source_matches : "away team"
    seasons ||--o{ season_links : "season A"
    seasons ||--o{ season_links : "season B"
    source_matches ||--o{ match_pairs : "match A"
    source_matches ||--o{ match_pairs : "match B"
```

## Getting Started

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- Docker with Docker Compose 2.20 or later (for the pipeline database)

### Installation

```bash
git clone https://github.com/korex-f/african-football-pipeline.git
cd african-football-pipeline

# Install dependencies
uv sync

# Install Playwright browser
uv run playwright install chromium

# Install the Git pre-commit hook (do this one time in each clone)
uv run pre-commit install

# Make your local settings file (do not commit .env)
cp .env.example .env

# Start the pipeline database and make the tables
docker compose up -d --wait
uv run --env-file .env af-migrate
```

The pipeline database is a PostgreSQL 18 container (`pipeline-db`, `localhost:5433`). For the connection, the migrations and the use with Airflow, refer to [The Pipeline Database](docs/database.md).

### Running the Pipeline

```bash
# The pipeline database must run (docker compose up -d)

# Run all steps (discover → collect with fallback → reconcile → verify → export)
uv run --env-file .env af-run --all
uv run --env-file .env af-run --league gh_pl
uv run --env-file .env af-run --league gh_pl --season 2023/2024
uv run --env-file .env af-run --all --no-resume   # also the seasons that are done

# Export OpenFootball TXT files again from PostgreSQL without scraping
uv run --env-file .env af-submission --all
```

`af-run` (`african_football.pipeline.run`) gets each season from Soccerway, and falls back to RSSSF when Soccerway has no page for the season, fails, or gives fewer matches than expected ([decision 39](docs/decisions/0039-source-manager.md)). It shares one Playwright browser per league, closes the database connection during page fetches, and then runs season linking, match pairing, verification, and submission export. Each complete season gets one OpenFootball TXT file in `data/submission/{country}/{league_code}/`, from its first complete source ([decision 42](docs/decisions/0042-submission-files.md)), in the Football.TXT form of [openfootball/world](https://github.com/openfootball/world) ([decision 47](docs/decisions/0047-openfootball-format.md)). The OpenFootball parser checks the files in CI and in the weekly run: `scripts/check_football_txt.sh FOLDER` ([decision 48](docs/decisions/0048-openfootball-parser-check.md)). An incomplete season gets no file, also if its count of matches is complete: a season in `incomplete_seasons` of `config/leagues.yaml`, or a season with very few teams, for example a page with only the final ([decision 44](docs/decisions/0044-incomplete-seasons.md)). A second run skips seasons that are done: verified, or complete and not in the current year ([decision 41](docs/decisions/0041-pipeline-resume.md)).

**The weekly run.** Each Monday the workflow `weekly-pipeline.yml` runs all the leagues on GitHub Actions with `af-scheduled` and the Neon database (the repository secret `DATABASE_URL`). The newest submission files are on the branch [`submission-files`](../../tree/submission-files) and in the artifact of each run. The branch also has `COMPARISON.md`: which seasons are new to openfootball/world, which are the same, and which are different ([decision 49](docs/decisions/0049-openfootball-comparison.md)). After each weekly run, the workflow Prepare OpenFootball PR puts the NEW seasons that are not submitted on branches of the fork of openfootball/world, and its run summary gives the links to open the pull requests ([decisions 50](docs/decisions/0050-openfootball-pr-workflow.md) and [51](docs/decisions/0051-openfootball-auto-prepare.md)). It can also run by hand for one league. To run it now: Actions > Weekly pipeline > Run workflow (the input `leagues` chooses leagues). For the setup (Neon, the first load, the secret), refer to [decision 46](docs/decisions/0046-github-actions-weekly-run.md). To see the Neon data from your computer, refer to [The Neon database](docs/database.md#the-neon-database).

### Example Output

```
======================================================================
  PIPELINE REPORT
======================================================================
  gh_pl (Ghana Premier League):
    collected: 1 (1 complete, 0 short, 0 failed)
    skipped:   25
    checks:    0 links, 240 pairs, 1 newly verified
    files:     26 submission files written
======================================================================
```

### Running Tests

```bash
# All tests
uv run pytest -v

# Unit tests only
uv run pytest tests/unit/ -v

# Integration tests only
uv run pytest tests/integration/ -v

# All tests, also the database tests (the pipeline database must run)
uv run --env-file .env pytest -v
```

The tests with the `db` marker need PostgreSQL. Without `DATABASE_URL`, pytest skips them. In CI, a missing `DATABASE_URL` is an error, not a skip. Each database test makes a new empty database, and deletes it after the test. Thus, the tests do not change the data in `football`.

The Soccerway tests use saved pages in `tests/fixtures/soccerway/`. They do not use the network:

- `tests/unit/test_soccerway_parser.py` tests the parser selectors. It does not need a browser.
- `tests/integration/test_soccerway_fixtures.py` tests the two selectors that the browser uses during `fetch`. It needs the Playwright Chromium installation.
- `tests/integration/test_soccerway_adapter.py` runs the real `fetch` code. Playwright stops each request of the browser and answers it with a fixture page (`page.route`). Thus, the tests examine page loads, the "Show more" loop, the halftime wait, retries and resume without a request to Soccerway.

If Soccerway changes its pages, get new fixtures from the live site. Then, run these tests. The failed tests show which selector does not work.

### Code Checks

A pre-commit hook runs Ruff, sqlfluff and file checks before each commit. GitHub Actions runs a `lint` job (Ruff, basedpyright, sqlfluff) and a `test` job (pytest with PostgreSQL 18). For the details and the version rules, refer to [Development](docs/development.md).

```bash
uv run pre-commit run --all-files   # all hooks on all files
uv run basedpyright                 # type check
```

### Standalone Tools

```bash
# Extract team names from TXT exports
uv run python tools/extract_teams.py

# Merge per-season team files into master list
uv run python tools/merge_teams.py

# Reformat TXT files with aligned columns
uv run python tools/format_matches.py
```

## Data Quality

### Validation

Every collection run validates parsed matches and standings rows with strict Pydantic models (`SourceMatch` and `SourceTableRow`) and repeats key structural rules as PostgreSQL `CHECK` constraints (`001_initial.sql`, `002_source_tables.sql`).

### Change Detection

`raw_documents` deduplicates stored HTML pages by `(url, sha256)`. On re-collection, `RunRecorder.load()` updates `source_matches.updated_at` only when a match field changes (`IS DISTINCT FROM`) and logs new, changed, and missing match counts.

### Team Name Normalisation

`TeamNormalizer` resolves raw team names by exact aliases only. It uses the same key rule as PostgreSQL: lowercase, trimmed, and single spaces. Unmatched names stay unchanged. The normalizer writes each unmatched name once per run to `data/logs/unmatched_teams/` with the closest suggestion (similarity 0.70 or more). If both sides of a match resolve to the same team, the export stops with a `ValueError`.

Canonical team files are YAML with explicit aliases, curated per league as the pipeline discovers new name variations.

The database uses the same files with exact aliases only ([decision 31](docs/decisions/0031-canonical-teams-in-the-database.md)). Each match gets the ids of its teams, and the coverage counts teams by their id. A name without an alias keeps no team. An alias is for all seasons, or for some seasons only when two clubs used one name (`{name: Cape Town Spurs, from: 2020/2021}`, [decision 34](docs/decisions/0034-season-scoped-aliases.md)). To see the names of a league that need an alias:

```bash
uv run --env-file .env python -m african_football.db.teams review npfl
```

After a change to a file, write it to the database (a run also does this for its league):

```bash
uv run --env-file .env python -m african_football.db.teams sync
```

### Awarded Matches

The parsers detect walkover and awarded matches and record `status = MatchStatus.AWARDED` (`'awarded'` in PostgreSQL). Soccerway does not fetch halftime scores for these matches. The Football.TXT submission file formats them as `3-0 (awd.)`.

### Penalty Shootouts

For a match with a penalty shootout, `home_goals` / `away_goals` hold the regular or extra-time score and `pen_home` / `pen_away` hold the shootout score. The Football.TXT export writes the shootout and halftime scores in OpenFootball format.

## Retry Logic

Season-level retry with backoff: attempt 1 (immediate) → attempt 2 (10s delay) → attempt 3 (30s delay). If all attempts fail, the pipeline logs the failure and continues to the next season. The run summary shows what succeeded and what failed.

The RSSSF client also retries transient HTTP and network errors after 5, 15, 45, 120 and 300 seconds (about 8 minutes). HTTP 4xx client errors (400, 403, 404, 410) are not retried. `connect_db()` retries transient PostgreSQL `OperationalError` connections with TCP keepalives to handle Neon compute cold starts.

## Currently Supported Leagues

| Country | League | Code | Submission Code | Timezone | Soccerway |
|---------|--------|------|-----------------|----------|-----------|
| Nigeria | Nigeria Professional Football League | npfl | ng1 | Africa/Lagos | yes |
| Nigeria | Nigeria National League | nnl | ng2 | Africa/Lagos | yes |
| Ghana | Ghana Premier League | gh_pl | gh1 | Africa/Accra | yes |
| Egypt | Egypt Premier League | eg_pl | eg1 | Africa/Cairo | yes |
| Algeria | Algerian Ligue Professionnelle 1 | dz_l1 | dz1 | Africa/Algiers | yes |
| Angola | Girabola | ao_girabola | ao1 | Africa/Luanda | yes |
| Benin | Benin Ligue 1 | bj_l1 | bj1 | Africa/Porto-Novo | yes |
| Botswana | Botswana Premier League | bw_pl | bw1 | Africa/Gaborone | yes |
| Burkina Faso | Burkina Faso Premier League | bf_pl | bf1 | Africa/Ouagadougou | yes |
| Burundi | Burundi Primus League | bi_pl | bi1 | Africa/Bujumbura | yes |
| Cameroon | Cameroon Elite One | cm_e1 | cm1 | Africa/Douala | yes |
| Cape Verde | Cape Verde Campeonato Nacional | cv_cn | cv1 | Atlantic/Cape_Verde | yes |
| Congo | Congo Ligue 1 | cg_l1 | cg1 | Africa/Brazzaville | no |
| Djibouti | Djibouti Premier League | dj_pl | dj1 | Africa/Djibouti | no |
| DR Congo | DR Congo Linafoot | cd_l1 | cd1 | Africa/Kinshasa | yes |
| Eswatini | Premier League of Eswatini | sz_pl | sz1 | Africa/Mbabane | yes |
| Ethiopia | Ethiopian Premier League | et_pl | et1 | Africa/Addis_Ababa | yes |
| Gabon | Gabon Championnat National D1 | ga_d1 | ga1 | Africa/Libreville | yes |
| Gambia | GFA League First Division | gm_gfa | gm1 | Africa/Banjul | yes |
| Guinea | Guinea Ligue 1 | gn_l1 | gn1 | Africa/Conakry | yes |
| Guinea-Bissau | Guinea-Bissau Campeonato Nacional | gw_cn | gw1 | Africa/Bissau | no |
| Ivory Coast | Ivory Coast Ligue 1 | ci_l1 | ci1 | Africa/Abidjan | yes |
| Kenya | Kenyan Premier League | ke_pl | ke1 | Africa/Nairobi | yes |
| Lesotho | Lesotho Premier League | ls_pl | ls1 | Africa/Maseru | yes |
| Liberia | Liberia First Division | lr_fd | lr1 | Africa/Monrovia | yes |
| Libya | Libyan Premier League | ly_pl | ly1 | Africa/Tripoli | yes |
| Malawi | Super League of Malawi | mw_sl | mw1 | Africa/Blantyre | yes |
| Mali | Mali Première Division | ml_pd | ml1 | Africa/Bamako | yes |
| Mauritania | Mauritania Ligue 1 | mr_l1 | mr1 | Africa/Nouakchott | yes |
| Mauritius | Mauritian Super League | mu_sl | mu1 | Indian/Mauritius | yes |
| Morocco | Botola Pro | ma_botola | ma1 | Africa/Casablanca | yes |
| Mozambique | Moçambola | mz_mocambola | mz1 | Africa/Maputo | yes |
| Namibia | Namibia Premiership | na_pl | na1 | Africa/Windhoek | no |
| Niger | Niger Super Ligue | ne_sl | ne1 | Africa/Niamey | yes |
| Rwanda | Rwanda Premier League | rw_pl | rw1 | Africa/Kigali | yes |
| Senegal | Senegal Ligue 1 | sn_l1 | sn1 | Africa/Dakar | yes |
| Seychelles | Seychelles Premier League | sc_pl | sc1 | Indian/Mahe | yes |
| Sierra Leone | Sierra Leone Premier League | sl_pl | sl1 | Africa/Freetown | yes |
| Somalia | Somalia National League | so_nl | so1 | Africa/Mogadishu | yes |
| South Africa | South African Premiership | za_psl | za1 | Africa/Johannesburg | yes |
| Sudan | Sudan Premier League | sd_pl | sd1 | Africa/Khartoum | yes |
| Tanzania | Tanzanian Premier League | tz_pl | tz1 | Africa/Dar_es_Salaam | yes |
| Togo | Togo Championnat National | tg_cn | tg1 | Africa/Lome | yes |
| Tunisia | Tunisian Ligue Professionnelle 1 | tn_l1 | tn1 | Africa/Tunis | yes |
| Uganda | Uganda Premier League | ug_pl | ug1 | Africa/Kampala | yes |
| Zambia | Zambia Super League | zm_sl | zm1 | Africa/Lusaka | yes |
| Zimbabwe | Zimbabwe Premier Soccer League | zw_psl | zw1 | Africa/Harare | yes |
| Zanzibar | Zanzibar Premier League | znz_pl | — | Africa/Dar_es_Salaam | no |
| Réunion | Réunion Régionale 1 | re_r1 | — | Indian/Reunion | no |

The leagues of 44 more countries came from the RSSSF survey ([decision 32](docs/decisions/0032-african-leagues.md)). "Soccerway: no" means that Soccerway has no page for the league: only `--source rsssf` works.

Adding a new league:

```yaml
# config/leagues.yaml
- code: mg_ta
  name: Madagascar Championnat National
  country: madagascar
  slug: ""                      # Soccerway has no page for the league
  fetch_halftime: false
  timezone: Indian/Antananarivo
  rsssf_index: tablesm/madagchamp.html
  rsssf_section: National Championship
```

The `timezone` field is necessary. It must be an IANA timezone name. The scraper shows all dates and kick-off times in this timezone. If the field is missing or the name is not known, the pipeline stops when it loads the configuration.

## Documentation

| Document | Content |
|---|---|
| [Architecture Decisions](docs/decisions/README.md) | One file for each decision: what, why, the options, how, and the trade-offs |
| [Changelog](CHANGELOG.md) | What each change did, why, how, and its verification |
| [The Pipeline Database](docs/database.md) | Connection, migrations, Airflow, the Neon database of the weekly run |
| [Development](docs/development.md) | The pre-commit hook, CI, and the version rules |
| [Design Notes](docs/design.md) | Config-driven leagues, capability flags, selectors, and other early design choices |

## Roadmap

At the end of each step, the pipeline works.

| Step | Work | Status |
|---|---|---|
| 1 | Repair the Soccerway scraper with stable selectors and saved-page fixtures | ✅ Done |
| 2 | Make a source-neutral match model and an adapter interface. Change Soccerway to fetch, parse, and raw storage. The output does not change. | ✅ Done |
| 3 | Add the PostgreSQL schema and loading. Make the exports from the database. Add a season coverage table. | ✅ Done |
| 4 | Add an RSSSF adapter. Start with the NPFL. Read multiple page formats and the final tables. | ✅ Done (RSSSF adapter and fixes from the Africa survey) |
| 5 | Add reconciliation between sources, validation rules, and season statuses | ✅ Done (canonical teams, season links, match pairs, verified seasons, Soccerway final tables: decisions 31 to 38) |
| 6 | Add the Source Manager with fallback and resume. The Airflow DAG calls the library. | ✅ Done (decisions 39 to 46): the weekly run on GitHub Actions writes the submission files to the branch `submission-files` |
| 7 | Add more leagues from RSSSF, and retire the legacy JSON/TXT export path (`v2.0.0`) | ✅ Done (DR Congo added, decision 53; federation scrapers out of scope; legacy `main.py`, `FootballScraper`, `exports/legacy.py`, and `utils/file_saver.py` retired) |

## Tech Stack

| Tool | Purpose |
|------|---------|
| Python 3.12 | Core language |
| uv | Package management |
| Playwright | Browser automation |
| PyYAML | Configuration |
| Pydantic | Checks the match records from the source parsers |
| BeautifulSoup | Reads the stored HTML pages |
| Apache Airflow | Orchestration (local Docker) |
| PostgreSQL 18 | Central database (roadmap step 3), in Docker |
| Neon | The free cloud PostgreSQL database of the weekly run on GitHub Actions ([decision 46](docs/decisions/0046-github-actions-weekly-run.md)) |
| psycopg 3 | PostgreSQL driver for Python |
| Docker Compose | Runs the pipeline database and the local Airflow stack |
| pytest | Testing framework |
| Ruff | Linting and formatting |
| sqlfluff | Linting and formatting of the SQL files |
| pre-commit | Runs the checks before each commit |
| GitHub Actions | CI: runs the checks and the tests on each pull request. The weekly run of all the leagues, with the Neon database |
| basedpyright | Static type checking (CI and editors) |

## License

MIT — see [LICENSE](LICENSE) for details.

The RSSSF data comes from the Rec.Sport.Soccer Statistics Foundation (https://www.rsssf.org/). Each RSSSF page names its authors. Their licence permits copies when the authors are acknowledged.
