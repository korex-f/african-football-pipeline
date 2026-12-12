# 48. The parser of OpenFootball checks the submission files in the CI and in the weekly run

*Status: accepted (December 2026). Roadmap step 6, the second part of the OpenFootball submission. Follows decision 47. [All decisions](README.md)*

- **What:** The parser of OpenFootball (`fbquick` of the Ruby gem `fbtok` 0.9.1) checks the Football.TXT files automatically:
  - **The CI** writes sample files that have each form of decision 47 (times, halftime scores, `[awarded]`, a shootout, stages, a team name with brackets, `# No date`, `# Left out`, a new year) and checks them. A change to the writer that breaks the format fails the pull request.
  - **The weekly run** checks all the real submission files after the export, before the commit to the branch `submission-files`. A file that fails stops the commit, and the run fails. The artifact keeps the files for the examination.
  - A file passes if the parser finds no parse errors and counts the same number of matches as the `# Matches` line.
- **Why:** The submission goes to openfootball/world, and its tools read the files with this parser. The first manual check found 5 Egypt files with parse errors (team names with brackets, decision 47). A manual check is easy to forget; an automatic check finds such a problem before the files go to the branch or to OpenFootball.
- **How the project did it:** see below.

## How the project did it

1. **The check script** (`scripts/check_football_txt.sh FOLDER`). For each `.txt` file, run `fbquick`. Read its count of matches (`N match(es)`) and its result line (`OK - no parse errors`). Read the `# Matches` line of the file. Write a `FAIL` line with the first errors for each file that fails, and stop with exit code 1 if a file failed or the folder has no files.
2. **The samples** (`scripts/write_football_txt_samples.py FOLDER`). Make `SourceMatch` records with each form and write two files with `render_season()`: a league season over the new year, and a season with group stages and a final.
3. **The CI** (`.github/workflows/ci.yml`, job `openfootball`). Install uv and the dependencies, install Ruby 3.3 (`ruby/setup-ruby@v1`) and `fbtok` 0.9.1, write the samples, run the check script.
4. **The weekly run** (`.github/workflows/weekly-pipeline.yml`, job `report`). After the upload of the artifact: install Ruby and `fbtok`, run the check script on `data/submission`. The step `Report` gets `if: always()`, thus the report also comes after a failed check.
5. **The tests** (`tests/unit/test_scheduled.py`). The check step is after the export and before the commit; the step `Report` is last with `if: always()`; the CI job writes and checks the samples.

## Verification

1. The check script in a `ruby:3.3-slim` container:
   - The 2 samples pass.
   - A sample with `Olympic Club (Alexandria)` fails with exit code 1 and shows the parse errors.
   - The 63 real files from a copy of the live database pass.
2. `actionlint` (with shellcheck): no findings. 2 new unit tests. All CI checks pass.

## Trade-offs

- **The gem version is fixed (0.9.1).** A newer parser can accept or refuse other forms; a change of the version is a manual step.
- **A failed check holds back all the files of the run from the branch**, not only the failed file. The branch keeps the files of the last good run. This is safer: a submission is from one good run.
- **Ruby adds approximately 1 minute** to the CI and to the weekly report job.
