# 35. Season links: one season with two labels, found by the match dates or named in leagues.yaml

*Status: accepted (December 2026). Roadmap step 5, part 2 (5.2). [All decisions](README.md)*

- **What:** A new table `season_links` (migration 005) records that two season rows of one league are one season. The module `db/season_links.py` writes the links: by the dates of the matches (`method = 'dates'`), or from a pair of labels in `leagues.yaml` (`method = 'override'`). The command `python -m african_football.db.season_links` writes the links of all the leagues again.
- **Why:** The `seasons` table has one row for each label of a league, and the sources share a row when their labels are the same (Ghana 2017, 2023/2024). Two sources can give one season different labels, for example RSSSF '2023' and Soccerway '2022/2023'. Then one season has two rows, and the comparison of the sources (5.3) does not compare their matches.
- **How the project did it:** A pure function compares two date ranges. A query gives the date range of each season and source. A function compares each pair and writes the links. A second function writes the overrides. The config loader reads the overrides.

## The debate

**Dates or labels.** A label is text that each source writes in its own way. The dates are the days when the matches were played. The project chose the dates, with an override for a pair where the dates cannot decide (for example, one source has no dates).

**The measure of the overlap.** A range is the date of the first match and the date of the last match. The overlap is the number of days in both ranges. The ratio is the overlap divided by the days of the shorter range, thus a short season inside a long one gives 1. Both the first and the last day are counted, thus a range of one day has 1 day, and the division is never by 0. Two seasons that follow each other share almost no days, and one season from two sources shares almost all its days. Thus the limit is 0.5 (`SAME_SEASON_MIN_RATIO`), far from the two cases. A ratio of exactly 0.5 is one season.

**A link table, or a merge of the rows.** A merge moves the matches of one row to the other. It cannot be undone, and the label of the source is lost. The project chose a table of links: the rows stay as they are, and the link can change when the data changes.

**One row for each pair.** A link has no direction: (7, 12) and (12, 7) are one link. The constraint `chk_season_links_pair_order` (`season_id_a < season_id_b`) gives each pair one form, and the primary key `(season_id_a, season_id_b)` refuses a second row. The constraint also refuses a link from a season to itself.

**Write again, or keep.** Each run deletes the links of the league and writes them again, in one transaction for each league. Thus the links agree with the data of the last runs: a link goes when a new run moves the dates. The 'dates' links and the 'override' links are deleted and written by different functions. `leagues.yaml` is the only record of the overrides, thus a pair that a person removes from the file loses its link.

**An override wins.** `link_overrides()` writes with `ON CONFLICT ... DO UPDATE SET method = 'override'`: a 'dates' row of the same pair becomes an override. `link_seasons()` writes with `ON CONFLICT DO NOTHING`: it cannot replace an override. Thus the order of the two functions has no effect on the result.

## The rules of the comparison

- Only the matches of the last succeeded run of each season and source count. A match that is not on the page of that run keeps the id of an earlier run, and its date can be wrong. A failed run does not remove the range of the last good run.
- A match without a date has no effect on the range. A season without dates has no range: only an override can link it.
- Two ranges of one source are two seasons. Two ranges of one season row need no link.
- Two pairs can give the same two season rows, when each source has matches in both seasons. The primary key then refuses the second row (`ON CONFLICT DO NOTHING`), and `cursor.rowcount` counts only the rows that were written.

## The override form

```yaml
  - code: npfl
    ...
    season_links:
      - ["2023", "2022/2023"]
```

- A pair has two labels of the league, in any order. The source is not necessary: a label is one row.
- The config loader makes each label text (YAML reads an unquoted `2023` as a number). A pair without 2 labels, or with the same label two times, stops the loader with `ValueError`.
- A label without a season row (the season is not loaded yet) gives no link. The link comes on a later run.

## Verification

1. 10 unit tests of `same_season()`, 6 unit tests of the config loader, 18 database tests of the three functions.
2. On a copy of the real database, with migration 005: the command wrote 0 links in all 48 leagues. This is correct: only Ghana has two sources, and its labels are the same.
3. All CI checks pass (ruff, basedpyright, sqlfluff, all tests with the database).

## Trade-offs

- **No real case yet.** The two Soccerway seasons in the database have the same labels as RSSSF. The rule is tested only with data of the tests, until a source with other labels is loaded.
- **The range ignores gaps.** A season with a long break (a stop of the league) is one range. A short season of another source inside the break shares no days with the matches, but the ratio uses the range and gives a link.
- **No negative override.** A person cannot say "these two seasons are not one season" when the dates give a wrong link. No case is known.
- **Each pair is compared.** For n ranges of a league, the function makes n × (n − 1) / 2 comparisons in Python. For the largest league this is a few thousand, which is fast.
