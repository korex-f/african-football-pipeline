# 54. The RSSSF page title gives the label of a season over two years

*Status: accepted (December 2026). Roadmap step 7. Changes option 1 of [decision 29](0029-dates.md) for the labels; refined for targeted and resumed runs by [decision 58](0058-shared-browser-and-lazy-rsssf-discovery.md). [All decisions](README.md)*

- **What:**
  - **The page title gives the label.** The RSSSF list of champions can give a season over two years by its last year: `2018` links the page "Botswana 2017/18". The discovery now reads the title of each season page with one year. If the title gives the year before and the year of the label, the label becomes `2017/2018`, with the start year 2017.
  - **The run removes the data of the old label.** After the discovery, the run removes the RSSSF data of each old label (`2018`) of the league from the database: the match pairs, the coverage, the tables, the matches, the pages and the runs. A season without the data of another source is removed, with its links.
- **Why:** The submission files had the wrong season in their names. `2018_bw1.txt` has the matches from 23 September 2017 to 23 May 2018: in OpenFootball it is `2017-18_bw1.txt`. The comparison with openfootball/world showed it: our `2025_ug1.txt` is their `2024-25_ug1.txt`. One season could also get two files: Uganda had `2022-23_ug1.txt` (Soccerway) and `2023_ug1.txt` (RSSSF), 210 matches each. 344 seasons of 29 leagues had a label of one year for a season over two years.
- **How the project did it:** see below.

## The debate

**The title, or a map for each league.** Decision 53 added `rsssf_labels`, a map in `leagues.yaml`. For 344 seasons, a map needs 344 lines and a new line each year in 29 leagues. The title is on each page, and the survey of 2,319 pages showed that it is correct. The project chose the title. The map stays for the pages with an anchor: a page with many seasons (DR Congo) has no title of one season.

**A narrow rule.** The label changes only if the title gives exactly the year before and the year of the label (`2018` and "2017/18"). A title with one year, or with other years, keeps the label of the list. Thus a calendar season (`2019` and "Botswana 2019") does not change.

**When the page cannot be read.** Decision 29 chose the title only for the dates, because the discovery must then get each season page. The discovery now reads the pages, but the raw store keeps them: the fetch of the season uses the same page, and the next runs read the page from the disk. If the discovery cannot get a page, the season is not in the result of this run. With the old label, the season could get a second row in the database.

**Remove the old data, or keep it.** The database of an earlier run has the old label `2018`. The submission export reads the database, thus it would write `2018_bw1.txt` and also `2017-18_bw1.txt`. The project chose to remove the RSSSF data of the old label. The rule is narrow: a label `Y` is old only if the discovery gives `Y-1/Y` and does not give `Y`. Thus a failed or a short list of champions removes nothing. The data of another source (for example Soccerway `2018`) stays.

## How the project did it

1. **The discovery.** `RsssfAdapter.discover_seasons()` in `sources/rsssf/adapter.py`. `_needs_title()`: a season with one year, a champion, and a page without an anchor. `_title_record()`: get the page from the raw store (the folder of the new label or of the old label) or from RSSSF; `title_years()` of `parser.py` gives the years; keep a fetched page in the folder of its label. The adapter gets the root of the raw store (`raw_root`) from `discover_all()` in `pipeline/run.py`.
2. **The removal.** `remove_old_labels()` in `db/season_labels.py`. `old_labels()` gives the old labels. The statements remove the rows that refer to other rows first (the foreign keys). `run_league()` calls it after the discovery, in one transaction.
3. **The configuration.** Two keys had an old label: the `expected_matches` of NPFL `2023` (now `2022/2023`), and an alias of Ivory Coast (`to: 1988`, now `to: 1987/1988`). Aliases compare start years, thus the team of each season is the same.

## Verification

1. All 47 lists of champions in `leagues.yaml`, before and after, with the pages of the RSSSF survey (22 other pages from RSSSF): 344 labels of 29 leagues changed. No season was lost, and no new label was the label of another season of the list.
2. A local run of NPFL 2022/2023: the title changed `2023` to `2022/2023`, the run removed the old row, and RSSSF (195 of 195 matches) and Soccerway are now in one season row. The file is `2022-23_ng1.txt`.
3. New tests: the title in the discovery (a new label, a label that stays, a page with an anchor, a page in the raw store, a page that cannot be read, `rsssf_labels`), and the removal (`old_labels()`, the removal with pairs and links, the data of another source, a second removal). All CI checks pass.

## Trade-offs

- **The first weekly run after the change is longer.** The seasons with a new label are not done (decision 41), thus they run again. A Soccerway season with the same label is in the same plan, and runs again too.
- **The discovery reads pages.** A league without a raw store (a new league, or a lost cache) gets each season page with one year at the discovery, 3 seconds each. The fetch then uses these pages.
- **The branches of the fork are not replaced.** The workflow does not replace a branch that the fork has already (decision 51). The branches with old file names must be deleted by hand before the next run.
