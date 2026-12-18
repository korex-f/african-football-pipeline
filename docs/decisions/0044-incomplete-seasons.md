# 44. An incomplete season gets no submission file, also with a complete count

*Status: accepted (December 2026). Roadmap step 6, a correction of decision 42 before 6.6. [All decisions](README.md)*

- **What:** A season with a complete count of matches can still get no submission file: it is "held back". Two rules hold a season back:
  - `incomplete_seasons` in `config/leagues.yaml` has its label, with the reason.
  - It has fewer teams than 4, or fewer than half the median number of teams of the complete seasons of the league. A season with an `expected_matches` value is not held back by this rule.

  The run report and the command `python -m african_football.pipeline.submission` show each held-back season with its reason.
- **Why:** The project rule is that an incomplete season (abandoned, stopped by COVID, or with only a part of its results on the source page) never gets a submission file. The count rule of decision 42 (found ≥ n × (n − 1)) cannot see a partial page with few teams: a page with only the final has 2 teams and 2 matches, and 2 = 2 × 1. Ghana 1958 and 1971 and Egypt 1991/92 got a file for this reason. The RSSSF survey of 56 African countries (`data/survey/`) found 44 such seasons: 562 seasons have a complete count, and 44 of them have 2 to 5 teams (a final, a play-off, a final round, or the known results only). A list by hand would find only the 3 seasons of the 3 loaded leagues.
- **How the project did it:** see "How the project did it" below.

## The rules

- **A season with a champion is complete.** A season that finished, with a champion and a final table, is complete also if a match was not played (NPFL 2007/2008: 1 of 380). Its real count goes to `expected_matches`. A season that stopped without a champion (Egypt 2013) is incomplete.
- **A season that the league shortened by an official decision, with a champion, is complete** (December 2026, [decision 53](0053-dr-congo-linafoot.md)). Its `expected_matches` is the number of matches that the decision left, for example DR Congo 2021/22 (190, one round-robin of 20 teams) and the 12 Covid-19 2019/2020 seasons whose declared champion and table agree.
- **The listed seasons first.** A season in `incomplete_seasons` is held back, with the reason of the list. Use the list for a season that the team rule cannot see, for example a season that stopped after most matches (Egypt 2013) and has an `expected_matches` value for its played matches.
- **The team rule.** The limit is the larger of `MIN_TEAMS` (4) and half the median of the teams of the complete seasons of the league (the listed seasons are not in the median). In the 3 loaded leagues the complete seasons have 14 to 34 teams (median 17.5 to 20), and the 3 partial seasons have 2.
- **An override means a person examined the format.** A season with an `expected_matches` value is not held back by the team rule. To allow a real small format (for example a national final of 2 teams), add its count to `expected_matches`.
- **The data stays.** A held-back season is in the database, in the JSON export and in the checks. Only the TXT file is not written.
- **Resume does not change.** A held-back season with a complete count is done (decision 41): a new run cannot make it complete.

## How the project did it

1. **The configuration** (`src/african_football/models/league_model.py`, `src/african_football/config/config_loader.py`). Add `incomplete_seasons: dict[str, str]` to `LeagueConfig`. The loader `_incomplete_seasons()` makes each label text (YAML reads an unquoted 1958 as a number), and refuses a list, a label two times, and an empty reason.
2. **The rule** (`src/african_football/pipeline/submission.py`).
   - Add `teams` to `SubmissionSeason`; `choose_sources()` already has the number.
   - Add `MIN_TEAMS = 4` and `hold_back(seasons, overrides, incomplete)`: it returns the seasons that get a file and a dict of held-back labels with the reasons.
   - `submission_seasons()` calls `hold_back()` after `choose_sources()`.
   - `write_submission()` returns `SubmissionResult(files, held_back)`, not a list of files.
3. **The report** (`src/african_football/pipeline/run.py`, `src/african_football/pipeline/airflow_tasks.py`). `LeagueReport.held_back` gets the dict; `format_report()` writes one line for each held-back season; the Airflow summary has `held_back`.
4. **The list** (`config/leagues.yaml`). gh_pl 1958 and 1971, eg_pl 1991/1992 and 2013, each with its reason and its RSSSF page. For npfl 2007/2008 (one match not played, a champion), add `"2007/2008": 379` to `expected_matches`.
5. **The tests.** `hold_back()`: a small season, a league of only small seasons (the minimum of 4), an override, a listed season. The loader: text labels, the default, a missing reason, a list. The database test: two seasons with overrides get files, a listed season is held back with its reason.

## Verification

1. 4 unit tests of `hold_back()`, 7 loader tests, 1 report test; the summary test and the database test have the held-back seasons.
2. The survey (`data/survey/rsssf_africa_seasons.csv`): the team rule holds back all 44 small seasons with a complete count, for example Burkina Faso 1993 (cup final), Tunisia 1931/32 (final), Liberia 1969, all São Tomé seasons (national final of 2 teams), and the 2–3 team final rounds of Libya.
3. An export from the live database (to a test folder): NPFL 17, Ghana 21, Egypt 25 files. Held back: gh_pl 1958, 1971; eg_pl 1991/1992, 2013.
4. NPFL 2007/2008 has 379 of 380 matches since the parser fix of PR #64 (a replayed match replaces the first match). The missing match, Wikki Tourists against Nasarawa United, was not played: RSSSF page nig08 has "n/p", and the final table has 37 games for these 2 teams. The season finished with a champion (Kano Pillars), thus it is complete: `expected_matches` has `"2007/2008": 379`, and the season gets its file.
5. All CI checks pass.

## Trade-offs

- **A real small season is held back too.** A league of 6 teams in its first years, with a median of 16 later, gets no file for those years. An `expected_matches` value allows it.
- **The median moves.** When more seasons of a league load, the limit can change. A held-back season is shown in each report, thus a change is visible.
- **The list needs a person.** A season that stopped after most of its matches (Egypt 2013) has many teams and passes the team rule; only the list holds it back.
