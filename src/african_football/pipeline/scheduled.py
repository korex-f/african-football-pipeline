"""
scheduled.py: the command line of the scheduled run on GitHub Actions
(roadmap step 6.6, decision 46).

The workflow .github/workflows/weekly-pipeline.yml calls one command for
each job. The commands use the same functions as the Airflow tasks
(airflow_tasks.py, decision 43), thus both schedulers run the same code.

Usage:
    python -m african_football.pipeline.scheduled prepare
    python -m african_football.pipeline.scheduled codes [--leagues "npfl gh_pl"]
    python -m african_football.pipeline.scheduled league gh_pl --summary out/gh_pl.json
    python -m african_football.pipeline.scheduled report out/ --codes '["npfl"]'

prepare  apply the migrations that the database does not have.
codes    write the league codes of the run as a JSON list (the job matrix).
league   run all the steps for one league, and write its summary as JSON.
report   read the summaries, write the report, and fail if a league failed.

All commands read the database from DATABASE_URL. The report also goes to
the file in GITHUB_STEP_SUMMARY (the summary page of the workflow run), if
that variable is set.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from african_football.pipeline.airflow_tasks import (
    PipelineRunFailed,
    league_codes,
    prepare_database,
    run_one_league,
    summarise,
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(description="The scheduled pipeline run.")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("prepare", help="apply the pending migrations")

    codes = commands.add_parser("codes", help="write the league codes as JSON")
    codes.add_argument(
        "--leagues",
        default="",
        help="league codes, separated by spaces or commas (empty: all leagues)",
    )

    league = commands.add_parser("league", help="run one league")
    league.add_argument("code", help="the league code")
    league.add_argument(
        "--summary", type=Path, required=True, help="the JSON file of the summary"
    )
    league.add_argument(
        "--seasons",
        default="",
        help="season labels, separated by spaces or commas (empty: all seasons)",
    )
    league.add_argument(
        "--no-resume",
        action="store_true",
        help="run seasons that are already complete in the database",
    )

    report = commands.add_parser("report", help="the report of the run")
    report.add_argument("folder", type=Path, help="the folder of the summaries")
    report.add_argument(
        "--codes", required=True, help="the league codes of the run, as JSON"
    )
    return parser.parse_args(argv)


def split_codes(text: str) -> list[str]:
    """Give the codes of a text with spaces or commas. '' gives []."""
    return [code for code in text.replace(",", " ").split() if code]


def read_summaries(folder: Path) -> list[dict]:
    """Read each *.json summary in the folder and its subfolders, by name."""
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(folder.rglob("*.json"))
    ]


def _write_step_summary(text: str, failed: bool) -> None:
    """Add the report to the summary page of the workflow run."""
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if not target:
        return
    title = "Pipeline run: FAILED" if failed else "Pipeline run: OK"
    with open(target, "a", encoding="utf-8") as file:
        file.write(f"## {title}\n\n```\n{text}\n```\n")


def main(argv: Sequence[str] | None = None) -> int:
    """The command line. Returns the exit code."""
    args = parse_args(argv)

    if args.command == "prepare":
        applied = prepare_database()
        print(f"Applied migrations: {', '.join(applied) or 'none'}")
        return 0

    if args.command == "codes":
        print(json.dumps(league_codes(split_codes(args.leagues))))
        return 0

    if args.command == "league":
        labels = set(split_codes(args.seasons)) or None
        if labels is None and not args.no_resume:
            summary = run_one_league(args.code)
        else:
            summary = run_one_league(
                args.code,
                labels=labels,
                resume=not args.no_resume,
            )
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(summary["report"])
        return 0

    # report
    expected = json.loads(args.codes)
    try:
        text = summarise(read_summaries(args.folder), expected)
    except PipelineRunFailed as e:
        _write_step_summary(str(e), failed=True)
        print(e, file=sys.stderr)
        return 1
    _write_step_summary(text, failed=False)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
