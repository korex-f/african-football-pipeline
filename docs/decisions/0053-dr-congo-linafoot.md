# 53. DR Congo Linafoot: RSSSF labels by the last year, anchors in competition headings

*Status: accepted (December 2026). Roadmap step 7, the first new league. [All decisions](README.md)*

- **What:**
  - **A new league, DR Congo Linafoot** (`cd_l1`, OpenFootball code `cd1`). Sources: RSSSF (`tablesz/zairechamp.html`) and Soccerway (`dr-congo/ligue-1`). 6 seasons get a submission file: 2013/14, 2014/15, 2020/21, 2021/22, 2023/24 and 2024/25.
  - **`rsssf_labels` in `leagues.yaml`.** It gives the label of a season when the RSSSF list of champions gives another label. The DR Congo list gives the seasons from 2014 by their last year: `2022` is Linafoot 2021/22.
  - **An anchor in a competition heading selects that competition.** From 2010, the DR Congo list links `zaire2022.html#lina`, and the page has `<h4><a name="lina">Linafoot 2021/22</a></h4>`. Before, the parser read an anchor only as the start of a season on a page with many seasons, and the season had 0 matches.
  - **The heading of a file takes the spelling of the country from the league name**: `= DR Congo | Linafoot 2021/2022`, not `Dr Congo`.
  - **A season that the league shortened by an official decision, with a champion, gets a file.** Its `expected_matches` is the number of matches that the decision left.
- **Why:** Without these changes, DR Congo gave 1 complete season of 56, and its file had the wrong name (`2021_cd1.txt` for the season 2020/21).
- **How the project did it:** see below.

## The debate

**The labels: a map in `leagues.yaml`, or the title of the page.** The season pages give the two years in the title ("Congo-Kinshasa (DR Congo) 2021/22"). A rule from the title needs no list, but it changes the labels of all the leagues, and the title comes only after the fetch. The project chose a map: each entry is visible, a person can check it, and no other league changes. The cost is one line for each new season. Decision 54 later chose the title for the pages without an anchor. The map stays for the pages with an anchor, as for DR Congo.

**The anchor: all headings, or only the headings of a competition.** On pages with many seasons (Morocco 1938/39 to 1944/45, Réunion 1956 to 1995, Uganda 1968 to 1991) the anchor is in a heading with only the season (`<h3><a name="56">1956</a></h3>`). One page title does not give the years of each season, thus the dates can get the wrong year. The rule applies only to a heading that is not a season.

**Shortened seasons.** The project rule (decision 44) holds back an incomplete season. A season that the league ended early by an official decision, with a champion, is a real season: 2014/15 (only the first half of the regular stage), 2021/22 (the second half cancelled), 2023/24 (2 matches not played), 2024/25 (cut to end by 31 May). A season that stopped without a champion still gets no file.

**One club or two.** Les Aigles du Congo took the place of Jeunesse Sportive de Kinshasa in 2023. The two never played in the same season, and Soccerway gives one club. The project chose one club, with the new name as the canonical name. OC Renaissance du Congo is FC Renaissance du Congo with a new name (one club). The FC Renaissance du Congo of 2025/26 is a new club, founded in 2023: a dated alias gives it its own team.

## How the project did it

1. **The index.** PR #84: a season link with the season in bold (`<a href="zaire98.html"><b>1998</b></a>`).
2. **The labels.** `LeagueConfig.rsssf_labels` (`models/league_model.py`). `_rsssf_labels()` in `config/config_loader.py` checks that each key and value is a season label, that the two are not the same, and that two keys do not give one season. `RsssfAdapter._season_record()` gives the season the new label and its years.
3. **The anchor.** `anchored_page()` in `sources/rsssf/parser.py`: no anchor gives the page; a season anchor gives the part of the season (`season_part()`); an anchor in a competition heading gives the page and a pattern for that competition (`rsssf_league` of `leagues.yaml` wins). `parse_page()`, `parse_tables()` and the log of the league choice use it.
4. **The country.** `heading_title()` in `exports/football_txt.py`.
5. **The league.** The entry in `leagues.yaml` (`rsssf_labels` for 2006 to 2009 and 2014 to 2026, `expected_matches`, `incomplete_seasons`) and `config/canonical_teams/dr-congo_cd_l1.yaml` (69 clubs). The names of the two sources were paired by match date and score.

## Verification

1. The 205 anchored season pages of the RSSSF survey (`data/survey/`), before and after. Changed: DR Congo, and 6 countries that are not in `leagues.yaml` (Central African Republic, Chad, Comoros, Equatorial Guinea, Madagascar, South Sudan). In `leagues.yaml`, only Djibouti 2017 to 2019 changed: the link `#sup` gives the Super Ligue of the top 5 (20 matches), not the league. These 3 seasons are in `incomplete_seasons`, thus the Djibouti files do not change.
2. The headings of all 49 leagues, before and after: only DR Congo changed.
3. A local run of DR Congo: 2,337 match pairs of RSSSF and Soccerway; 2020/21 is verified. The 6 files pass fbquick.
4. New unit tests: the anchor in a heading (matches and tables), `rsssf_labels` (adapter and loader), the country spelling. All CI checks pass.

## Trade-offs

- **2019/20 has no file yet.** The league stopped for COVID-19 and TP Mazembe were champions, but RSSSF has 182 results and the final table 176 matches.
- **Seasons without a file:** 2018/19 (RSSSF does not have the result of FC Mont Bleu v AC Rangers; Soccerway has it), 2015/16 to 2017/18 (zones with matches not played), 2025/26 (the counts do not agree with the tables yet), and the seasons before 2013 (regional groups and a short final stage, or tables only).
- **The map needs a new line each year** (`"2027": "2026/2027"`).
