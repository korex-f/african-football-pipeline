# 40. The pipeline run: one command, no questions

*Status: accepted (December 2026). Roadmap step 6, part 2 (6.2). Per-season JSON export and `main.py` superseded by [decision 61](0061-retire-legacy-pipeline-v2.md). [All decisions](README.md)*

- **What:** A new command `python -m african_football.pipeline.run` runs all the steps for the leagues on the command line (`--all`, or `--league CODE`, with `--season LABEL` to run only some seasons). It asks no questions, prints a report, and gives the exit code 1 if a season failed in all its sources.
- **Why:** Roadmap step 6 is a pipeline that runs without a person. `main.py` asks for the leagues and the seasons in menus, runs one source, and does not run the checks of decisions 35 to 37: a person ran three more commands.
- **How the project did it:** The module `pipeline/run.py` has the steps as functions. `run_league()` calls them in order. The command line is a thin layer on `run_league()`, thus Airflow (step 6.5) can call the same function.

## The steps of one league

1. **Discover.** The seasons of each source that has the league: the Soccerway archive (if the league has a `slug`) and the RSSSF list of champions (if it has an `rsssf_index`). A source whose discovery fails is not used, and the report shows the error. Only the completed seasons with a URL run.
2. **Collect.** Each season from the best source, with fallback (the Source Manager, decision 39).
3. **Check.** The season links, the match pairs and the verification, in this order and in one transaction (`run_checks()`). The pairs need the links, and the verification needs the pairs.
4. **Export.** The JSON file of the chosen data of each season. The OpenFootball TXT file only for a complete season: the TXT file is for the submission, and an incomplete season is not submitted. The team names change to the canonical names, as in `main.py`.
5. **Report.** One line for each season: complete or not, the chosen source, and the result of each source that ran (for example `soccerway short 200/240, rsssf complete 240/240`), then the counts of the checks.

## The debate

**A new command or a change of `main.py`.** The menus of `main.py` are useful when a person works on one season. The project kept `main.py` as it is in this part, and added a new command. Step 6.5 makes `main.py` a thin layer on `pipeline/run.py`, together with the Airflow tasks, which have a copy of the same logic now.

**When the checks run.** After all the seasons of a league, not after each season: the season links compare all the seasons of the league. A league without loaded data runs no checks.

**The exit code.** A short season is not an error: its data loads, and the report shows it. A season that no source could load is an error, and a league whose discovery failed in all its sources is an error. Thus a scheduler (Airflow, cron) can see a failed run.

## Verification

1. 9 unit tests with a fake discovery and a fake runner: the fallback through `run_league()`, the `--season` filter, no checks without data, the files of a complete and an incomplete season, the report, the command line.
2. 1 database test: `run_checks()` writes the pairs and verifies a season with two sources, and a second run gives no new verified season.
3. A real run on a copy of the database: `--league gh_pl --season 2016 --season 2017 --season 2023/2024`, with a real discovery of the two sources. Exit code 0. 2016 from RSSSF (no Soccerway season, 240 of 240), 2017 and 2023/2024 from Soccerway (240 of 240 and 306 of 306, RSSSF did not run). The checks wrote 546 pairs. Each season got its JSON and TXT files.
4. All CI checks pass.

## Trade-offs

- **Two copies of the team name step.** `normalise_team_names()` is in `main.py` and in `pipeline/run.py` until step 6.5.
- **The files of RSSSF are in a subfolder.** The TXT file of a season from RSSSF is in `rsssf/`, as before (decision 30). Step 6.4 puts the submission files in one place.
- **A full run is long.** `--all` discovers and runs each season of 48 leagues. The pages in the raw store are not fetched again, but each season loads again. Step 6.3 (resume) skips the seasons that are done.
