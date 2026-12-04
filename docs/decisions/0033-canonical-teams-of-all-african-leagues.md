# 33. Canonical teams of all African leagues: worker agents, review checks and club identity rules

*Status: accepted (December 2026). Roadmap step 5, part 2. [All decisions](README.md)*

- **What:** Each of the 44 leagues of decision 32 has a file of canonical teams. With Nigeria, Ghana and Egypt, `config/canonical_teams/` has 47 files, with 3,217 teams and 5,878 aliases.
- **Why:** Without a file, each spelling of a club in the RSSSF matches is a separate team. The later steps (season identity, the comparison of the sources, the status rules) need one id for each club (decision 31).
- **How the project did it:** Worker agents wrote the files by region, from the RSSSF survey pages on disk. A shared research script gave each worker the same data and checks. The reviewer ran the checks again on each file. The owner researched each open question about club identity. One pull request was made for each region (PRs #38 to #46).

## The regions

| Region | Leagues | PR |
|---|---|---|
| Indian Ocean islands | Mauritius, Seychelles, Réunion | #38, #41 |
| Southern Africa B | Angola, Botswana, Namibia, Lesotho, Eswatini | #39 |
| Southern Africa A | South Africa, Zimbabwe, Zambia, Malawi, Mozambique | #40 |
| Central Africa | Cameroon, Gabon, Congo, Burundi, Rwanda | #42 |
| West Africa B | Benin, Togo, Gambia, Guinea-Bissau, Liberia, Sierra Leone, Cape Verde | #43 |
| East Africa | Kenya, Uganda, Tanzania, Zanzibar, Ethiopia, Djibouti, Somalia | #44 |
| West Africa A | Senegal, Mali, Guinea, Ivory Coast, Burkina Faso, Niger | #45 |
| North Africa | Algeria, Morocco, Tunisia, Libya, Sudan, Mauritania | #46 |

## The research script

The script reads the survey pages with the RSSSF parser of the project. It does not fetch pages and does not use the database. Its commands:

| Command | What it gives |
|---|---|
| `names` | each match name of a league, with its number of matches, its seasons and the table rows of the same seasons |
| `met` | the seasons where two names played each other |
| `suggest` | for each season, the pairs of a match name and a table row that look like one club |
| `check` | names without a team, matches with one team on both sides, slug and alias clashes, and seasons where the teams of the matches are not the table rows |
| `audit` | possible missed merges: one table row whose match names are in two or more teams, and the names never played each other |
| `near` | possible duplicates: two teams whose names look like one club (one name without accents and FC/SC words, or a short form such as "Mumias S." of "Mumias Sugar"), and the names never played each other |

`near` was added during the work. `audit` did not find short forms that no table puts in one row. For example, a first draft of Kenya had `Gor`, `Gor Mahia (Nairobi)` and `GOR Mahia Nairobi` as three teams, and `audit` gave 0.

## The rules of club identity

1. **Two names that played each other are two clubs.** The data wins over a source. Example: Wikipedia says that Dynamos became AmaZulu, but the two played each other in three seasons, so they are two teams.
2. **Spellings and short forms of one club are one team.** They are not questions for the owner.
3. **A purchase, a change of name or a move is one club.** A club that bought the league place of another club is the same club as the seller (Bloemfontein Celtic and Royal AM).
4. **A re-founded club is one club:** the same town and short name, and no season in common.
5. **A merger makes a new club.** The old clubs keep their teams (Saint Louis Suns United; Ajax Cape Town).
6. **No source, no merge.** Different names without a source stay two teams, and the case goes to the owner.
7. **A name used by two clubs** goes to the club with the most matches under that name. The report of each region lists these names.

The slug is the club name in lower case with hyphens. A slug has the city only for a generic name or when another club uses the slug, and the country only when the city does not separate the clubs. One club has one slug in all files: Al-Hilal and Al-Merreikh of Omdurman played in the Sudan, Rwanda and Mauritania leagues, and the three files have the same slugs and names.

## The workers

The first plan had Codex and Sonnet agents, about half each. No Codex region passed the review: the drafts made one team for each spelling, used slugs that the database refuses, or stopped before the end. Each Sonnet region passed after one or two rounds. Thus Sonnet agents fixed the Codex drafts (not from the start), with `near` in the "done" rules of the brief.

## Verification

For each league before its pull request:

1. `check`: no names without a team, except text that is not a club (listed in the PR); no match with one team on both sides; no slug or alias clash.
2. `audit`: 0, or each case explained.
3. `near`: each pair merged, or explained (different towns, the owner kept them apart, or a name of two clubs).
4. A slug scan of all files: one slug is one club.
5. All 585 tests pass, with the database tests.

## Trade-offs

- **An alias is for the whole league, not for one season.** A name of two clubs gives the matches of one club to the other club. Known cases: "Cape Town Spurs" (34 matches of Ajax Cape Town after 2020 go to the old Spurs); "Bouaké" in 1987/88 (3 matches of ASC Bouaké go to Bouaké FC). [Decision 34](0034-season-scoped-aliases.md) fixes this with aliases that have seasons.
- **The parser gives some names that are not clubs** (Namibia: "In round", "or 2-1"; Tunisia 1994/95: cup text). These names have no team. A later fix of the parser removes them.
- **The owner decisions come from web research**, recorded in each PR as "owner's research". Some clubs could not be identified; each has its own team.
