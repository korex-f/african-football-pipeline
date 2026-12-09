# 37. Verified seasons: the rule of decision 7, from the match pairs and the final tables

*Status: accepted (December 2026). Roadmap step 5, part 4 (5.4). [All decisions](README.md)*

- **What:** The module `db/verification.py` changes a season to 'verified' in `season_coverage` when the rule of [decision 7](0007-testable-definition-of-verified.md) is true. The command `python -m african_football.db.verification` verifies the seasons of all the leagues. A new optional key `expected_matches` in `leagues.yaml` gives the expected number of matches of a season that is not a double round-robin.
- **Why:** Until now, the best status was 'complete_single_source': the count of one source. Decision 7 needs a proof from outside that source: a second source, or the final table.
- **How the project did it:** A query gives the facts of each season and source. Pure functions apply the rule. An `UPDATE` changes the status, and never changes a verified season back.

## The rule

A season is verified when the facts of one of its sources (the last succeeded run) give all of these:

1. **The count is exact.** The matches that count (status 'played' or 'awarded') are equal to the expected number. The expected number is the value of `expected_matches` for the label, or n × (n − 1) for n teams. One match too many is an error too: a stray match adds teams and a match. A season without matches is not verified.
2. **A proof**, one of the two:
   - **A second source agrees.** Each match that counts has a pair (decision 36) with the same status and the same score, and no match of the run is in a pair with a difference. The dates have no effect.
   - **The final table agrees.** The table of the same run has one stage, and `sum(goals_for)` = `sum(goals_against)` = the goals of the matches that count.

The first source (in alphabetical order) with a proof gives the numbers and the run of the coverage row.

## The debate

**How strict is "agrees".** The project chose: each match, the same status and the same score. A threshold (for example 95 %) needs a number without a reason. "The same score only" accepts a played match against an awarded match. The dates are not compared: two sources often give dates one day apart for one match.

**An exact count, or at least the count.** 'complete_single_source' uses `found >= expected`. For 'verified', the project chose `found = expected`: an extra match is an error in the data, not more data.

**The form of the override.** A number of matches for each label (`"2019": 90`). A number of teams does not fit a season with groups or a season that stopped.

**Where the rule runs.** The second source needs the pairs, and a separate command writes them after the loads. Thus the rule is a new command, after `season_links` and `match_pairs`. It only changes a season to 'verified'. The loader keeps its single-source rule.

**The table of the same source.** The table and the matches come from one run: one consistent read of one source. A table of a second source is not used: its proof is the second source rule. Example: in Ghana 2017 the RSSSF table (530 goals) agrees with the Soccerway matches (530), but not with the RSSSF matches (533, with a stray match). The season is not verified by the table.

**The Soccerway tables.** The Soccerway website has a final table for a completed season, on a standings page. When this decision was written, the pipeline fetched only the results pages, thus only RSSSF gave tables (decision 23). [Decision 38](0038-soccerway-standings.md) collects the Soccerway standings. Then the rule compares the Soccerway matches with the Soccerway table, as it compares the RSSSF matches with the RSSSF table.

## The order of the commands

```bash
uv run --env-file .env python -m african_football.db.season_links
uv run --env-file .env python -m african_football.db.match_pairs
uv run --env-file .env python -m african_football.db.verification
```

## Verification

1. 14 unit tests of the rule (with the real facts of Ghana 2023/2024 and 2017), 10 unit tests of `expected_matches` in the config loader, and 9 database tests.
2. On a copy of the real database: 45 seasons verified (npfl 8, gh_pl 16, eg_pl 21). A second run verified 0. Ghana 2023/2024 has the two proofs (306 equal pairs, and the table). Ghana 2017 is not verified: Soccerway has the exact count (16 teams, 240 matches) but one pair has a different status and score (Great Olympics v Hearts of Oak), and the pipeline did not collect the Soccerway tables at that time ([decision 38](0038-soccerway-standings.md) adds them).
3. All CI checks pass (ruff, basedpyright, sqlfluff, all tests with the database).

## Trade-offs

- **The table proof is a sum.** Two errors in the matches that cancel give the same sum. A wrong score that the table also has gives the same sum. The second source has no such gap.
- **A table with a deduction or a correction.** A table can give goals that are not the goals of the matches (an awarded match 3-0 in the table and the real score in the matches). The season is then not verified by the table.
- **The override is only for 'verified'.** The loader still writes n × (n − 1) in `expected_matches` of a season that is not verified.
- **No overrides yet.** The file has no `expected_matches` values. The person who adds one must know the real number of matches of the season.
- **Verified is permanent.** A later run cannot remove the status. To check a season again, a person must change its status in the database.
