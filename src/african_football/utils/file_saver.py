"""
file_saver.py — File persistence utilities for the African football pipeline.

Handles saving scraped match data to the structured data lake directory
layout. Supports JSON (raw layer) and TXT (export layer) formats.

Output paths follow the convention:
    data/raw/{country}/{league_code}/{season}.json
    data/exports/{country}/{league_code}/{season}.txt

Typical usage:
    from utils.file_saver import save_json, save_txt

    save_json(data, league_config, start_year, end_year)
    save_txt(data, league_config, start_year, end_year)
"""

import copy
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from african_football.models.league_model import LeagueConfig

# Playoff round display order for TXT formatting
PLAYOFF_ROUND_ORDER: dict[str, int] = {
    "quarter-finals": 1,
    "quarter-final": 1,
    "quarterfinals": 1,
    "quarterfinal": 1,
    "semi-finals": 2,
    "semi-final": 2,
    "semifinals": 2,
    "semifinal": 2,
    "final": 3,
    "finals": 3,
}


def build_season_str(start_year: int, end_year: int) -> str:
    """
    Build a standardised season string for use in file names.

    Args:
        start_year: The year the season starts (e.g. 2024).
        end_year:   The year the season ends (e.g. 2025).

    Returns:
        '2024-25' for a season that crosses into the next year, or '2019' for
        a calendar-year season. main.py and the Airflow tasks use this
        function too, thus all file names of a season agree.
    """
    if start_year == end_year:
        return str(start_year)
    return f"{start_year}-{str(end_year)[-2:]}"


# Keys excluded from the CDC checksum so identical match data produces the
# same digest across runs regardless of scrape timestamp.
_VOLATILE_CHECKSUM_KEYS = frozenset({"scraped_at", "checksum"})


def _compute_checksum(data: dict) -> str:
    """
    Compute a SHA256 checksum of the serialised match data.

    Excludes volatile metadata keys (scraped_at, checksum) so re-scraping
    identical data produces the same checksum for CDC.

    Args:
        data: The scraped match data dictionary to checksum.

    Returns:
        A hex-encoded SHA256 digest string.
    """
    payload = {k: v for k, v in data.items() if k not in _VOLATILE_CHECKSUM_KEYS}
    serialised = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialised.encode("utf-8")).hexdigest()


def _source_dir(league: LeagueConfig, base_dir: str | Path, source: str | None) -> Path:
    """
    Give the folder of the files of a league and a source.

    The Soccerway files stay in {base_dir}/{country}/{league_code}/, as
    before. The files of another source are in a subfolder with the source
    name ({base_dir}/{country}/{league_code}/rsssf/). Thus an RSSSF run does
    not replace the Soccerway file of the same season. With source None,
    the files are in {base_dir}/{country}/{league_code}/ (the submission
    files of decision 42: each season has one source).
    """
    folder = Path(base_dir) / league.country / league.code
    return folder if source in (None, "soccerway") else folder / source


def _build_json_path(
    league: LeagueConfig,
    start_year: int,
    end_year: int,
    base_dir: str | Path = "data/raw",
    source: str = "soccerway",
) -> Path:
    """
    Build the output path for a raw JSON file.

    Args:
        league:     The league configuration object.
        start_year: The year the season starts.
        end_year:   The year the season ends.
        base_dir:   Root directory for raw data. Defaults to 'data/raw'.
        source:     The source of the data. A source other than 'soccerway'
                    has its own subfolder.

    Returns:
        A Path object for the JSON output file.
    """
    season_str = build_season_str(start_year, end_year)
    return _source_dir(league, base_dir, source) / f"{season_str}.json"


def _build_txt_path(
    league: LeagueConfig,
    start_year: int,
    end_year: int,
    base_dir: str | Path = "data/exports",
    source: str | None = "soccerway",
) -> Path:
    """
    Build the output path for a TXT export file.

    Args:
        league:     The league configuration object.
        start_year: The year the season starts.
        end_year:   The year the season ends.
        base_dir:   Root directory for exports. Defaults to 'data/exports'.
        source:     The source of the data. A source other than 'soccerway'
                    has its own subfolder.

    Returns:
        A Path object for the TXT output file.
    """
    season_str = build_season_str(start_year, end_year)
    filename = (
        f"{season_str}_{league.submission_code}.txt"
        if league.submission_code
        else f"{season_str}.txt"
    )
    return _source_dir(league, base_dir, source) / filename


def save_json(
    data: dict,
    league: LeagueConfig,
    start_year: int,
    end_year: int,
    base_dir: str | Path = "data/raw",
    source: str = "soccerway",
) -> Path:
    """
    Save scraped match data as a raw JSON file with checksum metadata.

    Sorts matches within each stage by round number before saving.
    Attaches a SHA256 checksum to the output for downstream CDC use.
    The raw file is treated as immutable once written — it represents
    exactly what was scraped at that point in time.

    Args:
        data:       The scraped match data dictionary.
        league:     The league configuration object.
        start_year: The year the season starts.
        end_year:   The year the season ends.
        base_dir:   Root directory for raw data. Defaults to 'data/raw'.
        source:     The source of the data. A source other than 'soccerway'
                    has its own subfolder.

    Returns:
        The Path where the JSON file was written.
    """
    output_path = _build_json_path(league, start_year, end_year, base_dir, source)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    data_copy = copy.deepcopy(data)

    # Sort matches within each stage by round number, None values last
    for stage in data_copy.get("stages", []):
        stage["matches"] = sorted(
            stage["matches"],
            key=lambda m: (
                m.get("round_number") is None,
                m.get("round_number") if m.get("round_number") is not None else 999,
                m.get("date") or "",
            ),
        )

    # Attach checksum for CDC and auditability
    data_copy["checksum"] = _compute_checksum(data_copy)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(data_copy, file, indent=2, ensure_ascii=False)

    return output_path


def save_txt(
    data: dict,
    league: LeagueConfig,
    start_year: int,
    end_year: int,
    base_dir: str | Path = "data/exports",
    source: str | None = "soccerway",
) -> Path:
    """
    Save scraped match data as a human-readable TXT export.

    Formats matches grouped by stage, round, and date. Handles
    penalty shootouts, halftime scores, and playoff round ordering.
    Stages are written in reverse order to present chronologically
    (Soccerway displays latest stage first).

    A match line has the kick-off time only if the source gives it. The
    file does not show a time that the source does not give.

    data can have the key 'left_out': the matches that are not in the file
    (for example a cancelled match). Each one gets a comment line
    '# Left out' in the header, with its date and its reason.

    Args:
        data:       The scraped match data dictionary.
        league:     The league configuration object.
        start_year: The year the season starts.
        end_year:   The year the season ends.
        base_dir:   Root directory for exports. Defaults to 'data/exports'.
        source:     The source of the data. A source other than 'soccerway'
                    has its own subfolder.

    Returns:
        The Path where the TXT file was written.
    """
    output_path = _build_txt_path(league, start_year, end_year, base_dir, source)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    all_matches = [m for s in data["stages"] for m in s["matches"]]
    teams = {m["home_team"] for m in all_matches} | {
        m["away_team"] for m in all_matches
    }

    with open(output_path, "w", encoding="utf-8") as file:
        file.write(f"= {data['season']}\n")
        file.write(f"# Teams      {len(teams)}\n")
        file.write(f"# Matches    {len(all_matches)}\n")

        if len(data["stages"]) > 1:
            stage_info = "  ".join(
                f"{s['stage_name']} ({s['total_matches']})"
                for s in reversed(data["stages"])
            )
            file.write(f"# Stages     {stage_info}\n")

        for m in data.get("left_out", []):
            date = m["date"].split()[0] if m["date"] else "no date"
            file.write(
                f"# Left out   {m['home_team']} v {m['away_team']}  "
                f"{date} ({m['left_out_reason']})\n"
            )

        file.write("\n")

        for stage in reversed(data["stages"]):
            if len(data["stages"]) > 1:
                sep = "=" * 70
                file.write(f"\n{sep}\n  {stage['stage_name'].upper()}\n{sep}\n\n")

            rounds = defaultdict(list)
            for m in stage["matches"]:
                round_key = m.get("round") or "Unknown Round"
                rounds[round_key].append(m)

            sorted_rounds = sorted(
                rounds.items(),
                key=lambda item: _round_sort_key(item[0], item[1]),
            )

            for round_name, round_matches in sorted_rounds:
                file.write(f"» {_format_round_header(round_name)}\n")

                dates = defaultdict(list)
                for m in sorted(round_matches, key=lambda x: x.get("date") or ""):
                    date = m["date"].split()[0] if m["date"] else "Unknown"
                    dates[date].append(m)

                for date in sorted(dates.keys(), key=_date_sort_key):
                    file.write(f"  {date}\n")
                    for m in dates[date]:
                        parts = m["date"].split() if m["date"] else []
                        # No time from the source: no time in the line.
                        time = f"{parts[1]:6} " if len(parts) > 1 else ""
                        score = _format_score(m)
                        file.write(
                            f"    {time}{m['home_team']:24} v "
                            f"{m['away_team']:24} {score}\n"
                        )
                file.write("\n")

    return output_path


def _date_sort_key(date_str: str) -> tuple[int, tuple[int, int, int], str]:
    """Sort 'DD.MM.YYYY' and 'YYYY-MM-DD' dates chronologically, 'Unknown' last."""
    parts = date_str.split(".")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
        return (0, (year, month, day), date_str)
    iso = date_str.split("-")
    if len(iso) == 3 and all(p.isdigit() for p in iso):
        year, month, day = int(iso[0]), int(iso[1]), int(iso[2])
        return (0, (year, month, day), date_str)
    if date_str == "Unknown":
        return (2, (9999, 99, 99), date_str)
    return (1, (9999, 99, 99), date_str)


def _round_sort_key(round_name: str, matches: list) -> tuple:
    """
    Generate a sort key for ordering rounds in TXT output.

    Playoff rounds (finals, semis, quarters) sort before regular rounds.
    Regular rounds sort by round number. Unknown rounds sort last.

    Args:
        round_name: The display name of the round (e.g. 'Round 1', 'Final').
        matches:    The list of matches in that round (used to read round_number).

    Returns:
        A tuple used for sorting: (priority, order, name).
    """
    round_lower = round_name.lower()
    playoff_order = PLAYOFF_ROUND_ORDER.get(round_lower)
    round_num = matches[0].get("round_number") if matches else None

    if playoff_order is not None:
        return (0, playoff_order, round_name)
    elif round_num is not None:
        return (1, round_num, round_name)
    else:
        return (2, 999, round_name)


def _format_round_header(round_name: str) -> str:
    """
    Format a round name for display in TXT output.

    Converts 'Round N' to 'Matchday N' for regular rounds.
    Playoff and other round names are returned as-is.

    Args:
        round_name: The raw round name from scraped data.

    Returns:
        A formatted string for display in the TXT export.
    """
    if round_name.lower().startswith("round"):
        number = round_name.split()[-1]
        return f"Matchday {number}"
    return round_name


def _format_score(match: dict) -> str:
    """
    Format the score string for a match in TXT export.

    Handles four cases in priority order:
    1. Awarded matches: score with '(awarded)' suffix
    2. Penalty shootouts: pen result with full-time and halftime
    3. Regular matches: score with optional halftime in brackets
    4. Missing scores: returns 'vs' placeholder

    Format examples:
        Awarded:     '3-0 (awarded)'
        Penalty:     '4-3 pen (2-2 aet; 1-1)'
        With HT:     '2-1 (1-0)'
        Without HT:  '2-1'
        No scores:   'vs'

    Args:
        match: A match dictionary expected to contain:
            - home_score:       Home team score as string, or None.
            - away_score:       Away team score as string, or None.
            - awarded:          Boolean, True if match was a walkover.
            - penalty_shootout: Boolean, True if decided by penalties.
            - full_time_score:  Full-time score before penalties, or None.
            - half_time_score:  Halftime score string, or None.

    Returns:
        A formatted score string for TXT export display.
    """

    # The legacy halftime score has spaces ('1 - 0'). Football.TXT has none.
    halftime = match.get("half_time_score")
    if halftime is not None:
        halftime = halftime.replace(" ", "")

    # Awarded Match
    if match.get("awarded"):
        if match.get("home_score") is not None and match.get("away_score") is not None:
            return f"{match['home_score']}-{match['away_score']} (awarded)"
        return "awarded"

    # Penalty shootout
    if match.get("penalty_shootout") and match.get("full_time_score"):
        base = f"{match['home_score']}-{match['away_score']} pen"
        fulltime = match["full_time_score"]
        detail = f"{fulltime} aet; {halftime}" if halftime is not None else fulltime
        return f"{base} ({detail})"

    if match.get("home_score") is not None and match.get("away_score") is not None:
        score = f"{match['home_score']}-{match['away_score']}"
        if halftime is not None:
            score += f" ({halftime})"
        return score

    return "vs"
