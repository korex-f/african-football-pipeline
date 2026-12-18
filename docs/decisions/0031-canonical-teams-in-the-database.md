# 31. Canonical teams in the database: one id for each club, and only exact aliases

*Status: accepted (December 2026). Roadmap step 5, part 1. [All decisions](README.md)*

- **What:** Migration 003 adds the tables `teams` and `team_aliases`, and the team ids of each match (`home_team_id`, `away_team_id`). `db/teams.py` writes the files of `config/canonical_teams/` to these tables. The loader gives each match its team ids. The coverage counts teams by their id.
- **Why:** The database kept only the names of the sources. The coverage counted each name as a team: RSSSF writes one club in different forms, thus NPFL 1998 had 31 "teams" and an expected number of 930 matches. The comparison of two sources (step 5, part 3) also needs one id for one club. `TeamNormalizer` changed only the exported files, not the database.
- **How the project did it:** Exact aliases only, a key that the database makes, a review list for the names without a team, and a live run on the NPFL database.

## The debate

**Where the canonical team lives.** In the database (the decision), or only when the pipeline reads the matches. The project chose the database: the coverage, the comparison of the sources and the status rules then use the same ids.

**How a name gets its team.** Two options:

1. Exact aliases only (the decision). A name gets a team only if it is an alias in the file. A name without an alias goes to a review list with a suggestion.
2. Exact, then similar names, as `TeamNormalizer` does (85 % similarity or more is applied automatically).

The NPFL review showed why option 1 is necessary. The most similar alias of `Jigawa` is `Giwa`, of `Jasper United` is `Kwara United`, and of `Udoji United` is `Doma United`: three different clubs. With option 2, their matches go to the wrong club in the database, and no person sees it.

**One id for each club, or one for each league.** The project chose one id for all leagues: a club that goes down from the NPFL to the NNL keeps its id. Thus a slug must have the same canonical name in all files.

## The tables

| Table or column | What it holds |
|---|---|
| `teams` | `team_id` (the slug of the file, for example `enyimba`) and `canonical_name` |
| `team_aliases` | for each league: each name of a team (the canonical name and the aliases), and its key |
| `source_matches.home_team_key`, `away_team_key` | the key of the names of the match |
| `source_matches.home_team_id`, `away_team_id` | the team of each name, or NULL |

`team_aliases.league_code` has no reference to `leagues`: the files can go to the database before the first run of a league.

## The key: one rule, in the database

Two names are the same name if they are the same after these changes: lower case, no spaces at the start and at the end, one space between words. The database makes the key with a generated column, for the aliases and for the names of the matches:

```sql
lower(regexp_replace(btrim(alias), '\s+', ' ', 'g'))
```

If Python made the key of one side and SQL the key of the other side, the two rules could be different for some letters, and a match could fail without an error.

## When the ids change

- `sync_teams()` replaces all the aliases of a league with the aliases of its file, and gives all the matches of the league their ids again. An alias that a person removes also removes the team of its matches.
- `run_league()` and `main.py` sync the league file once before scraping its seasons (not once per season). A file that is not correct stops the league run before it starts.
- The loader gives the ids to the matches of the run, in the transaction of `load()`, before the coverage.

`sync_teams()` refuses two contradictions, and then writes nothing: a slug with two different canonical names across leagues (either inside one sync or against another league in the database), and one alias for two teams of one league in the same season (decision 34 made an alias able to have seasons; before, one alias for two teams of a league was always an error). When no other league outside the sync references that slug, `sync_teams()` updates `teams.canonical_name` so intentional renames work without manual SQL.

## The coverage

The coverage counts `coalesce(team_id, 'raw:' || name)`. A name with a team counts as its team; a name without a team counts as its name. Thus a league without a file of canonical teams (Ghana and Egypt today) is counted as before.

## The review list

```text
uv run --env-file .env python -m african_football.db.teams review npfl
```

It gives each name without a team, the number of its matches, its first and last season, and a suggestion: the team of the most similar alias. A person must add the alias to the file.

The first review of the NPFL database (49 RSSSF seasons): 122 names, 43 with a team (73 % of the names in the matches), 79 without a team. The file had the long names of Soccerway (`Enyimba International FC`); RSSSF uses short names (`Pillars`, `Berger`), and many clubs of the past are not in the file.

## Trade-offs

- A name without an alias has no team until a person adds it. The coverage of such a season counts too many teams.
- `TeamNormalizer` was updated later to use exact aliases only and the same key rule, so exports and the database now match teams by the same rule.
- `league_code` in `team_aliases` has no reference: a wrong code in a file name gives aliases that no match uses.
