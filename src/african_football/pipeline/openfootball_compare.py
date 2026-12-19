"""
openfootball_compare.py: compare the submission files with openfootball/world
(decision 49).

The weekly run reads both sides with the parser of OpenFootball
(scripts/football_txt_to_json.rb) and gives the two JSON files to this
module. The result is a Markdown report, COMPARISON.md on the branch
submission-files:

    - NEW:       openfootball/world has no file for the season. These are
                 the files for a submission.
    - SAME:      each match is on both sides, with the same date and score.
    - DIFFERENT: some matches are only on one side, or have a different
                 score or date. The report gives the numbers and examples.
    - ONLY OPENFOOTBALL: openfootball/world has the season (with a code of
                 our leagues), the pipeline has no file.

A season can have another file name on each side: the NPFL season of 2013
is 2013_ng1.txt in the pipeline and 2013-14_ng1.txt in openfootball/world.
If a file has no partner with the same name, the comparison looks for a
file of the other side with the same code and most of the same match dates
(season_likeness()). The report shows the OpenFootball name of such a file.

A file of the pipeline, for example ghana/gh_pl/2017_gh1.txt, agrees with
the file africa/ghana/2017_gh1.txt: the country folder and the file name.

The team names of the two sides are not always the same ('Cape Coast Ebusua
Dwarfs' and 'Ebusua Dwarfs'). Thus the comparison first finds the team of
the other side for each team (team_map()), then pairs the matches by home
team and away team.

Usage:
    uv run python -m african_football.pipeline.openfootball_compare \\
        ours.json theirs.json --out data/submission/COMPARISON.md
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Words that do not help to identify a team ('Medeama SC' = 'Medeama').
_NOISE_WORDS = {"fc", "sc", "afc", "club", "sporting", "football", "the", "cf"}

# The number of examples of each kind of difference in the report.
EXAMPLES = 5

Match = dict[str, Any]


@dataclass
class SeasonComparison:
    """The comparison of one season file.

    Attributes:
        country:     The country folder, for example 'ghana'.
        name:        The file name, for example '2017_gh1.txt'.
        status:      'NEW', 'SAME', 'DIFFERENT' or 'ONLY OPENFOOTBALL'.
        ours:        The number of matches with a score in our file.
        theirs:      The number of matches with a score in their file.
        same:        The matches with the same date and score.
        score_diff:  Examples of matches with a different score.
        date_diff:   Examples of matches with the same score and another date.
        only_ours:   Examples of matches only in our file.
        only_theirs: Examples of matches only in their file.
        counts:      The number of each kind of difference.
        renamed:     Our team name and their team name, if different.
        their_name:  The name of their file, if it is not the same name.
    """

    country: str
    name: str
    status: str
    ours: int = 0
    theirs: int = 0
    same: int = 0
    score_diff: list[str] = field(default_factory=list)
    date_diff: list[str] = field(default_factory=list)
    only_ours: list[str] = field(default_factory=list)
    only_theirs: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    renamed: dict[str, str] = field(default_factory=dict)
    their_name: str | None = None


def normalise(name: str) -> str:
    """Give a simple form of a team name: small letters, no punctuation,
    no words such as 'FC' or 'SC'. 'Medeama S.C.' gives 'medeama'."""
    words = re.sub(r"[^\w\s]", "", name.lower()).split()
    kept = [w for w in words if w not in _NOISE_WORDS]
    return " ".join(kept or words)


def file_key(path: str) -> tuple[str, str]:
    """Give the country folder and the file name of a path:
    'ghana/gh_pl/2017_gh1.txt' and 'ghana/2017_gh1.txt' both give
    ('ghana', '2017_gh1.txt')."""
    parts = path.split("/")
    return parts[0], parts[-1]


def file_code(name: str) -> str:
    """Give the league code of a file name: '2017_gh1.txt' gives 'gh1'."""
    return name.rsplit(".", 1)[0].rsplit("_", 1)[-1]


def scored(matches: Sequence[Match]) -> list[Match]:
    """Give the matches with a score (not a cancelled or a postponed line)."""
    return [m for m in matches if m.get("score") and m.get("date")]


def _overlap(a: set[str], b: set[str]) -> float:
    """The part of the smaller set that is also in the other set (0 to 1)."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def season_likeness(ours: Sequence[Match], theirs: Sequence[Match]) -> float:
    """Tell how much two files are the same season: 0 if not, else a value
    above 1 (higher is more alike).

    Two files are the same season if more than half of the match days,
    more than half of the teams (simple names, normalise()) and more than
    half of the matches (compare_season()) are the same.
    The days have no year ('03-07'): some files of openfootball/world give
    dates without a year ('07.03.'), and the parser takes the year from the
    season name. For a season such as NPFL 2015 (March to November) in a
    file 2014-15, part of the years are then wrong.
    """
    ours, theirs = scored(ours), scored(theirs)
    days = _overlap({m["date"][5:] for m in ours}, {m["date"][5:] for m in theirs})
    teams = _overlap(
        {normalise(m[side]) for m in ours for side in ("team1", "team2")},
        {normalise(m[side]) for m in theirs for side in ("team1", "team2")},
    )
    if days <= 0.5 or teams <= 0.5:
        return 0.0
    # The clubs and the match days of a league repeat from season to season.
    # Thus also most matches must be on both sides.
    result = compare_season("", "", ours, theirs)
    one_side = result.counts.get("only ours", 0) + result.counts.get(
        "only OpenFootball", 0
    )
    paired = 1 - one_side / (len(ours) + len(theirs))
    if paired <= 0.5:
        return 0.0
    return days + teams + paired


def team_map(ours: Sequence[Match], theirs: Sequence[Match]) -> dict[str, str]:
    """Find the team of their file for each team of our file.

    1. The same simple name (normalise()).
    2. For the other teams: the team that plays most often in the same
       place (home or away) of a match with the same date and score. At
       least 2 such matches are necessary.

    A team without a partner is not in the result.
    """
    our_teams = {m[side] for m in ours for side in ("team1", "team2")}
    their_teams = {m[side] for m in theirs for side in ("team1", "team2")}
    by_simple = {normalise(t): t for t in their_teams}

    mapping: dict[str, str] = {}
    for team in our_teams:
        partner = by_simple.get(normalise(team))
        if partner is not None:
            mapping[team] = partner

    free_ours = our_teams - set(mapping)
    free_theirs = their_teams - set(mapping.values())
    if not free_ours or not free_theirs:
        return mapping

    by_result: dict[tuple[str, tuple[int, ...]], list[Match]] = defaultdict(list)
    for match in theirs:
        by_result[(match["date"], tuple(match["score"]))].append(match)
    votes: Counter[tuple[str, str]] = Counter()
    for match in ours:
        for other in by_result.get((match["date"], tuple(match["score"])), []):
            for side in ("team1", "team2"):
                if match[side] in free_ours and other[side] in free_theirs:
                    votes[(match[side], other[side])] += 1

    for (team, partner), count in votes.most_common():
        if count < 2:
            break
        if team in free_ours and partner in free_theirs:
            mapping[team] = partner
            free_ours.discard(team)
            free_theirs.discard(partner)
    return mapping


def _text(match: Match) -> str:
    """'2017-02-12 Aduana FC v Medeama SC 1-0'."""
    home, away = match["score"]
    return f"{match['date']} {match['team1']} v {match['team2']} {home}-{away}"


def compare_season(
    country: str, name: str, ours: Sequence[Match], theirs: Sequence[Match]
) -> SeasonComparison:
    """Compare the matches of one season file of each side."""
    ours, theirs = scored(ours), scored(theirs)
    mapping = team_map(ours, theirs)
    result = SeasonComparison(country, name, "SAME", len(ours), len(theirs))
    result.renamed = {a: b for a, b in sorted(mapping.items()) if a != b}

    # Pair the matches by home team and away team (their names), in date
    # sequence: a pair of teams can play more than once in a season.
    their_pairs: dict[tuple[str, str], list[Match]] = defaultdict(list)
    for match in sorted(theirs, key=lambda m: m["date"]):
        their_pairs[(match["team1"], match["team2"])].append(match)
    our_pairs: dict[tuple[str, str], list[Match]] = defaultdict(list)
    for match in sorted(ours, key=lambda m: m["date"]):
        home: str = match["team1"]
        away: str = match["team2"]
        our_pairs[(mapping.get(home, home), mapping.get(away, away))].append(match)

    counts: Counter[str] = Counter()
    for key in sorted(our_pairs.keys() | their_pairs.keys()):
        mine, other = our_pairs.get(key, []), their_pairs.get(key, [])
        for a, b in zip(mine, other, strict=False):
            if a["score"] != b["score"]:
                counts["score"] += 1
                if len(result.score_diff) < EXAMPLES:
                    result.score_diff.append(f"{_text(a)} (OpenFootball: {_text(b)})")
            elif a["date"][5:] == b["date"][5:] and a["date"] != b["date"]:
                # Same day and month: the year of their date comes from the
                # season name (season_likeness()).
                counts["year only"] += 1
            elif a["date"] != b["date"]:
                counts["date"] += 1
                if len(result.date_diff) < EXAMPLES:
                    result.date_diff.append(f"{_text(a)} (OpenFootball: {b['date']})")
            else:
                result.same += 1
        for a in mine[len(other) :]:
            counts["only ours"] += 1
            if len(result.only_ours) < EXAMPLES:
                result.only_ours.append(_text(a))
        for b in other[len(mine) :]:
            counts["only OpenFootball"] += 1
            if len(result.only_theirs) < EXAMPLES:
                result.only_theirs.append(_text(b))

    result.counts = dict(counts)
    if counts:
        result.status = "DIFFERENT"
    for examples in (result.score_diff, result.date_diff):
        examples.sort()
    result.only_ours.sort()
    result.only_theirs.sort()
    return result


def compare(ours: dict[str, Any], theirs: dict[str, Any]) -> list[SeasonComparison]:
    """Compare all the files.

    Args:
        ours:   The JSON of our files (path: matches).
        theirs: The JSON of the files of openfootball/world/africa.

    Returns:
        One SeasonComparison for each of our files, and one for each of
        their files with a league code of our files and no partner
        ('ONLY OPENFOOTBALL'). In country and file-name sequence.
    """
    their_files: dict[tuple[str, str], Any] = {
        file_key(path): matches for path, matches in theirs.items()
    }
    our_files: dict[tuple[str, str], Any] = {
        file_key(path): matches for path, matches in ours.items()
    }
    our_codes: dict[str, set[str]] = defaultdict(set)
    for country, name in our_files:
        our_codes[country].add(file_code(name))

    # The partner of each of our files: the same name, or else a free file
    # of the same country and code with the same season (season_likeness()).
    # The most alike pairs are first.
    partners: dict[tuple[str, str], tuple[str, str]] = {
        key: key for key in our_files if key in their_files
    }
    used = set(partners.values())
    candidates: list[tuple[float, tuple[str, str], tuple[str, str]]] = []
    for key, matches in our_files.items():
        if key in partners or not isinstance(matches, list):
            continue
        for other_key, other in their_files.items():
            if (
                other_key not in used
                and other_key[0] == key[0]
                and file_code(other_key[1]) == file_code(key[1])
                and isinstance(other, list)
            ):
                likeness = season_likeness(matches, other)
                if likeness > 0:
                    candidates.append((likeness, key, other_key))
    for _, key, other_key in sorted(candidates, reverse=True):
        if key not in partners and other_key not in used:
            partners[key] = other_key
            used.add(other_key)

    results: list[SeasonComparison] = []
    for (country, name), matches in our_files.items():
        if not isinstance(matches, list):
            continue
        partner = partners.get((country, name))
        if partner is None:
            results.append(
                SeasonComparison(country, name, "NEW", ours=len(scored(matches)))
            )
            continue
        other = their_files[partner]
        if not isinstance(other, list):
            result = SeasonComparison(country, name, "DIFFERENT")
        else:
            result = compare_season(country, name, matches, other)
        if partner[1] != name:
            result.their_name = partner[1]
        results.append(result)

    for (country, name), matches in their_files.items():
        if (country, name) in used or file_code(name) not in our_codes[country]:
            continue
        count = len(scored(matches)) if isinstance(matches, list) else 0
        results.append(
            SeasonComparison(country, name, "ONLY OPENFOOTBALL", theirs=count)
        )
    return sorted(results, key=lambda r: (r.country, r.name))


def _details(result: SeasonComparison) -> str:
    """The short text of the differences of a season for the table."""
    parts = [f"{count} {kind}" for kind, count in sorted(result.counts.items())]
    if result.status == "DIFFERENT" and not parts:
        parts.append("OpenFootball file not readable")
    if result.their_name:
        parts.append(f"OpenFootball name: {result.their_name}")
    return ", ".join(parts)


def summary_table(results: Sequence[SeasonComparison]) -> str:
    """The Markdown summary: the number of seasons for each status."""
    counts = Counter(r.status for r in results)
    lines = ["| Status | Seasons |", "|---|---|"]
    for status in ("NEW", "SAME", "DIFFERENT", "ONLY OPENFOOTBALL"):
        lines.append(f"| {status} | {counts.get(status, 0)} |")
    return "\n".join(lines)


def render_report(results: Sequence[SeasonComparison]) -> str:
    """Give the Markdown text of COMPARISON.md."""
    lines = [
        "# Comparison with openfootball/world",
        "",
        "The weekly run compares each submission file with the file of the same",
        "name in [openfootball/world](https://github.com/openfootball/world)"
        " (`africa/<country>/`). Decision 49.",
        "",
        "- **NEW**: openfootball/world has no file for the season.",
        "- **SAME**: each match is on both sides, with the same date and score.",
        "- **DIFFERENT**: some matches differ; the details are below the table.",
        "- **ONLY OPENFOOTBALL**: openfootball/world has the season, the pipeline"
        " has no file.",
        "",
        "A season can have another file name in openfootball/world (for example"
        " `2013_ng1.txt` and `2013-14_ng1.txt`).",
        "The column Differences then gives the OpenFootball name. A submission"
        " must use that name.",
        "",
        summary_table(results),
        "",
        "| Country | File | Pipeline | OpenFootball | Status | Differences |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.country} | {r.name} | {r.ours} | {r.theirs} | {r.status} "
            f"| {_details(r)} |"
        )

    different = [r for r in results if r.status == "DIFFERENT"]
    if different:
        lines.extend(["", "## The differences", ""])
    for r in different:
        lines.extend([f"### {r.country}/{r.name}", ""])
        for title, examples in (
            ("Other score", r.score_diff),
            ("Other date", r.date_diff),
            ("Only in the pipeline file", r.only_ours),
            ("Only in the OpenFootball file", r.only_theirs),
        ):
            if examples:
                lines.append(f"{title}:")
                lines.extend(f"- {text}" for text in examples)
                lines.append("")
        if r.renamed:
            lines.append("Team names (pipeline → OpenFootball):")
            lines.extend(f"- {a} → {b}" for a, b in r.renamed.items())
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Compare the submission files with openfootball/world."
    )
    parser.add_argument("ours", type=Path, help="JSON of the submission files")
    parser.add_argument("theirs", type=Path, help="JSON of openfootball/world/africa")
    parser.add_argument("--out", type=Path, required=True, help="the Markdown report")
    parser.add_argument(
        "--json",
        type=Path,
        help="also the results as JSON (for openfootball_prepare, decision 50)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """The command line. Writes the report, prints the summary, and adds it
    to the step summary of GitHub Actions (GITHUB_STEP_SUMMARY)."""
    args = parse_args(argv)
    ours = json.loads(args.ours.read_text(encoding="utf-8"))
    theirs = json.loads(args.theirs.read_text(encoding="utf-8"))
    results = compare(ours, theirs)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_report(results), encoding="utf-8")
    if args.json:
        args.json.write_text(
            json.dumps([asdict(r) for r in results], indent=2), encoding="utf-8"
        )

    summary = summary_table(results)
    print(summary)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as file:
            file.write(f"## Comparison with openfootball/world\n\n{summary}\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
