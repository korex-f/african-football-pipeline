# 45. The submission file shows only what the source gives: no invented times, no unplayed fixtures

*Status: accepted (December 2026). Roadmap step 6, a correction of decision 42 before 6.6. [All decisions](README.md)*

- **What:** Three changes to the TXT lines:
  - A match without a kick-off time from the source has no time in its line. Before, the line had `15.00`.
  - A submission file has only the played and awarded matches. `# Matches` counts only these. Each other match (abandoned, postponed, cancelled, unknown) gets a comment line in the header: `# Left out   Home v Away  DD.MM.YYYY (status)`.
  - The halftime score has no spaces: `2-1 (1-0)`, not `2-1 (1 - 0)`.
- **Why:** A submission file must show the real data. RSSSF gives dates only, thus each RSSSF match had an invented kick-off time of 15.00. An abandoned match that was replayed, or a cancelled match that was played later, was a second fixture line without a score (`vs`), and `# Matches` counted it: NPFL 2007/2008 showed 382, but 379 matches were played. The halftime score kept the spaces of the legacy JSON format (decision 42 uses the legacy dicts), and Football.TXT has no spaces.
- **How the project did it:** see below.

## The rules

- **Only data from the source.** No default for a missing time. A file with Soccerway times and a file without times can be in the same league.
- **Only matches with a result in the lines.** A replay is a played match, thus it stays. The abandoned first match goes to the header as `# Left out`.
- **Nothing is lost.** The left-out matches are comment lines, with the date and the reason. The database and the JSON export do not change.
- **Only the TXT text changes.** The legacy dicts and the JSON files keep their format.

## How the project did it

1. **The time** (`src/african_football/utils/file_saver.py`, `save_txt()`). Split the legacy date (`DD.MM.YYYY HH:MM`). If it has a second part, write the time and a space; if not, write nothing.
2. **The left-out lines** (`save_txt()`). Read `data.get("left_out", [])`. For each match, write `# Left out   {home} v {away}  {date} ({left_out_reason})` after the `# Stages` line.
3. **The split** (`src/african_football/pipeline/submission.py`). `FILE_STATUSES = {PLAYED, AWARDED}`. `split_matches()` gives the matches with these statuses, and a legacy dict with `left_out_reason` (the status) for each other match. `season_data()` makes the stages from the kept matches and puts the others in `left_out`. `normalise_team_names()` changes the names in `left_out` too.
4. **The halftime** (`_format_score()`). Remove the spaces of the halftime score once, at the start, and use it for all cases.
5. **The tests.** `save_txt()`: a line without a time, a line with a time, a left-out match in the header (and not in the lines). `split_matches()`: played and awarded stay; cancelled and abandoned are left out with the reason. `_format_score()`: a legacy halftime with spaces.

## Verification

1. 5 new unit tests (`tests/unit/test_file_saver.py`, `tests/unit/test_submission.py`). The integration test of the halftime in the TXT file now expects `(1-0)`.
2. An export from the live database: NPFL 17, Ghana 21, Egypt 25 files. No file has `15.00` or a `vs` line. 56 `# Left out` lines in all files. NPFL 2007/2008: `# Matches 379`, and 3 left-out matches (Wikki Tourists against Nasarawa United, cancelled; Gombe United against Jigawa Golden Stars, abandoned and replayed; Kwara United against Niger Tornadoes, cancelled and played later).
3. All CI checks pass.

## Trade-offs

- **A current season loses its future fixtures in the submission file.** A fixture without a result has the status unknown or postponed, thus it is a `# Left out` line. The submission files are for complete seasons (decision 42), thus this is correct for them. The exports of `main.py` also use `save_txt()`, but they do not call `split_matches()`: their fixtures stay.
- **The left-out list is long for some seasons.** It is in the header, before the matches.
