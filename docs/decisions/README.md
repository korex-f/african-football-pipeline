# Architecture Decisions

The project made these decisions in November 2026. At that time, the pipeline started to change from a Soccerway-only scraper to a multi-source system for historical data. Each decision shows what the decision is, why the project made it, and how the project applies it.

Each file is one decision. A decision file is not deleted. If the project changes a decision, a new file replaces it, and the old file shows this in its status line.

| # | Decision |
|---|---|
| 1 | [Cloud platforms are not in scope at this time](0001-no-cloud-platforms.md) |
| 2 | [The pipeline uses multiple sources with fallback](0002-multiple-sources-with-fallback.md) |
| 3 | [Each adapter keeps fetch and parse separate](0003-separate-fetch-and-parse.md) |
| 4 | [Sources and fetchers are different; the project does not use Firecrawl](0004-sources-and-fetchers-no-firecrawl.md) |
| 5 | [PostgreSQL comes after the source-neutral data model](0005-postgresql-after-source-neutral-model.md) |
| 6 | [Soccerway and Flashscore are one source](0006-soccerway-and-flashscore-are-one-source.md) |
| 7 | ["Verified" has a definition that you can test](0007-testable-definition-of-verified.md) |
| 8 | [Pydantic for data from a source, frozen dataclasses for internal data](0008-pydantic-and-frozen-dataclasses.md) |
| 9 | [Parsing runs in Python, not in the browser](0009-parse-in-python-not-in-browser.md) |
| 10 | [The raw store keeps pages as files, with a manifest](0010-raw-store-files-with-manifest.md) |
| 11 | [The adapter interface is a Protocol, not a base class](0011-adapter-interface-is-a-protocol.md) |
| 12 | [The type checker is basedpyright, in standard mode](0012-basedpyright-in-standard-mode.md) |
| 13 | [Build the new code next to the old code, and prove that they are equal](0013-build-new-code-next-to-old-code.md) |
| 14 | [The pipeline database is a separate PostgreSQL 18 container](0014-separate-postgresql-18-container.md) |
| 15 | [Plain SQL migrations with a small runner, not Alembic](0015-plain-sql-migrations-not-alembic.md) |
| 16 | [The database repeats the simple rules of SourceMatch](0016-database-repeats-sourcematch-rules.md) |
| 17 | [sqlfluff formats the SQL files](0017-sqlfluff-formats-sql.md) |
| 18 | [The loader records each run in three transactions, and keeps the matches that the source stops to show](0018-loader-records-each-run.md) |
| 19 | [The exports read from the database, and the coverage uses n × (n − 1)](0019-exports-read-from-the-database.md) |
| 20 | [One season label style for all sources](0020-one-season-label-style-for-all-sources.md) |
| 21 | [The RSSSF adapter: discovery from the list of champions, and polite plain HTTP](0021-rsssf-adapter-discovery-and-fetch.md) |
| 22 | [The RSSSF parser: the first competition with results, line rules, and visible problems](0022-rsssf-parser.md) |
| 23 | [Final tables are stored, and a table check compares them with the matches](0023-final-tables-and-the-table-check.md) |
| 24 | [Choosing the national league on an RSSSF page: rules, an override, and a visible choice](0024-choosing-the-national-league-on-a-page.md) |
| 25 | [Result lines on RSSSF pages of all African countries: more forms, more guards, and full notes](0025-result-line-forms.md) |
| 26 | [Final tables on RSSSF pages of all African countries: more heading words, and complete plain tables](0026-table-headings.md) |
| 27 | [Table rows on RSSSF pages: two more full forms, and short forms stay problems](0027-table-row-forms.md) |
| 28 | [Lists of champions on RSSSF: more season-line forms](0028-index-line-forms.md) |
| 29 | [Dates on RSSSF pages: the years from the page title, a tested window, and more month names](0029-dates.md) |
| 30 | [RSSSF in the pipeline: a source option, a source folder for the files, and a check of the migrations](0030-rsssf-in-the-pipeline.md) |
| 31 | [Canonical teams in the database: one id for each club, and only exact aliases](0031-canonical-teams-in-the-database.md) |
| 32 | [The national leagues of 44 more African countries in leagues.yaml](0032-african-leagues.md) |
| 33 | [Canonical teams of all African leagues: worker agents, review checks and club identity rules](0033-canonical-teams-of-all-african-leagues.md) |
| 34 | [Season-scoped aliases: one name for two clubs in different years](0034-season-scoped-aliases.md) |
| 35 | [Season links: one season with two labels, found by the match dates or named in leagues.yaml](0035-season-links.md) |
| 36 | [Match pairs: the two rows of one match in two sources, and their differences](0036-match-pairs.md) |
| 37 | [Verified seasons: the rule of decision 7, from the match pairs and the final tables](0037-verified-seasons.md) |
| 38 | [Soccerway standings: the final tables of the Soccerway source](0038-soccerway-standings.md) |
| 39 | [The Source Manager: each season from the best source, with fallback](0039-source-manager.md) |
| 40 | [The pipeline run: one command, no questions](0040-pipeline-run.md) |
| 41 | [Resume: a second run skips the seasons that are done](0041-pipeline-resume.md) |
| 42 | [The submission files: one TXT file for each complete season, from the database](0042-submission-files.md) |
| 43 | [The Airflow DAG calls the library: one task for each league](0043-airflow-dag.md) |
| 44 | [An incomplete season gets no submission file, also with a complete count](0044-incomplete-seasons.md) |
| 45 | [The submission file shows only what the source gives: no invented times, no unplayed fixtures](0045-submission-match-lines.md) |
| 46 | [A free weekly run on GitHub Actions, with the database on Neon](0046-github-actions-weekly-run.md) |
| 47 | [The submission files have the Football.TXT format of openfootball/world](0047-openfootball-format.md) |
| 48 | [The parser of OpenFootball checks the submission files in the CI and in the weekly run](0048-openfootball-parser-check.md) |
| 49 | [The weekly run compares the submission files with openfootball/world](0049-openfootball-comparison.md) |
| 50 | [A manual workflow prepares the OpenFootball pull request; a person opens it](0050-openfootball-pr-workflow.md) |
| 51 | [The weekly run prepares the OpenFootball branches, without seasons that are submitted already](0051-openfootball-auto-prepare.md) |
| 52 | [Wrong home teams and repeated lines of RSSSF](0052-swapped-and-repeated-matches.md) |
| 53 | [DR Congo Linafoot: RSSSF labels by the last year, anchors in competition headings](0053-dr-congo-linafoot.md) |
| 54 | [The RSSSF page title gives the label of a season over two years](0054-rsssf-labels-from-the-page-title.md) |
| 55 | [Short-lived PostgreSQL connections, keepalives, retries, and stale-run cleanup](0055-short-lived-db-connections-and-resilience.md) |
| 56 | [Exact season-scoped team matching in exports, once-per-league sync, and safe canonical renames](0056-exact-export-team-matching-and-league-sync.md) |
| 57 | [Query indexes (migration 007), batched submission counts, and explicit ProjectPaths](0057-indexes-batched-submission-and-explicit-paths.md) |
| 58 | [Shared Playwright browser per league and lazy RSSSF title discovery](0058-shared-browser-and-lazy-rsssf-discovery.md) |
| 59 | [Security and supply-chain hardening for Airflow, GitHub Actions, and RawStore](0059-security-and-supply-chain-hardening.md) |
| 60 | [Split the RSSSF parser, expand Ruff rules, and add coverage and CLI entrypoints](0060-rsssf-parser-split-and-quality-gates.md) |
| 61 | [Retire the legacy JSON/TXT pipeline, main.py, and federation scrapers (v2.0.0)](0061-retire-legacy-pipeline-v2.md) |
| 62 | [Short-lived GitHub App tokens and least-privilege PostgreSQL roles in CI](0062-ci-github-app-token-and-least-privilege-db-roles.md) |
| 63 | [Emit undated matchdays before the first date line in Football.TXT](0063-undated-matchdays-before-first-date.md) |
| 64 | [Add Global Sports Archive (GSA) as an independent third source adapter](0064-global-sports-archive-source-adapter.md) |
| 65 | [On-demand Wikipedia MediaWiki cross-check helper (`tools/wiki_crosscheck.py`)](0065-wikipedia-crosscheck-helper-tool.md) |
| 66 | [Wire Global Sports Archive into SOURCE_PRIORITY with opt-in discovery](0066-wire-gsa-into-source-priority.md) |
| 67 | [Soccerway stage date window and submission source and date repair](0067-soccerway-stage-window-and-submission-source-date-repair.md) |
| 68 | [Anchor RSSSF date windows with explicit years and shared forward-wrap resolution](0068-rsssf-explicit-year-and-long-season-dates.md) |
| 69 | [Anchor RSSSF dates to round starts and guard Soccerway explicit-year typos](0069-rsssf-round-anchor-and-soccerway-explicit-year-guard.md) |
| 70 | [Add South Africa playoff match overrides and Global Sports Archive Wave 1 URLs](0070-za-playoff-overrides-and-gsa-wave-1-rollout.md) |
| 71 | [Disambiguate multi-table Global Sports Archive standings stages](0071-gsa-multi-table-standings-stage-disambiguation.md) |
| 72 | [Expand Global Sports Archive URLs to all 48 top-flight African leagues](0072-gsa-full-top-flight-rollout.md) |
| 73 | [Guard GSA single-match year typos and hold partial or duplicate GSA seasons](0073-gsa-round-year-typo-guard-and-partial-season-holds.md) |
