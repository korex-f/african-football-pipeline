"""
run.py: run the pipeline without a person (roadmap step 6.2, decision 40).

One command runs all the steps for each league:

    1. discover:  the seasons of each source (the Soccerway archive, and the
                  RSSSF list of champions).
    2. collect:   each season from the best source, with fallback
                  (source_manager.py, decision 39).
    3. check:     the season links, the match pairs and the verification
                  (decisions 35, 36 and 37), in one transaction.
    4. export:    the JSON file of the chosen data of each season, and the
                  OpenFootball TXT file of each complete season of the
                  league, from the database (submission.py, decision 42).
    5. report:    one line for each season: the chosen source, the counts,
                  and the result of each source.

Usage:
    uv run --env-file .env python -m african_football.pipeline.run --all
    uv run --env-file .env python -m african_football.pipeline.run --league gh_pl
    uv run --env-file .env python -m african_football.pipeline.run \\
        --league gh_pl --season 2017 --season 2023/2024
    uv run --env-file .env python -m african_football.pipeline.run --all --no-resume

A second run skips the seasons that are done (verified or complete, and
not in this year). --no-resume runs them again (decision 41).

The command asks no questions. The exit code is 1 if a season failed in all
its sources, or if the discovery of a league failed in all its sources.
"""

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path

from playwright.async_api import Browser, async_playwright

from african_football.config.config_loader import load_leagues, select_leagues
from african_football.config.paths import ProjectPaths
from african_football.db.match_pairs import write_pairs
from african_football.db.migrate import pending
from african_football.db.queries import connect_db, require_database_url
from african_football.db.season_labels import remove_old_labels
from african_football.db.season_links import link_overrides, link_seasons
from african_football.db.teams import LEAGUES_FILE, read_team_files, sync_teams
from african_football.db.verification import verify_league
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord
from african_football.pipeline.source_manager import (
    AttemptStatus,
    Runner,
    SeasonOutcome,
    SeasonPlan,
    plan_seasons,
    run_season,
    scrape_season,
)
from african_football.pipeline.submission import (
    CANONICAL_TEAMS_DIR,
    SUBMISSION_DIR,
    normalise_team_names,
    write_submission,
)
from african_football.scraping.scraper import DEFAULT_RAW_ROOT
from african_football.scraping.season_discoverer import SeasonDiscoverer
from african_football.sources.rsssf.adapter import RsssfAdapter
from african_football.utils.file_saver import save_json
from african_football.utils.logger import PipelineLogger

JSON_DIR = Path("data/raw")

# The coverage row of each season of a league (decision 41: resume).
COVERAGE_OF_LEAGUE = """
    SELECT s.label, c.status, c.found_matches
    FROM season_coverage AS c
    INNER JOIN seasons AS s ON c.season_id = s.season_id
    WHERE s.league_code = %s
"""


@dataclass
class LeagueReport:
    """What one run did for one league.

    Attributes:
        league:     The league.
        outcomes:   The result of each season.
        discovery_errors: The error of each source whose discovery failed.
        checks:     The counts of the checks: season links, match pairs and
                    new verified seasons.
        files:      The files that the run wrote.
        skipped:    The labels of the seasons that were done before the run
                    (decision 41: resume).
        submission: The OpenFootball files of the complete seasons of the
                    league (decision 42).
        held_back:  The seasons with a complete count that got no file, with
                    the reason of each (decision 44).
    """

    league: LeagueConfig
    outcomes: list[SeasonOutcome] = field(default_factory=list)
    discovery_errors: dict[str, str] = field(default_factory=dict)
    checks: dict[str, int] = field(default_factory=dict)
    files: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    submission: list[Path] = field(default_factory=list)
    held_back: dict[str, str] = field(default_factory=dict)

    @property
    def failed(self) -> list[SeasonOutcome]:
        """The seasons that no source could load."""
        return [o for o in self.outcomes if o.chosen is None]


@asynccontextmanager
async def _shared_browser(
    league: LeagueConfig, headless: bool
) -> AsyncIterator[Browser | None]:
    """Launch one Playwright browser for all Soccerway work of a league.

    Yields None when the league has no Soccerway slug or when Chromium fails
    to launch, so discover_all() still records the Soccerway error and
    continues with RSSSF.
    """
    if not league.slug:
        yield None
        return
    playwright = None
    browser: Browser | None = None
    try:
        playwright = await async_playwright().start()
        browser = await playwright.chromium.launch(headless=headless)
    except Exception:
        if playwright is not None:
            await playwright.stop()
        yield None
        return
    try:
        yield browser
    finally:
        if browser.is_connected():
            await browser.close()
        await playwright.stop()


async def discover_all(
    league: LeagueConfig,
    logger: PipelineLogger,
    headless: bool = True,
    raw_root: Path = DEFAULT_RAW_ROOT,
    browser: Browser | None = None,
    *,
    only_labels: set[str] | None = None,
    done_labels: set[str] | None = None,
) -> tuple[dict[str, list[SeasonRecord]], dict[str, str]]:
    """Give the seasons of each source that has the league.

    RSSSF keeps in the raw store (raw_root) the pages that it reads for
    their titles (decision 54).

    A source without a page for the league (no slug, no rsssf_index) is not
    used. A source whose discovery fails is not used, and its error is in
    the second result. Only the seasons that can be scraped (completed, with
    a URL) are in the result.

    Returns:
        The seasons of each source, and the error of each failed source.
    """
    seasons: dict[str, list[SeasonRecord]] = {}
    errors: dict[str, str] = {}
    if league.slug:
        try:
            async with SeasonDiscoverer(
                league, logger, headless, browser=browser
            ) as discoverer:
                seasons["soccerway"] = await discoverer.discover()
        except Exception as e:
            errors["soccerway"] = str(e)
    if league.rsssf_index:
        try:
            rsssf = RsssfAdapter(logger, raw_root=raw_root)
            seasons["rsssf"] = await rsssf.discover_seasons(
                league, only_labels=only_labels, done_labels=done_labels
            )
        except Exception as e:
            errors["rsssf"] = str(e)
    for source, error in errors.items():
        logger.log(f"{league.code}: {source} discovery failed: {error}", level="ERROR")
    scrapeable = {
        source: [s for s in found if s.is_scrapeable()]
        for source, found in seasons.items()
    }
    return scrapeable, errors


def remove_old_rsssf_labels(
    database_url: str, league: LeagueConfig, seasons: list[SeasonRecord]
) -> list[str]:
    """Remove the RSSSF data of the labels that the page titles changed.

    For example '2018' after the discovery gives '2017/2018' (decision 54).

    Args:
        database_url: The pipeline database.
        league: The league.
        seasons: The seasons of the RSSSF discovery of this run.

    Returns:
        The labels that the function removed.
    """
    with connect_db(database_url, autocommit=True) as conn:
        with conn.transaction():
            return remove_old_labels(conn, league.code, {s.season for s in seasons})


def done_labels(
    rows: Sequence[tuple[str, str, int]], overrides: dict[str, int]
) -> set[str]:
    """Give the labels of the seasons that are done (decision 41).

    A season is done if it is verified, or if it is complete. The coverage
    row uses n x (n - 1) as the expected number. Thus for a label with an
    override in leagues.yaml, the override decides, not the status.

    Args:
        rows: (label, status, found matches) of each season of the league.
        overrides: The expected_matches of the league.
    """
    done: set[str] = set()
    for label, status, found in rows:
        if status == "verified":
            done.add(label)
        elif label in overrides:
            if found > 0 and found >= overrides[label]:
                done.add(label)
        elif status == "complete_single_source":
            done.add(label)
    return done


def sync_league_teams(
    database_url: str,
    league: LeagueConfig,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
) -> None:
    """Sync the canonical teams file of one league to the database once.

    Runs at the start of a league run so an invalid team file stops the run
    before scraping starts, and team IDs and coverage are current before
    load_done_labels() runs (decision 31).
    """
    files = read_team_files([league], folder=canonical_dir)
    if not files:
        return
    with connect_db(database_url, autocommit=True) as conn:
        sync_teams(conn, files)


def load_done_labels(database_url: str, league: LeagueConfig) -> set[str]:
    """Give the labels of the seasons of the league that are done."""
    with connect_db(database_url) as conn:
        rows = conn.execute(COVERAGE_OF_LEAGUE, (league.code,)).fetchall()
    return done_labels(rows, league.expected_matches)


def is_done(plan: SeasonPlan, done: set[str], today: date) -> bool:
    """Tell if the run can skip a season (decision 41).

    A season that ends in this year or later always runs: its data can
    still change. Another season is done if one of its labels is done.
    """
    seasons = plan.seasons.values()
    if any(s.end_year >= today.year for s in seasons):
        return False
    return any(s.season in done for s in seasons)


def run_checks(database_url: str, league: LeagueConfig) -> dict[str, int]:
    """Run the checks of one league after its seasons are loaded.

    The order is necessary: the pairs need the season links, and the
    verification needs the pairs. The checks are in one transaction: if one
    fails, the league keeps its old links, pairs and statuses.

    Returns:
        The counts: 'links' (overrides and dates links), 'pairs' and
        'verified' (the seasons that became verified in this run).
    """
    with connect_db(database_url, autocommit=True) as conn:
        with conn.transaction():
            links = link_overrides(conn, league.code, league.season_links)
            links += link_seasons(conn, league.code)
            pairs = write_pairs(conn, league.code)
            verified = verify_league(conn, league.code, league.expected_matches)
    return {"links": links, "pairs": pairs, "verified": verified}


def export_season(
    outcome: SeasonOutcome,
    league: LeagueConfig,
    *,
    canonical_dir: Path = CANONICAL_TEAMS_DIR,
    json_dir: Path = JSON_DIR,
) -> list[Path]:
    """Write the JSON file of the chosen data of one season.

    Each season with a chosen source gets its JSON file, also an incomplete
    season. The OpenFootball TXT files come from the database after the
    checks (write_submission(), decision 42).

    Returns:
        The files that the function wrote.
    """
    chosen = outcome.chosen
    if chosen is None or chosen.data is None or chosen.season is None:
        return []
    season = chosen.season
    data = normalise_team_names(chosen.data, league, season, canonical_dir)
    return [
        save_json(
            data,
            league,
            season.start_year,
            season.end_year,
            base_dir=json_dir,
            source=chosen.source,
        )
    ]


async def run_league(
    league: LeagueConfig,
    *,
    database_url: str,
    logger: PipelineLogger,
    labels: set[str] | None = None,
    raw_root: Path | None = None,
    headless: bool = True,
    runner: Runner | None = None,
    export: bool = True,
    resume: bool = True,
    today: date | None = None,
    paths: ProjectPaths | None = None,
) -> LeagueReport:
    """Run all the steps for one league.

    Args:
        league: The league.
        database_url: The pipeline database.
        logger: The pipeline logger.
        labels: Only the seasons with one of these labels (in any source).
            None: all the seasons.
        raw_root: The root folder of the raw store. Defaults to
            paths.raw_sources_dir when paths is given, else DEFAULT_RAW_ROOT.
        headless: Run the browser without a window.
        runner: Gets one season from one source. None: scrape_season().
        export: Write the JSON file of each season that ran, and the
            submission file of each complete season of the league.
        resume: Skip the seasons that are done (decision 41). False: run
            all the seasons.
        today: The date of the run. None: the date of today.
        paths: Optional ProjectPaths overriding config/ and data/ locations.

    Returns:
        What the run did for the league.
    """
    effective_raw_root = (
        raw_root
        if raw_root is not None
        else (paths.raw_sources_dir if paths is not None else DEFAULT_RAW_ROOT)
    )
    report = LeagueReport(league)
    logger.log_section(f"LEAGUE: {league.name} ({league.code})")
    if paths is not None:
        sync_league_teams(database_url, league, canonical_dir=paths.canonical_teams_dir)
    else:
        sync_league_teams(database_url, league)

    done = load_done_labels(database_url, league) if resume else set()

    async with AsyncExitStack() as stack:
        browser = (
            await stack.enter_async_context(_shared_browser(league, headless))
            if runner is None
            else None
        )
        discover_kwargs: dict[str, object] = {}
        if browser is not None:
            discover_kwargs["browser"] = browser
        if labels is not None:
            discover_kwargs["only_labels"] = labels
        if done:
            discover_kwargs["done_labels"] = done
        by_source, report.discovery_errors = await discover_all(
            league,
            logger,
            headless,
            effective_raw_root,
            **discover_kwargs,  # type: ignore[arg-type]
        )
        if "rsssf" in by_source and labels is None:
            removed = remove_old_rsssf_labels(database_url, league, by_source["rsssf"])
            if removed:
                logger.log(
                    f"{league.code}: RSSSF data of the old labels removed: "
                    f"{', '.join(removed)} (decision 54)"
                )
        plans = plan_seasons(by_source)
        if labels is not None:
            plans = [
                p for p in plans if any(s.season in labels for s in p.seasons.values())
            ]
        if resume:
            when = today or date.today()
            report.skipped = [p.label for p in plans if is_done(p, done, when)]
            plans = [p for p in plans if p.label not in report.skipped]
        logger.log(
            f"{league.code}: {len(plans)} season(s) to run, "
            f"{len(report.skipped)} done before"
        )

        if runner is None:
            runner = partial(
                scrape_season,
                logger=logger,
                database_url=database_url,
                raw_root=effective_raw_root,
                headless=headless,
                browser=browser,
            )

        for plan in plans:
            logger.log_section(f"SEASON: {league.code} {plan.label}")
            outcome = await run_season(league, plan, runner)
            report.outcomes.append(outcome)
            if export:
                if paths is not None:
                    report.files.extend(
                        export_season(
                            outcome,
                            league,
                            canonical_dir=paths.canonical_teams_dir,
                            json_dir=paths.json_dir,
                        )
                    )
                else:
                    report.files.extend(export_season(outcome, league))

    if any(o.chosen is not None for o in report.outcomes):
        report.checks = run_checks(database_url, league)
    if export:
        # From the database: also the seasons that this run skipped.
        if paths is not None:
            result = write_submission(
                database_url,
                league,
                paths.submission_dir,
                canonical_dir=paths.canonical_teams_dir,
            )
        else:
            result = write_submission(database_url, league, SUBMISSION_DIR)
        report.submission = result.files
        report.held_back = result.held_back
    return report


def format_report(reports: Sequence[LeagueReport]) -> str:
    """Give the report of a run: one block for each league.

    A season line has the chosen source, the matches found and expected,
    'complete' or 'NOT complete', and the result of each source that ran.
    """
    lines = ["=" * 70, "  PIPELINE RUN REPORT", "=" * 70]
    for report in reports:
        complete = sum(1 for o in report.outcomes if o.complete)
        lines.append(
            f"{report.league.code}: {len(report.outcomes)} season(s), "
            f"{complete} complete, {len(report.failed)} failed, "
            f"{len(report.skipped)} skipped (done before)"
        )
        for source, error in report.discovery_errors.items():
            lines.append(f"  discovery failed ({source}): {error}")
        for outcome in report.outcomes:
            tried = ", ".join(
                f"{a.source} {a.status.value}"
                + (
                    f" {a.found}/{a.expected}"
                    if a.status is not AttemptStatus.FAILED
                    else ""
                )
                for a in outcome.attempts
                if a.status is not AttemptStatus.NO_SEASON
            )
            chosen = outcome.chosen.source if outcome.chosen else "none"
            state = "complete" if outcome.complete else "NOT complete"
            lines.append(
                f"  {outcome.label:<10} {state:<13} chosen: {chosen:<9} ({tried})"
            )
        if report.submission:
            lines.append(
                f"  submission: {len(report.submission)} file(s) in "
                f"{report.submission[0].parent}"
            )
        for label, reason in report.held_back.items():
            lines.append(f"  held back (no file): {label} ({reason})")
        if report.checks:
            lines.append(
                f"  checks: {report.checks['links']} season links, "
                f"{report.checks['pairs']} match pairs, "
                f"{report.checks['verified']} new verified season(s)"
            )
    lines.append("=" * 70)
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Run the pipeline for leagues without questions."
    )
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--all", action="store_true", help="all the leagues")
    which.add_argument(
        "--league", action="append", metavar="CODE", help="a league code (repeatable)"
    )
    parser.add_argument(
        "--season",
        action="append",
        metavar="LABEL",
        help="only this season label, for example 2023/2024 (repeatable)",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="run all the seasons, also the seasons that are done",
    )
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    return parser.parse_args(argv)


def _has_failures(reports: Sequence[LeagueReport]) -> bool:
    """Return True if any league failed a season or failed discovery with no runs."""
    return any(
        r.failed or (r.discovery_errors and not r.outcomes and not r.skipped)
        for r in reports
    )


async def run(argv: Sequence[str] | None = None) -> int:
    """The command line. Returns the exit code."""
    args = parse_args(argv)
    database_url = require_database_url()
    with connect_db(database_url, connect_timeout=10) as conn:
        missing = pending(conn)
    if missing:
        sys.exit(
            f"The database does not have the migrations {', '.join(missing)}. Run: "
            "uv run --env-file .env python -m african_football.db.migrate"
        )

    try:
        leagues = select_leagues(load_leagues(LEAGUES_FILE), args.league)
    except ValueError as e:
        sys.exit(str(e))
    labels = set(args.season) if args.season else None

    logger = PipelineLogger()
    reports: list[LeagueReport] = []
    for league in leagues:
        reports.append(
            await run_league(
                league,
                database_url=database_url,
                logger=logger,
                labels=labels,
                headless=not args.headed,
                resume=not args.no_resume,
            )
        )

    print(format_report(reports))
    print(f"Log file: {logger.log_file}")
    return 1 if _has_failures(reports) else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Synchronous CLI entrypoint for ``af-run``."""
    return asyncio.run(run(argv))


if __name__ == "__main__":
    sys.exit(main())
