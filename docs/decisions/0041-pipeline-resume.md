# 41. Resume: a second run skips the seasons that are done

*Status: accepted (December 2026). Roadmap step 6, part 3 (6.3). [All decisions](README.md)*

- **What:** `pipeline.run` now skips each season that is done before the run. A season is done if it is verified, or if it is complete. The option `--no-resume` runs all the seasons again.
- **Why:** A scheduled run (step 6.5) runs all 48 leagues. Without resume, each run loads each season again: many hours of work that changes nothing. The project chose to skip the finished seasons that are verified or complete, and to run the current season and the incomplete seasons each time.
- **How the project did it:** Before the seasons of a league run, `load_done_labels()` reads the coverage row of each season of the league. `done_labels()` applies the rule, and `is_done()` decides for each season plan.

## The rules

- **Verified** (decision 37): done.
- **An override in `leagues.yaml`:** done if the matches found are more than 0 and at least the override. The coverage row uses n × (n − 1) as the expected number, thus its status is not correct for these seasons (for example NPFL 2019: 279 matches, the row says 'incomplete').
- **Else 'complete_single_source':** done.
- **A season that ends in this year or later always runs.** Its data can still change (late results, awarded matches). Discovery already gives only completed seasons.
- **One plan, two labels.** A plan is done if the label of one of its sources is done (for example Soccerway '2023/2024' and RSSSF '2023-24').

## The debate

**Skip only verified seasons.** This is stricter, but most seasons have one source and are never verified (there is no second source to agree). They would run again in each run. The project chose verified or complete.

**Skip by the files on disk.** A file can exist after a bad run, and it does not tell if the season is complete. The database has the coverage of each season. The project chose the database.

**The coverage row of the last run.** The row is written by the last run of the season. If a person runs `main.py --source rsssf` after a complete Soccerway run and RSSSF is short, the row says 'incomplete', and the next run does the season again. This is safe: the run only does more work.

## Verification

1. 7 unit tests: the rule of `done_labels()` (verified, complete, incomplete, an override that is met, an override that is larger than n × (n − 1)), `is_done()` (an earlier year, this year, the label of each source), `run_league()` with and without resume, and `--no-resume`.
2. 1 database test: after the checks verify a season, `load_done_labels()` gives its label.
3. A real run on a copy of the database: `--league gh_pl --season 2016 --season 2017 --season 2023/2024 --season 2018`. The run skipped 2016, 2017 and 2023/2024 (done) and ran only 2018 (Soccerway 116 of 240: the 2018 league was abandoned, and RSSSF has no page for it). Exit code 0. With this rule the database had 17 NPFL, 23 Ghana and 27 Egypt seasons done.
4. All CI checks pass.

## Trade-offs

- **A skipped season gets no new files.** Its files are from the run that loaded it. Step 6.4 makes the submission files from the database, and then this is not a problem.
- **The current season runs until the end of the year in which it ends.** For a season that ends in May, this is about seven runs of a monthly schedule more than necessary.
