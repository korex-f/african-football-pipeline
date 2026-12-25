# 63. Emit undated matchdays before the first date line in Football.TXT

*Status: accepted (December 2026). Extends [decision 47](0047-openfootball-format.md) and [decision 48](0048-openfootball-parser-check.md). [All decisions](README.md)*

- **What:** Updated `render_season()` in `src/african_football/exports/football_txt.py` so undated matches inside named rounds (`round_name is not None`) that appear before the first date line are written as real match lines instead of `# No date` header comments. Undated matches that appear after any date line, or without a round name, remain `# No date` comments.
- **Why:** In [decision 47](0047-openfootball-format.md), all undated matches moved to `# No date` header comments because Football.TXT date lines carry down to subsequent matches. As a result, complete seasons whose RSSSF pages list rounds without dates (for example Morocco 1995/96 with 240 matches and Mozambique 1980 with 56 matches) exported with `# Matches 0` and zero body lines, and seasons with undated early rounds (for example Tunisia 1996/97 Matchdays 1 to 13) lost half their body matches. Inspecting and testing OpenFootball's Ruby parser (`fbtok 0.9.1`, `MatchTree#on_round_outline`) confirmed that `@last_date` is `nil` until the first date line appears, so leading undated matchdays parse cleanly with `date = nil` and the exact round name.
- **How the project did it:** see below.

## The debate

**Hold back undated seasons in `incomplete_seasons`, or emit leading undated matchdays.** Holding back 100%-undated seasons discards real matchday results even though OpenFootball's `fbtok 0.9.1` parses undated matchdays cleanly when no date line precedes them. Emitting undated named rounds before the first date line preserves those results while keeping post-date undated matches in `# No date` so `fbtok` never attaches an earlier date to them.

## How the project did it

1. **Exporter (`src/african_football/exports/football_txt.py`).** Walked `_stages(matches)` and `_rounds(stage_matches)` in output order while tracking `date_seen`. Emitted undated matches without a date line (indented by `TIME_COLUMN` spaces) when `not date_seen` and `round_name is not None`, before any dated matches in that round. Kept later or unrounded undated matches in `# No date` header comments. Computed `# Matches`, `# Stages`, `home_width`, and `away_width` from all emitted matches, and omitted `# Date` when no emitted match has a date.
2. **CI parser check (`scripts/write_football_txt_samples.py`).** Added a 100%-undated matchday sample (`1980_mz1.txt`) and a leading-undated + dated + trailing-undated sample (`1996-97_tn1.txt`) verified by `scripts/check_football_txt.sh` (`fbquick`).
3. **Tests (`tests/unit/test_football_txt.py`, `tests/unit/test_football_txt_to_json.py`).** Added unit tests and Ruby `fbtok 0.9.1` JSON assertions confirming `date = None` on leading undated matchdays and exact ISO dates on dated rounds.

## Verification

1. `scripts/check_football_txt.sh` with `fbquick` (`fbtok 0.9.1`): 4 sample files checked, 0 failed.
2. `tests/unit/test_football_txt.py` and `tests/unit/test_football_txt_to_json.py` pass locally and in CI (`PR #122`).

## Trade-offs

- **Post-date undated rounds stay in `# No date`.** Because `fbtok 0.9.1` does not reset `@last_date` on a new `▪ Matchday` heading, an undated round that follows a dated round cannot be emitted in the body without receiving the previous round's date.
