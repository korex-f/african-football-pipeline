# 47. The submission files have the Football.TXT format of openfootball/world

*Status: accepted (December 2026). Roadmap step 6, the first of three parts of the OpenFootball submission. Replaces the TXT form of decisions 42 and 45 for the submission files; `main.py` legacy `save_txt()` note superseded by [decision 61](0061-retire-legacy-pipeline-v2.md). [All decisions](README.md)*

- **What:** The submission files have the same form as the files in the repository [openfootball/world](https://github.com/openfootball/world) (folder `africa/<country>/`), which gets the submission:
  - The heading has the country and the league: `= Ghana | Premier League 2017`.
  - The header has `# Date` (first and last match day, and the number of days), `# Teams`, `# Matches`, `# Stages` (if more than one stage), and a `# Source` line for each source page.
  - A round line starts with `▪`: `▪ Matchday 1`. In a season with more than one stage, the round line has the stage: `▪ Championship Playoff, Matchday 18`.
  - A date line has the form `Sun Feb 12 2017`. The year is on the first date line and where the year changes.
  - A match line has the time column (`    15:00  ` or 11 spaces), the teams in aligned columns, and the result: `1-0 (0-0)`, `3-0 [awarded]`, `1-1, 4-5 pen`.
  - A match without a date is a comment line in the header: `# No date    Home v Away  1-1`.
  - A left-out match (decision 45) has an ISO date: `# Left out   Home v Away  2017-03-01 (cancelled)`.
  - A team name has no brackets: `Olympic Club (Alexandria)` becomes `Olympic Club Alexandria`. The parser of OpenFootball reads brackets after a team as the goal scorers. The canonical names do not change.
- **Why:** The submission goes to openfootball/world. Files in a different form need a maintainer to change each file. The old form had `= 2017`, `» Matchday 1`, dates as `12.02.2017`, `(awarded)` and stage banners. The old form also had two errors:
  - The dates of a round were sorted as text, so `01.03.2017` came before `12.02.2017`.
  - The stages were always reversed, which is correct for Soccerway but not for RSSSF. Egypt 2024/2025 started with the relegation playoff.
- **How the project did it:** see below.

## The rules

- **The form of the existing files.** The form follows the files in `africa/` (for example `ghana/2017_gh1.txt`, `egypt/2024-25_eg1.txt`) and the Football.TXT spec ([openfootball/spec](https://github.com/openfootball/spec), the "Nano Edition"): `[awarded]` for an awarded match, and `N-N, N-N pen` for a shootout without known extra time.
- **No wrong data.** A date line applies to all the match lines below it, and the format has no way to say "no date". Thus a match without a date cannot be a match line, because it would get the date of the line above it. It is a `# No date` comment line, with its result. `# Matches` counts only the match lines.
- **Calendar order.** The stages are in the sequence of their first match. The rounds are in number sequence (or in date sequence if a round has no number). The matches of a round are in date and time sequence.
- **Only the submission files change.** The exports of `main.py` keep `save_txt()` and the old form.

## How the project did it

1. **The writer** (`src/african_football/exports/football_txt.py`). It reads `SourceMatch` records, not the legacy dicts, so it has real dates and times.
   - `team_name()` removes the brackets of a team name, and keeps the text in them.
   - `heading_title()` puts the country slug as a title in front and removes the country from the league name.
   - `match_score()` makes the result text.
   - `round_label()` changes `Round N` to `Matchday N`.
   - `render_season()` gives the text of the file: it puts the matches into stages and rounds and sorts them, and it writes the header, the round lines, the date lines and the match lines.
   - It is a pure function, so it needs no database and no files.
2. **The submission** (`src/african_football/pipeline/submission.py`).
   - `split_matches()` now gives two lists of `SourceMatch`.
   - `canonical_matches()` changes the team names to the canonical names (with `model_copy()`).
   - `SOURCE_PAGES` reads the URLs of the stored source pages (not the match pages or the standings page) for the `# Source` lines.
   - `season_text()` puts these together, and `write_submission()` writes the text to `submission_path()`.
3. **The tests** (`tests/unit/test_football_txt.py`). A full small file, compared as text. Also: a team name without brackets, the calendar order of dates, the year on a date line, the round order, the stage order and the stage in the round line, the `# No date` and `# Left out` lines, and the result forms.

## Verification

1. 13 new unit tests. The tests of `split_matches()` and of the integration test of `write_submission()` were changed for the new form.
2. An export from a copy of the live database: NPFL 17, Ghana 21, Egypt 25 files.
   - Ghana 2017 has the same header as the file in openfootball/world (`Sun Feb 12 2017 - Sun Oct 22 2017 (252d)`, 16 teams, 240 matches).
   - Egypt 2024/2025 starts with the regular stage.
   - 10 matches in all files are `# No date` lines.
3. **The parser of OpenFootball** (`fbquick` of the Ruby gem `fbtok` 0.9.1, in a `ruby:3.3-slim` container): all 63 files have no parse errors. For each file, the parser counts the same number of matches as the `# Matches` line. For three files, the first and last parsed dates are the same as the `# Date` line, also across the new year (Egypt 2024/2025, Nigeria 2008/2009). The first check found 5 Egypt files with errors: three canonical names had brackets. Thus `team_name()` was added.
4. All CI checks pass.

To do the parser check again:

```
docker run --rm -v "$PWD:/w" -w /w ruby:3.3-slim sh -c 'gem install --no-document fbtok >/dev/null && fbquick data/submission/ghana/gh_pl/2017_gh1.txt'
```

## Later change: the main stage of an RSSSF page

RSSSF gives the main stage of some old seasons the name of the page heading, for example `Egypt 2008/09`. A file shows stage names only when the season has more than one stage, thus Egypt 2008/2009 had `▪ Egypt 2008/09, Matchday 1`. Now `stage_name()` changes a stage name that is a country and a season to `Regular Season`, the name that openfootball/world uses. Of the 63 files of December 2026, only Egypt 2008/2009 changed.

## Trade-offs

- **A match without a date is not in the parsed data of OpenFootball.** It is only a comment. The alternative was a wrong date. This applies to 10 matches, all from RSSSF pages of old seasons.
- **The stage names come from the source**, for example `Championship Playoff` where the file in openfootball/world has `Championship`. The comparison report (the next part) shows such differences.
- **The parser check is manual.** The CI does not run `fbtok`, because the CI has no Ruby. The comparison report (the next part) can add it to the weekly run.
