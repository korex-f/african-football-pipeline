"""
openfootball_prepare.py: put the NEW seasons of a league into a copy of
openfootball/world, for a pull request (decision 50).

The workflow 'Prepare OpenFootball PR' runs this module on a clone of the
fork of openfootball/world. The module:

    1. Reads COMPARISON.json of the branch submission-files (decision 49)
       and takes the seasons of the league with the status NEW. Only NEW
       seasons go to OpenFootball: a SAME or DIFFERENT season is there
       already, and a person must examine a difference.
    2. Copies their files to africa/<country>/ of the clone.
    3. Writes the title and the description of the pull request, in the
       form of the earlier pull requests of the project:
       'Add Ghana Premier League seasons 1999-2016'.
    4. Prints the name of the branch, for example
       add-ghana-premier-league-1999-2016.

The module does not commit, push or open the pull request. The workflow
pushes the branch, and a person opens the pull request.

Usage:
    uv run python -m african_football.pipeline.openfootball_prepare \\
        --league gh_pl --submission submission --world world --out pr
"""

import argparse
import json
import re
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from african_football.config.config_loader import load_leagues, select_leagues
from african_football.db.teams import LEAGUES_FILE
from african_football.models.league_model import LeagueConfig

# The header lines of a submission file (decision 47) that the description uses.
_HEADER = re.compile(r"^# (Date|Teams|Matches|Source) +(.+)$")


@dataclass(frozen=True)
class NewSeason:
    """One NEW season file of the league.

    Attributes:
        name:    The file name, for example '2016_gh1.txt'.
        path:    The file in the submission folder.
        header:  The '# Date', '# Teams', '# Matches' lines (key: value).
        sources: The '# Source' URLs.
    """

    name: str
    path: Path
    header: dict[str, str]
    sources: tuple[str, ...]


def season_label(name: str) -> str:
    """Give the season text of a file name: '2016_gh1.txt' gives '2016',
    '2008-09_ng1.txt' gives '2008/09'."""
    return name.rsplit("_", 1)[0].replace("-", "/")


def read_header(path: Path) -> tuple[dict[str, str], tuple[str, ...]]:
    """Read the header lines of a submission file."""
    header: dict[str, str] = {}
    sources: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("▪"):
            break
        found = _HEADER.match(line)
        if found is None:
            continue
        key, value = found.groups()
        if key == "Source":
            sources.append(value.strip())
        else:
            header[key] = value.strip()
    return header, tuple(sources)


def new_seasons(
    league: LeagueConfig,
    comparison: Sequence[dict[str, Any]],
    submission: Path,
    only: Sequence[str] = (),
) -> list[NewSeason]:
    """Give the NEW seasons of the league, oldest first.

    Args:
        league:     The league.
        comparison: The content of COMPARISON.json.
        submission: The folder of the submission files (the branch).
        only:       If not empty, only these file names. A name that is not
                    a NEW season of the league is an error.

    Raises:
        ValueError: A name of 'only' is not a NEW season of the league.
    """
    code = league.submission_code
    folder = submission / league.country / league.code
    found = {
        entry["name"]
        for entry in comparison
        if entry["status"] == "NEW"
        and entry["country"] == league.country
        and entry["name"].rsplit(".", 1)[0].endswith(f"_{code}")
    }
    if only:
        wrong = sorted(set(only) - found)
        if wrong:
            raise ValueError(
                f"Not a NEW season of {league.code}: {', '.join(wrong)}. "
                "Refer to COMPARISON.md on the branch submission-files."
            )
        found = set(only)

    seasons = []
    for name in sorted(found):
        path = folder / name
        header, sources = read_header(path)
        seasons.append(NewSeason(name, path, header, sources))
    return seasons


def year_span(seasons: Sequence[NewSeason]) -> str:
    """The first and last year of the seasons, as in the earlier pull
    requests: 2021/22 and 2022/23 give '2021-2023'; 2016 gives '2016'."""
    first = seasons[0].name[:4]
    label = season_label(seasons[-1].name)
    # '1999/00' ends in 2000: the year after the first year of the season.
    last = str(int(label[:4]) + 1) if "/" in label else label[:4]
    return first if first == last else f"{first}-{last}"


def branch_name(league: LeagueConfig, seasons: Sequence[NewSeason]) -> str:
    """'add-ghana-premier-league-1999-2016': the league name and the years."""
    slug = re.sub(r"[^a-z0-9]+", "-", league.name.lower()).strip("-")
    return f"add-{slug}-{year_span(seasons)}"


def pr_title(league: LeagueConfig, seasons: Sequence[NewSeason]) -> str:
    """'Add Ghana Premier League seasons 1999-2016' or '... season 2016'."""
    word = "seasons" if len(seasons) > 1 else "season"
    return f"Add {league.name} {word} {year_span(seasons)}"


def pr_body(league: LeagueConfig, seasons: Sequence[NewSeason]) -> str:
    """The description of the pull request: one line for each season (the
    dates, teams, matches and source), and how the files were made."""
    lines = [
        f"Adds {len(seasons)} {league.name} season(s) that openfootball/world "
        "does not have yet.",
        "",
        "| Season | File | Teams | Matches | Dates | Source |",
        "|---|---|---|---|---|---|",
    ]
    for season in seasons:
        h = season.header
        sources = " ".join(f"<{url}>" for url in season.sources) or "-"
        lines.append(
            f"| {season_label(season.name)} | `africa/{league.country}/{season.name}` "
            f"| {h.get('Teams', '-')} | {h.get('Matches', '-')} "
            f"| {h.get('Date', '-')} | {sources} |"
        )
    lines.extend(
        [
            "",
            "Each file has only complete seasons: all played and awarded matches. "
            "A match that was not played is a `# Left out` comment line, and a "
            "match without a known date is a `# No date` comment line. All files "
            "pass `fbquick` (fbtok 0.9.1) with the match count of `# Matches`.",
        ]
    )
    return "\n".join(lines) + "\n"


def prepare(
    league: LeagueConfig,
    comparison: Sequence[dict[str, Any]],
    submission: Path,
    world: Path,
    out: Path,
    only: Sequence[str] = (),
) -> str | None:
    """Copy the NEW seasons to the clone and write the pull request text.

    Writes out/title.txt, out/body.md and out/branch.txt.

    Returns:
        The branch name, or None if the league has no NEW season.
    """
    seasons = new_seasons(league, comparison, submission, only)
    if not seasons:
        return None
    target = world / "africa" / league.country
    target.mkdir(parents=True, exist_ok=True)
    for season in seasons:
        shutil.copyfile(season.path, target / season.name)

    branch = branch_name(league, seasons)
    out.mkdir(parents=True, exist_ok=True)
    (out / "title.txt").write_text(pr_title(league, seasons) + "\n", encoding="utf-8")
    (out / "body.md").write_text(pr_body(league, seasons), encoding="utf-8")
    (out / "branch.txt").write_text(branch + "\n", encoding="utf-8")
    return branch


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Put the NEW seasons of a league into a clone of openfootball/world."
    )
    parser.add_argument("--league", required=True, help="the league code, e.g. gh_pl")
    parser.add_argument(
        "--seasons",
        default="",
        help="only these file names (space separated); empty: all NEW seasons",
    )
    parser.add_argument(
        "--submission", type=Path, required=True, help="the branch submission-files"
    )
    parser.add_argument(
        "--world", type=Path, required=True, help="the clone of openfootball/world"
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="the folder for title, body, branch"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """The command line. Returns 1 if the league has no NEW season."""
    args = parse_args(argv)
    try:
        (league,) = select_leagues(load_leagues(LEAGUES_FILE), [args.league])
        comparison = json.loads(
            (args.submission / "COMPARISON.json").read_text(encoding="utf-8")
        )
        branch = prepare(
            league,
            comparison,
            args.submission,
            args.world,
            args.out,
            args.seasons.split(),
        )
    except (ValueError, FileNotFoundError) as e:
        sys.exit(str(e))
    if branch is None:
        print(f"{league.code}: no NEW season. Refer to COMPARISON.md.")
        return 1
    print(f"{league.code}: branch {branch}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
