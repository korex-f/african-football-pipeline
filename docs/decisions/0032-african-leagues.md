# 32. The national leagues of 44 more African countries in leagues.yaml

*Status: accepted (December 2026). Roadmap step 5, part 1. [All decisions](README.md)*

- **What:** `config/leagues.yaml` has 44 more national leagues (48 in total). Each league has its RSSSF list of champions, its timezone and, if Soccerway has the league, its Soccerway slug. `rsssf_section` can be a list of headings.
- **Why:** The project writes canonical teams for each African league with RSSSF data (decision 31). `db/teams.py` reads the file of a league only if the league is in `leagues.yaml`. The later steps (season identity, the comparison of the sources, the status rules) also work for each league in this file.
- **How the project did it:** The leagues come from the RSSSF survey of 2026-11-25 (`data/survey/rsssf_africa_report.md`, section 4). The Soccerway slugs come from the country pages of Soccerway. A live run of `discover_seasons()` checked each league.

## Which leagues

The countries with 1,000 matches or more in the survey: 44 new countries, and Nigeria, Ghana and Egypt (already in the file). Nine countries have less data and are not in the file: Madagascar, São Tomé and Príncipe, Eritrea, Central African Republic, Chad, DR Congo, Equatorial Guinea, Comoros and South Sudan. They can come later.

## The fields

| Field | Rule |
|---|---|
| `code` | the ISO 3166 code of the country, an underscore, and a short name of the league: `ke_pl`, `ma_botola`. Zanzibar has no ISO code: `znz_pl`. |
| `country`, `slug` | from the Soccerway country page, for example `https://ng.soccerway.com/kenya/` links `/kenya/premier-league/`. |
| `slug: ""` | Soccerway has no league page: Congo, Djibouti, Guinea-Bissau, Namibia, Zanzibar, Réunion. A Soccerway run of such a league stops in discovery with an error; RSSSF runs work. |
| `timezone` | the IANA timezone of the capital. The islands use `Indian/` and `Atlantic/` zones (Mauritius, Seychelles, Réunion, Cape Verde). |
| `submission_code` | the ISO code and `1`, as `gh1`. Zanzibar and Réunion have no code. |
| `fetch_halftime` | `false`: not examined yet. |
| `rsssf_section` | only when the page has lists that are not the national league. A list of headings when the league is in more than one list. |

## A list of headings

Some pages give the national league in more than one list: "before independence" and "since independence", or one list for each name of the league. If the page has no other lists, `rsssf_section` stays empty and the adapter uses all the lists. If the page also has other lists (a regional league, a cup), `rsssf_section` gives each heading of the national league. Examples:

- South Africa: nine lists of the national league; the lists of Transvaal, Natal Province and Eastern Province are regional.
- Somalia: three lists of the national league; the Inter-State Championship is not the national league.

`select_section()` accepts one heading (text) or a tuple of headings. The loader changes a YAML list to a tuple.

## Verification

`discover_seasons()` ran on the live RSSSF index of each new league. The number of seasons is the number of the survey, less the season that has no champion yet. Three leagues are different, because the index parser changed after the survey (decision 28): Congo has 14 more season lines; South Africa has two new headings (`Coca Cola Challenge`, `PSL`); Somalia has a new list (the Inter-State Championship), which `rsssf_section` now excludes.

## Trade-offs

- **The codes are new.** A league code is in the database and in the file names. A change of a code later is a migration of data. Thus the codes follow one rule.
- **`rsssf_league` is not set.** The rules of `choose_league()` (decision 24) choose the competition on each page. The survey found some wrong choices; a later fix gives `rsssf_league` to those leagues.
- **No Soccerway check.** The slugs come from the country pages, but no Soccerway run was done for the new leagues.
