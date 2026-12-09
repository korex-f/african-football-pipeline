# 39. The Source Manager: each season from the best source, with fallback

*Status: accepted (December 2026). Roadmap step 6, part 1 (6.1). [All decisions](README.md)*

- **What:** A new module `pipeline/source_manager.py` gets one season from the sources in a fixed order, and stops at the first source with a complete result. It gives the chosen source of the season, and the result of each source that ran.
- **Why:** Roadmap step 6 is a pipeline that runs without a person. Until now a person chose the source of each run (`main.py --source`), and each source wrote its own files. The pipeline needs one rule that chooses the data of a season.
- **How the project did it:** Pure functions put the seasons of the sources together (`plan_seasons()`), judge a run (`judge()`) and choose the data (`choose()`). `run_season()` runs the sources in order with a runner. The runner of the pipeline, `scrape_season()`, runs `FootballScraper` with three attempts.

## The rules

- **The order.** Soccerway first: it gives the dates, the kick-off times and the halftime scores. Then RSSSF: it has the full history and the final tables.
- **The fallback.** The next source runs if the source has no page for the season, if all the attempts of the run failed, or if the played and awarded matches of the run are fewer than the expected number. The expected number is the `expected_matches` of `leagues.yaml` for the season, or n × (n − 1). This is the test of 'complete_single_source' with the override.
- **The choice.** The first complete source is the chosen source. If no source is complete, the source with the most matches is the chosen source, and the season is not complete (it gets no submission file, roadmap step 6.4). A failed source is never chosen.
- **The counts of the run.** `LoadSummary` now has `run_id`, `run_teams` and `run_found`: the counts of the matches of this run, with the rules of the coverage. The coverage row (`season_coverage`) is for the season, not for the source: after a fallback it shows the last source, and a 'verified' row can come from an earlier run. Thus the Source Manager uses the counts of the run.
- **One rule for the expected number.** `coverage.expected_matches()` is the rule (the override, else n × (n − 1)). The verification (decision 37) and the Source Manager use it.
- **One season in two sources.** The plan puts two season records together if the labels are the same, or the start and end years are the same. Two records with other years (RSSSF '2023', Soccerway '2022/2023') are two plans. The season links join them after the load (decision 35).

## The debate

**Fallback or always both sources.** The project chose fallback (decided at the start of the multi-source work): the second source runs only when it is necessary. A season that is complete in Soccerway gets no RSSSF run, thus no second-source proof (decision 37). The RSSSF table can still verify a season that RSSSF gives.

**The trigger.** "Not verified" as the trigger runs the second source almost always. "Only on a failure" keeps incomplete seasons incomplete. The project chose "fewer matches than expected".

**The order.** RSSSF first is faster (one page for each season). Soccerway first gives more data for each match. The project chose Soccerway first.

## Verification

1. 18 unit tests with a fake runner: the plan (same label, same years, other years, no URL, order), the judgement (the override, no matches), the choice, and each path of `run_season()`.
2. 1 database test: the counts of the run, with a postponed match and a second source.
3. A real run on a copy of the database with the stored pages: Ghana 2017 (Soccerway complete, 240 of 240, RSSSF did not run) and Ghana 2016 (no Soccerway season, RSSSF complete, 240 of 240).
4. All CI checks pass.

## Trade-offs

- **Two plans for one season with other labels.** A Soccerway season and an RSSSF season with other years are both run, and the fallback does not apply between them. The season links (decision 35) and the export (step 6.4) must handle them.
- **A short source is still loaded.** The run of a short source writes its matches to the database. The next source adds its own matches. The choice decides which data the exports use.
- **Retries.** Three attempts with pauses of 0, 10 and 30 seconds. A permanent error (for example a team file that is not correct) is tried three times.
