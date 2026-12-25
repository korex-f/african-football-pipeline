"""
config_loader.py — League configuration loader for the African football pipeline.

Reads league definitions from a YAML configuration file and constructs
validated LeagueConfig objects for use across the pipeline.

Typical usage:
    from src.config_loader import load_leagues

    leagues = load_leagues("config/leagues.yaml")
"""

import re
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from african_football.models.league_model import LeagueConfig, SwappedMatch

# A season label of the pipeline: '2021' or '2020/2021' (decision 20).
SEASON_LABEL_RE = re.compile(r"(?P<start>\d{4})(?:/(?P<end>\d{4}))?")


def parse_season_label(label: str) -> tuple[int, int]:
    """Validate and split a season label into (start_year, end_year).

    Accepts 'YYYY' or 'YYYY/YYYY' where end_year == start_year + 1.

    Raises:
        ValueError: The label does not match the expected format.
    """
    match = SEASON_LABEL_RE.fullmatch(label.strip())
    if match is None:
        raise ValueError(f"{label!r} is not a season label (for example 2020/2021)")
    start = int(match["start"])
    if match["end"] is None:
        return start, start
    end = int(match["end"])
    if end != start + 1:
        raise ValueError(
            f"{label!r} is not a valid season label (end must follow start)"
        )
    return start, end


def load_leagues(config_path: str | Path) -> list[LeagueConfig]:
    """
    Load and validate league configurations from a YAML file.

    Reads league definitions from the specified YAML file and constructs
    a list of LeagueConfig objects. Raises descriptive errors if the file
    is missing, malformed, or contains incomplete league entries.

    Args:
        config_path: Path to the YAML configuration file.

    Returns:
        A list of LeagueConfig objects, one per league defined in the file.

    Raises:
        FileNotFoundError: If the config file does not exist at the given path.
        ValueError: If the YAML structure is invalid or a league entry is
                    missing required fields.
    """
    config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(
            f"League config file not found: {config_path}. "
            "Ensure leagues.yaml exists in the config/ directory."
        )

    with open(config_path, encoding="utf-8") as file:
        raw = yaml.safe_load(file)

    if not isinstance(raw, dict) or "leagues" not in raw:
        raise ValueError(
            "Invalid leagues.yaml structure. "
            "Expected a top-level 'leagues' key containing a list of league definitions."
        )

    leagues = []
    for entry in raw["leagues"]:
        league = _parse_league_entry(entry)
        leagues.append(league)

    return leagues


def _parse_league_entry(entry: dict) -> LeagueConfig:
    """
    Parse and validate a single league entry from the YAML config.

    Validates that all required fields are present before constructing
    a LeagueConfig object. Optional capability flags default to False
    if not specified in the config.

    Args:
        entry: A dictionary representing a single league's configuration,
               as parsed from the YAML file.

    Returns:
        A validated LeagueConfig object.

    Raises:
        ValueError: If any required field is missing from the entry, or if
                    the timezone is not a known IANA timezone.
    """
    required_fields = ["code", "name", "country", "slug", "fetch_halftime", "timezone"]
    missing = [field for field in required_fields if field not in entry]

    if missing:
        raise ValueError(
            f"League entry is missing required fields: {missing}Entry received: {entry}"
        )

    # Soccerway shows times in the timezone of the browser. An incorrect
    # timezone gives incorrect times. Thus, stop if the timezone is not known.
    try:
        ZoneInfo(entry["timezone"])
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(
            f"League '{entry['code']}' has an unknown timezone: {entry['timezone']!r}"
        ) from e

    rsssf_league = entry.get("rsssf_league", "")
    if rsssf_league:
        try:
            re.compile(rsssf_league)
        except re.error as e:
            raise ValueError(
                f"League '{entry['code']}' has an invalid rsssf_league regex "
                f"{rsssf_league!r}: {e}"
            ) from e

    gsa_url = entry.get("gsa_url")
    if gsa_url is not None and (not isinstance(gsa_url, str) or not gsa_url.strip()):
        raise ValueError(
            f"League '{entry['code']}' has an invalid gsa_url: {gsa_url!r}"
        )

    return LeagueConfig(
        code=entry["code"],
        name=entry["name"],
        country=entry["country"],
        slug=entry["slug"],
        fetch_halftime=entry["fetch_halftime"],
        timezone=entry["timezone"],
        submission_code=entry.get("submission_code", ""),
        rsssf_index=entry.get("rsssf_index", ""),
        rsssf_section=_section(entry.get("rsssf_section", "")),
        rsssf_league=rsssf_league,
        rsssf_labels=_rsssf_labels(entry.get("rsssf_labels")),
        season_links=_season_links(entry.get("season_links", [])),
        expected_matches=_expected_matches(entry.get("expected_matches")),
        incomplete_seasons=_incomplete_seasons(entry.get("incomplete_seasons")),
        swapped_matches=_swapped_matches(entry.get("swapped_matches")),
        gsa_url=gsa_url.strip() if isinstance(gsa_url, str) else None,
    )


def _section(value: str | list[str]) -> str | tuple[str, ...]:
    """Give the rsssf_section of a YAML entry: one heading as text, or a list
    of headings as a tuple (a dataclass field must not be a list)."""
    return tuple(value) if isinstance(value, list) else value


def _rsssf_labels(value: dict | None) -> dict[str, str]:
    """Give the rsssf_labels of a YAML entry: the label of the RSSSF list,
    and the label of the season (decision 53).

    str() makes a label text, as in _expected_matches(). Each label must be
    a season label: '2021' or '2020/2021'.

    Raises:
        ValueError: The value is not a mapping, a label is not a season
            label, two RSSSF labels give the same season, or a pair has the
            same label two times.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(
            f"rsssf_labels must be a mapping of a label to a label: {value!r}."
        )
    labels: dict[str, str] = {}
    for key, target in value.items():
        rsssf, season = str(key), str(target)
        for label in (rsssf, season):
            try:
                parse_season_label(label)
            except ValueError as e:
                raise ValueError(
                    f"rsssf_labels: {label!r} is not a season label."
                ) from e
        if rsssf == season:
            raise ValueError(f"rsssf_labels: {rsssf!r} gives the same label.")
        if season in labels.values():
            raise ValueError(f"rsssf_labels: two labels give {season!r}.")
        labels[rsssf] = season
    return labels


def _season_links(value: list[list[str]]) -> tuple[tuple[str, str], ...]:
    """Give the season_links of a YAML entry as a tuple of label pairs.

    Each pair must have 2 different labels. str() makes a label text: YAML
    reads an unquoted 2023 as a number, but seasons.label is text. The
    comparison of the labels is after str(), thus [2023, "2023"] is the same
    label.

    Raises:
        ValueError: A pair does not have 2 labels, or its 2 labels are the
            same.
    """
    links: list[tuple[str, str]] = []
    for pair in value:
        if len(pair) != 2:
            raise ValueError(f"A season_links pair must have 2 labels: {pair}.")
        label_a, label_b = str(pair[0]), str(pair[1])
        if label_a == label_b:
            raise ValueError(
                f"A season_links pair must not have the same label: {pair}."
            )
        links.append((label_a, label_b))
    return tuple(links)


def _expected_matches(value: dict | None) -> dict[str, int]:
    """Give the expected_matches of a YAML entry: a number of matches for
    each season label.

    str() makes a label text: YAML reads an unquoted 2019 as a number, but
    seasons.label is text. An empty key ('expected_matches:' without
    values) is None in YAML, and gives no values.

    Raises:
        ValueError: The value is not a mapping, a label is two times in it
            (2019 and "2019"), or a number is not a whole number of 0 or
            more.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(
            f"expected_matches must be a mapping of a label to a number: {value!r}."
        )
    numbers: dict[str, int] = {}
    for label, number in value.items():
        text = str(label)
        if text in numbers:
            raise ValueError(f"expected_matches has the label {text!r} two times.")
        # bool is a subclass of int: True is 1. Thus refuse a bool first.
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise ValueError(
                f"expected_matches of {text!r} must be a whole number of 0 or "
                f"more: {number!r}."
            )
        numbers[text] = number
    return numbers


def select_leagues(
    leagues: list[LeagueConfig], codes: list[str] | None
) -> list[LeagueConfig]:
    """Give the leagues of the codes, in the order of leagues.yaml.

    Raises:
        ValueError: A code is not in leagues.yaml.
    """
    if codes is None:
        return leagues
    known = {league.code for league in leagues}
    unknown = [code for code in codes if code not in known]
    if unknown:
        raise ValueError(f"Unknown league code(s): {', '.join(unknown)}")
    return [league for league in leagues if league.code in codes]


def _incomplete_seasons(value: dict | None) -> dict[str, str]:
    """Give the incomplete_seasons of a YAML entry: a reason for each season
    label.

    str() makes a label text, as in _expected_matches(). An empty key gives
    no values.

    Raises:
        ValueError: The value is not a mapping, a label is two times in it,
            or a reason is not a text that is not empty.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(
            f"incomplete_seasons must be a mapping of a label to a reason: {value!r}."
        )
    reasons: dict[str, str] = {}
    for label, reason in value.items():
        text = str(label)
        if text in reasons:
            raise ValueError(f"incomplete_seasons has the label {text!r} two times.")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(
                f"incomplete_seasons of {text!r} must have a reason: {reason!r}."
            )
        reasons[text] = reason.strip()
    return reasons


def _swapped_matches(value: dict | None) -> dict[str, tuple[SwappedMatch, ...]]:
    """Give the swapped_matches of a YAML entry: the matches of each season
    label.

    Raises:
        ValueError: The value is not a mapping of a label to a list, or a
            match does not have a date, two teams and a reason.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(
            f"swapped_matches must be a mapping of a label to a list: {value!r}."
        )
    result: dict[str, tuple[SwappedMatch, ...]] = {}
    for label, entries in value.items():
        if not isinstance(entries, list):
            raise ValueError(f"swapped_matches of {label!r} must be a list.")
        matches = []
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {
                "date",
                "home",
                "away",
                "reason",
            }:
                raise ValueError(
                    f"swapped_matches of {label!r}: a match must have date, home, "
                    f"away and reason: {entry!r}."
                )
            texts = [entry["home"], entry["away"], entry["reason"]]
            # YAML reads 2021-05-09 as a date.
            if type(entry["date"]) is not date or not all(
                isinstance(text, str) and text.strip() for text in texts
            ):
                raise ValueError(
                    f"swapped_matches of {label!r}: the date must be a date, and "
                    f"the teams and the reason must be texts: {entry!r}."
                )
            matches.append(
                SwappedMatch(entry["date"], *(text.strip() for text in texts))
            )
        result[str(label)] = tuple(matches)
    return result
