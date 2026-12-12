# 52. Wrong home teams and repeated lines of RSSSF

*Status: accepted (December 2026). [All decisions](README.md)*

- **What:**
  - **`swapped_matches` in `leagues.yaml`.** It names a match that RSSSF gives with the wrong home team: the season, the date, the two teams as on the page, and a reason. The RSSSF adapter changes the two teams and their scores. First entry: NPFL 2020/2021, 9 May 2021, `Enyimba 0-2 Enugu Rangers` becomes `Enugu Rangers 2-0 Enyimba`.
  - **A result line that the page gives two times is one match.** The stage, the round, the date, the two teams and the score must be the same.
- **Why:**
  - In a double round-robin, a team is at home one time against each opponent. RSSSF has Enyimba at home two times against Enugu Rangers. The final table cannot show this error: the points and the goals of the two teams are the same after the change.
  - RSSSF gives `Pillars 7-1 Gombe` and `Wikki 3-0 Gabros` of Nigeria 2004, round 34, two times, beside a long note. The season had 308 matches, not 306.
- **How the project did it:** see below.

## How the project did it

1. **The configuration.** `SwappedMatch` in `models/league_model.py` (`match_date`, `home`, `away`, `reason`) and `LeagueConfig.swapped_matches`. `_swapped_matches()` in `config/config_loader.py` reads it. A match without one of the four values is an error.
2. **The swap.** `swap_teams()` in `sources/rsssf/parser.py` finds the match with the date and the two teams. If the page does not have exactly one such match, it changes nothing and gives a problem for the log. The `source_match_id` does not change, thus a new run updates the row in the database. `RsssfAdapter.parse` calls it after `parse_page`.
3. **The repeated lines.** `drop_repeated()` in `sources/rsssf/parser.py`, called before `supersede_replayed()`. A line without a date or without a score is not removed.

## Verification

1. The 99 stored RSSSF pages of NPFL, Ghana and Egypt, before and after: only Nigeria 2004 (308 to 306 matches) and the Enyimba match changed.
2. Algeria 1972/1973 (a test page) gives round 10 two times: 248 matches before, 240 now, the number for 16 teams.
3. 7 new unit tests. All CI checks pass.

## Trade-offs

- **No automatic swap.** A double home fixture shows that one of two matches is wrong, not which one. An entry needs a second source. Other seasons have such pairs, most of them in Egypt (26 in 1997/1998).
- **A change of the page.** If RSSSF corrects the page, the entry finds no match, and the log has a warning. Then remove the entry.
