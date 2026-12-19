# 42. The submission files: one TXT file for each complete season, from the database

*Status: accepted (December 2026). Roadmap step 6, part 4 (6.4). Query batching extended by [decision 57](0057-indexes-batched-submission-and-explicit-paths.md); legacy JSON/TXT export notes superseded by [decision 61](0061-retire-legacy-pipeline-v2.md). [All decisions](README.md)*

- **What:** A new module `pipeline/submission.py` writes the OpenFootball TXT file of each complete season of a league to one folder: `data/submission/{country}/{league_code}/{season}_{submission_code}.txt`. `pipeline.run` calls it for each league after the checks. A command writes the files without a run: `python -m african_football.pipeline.submission --all`.
- **Why:** The goal of the project is the TXT files for the OpenFootball submission. Until now the TXT files came from each run, in a folder for each source (`data/exports/…` and `data/exports/…/rsssf/`), also for incomplete seasons. A person had to choose the file of each season.
- **How the project did it:** For each season, the module finds the last succeeded run of each source. The source of the file is the first source in the order (Soccerway, then RSSSF) whose run is complete: its played and awarded matches are at least the expected number (the override of `leagues.yaml`, or n × (n − 1)). This is the rule of the Source Manager (decision 39). Then it reads the matches of that run (`read_season_matches()`), makes the stages (`to_legacy_stages()`), changes the team names to the canonical names, and writes the file (`save_txt()`).

## The rules

- **Only complete seasons.** A season without a complete source gets no file (decision of step 6: only verified or complete seasons). A verified season is always complete: the verification needs found = expected.
- **One source for each season.** The file does not mix the matches of two sources.
- **From the database.** The files do not use the data of the run in memory. Thus a season that a run skipped (decision 41) still gets its file, and two exports of the same data write the same text.
- **The run writes the JSON files, not the TXT files.** `pipeline.run` still writes the JSON file of each season that ran, also an incomplete one. The TXT files of `main.py` in `data/exports/` do not change.

## The debate

**Write the file in the run, or from the database.** The run knows the chosen source, but it does not see the seasons that resume skipped. The database has all the seasons. The project chose the database, with the same rule as the Source Manager.

**Store the chosen source in the database.** A new column would record the choice of each run. The rule gives the same result from the runs that are in the database, thus the project added no column.

## Verification

1. 5 unit tests of `choose_sources()`: the order, a short first source, no complete source, the override, the order of the seasons.
2. 1 database test: three seasons (RSSSF only; Soccerway short and RSSSF complete; Soccerway short only). Two files, with the matches of the complete source. A second export writes the same text.
3. A real export from the database: 17 NPFL, 23 Ghana and 27 Egypt files. These are the same seasons that resume (decision 41) finds done. NPFL 2019 has 280 matches in its file: 279 played and 1 abandoned.
4. All CI checks pass.

## Trade-offs

- **A file has the matches that are not played.** An abandoned or cancelled match is in the file with its status, as in the other TXT files.
- **The coverage row of the last run is not used.** The module computes the counts of each run again. This is a small query for each season.
