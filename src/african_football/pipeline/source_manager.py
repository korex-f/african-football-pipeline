"""
source_manager.py: get each season from the best source, with fallback (decision 39).

The sources are tried in the order of SOURCE_PRIORITY: Soccerway first
(dates, kick-off times, halftime scores), then RSSSF (the full history and
the final tables). The next source runs only if the result of a source is
not complete:

- the source has no page for the season,
- the run failed (all the attempts),
- or the played and awarded matches of the run are fewer than the expected
  number (the expected_matches of leagues.yaml, or n * (n - 1)).

The chosen source of a season is the first complete source. If no source
is complete, the chosen source is the source with the most matches, and
the season is not complete: it gets no submission file (roadmap step 6.4).

The functions plan_seasons(), judge() and choose() do not use the network
or the database. run_season() gets a runner: scrape_season() in the
pipeline, a fake in the tests.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from playwright.async_api import Browser

from african_football.db.coverage import expected_matches
from african_football.db.loader import LoadSummary
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord
from african_football.scraping.scraper import (
    DEFAULT_RAW_ROOT,
    SOURCES,
    FootballScraper,
)
from african_football.utils.logger import PipelineLogger

# The order of the sources (decision 39). The names are the names of the
# adapters (scraper.SOURCES).
SOURCE_PRIORITY: tuple[str, ...] = ("soccerway", "rsssf")

# The pause (seconds) before each attempt of a run. Three attempts.
RETRY_DELAYS: tuple[int, ...] = (0, 10, 30)


class AttemptStatus(StrEnum):
    """The result of one source for one season.

    Attributes:
        COMPLETE:  The run succeeded, and the matches that count are the
                   expected number or more.
        SHORT:     The run succeeded with fewer matches than expected.
        FAILED:    All the attempts of the run failed.
        NO_SEASON: The source has no page for the season. It did not run.
    """

    COMPLETE = "complete"
    SHORT = "short"
    FAILED = "failed"
    NO_SEASON = "no_season"


@dataclass(frozen=True)
class Attempt:
    """What one source gave for one season.

    Attributes:
        source:   The source, for example 'soccerway'.
        season:   The season record of the source, or None (NO_SEASON).
        status:   The result.
        found:    The played and awarded matches of the run.
        expected: The expected number of matches. 0 if the source did not
                  load matches.
        data:     The output of FootballScraper.scrape() for the exports,
                  or None.
        error:    The error of the last attempt (FAILED), or None.
    """

    source: str
    season: SeasonRecord | None
    status: AttemptStatus
    found: int = 0
    expected: int = 0
    data: dict[str, Any] | None = None
    error: str | None = None


@dataclass(frozen=True)
class SeasonPlan:
    """One season, and the season record of each source that has it.

    Attributes:
        label:   The label of the season, from the first source in the
                 order of SOURCE_PRIORITY that has it.
        seasons: The season record of each source, by source name.
    """

    label: str
    seasons: dict[str, SeasonRecord]


@dataclass(frozen=True)
class SeasonOutcome:
    """The result of the Source Manager for one season.

    Attributes:
        league_code: The league, for example 'gh_pl'.
        label:       The label of the season.
        attempts:    The result of each source, in the order of
                     SOURCE_PRIORITY. A source after a complete source
                     is not in the list: it did not run.
        chosen:      The attempt whose data the season uses, or None if no
                     source loaded matches.
    """

    league_code: str
    label: str
    attempts: tuple[Attempt, ...]
    chosen: Attempt | None

    @property
    def complete(self) -> bool:
        """True if a source gave the expected number of matches or more."""
        return self.chosen is not None and self.chosen.status is AttemptStatus.COMPLETE


# A runner gets one season from one source.
Runner = Callable[[LeagueConfig, SeasonRecord, str], Awaitable[Attempt]]


def _same_season(a: SeasonRecord, b: SeasonRecord) -> bool:
    """Tell if two season records of two sources are one season.

    The labels are the same, or the start years and the end years are the
    same. For example, RSSSF '2023' and Soccerway '2023' are one season.
    The seasons with other labels and other years are linked after the
    load, from the match dates (decision 35).
    """
    return a.season == b.season or (
        a.start_year == b.start_year and a.end_year == b.end_year
    )


def plan_seasons(by_source: dict[str, list[SeasonRecord]]) -> list[SeasonPlan]:
    """Put the seasons of the sources together, one plan for each season.

    A season record without a URL is not in a plan: no source can run it.
    The order of the sources is SOURCE_PRIORITY. A source that is not in
    SOURCE_PRIORITY is not used.

    Args:
        by_source: The discovered seasons of each source, by source name.

    Returns:
        The plans, in the order of the start year and the end year.
    """
    plans: list[tuple[str, dict[str, SeasonRecord]]] = []
    for source in SOURCE_PRIORITY:
        for season in by_source.get(source, []):
            if not season.url:
                continue
            for _label, seasons in plans:
                first = next(iter(seasons.values()))
                if source not in seasons and _same_season(first, season):
                    seasons[source] = season
                    break
            else:
                plans.append((season.season, {source: season}))

    def start(plan: tuple[str, dict[str, SeasonRecord]]) -> tuple[int, int]:
        first = next(iter(plan[1].values()))
        return (first.start_year, first.end_year)

    return [SeasonPlan(label, seasons) for label, seasons in sorted(plans, key=start)]


def judge(
    source: str,
    season: SeasonRecord,
    summary: LoadSummary,
    overrides: dict[str, int],
    data: dict[str, Any] | None = None,
) -> Attempt:
    """Give the result of a run that succeeded.

    The counts are the counts of this run (LoadSummary.run_found and
    run_teams), not the coverage row of the season: the coverage row can
    come from an earlier run of another source.

    Args:
        source: The source of the run.
        season: The season record of the source.
        summary: What the run wrote to the database.
        overrides: The expected_matches of the league (leagues.yaml).
        data: The output of the run for the exports.
    """
    expected = expected_matches(summary.run_teams, season.season, overrides)
    complete = summary.run_found > 0 and summary.run_found >= expected
    return Attempt(
        source=source,
        season=season,
        status=AttemptStatus.COMPLETE if complete else AttemptStatus.SHORT,
        found=summary.run_found,
        expected=expected,
        data=data,
    )


def choose(attempts: list[Attempt]) -> Attempt | None:
    """Choose the attempt whose data the season uses.

    The first complete attempt wins. If no attempt is complete, the short
    attempt with the most matches wins (the first one if two are equal). A
    failed source or a source without the season is never chosen.
    """
    for attempt in attempts:
        if attempt.status is AttemptStatus.COMPLETE:
            return attempt
    short = [a for a in attempts if a.status is AttemptStatus.SHORT]
    if not short:
        return None
    # max() gives the first of the equal values, thus the order of the
    # sources decides a tie.
    return max(short, key=lambda a: a.found)


async def run_season(
    league: LeagueConfig, plan: SeasonPlan, runner: Runner
) -> SeasonOutcome:
    """Get one season: each source in order, until a source is complete.

    Args:
        league: The league.
        plan: The season and its season record in each source.
        runner: Gets one season from one source (scrape_season()).

    Returns:
        The attempts and the chosen attempt.
    """
    attempts: list[Attempt] = []
    for source in SOURCE_PRIORITY:
        season = plan.seasons.get(source)
        if season is None:
            attempts.append(Attempt(source, None, AttemptStatus.NO_SEASON))
            continue
        attempt = await runner(league, season, source)
        attempts.append(attempt)
        if attempt.status is AttemptStatus.COMPLETE:
            break
    return SeasonOutcome(league.code, plan.label, tuple(attempts), choose(attempts))


async def scrape_season(
    league: LeagueConfig,
    season: SeasonRecord,
    source: str,
    logger: PipelineLogger,
    *,
    database_url: str,
    raw_root: Path = DEFAULT_RAW_ROOT,
    headless: bool = True,
    retry_delays: tuple[int, ...] = RETRY_DELAYS,
    browser: Browser | None = None,
) -> Attempt:
    """Get one season from one source, with a pause before each new attempt.

    This is the runner of the pipeline. The run writes to the database
    (FootballScraper). An error of one attempt is written to the log, and
    the next attempt starts. The pages in the raw store are not fetched
    again, thus a new attempt continues the work of the last one.

    Returns:
        The result of the run (judge()), or FAILED with the last error.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source}")
    error = ""
    for number, delay in enumerate(retry_delays, start=1):
        if delay:
            await asyncio.sleep(delay)
        try:
            active_browser = (
                browser if browser is not None and browser.is_connected() else None
            )
            async with FootballScraper(
                league,
                season,
                logger,
                headless,
                raw_root=raw_root,
                database_url=database_url,
                source=source,
                browser=active_browser,
            ) as scraper:
                data = await scraper.scrape()
                summary = scraper.load_summary
            if summary is None:
                raise RuntimeError("the run wrote no load summary")
            return judge(source, season, summary, league.expected_matches, data)
        except Exception as e:
            error = str(e)
            logger.log(
                f"{source} attempt {number}/{len(retry_delays)} failed for "
                f"{league.name} {season.season}: {e}",
                level="ERROR",
            )
    return Attempt(source, season, AttemptStatus.FAILED, error=error)
