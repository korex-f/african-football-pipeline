# 36. Match pairs: the two rows of one match in two sources, and their differences

*Status: accepted (December 2026). Roadmap step 5, part 3 (5.3). [All decisions](README.md)*

- **What:** A new table `match_pairs` (migration 006) records that a match row of one source and a match row of another source are one match. Each pair keeps three differences: `days_apart`, `same_status` and `same_score`. The module `db/match_pairs.py` finds the pairs. The command `python -m african_football.db.match_pairs` writes the pairs of all the leagues again.
- **Why:** The rules of step 5.4 choose the correct data of a match when the sources do not agree. They must first know which rows are one match, and how the rows are different.
- **How the project did it:** A pure function compares two rows. A second pure function pairs the rows of one fixture. A query reads the rows of a league with a season key. A function groups the rows in fixtures, and `write_pairs()` writes the pairs.

## The debate

**The key of a match.** The key is the season, the home team id and the away team id: a fixture. The date is not in the key: two sources can give dates one day apart (Ghana 2017, Tema Youth v Bolga All Stars: 5 March in RSSSF, 4 March in Soccerway). The date only chooses between more rows of one fixture.

**More rows of one fixture.** A source can give an abandoned match and the replay (RSSSF Ghana 2017: Great Olympics v Aduana, Tema Youth v Legon Cities; 2023/2024: Medeama v Aduana). The other source gives only the replay. A league can also play one fixture two times in a season. The rows with the nearest dates are a pair, and the other rows stay without a pair. The function sorts all the candidates by the distance in days, then takes each candidate whose two rows are not used. A loop over the rows of one source in their order is wrong: the abandoned row can take the replay of the other source first.

**A table, or columns in `source_matches`.** A column `pair_id` in `source_matches` gives each row one pair only, and the loader must not touch it. The project chose a separate table, written again for each league, as `season_links`.

**Three columns, or one priority.** One value (for example 'date', 'status', 'score') hides a pair with two differences. The project chose three separate columns, and step 5.4 makes the rules from them.

## The rules

- Only the rows of the last succeeded run of each season and source count (as `season_ranges()`).
- A row without a home team id or an away team id is not paired.
- The season key is the `season_id_a` of a link for a row of the season `season_id_b`, and else the `season_id` of the row. Thus one season row and two linked season rows are the same case.
- The row `source_match_pk_a` is from the source whose name comes first in alphabetical order. `days_apart` is the date of b minus the date of a, NULL if a row has no date.
- `same_score` is True only if the two rows have a full score and the scores are the same. Two abandoned rows without a score give `same_status = True, same_score = False`.
- A row with a known distance comes before a row without a date. The two ids decide between equal distances, thus the result does not change with the order of the rows.
- Each run deletes the pairs of the league and writes them again, in one transaction for each league. Run the season links first.

## Verification

1. 21 unit tests of the pure functions, with the real Ghana cases.
2. 12 database tests: one season row, linked seasons, the abandoned match, an earlier run, rows without a team id, a second run, a new run, and other leagues.
3. On a copy of the real database, with migration 006: 546 pairs, all in Ghana. Each Soccerway row has a pair (240 in 2017, 306 in 2023/2024). The 4 RSSSF rows without a pair are the 3 abandoned matches and Venomous Vipers v Swedru (only in RSSSF). Two pairs have a difference: Great Olympics v Hearts of Oak 2017 (RSSSF played 1-2, Soccerway awarded 3-0) and Tema Youth v Bolga All Stars 2017 (one day apart).
4. All CI checks pass (ruff, basedpyright, sqlfluff, all tests with the database).

## Trade-offs

- **Nearest first is not a full assignment.** For a fixture with many rows in each source, the nearest-first rule can give a larger total distance than the best assignment. A fixture has one or two rows in each source, and the rule is simple to explain and to test.
- **Only one level of links.** A season that is `season_id_b` of two links gets two keys, and a chain of links (a to b, b to c) gives two keys. With two sources, no such case is known.
- **No team id, no pair.** A match whose team name has no alias is not compared. `python -m african_football.db.teams review LEAGUE` shows these names.
- **Two dates far apart are still a pair.** The fixture is the same. `days_apart` keeps the difference, and step 5.4 decides.
