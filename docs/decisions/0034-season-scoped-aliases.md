# 34. Season-scoped aliases: one name for two clubs in different years

*Status: accepted (December 2026). Roadmap step 5, part 2. [All decisions](README.md)*

- **What:** An alias in `config/canonical_teams/*.yaml` can have a first season (`from`) and a last season (`to`). Migration 004 adds the columns `from_start_year` and `to_start_year` to `team_aliases`. One name can have several rows in a league if their seasons do not overlap. `resolve_team_ids()` gives a match the team of the alias whose seasons contain the season of the match.
- **Why:** Until now an alias was for the whole league ([decision 33](0033-canonical-teams-of-all-african-leagues.md), trade-offs). A name that two clubs used in different years gave the matches of one club to the other. Two cases were known: "Cape Town Spurs" (34 matches of Ajax Cape Town after 2020 went to the old Cape Town Spurs of the 1990s) and "Bouaké" in 1987/88 (3 matches of ASC Bouaké went to Bouaké FC). A wrong team id also puts wrong teams in the coverage and in the later comparison of the sources.
- **How the project did it:** A new YAML form for an alias, a new migration with an exclusion constraint, a check in Python with the same rule, and the two known cases in the files.

## The debate

**Seasons in the file, or one slug for each period.** The project could make a new club (a new slug) for each period of a name. This is wrong when the club is the same: Ajax Cape Town is one club with two names. The project chose seasons on the alias. The club stays one team, and only the name has a period.

**Labels or numbers in the database.** The file uses season labels (`2020/2021`), as in the `seasons` table. The database stores the start years (`int`), because `seasons.start_year` is a number and the join is then `a.from_start_year <= s.start_year`. With labels, SQL would have to read text such as `1999/2000` or `1987`, and a comparison of text is not a comparison of years. Python converts a label to its start year once, when it reads the file (`season_start_year()`). The limit of the method: two seasons of one league with the same start year (`2020` and `2020/2021`) are one year for an alias.

**An exclusion constraint, or a check in `sync_teams()`.** A unique key cannot say "the seasons of the two rows do not overlap". The project chose both:

- The database has `EXCLUDE USING gist (league_code WITH =, alias_key WITH =, int4range(from_start_year, to_start_year, '[]') WITH &&)`. A writer that does not use `sync_teams()` cannot break the rule. It needs the extension `btree_gist` (in the contrib set of PostgreSQL, "trusted" since version 13: the owner of the database can add it).
- `check_aliases()` has the same rule in Python, before the first write. It names the two teams and the name. The error of the database does not. It also stops `read_team_files()` for a file that is not correct, before a run starts.

An exclusion constraint cannot be the target of `ON CONFLICT`. Thus `sync_teams()` no longer uses the conflict to find a contradiction (decision 31). The Python check does this, and the same name and seasons twice in one team (the canonical name is often also an alias) is one row.

**A season outside all ranges.** The match has no team id. The same rule applies to a name that has no alias: only an exact alias in the right season is a match ([decision 31](0031-canonical-teams-in-the-database.md)). The review list shows these names.

## The YAML form

```yaml
- canonical: Cape Town Spurs
  slug: cape-town-spurs
  canonical_to: 1998/1999          # the canonical name, for these seasons only
  aliases:
    - Spurs                        # a plain text: all seasons

- canonical: Ajax Cape Town
  slug: ajax-cape-town
  aliases:
    - {name: Cape Town Spurs, from: 2020/2021}
    - {name: Old name, to: 1988}                # a year of a calendar-year league
    - {name: Other, from: 1999, to: 2005}
```

- `from` and `to` are season labels, as in the `seasons` table (`2020/2021`, or `2020` for a calendar-year league). Both seasons are included. A year without quotes (`to: 1988`) is also correct. Each of the two is optional.
- The canonical name is also a name of the team. When another club used it in other seasons, the team has `canonical_from` and `canonical_to` with the same meaning. This was needed for Cape Town Spurs: the canonical name of the old club was the name that Ajax Cape Town used later.
- A key that is not `name`, `from` or `to`, a label that is not a season, or a first season after the last season stops the reader with `TeamsError`.
- The same name can be in two teams if their seasons do not overlap. A name for all seasons and the same name with seasons overlap, thus this is an error. The same name twice in one team is correct only with the same seasons.

## The two cases

| Name | League | Seasons | Team |
|---|---|---|---|
| Cape Town Spurs | `za_psl` | 1989 to 1998/1999 (matches in 1989 to 1996/1997) | `cape-town-spurs` (`canonical_to: 1998/1999`) |
| Cape Town Spurs | `za_psl` | from 2020/2021 (matches in 2022/2023 and 2023/2024: 34) | `ajax-cape-town` |
| Bouaké | `ci_l1` | to 1988 (matches in 1987 and 1988: 3) | `asc-bouake` |
| Bouaké | `ci_l1` | from 1989 (matches from 2018) | `bouake-fc` |

The comments in the two files that described the limit were removed.

## How the data changes

`sync_teams()` replaces the aliases of a league and gives all its matches their ids again, as before (decision 31). The coverage refresh needs no change: it counts the teams by `coalesce(team_id, 'raw:' || name)` for the matches of each run, and `sync_teams()` calls it after `resolve_team_ids()`. A season where Ajax Cape Town played under its new name now counts one team less (the old Spurs no longer have its matches), which is correct.

## Later change: the export reads the files with the same reader

The weekly run of 14 December 2026 failed for 6 leagues (ci_l1, mw_sl, mz_mocambola, za_psl, zm_sl, zw_psl) after their seasons were loaded. Their files have an empty `aliases` or an alias for some seasons only. The database sync accepted these files, but `TeamNormalizer` (the export of the JSON files and the submission files) had its own reader, and it stopped. Now `TeamNormalizer` reads the file with `parse_team_file()` of `db/teams.py`, and it gets the start year of the season: a name for other seasons is not used. All 47 files load.

## Trade-offs

- **The file is more complex.** An alias is text or a mapping, and the canonical name has two more keys. A person who edits a file must know that a name without seasons is for all seasons. `check_aliases()` finds a name in two teams with overlapping seasons. It cannot find a name that a person forgot to limit, when only one team has the name.
- **A season limit is a year.** The seasons of one league with the same start year cannot be separated by an alias.
- **The database needs `btree_gist`.** If the database of a new environment does not let the owner add an extension, migration 004 fails. The check in Python alone would also work, but the database would not stop another writer.
- **The seasons come from the sources.** The first and last season of a name are from the survey pages and the sources of decision 33 (Wikipedia franchise list). If a page is wrong, the range is wrong.
