# 49. The weekly run compares the submission files with openfootball/world

*Status: accepted (December 2026). Roadmap step 6, the third part of the OpenFootball submission. Follows decisions 47 and 48. [All decisions](README.md)*

- **What:** Each weekly run compares each submission file with the file of the same season in [openfootball/world](https://github.com/openfootball/world) (`africa/<country>/`). The report `COMPARISON.md` goes to the branch `submission-files` with the files, and its summary goes to the run summary. Each season gets a status:
  - **NEW**: openfootball/world has no file for the season. These files are for a submission.
  - **SAME**: each match is on both sides, with the same date and score.
  - **DIFFERENT**: the report gives the number of each kind of difference (other score, other date, other year only, only on one side), five examples of each, and the team names that are not the same.
  - **ONLY OPENFOOTBALL**: openfootball/world has a season of a league of the pipeline, and the pipeline has no file.
- **Why:** A submission must not send a season again that OpenFootball has, or send the same season with a second file name. And a difference can show an error on one of the two sides, which a person must examine before a submission.
- **How the project did it:** see below.

## The rules

- **Both sides are read with the parser of OpenFootball.** The files of openfootball/world have more than one form of date (`Sun Feb 12 2017`, `08.09.`). The parser reads all of them, so the comparison has no reader of its own.
- **The same season can have another file name.** The NPFL season of 2013 is `2013_ng1.txt` in the pipeline and `2012-13_ng1.txt` in openfootball/world. A file without a partner of the same name gets the most alike free file of the same country and code. Such a file needs more than half of the match days (day and month), of the teams and of the matches on both sides. The report gives the OpenFootball name, and a submission must use it.
- **Team names are found from the results.** The two sides do not always use the same names (`Modern Sport FC` and `Future FC`). First, simple names (small letters, no `FC`, `SC`, `Club`) are compared. Then a team gets the team that plays in the same place (home or away) of most matches with the same date and score (at least 2).
- **A difference of only the year is a separate kind.** Some files of openfootball/world give dates without a year (`07.03.`). The parser takes the year from the file name. For the NPFL 2015 season (March to November) in the file `2014-15_ng1.txt`, the matches from July get the year 2014.
- **The comparison does not stop the files.** If it fails, for example because openfootball/world is not available, the files still go to the branch.

## How the project did it

1. **The JSON of the parser** (`scripts/football_txt_to_json.rb FOLDER OUTPUT.json`). For each `.txt` file of the folder, read the matches with `Fbtxt::Document` (gem `fbtok`) and write the date, the two teams, the score (`ft`, or `reported` if the line has no halftime score) and the status. A file that the parser cannot read gets `{"error": ...}`. The parser writes debug lines to stdout, thus the script sends stdout to `/dev/null`.
2. **The comparison** (`src/african_football/pipeline/openfootball_compare.py`):
   - `file_key()` gives the country and the file name of a path. `file_code()` gives the league code.
   - `team_map()` finds the team names of the other side.
   - `compare_season()` pairs the matches by home team and away team, in date sequence, and counts the differences.
   - `season_likeness()` finds the partner with another file name.
   - `compare()` gives a status for each file, and `render_report()` writes the Markdown.
   - The command line writes the report and adds the summary to `GITHUB_STEP_SUMMARY`.
3. **The weekly run** (job `report`, after the parser check). Clone only the folder `africa` of openfootball/world (`--depth 1 --filter=blob:none --sparse`). Run the JSON script on both sides, then the comparison with `--out data/submission/COMPARISON.md`. Use `continue-on-error: true`.
4. **The tests** (`tests/unit/test_openfootball_compare.py`, `tests/unit/test_scheduled.py`): simple names, team names from the results, each kind of difference, the statuses, a season with another file name and wrong years, a different season with the same clubs and days, the report text, and the place of the step in the workflow.

## Verification

1. The live data (63 files, a copy of the database) against openfootball/world on 12 December 2026: 44 NEW, 8 SAME, 12 DIFFERENT, 4 ONLY OPENFOOTBALL.
   - Ghana 2020/2021 to 2022/2023 and 2024/2025, and Nigeria 2023 to 2025/2026, are SAME.
   - Five NPFL seasons pair with another file name, for example `2015_ng1.txt` with `2014-15_ng1.txt` (239 differences of only the year).
   - Egypt 2024/2025: the OpenFootball file has no championship playoff (42 matches only in the pipeline), and `Modern Sport FC` is `Future FC`.
   - Ghana 2017: Great Olympics against Hearts of Oak is 3-0 in the pipeline and 1-2 in OpenFootball.
2. 11 new unit tests. `actionlint` has no findings. All CI checks pass.

## Trade-offs

- **The thresholds (more than half) are a choice.** A season with few matches on one side (a file with only the known results) does not pair and shows as NEW and ONLY OPENFOOTBALL.
- **The report does not decide which side is correct.** A person examines each DIFFERENT season before a submission. For a date that is not the same, the rule is the date of Soccerway: a correction uses it (Soccerway is the first source of `SOURCE_PRIORITY`, decisions 39 and 42).
- **COMPARISON.md changes when openfootball/world changes.** Then the branch gets a commit, also if the files of the pipeline did not change.
