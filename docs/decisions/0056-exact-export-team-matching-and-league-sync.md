# 56. Exact season-scoped team matching in exports, once-per-league sync, and safe canonical renames

*Status: accepted (December 2026). Extends [decision 31](0031-canonical-teams-in-the-database.md) and [decision 34](0034-season-scoped-aliases.md). [All decisions](README.md)*

- **What:**
  - **Exact aliases only in submission exports.** `TeamNormalizer` (`utils/team_normalizer.py`) and `canonical_matches()` (`pipeline/submission.py`) resolve raw team names by exact season-scoped alias matching only, using the same normalized key rule as PostgreSQL (`" ".join(name.split()).lower()`). Fuzzy matching (`difflib`) is used only to write review suggestions to `data/logs/unmatched_teams/`, never to rewrite team names automatically.
  - **Fail loudly on self-match collisions.** If both sides of a match resolve to the same canonical team name, `canonical_matches()` raises `ValueError` instead of emitting `Team A v Team A` in a submission file.
  - **Sync canonical teams once per league, and allow safe renames.** `sync_teams()` runs once per league in `run_league()` instead of before every season scrape. It allows updating `teams.canonical_name` when every league in the sync agrees and no league outside the sync references that team slug in `team_aliases`.
- **Why:** [Decision 31](0031-canonical-teams-in-the-database.md) banned fuzzy matching in PostgreSQL because a wrong fuzzy match merges two distinct clubs. However, `TeamNormalizer` still auto-applied fuzzy matches down to `0.70` similarity during submission export, ignored `from`/`to` season bounds on canonical names, did not collapse internal whitespace, and bypassed `SourceMatch` validation via `model_copy(update=...)`. Meanwhile, calling `sync_teams()` per season re-wrote every alias and refreshed every season of a league 20 or more times in one run, and fixing a typo in a team's `canonical` name failed with `TeamsError` and required manual SQL.
- **How the project did it:** see below.

## The debate

**Keep fuzzy auto-apply with a higher threshold, or ban it everywhere.** Even a high threshold (`0.90`) can merge two real clubs with similar names (for example, two clubs from the same city with different suffixes). Unmatched names are already written to the review log and checked by `db.teams review`. Banning fuzzy auto-apply makes the export layer match the database rule.

**Drop conflicting matches silently, or raise `ValueError`.** Silently dropping a match hides a broken alias file and makes a complete season short. Raising `ValueError` fails the export loudly so the alias mistake is fixed before submission.

**Allow all canonical renames, or check cross-league references.** A club slug can appear in two league YAML files (for example, a top division and a second division). Allowing a rename only when no league outside the current sync references that slug in `team_aliases` lets single-league typo fixes succeed while still stopping cross-league drift.

## How the project did it

1. **Exact season-scoped normalizer.** `TeamNormalizer` normalizes keys with `" ".join(name.split()).lower()`, respects `canonical_from`/`canonical_to` bounds, keeps unmatched names unchanged, and runs case-insensitive fuzzy lookup only for review log suggestions.
2. **Collision guard.** `canonical_matches()` checks `resolved_home == resolved_away` after normalization and raises `ValueError` naming the season, match ID, raw names, and resolved canonical name.
3. **Once-per-league sync and safe renames.** Moved `sync_teams()` out of the per-season scrape loop into `run_league()`. Updated `sync_teams()` in `db/teams.py` to query referencing leagues in `team_aliases` before allowing `teams.canonical_name` updates.

## Verification

1. Unit tests in `tests/unit/test_team_normalizer.py` and `tests/unit/test_submission.py` cover whitespace normalization, season-scoped canonical bounds, unchanged unmatched names with review suggestions, and `ValueError` on same-team collisions.
2. PostgreSQL integration tests in `tests/integration/test_teams.py` cover conflict-free canonical renames and rejection when an unsynced league shares the slug.
3. All CI checks pass (`ruff`, `basedpyright`, `sqlfluff`, unit and integration tests).

## Trade-offs

- **Unmatched names stay raw until curated.** A new team spelling in a season appears raw in the exported file until an explicit alias is added to `config/canonical_teams/`, rather than being guessed by similarity.
- **Cross-league renames require syncing all referencing leagues together.** Renaming a slug shared by two leagues requires running `db.teams sync` across both leagues (or all leagues) at once.
