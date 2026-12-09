# 38. Soccerway standings: the final tables of the Soccerway source

*Status: accepted (December 2026). Roadmap step 5, part 4, follow-up to [decision 37](0037-verified-seasons.md). [All decisions](README.md)*

- **What:** `SoccerwayAdapter` gets the standings page of each season, and `SoccerwayAdapter.parse_tables` gives the final table as `SourceTableRow` records. `parse_tables` is now a method of the `SourceAdapter` Protocol, and the scraper loads the tables of any source into `source_tables`.
- **Why:** [Decision 37](0037-verified-seasons.md) verifies a season with the table of the same source. Only RSSSF gave tables ([decision 23](0023-final-tables-and-the-table-check.md)). Now each source has its own table, and the matches of each source are compared with the table of the same source.
- **How the project did it:** `sources/soccerway/standings.py` has the address rule and a pure parser. The adapter gets the page in `fetch`, keeps it in the raw store, and reads it in `parse_tables`. No new migration: `source_tables` already has the columns.

## The rules

- **The address.** The standings page of a season has the address of its results page with `/standings/` in place of the last `/results/`. Soccerway redirects it to `.../standings/<season id>/standings/overall/`. The raw store keeps the page under the address that `standings_url()` gives, not under the redirected address.
- **The Overall tab.** The page opens on the 'Overall' table. No click is necessary. All the rows are in the HTML.
- **The stages.** A page can have more than one table. The text of the team header cell is the stage, for example 'Group A'. A table with the text 'Team' has no name: its stage is the league name.
- **The note.** The title of the rank cell (the qualification or relegation text) and the title of the points cell (a points deduction) go to the note of the row.
- **A missing table does not fail the run.** A season in progress, or a season that Soccerway has no table for, gives a warning and the URL in `missing_standings`. The matches load.
- **A bad row gives no table.** If one row is not readable, `parse_tables` writes a warning, adds the URL to `missing_standings` and gives an empty list. A partial table must never be loaded: the sums of the verification rule would be wrong. The matches of the run still load.

## The debate

**A partial table, or no table.** The rule of decision 37 compares sums of goals. A table with a missing row has smaller sums, and would give a wrong answer. The project chose no table for the run. The next run, after the parser is corrected, loads the whole table from the stored page.

**An error, or a warning.** A bad standings page must not stop the matches: they have the main value of the run. The project chose a warning, as for a missing page.

**The table check (decision 23).** `table_check()` compares a table with the matches and is a diagnostic of RSSSF data. The scraper does not call it for any source: the verification (decision 37) is the only user of the tables. The project did not add a call for Soccerway.

**`parse_tables` in the Protocol.** Decision 23 kept `parse_tables` out of the Protocol, because only RSSSF had tables. Now both adapters have it, thus the scraper calls it for every source, with no `isinstance` check. A source with no table gives an empty list.

## Verification

1. Unit tests of the address and the parser (22 tests in `test_soccerway_standings.py`), including 3 tests of `parse_tables` (18 rows with the league name as stage, no document, an unreadable page with a warning).
2. 1 extended database test: a scraper run of a stored Soccerway season writes 18 rows with the source 'soccerway' to `source_tables`.
3. A real run of Ghana 2017 and 2023/2024 (Soccerway) on a copy of the real database, with the stored results and match pages: the standings page was fetched for each season and 16 and 18 rows were loaded. The Soccerway tables agree with the RSSSF tables (2017: 530 goals for and against, 480 played; 2023/2024: 628 goals, 612 played). Then `verification` verified Ghana 2017 with the Soccerway table (240 matches of 240 expected, 530 goals in the table and in the matches). Before, this season had no proof.
4. All CI checks pass (ruff, basedpyright, sqlfluff, all tests with the database).

## Trade-offs

- **The page structure.** The parser depends on the `ui-table*`, `table__*` and `tableCell*` class names. If Soccerway changes them, the tables stop, and a warning shows the problem. The matches still load.
- **Overall tab only.** The home and away tables are not collected.
- **A table in progress.** A season in progress can show a table, and the run keeps it. The count rule of decision 37 needs all the matches of the season, thus a table in progress cannot verify a season.
- **Time.** The standings page adds a page load to each run. In the real run it took approximately 45 seconds for one season.
- **One table for one run.** Soccerway can show a table that is changed after the run. The stored page is the record of the run.
