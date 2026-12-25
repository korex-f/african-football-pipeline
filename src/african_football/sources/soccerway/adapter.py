"""
adapter.py — The Soccerway source adapter.

The adapter has the three steps of the SourceAdapter interface:

    1. discover_seasons: find the seasons in the Soccerway archive.
    2. fetch:            get the results page, the standings page and the
                         match pages of one season with Playwright. Keep
                         them in the raw store.
    3. parse:            read the stored pages with the Python parser and
                         make SourceMatch records. No browser, no network.
       parse_tables:     read the stored standings page and make
                         SourceTableRow records (decision 38).

Resume: fetch does not get a page again if the raw store has a complete
copy. A match page is complete when it has a halftime score. If a match
page has no halftime score, the store keeps it (the page can contain the
kick-off time). The next fetch tries to get the page again.

The standings page is optional. A season can have no table (for example,
a season in progress). Then fetch writes a warning, does not keep the page
and does not fail.

Typical usage:
    async with SoccerwayAdapter(logger) as adapter:
        documents = await adapter.fetch(league, season, store)
        matches = adapter.parse(league, season, documents, store)
"""

import asyncio
import random
from datetime import date
from typing import Any

from playwright.async_api import (
    Browser,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)
from pydantic import ValidationError

from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.models.source_table import SourceTableRow
from african_football.scraping.season_discoverer import SeasonDiscoverer
from african_football.sources.base import RawDocument
from african_football.sources.raw_store import RawStore, RawStoreError
from african_football.sources.soccerway.parser import (
    KICKOFF_TIME,
    SOURCE_NAME,
    MatchPage,
    ResultRow,
    fix_stage_explicit_year_typos,
    parse_match_page,
    parse_results_page,
    stage_date_window,
    to_source_match,
)
from african_football.sources.soccerway.standings import (
    STANDINGS_NAME,
    STANDINGS_ROW,
    parse_standings_page,
    standings_url,
)
from african_football.utils.logger import PipelineLogger

# ---------------------------------------------------------------------------
# Selectors for the browser steps. The parser has the selectors that read
# the stored pages. Use only stable selectors: see parser.py.
# ---------------------------------------------------------------------------
MATCH_ROW = "div.event__match"
SHOW_MORE_BUTTON = "[data-testid='wcl-buttonLink']:has-text('Show more matches')"
HALFTIME_SCORE = (
    "[data-testid='wcl-overline-02']:text-is('1st Half')"
    " >> xpath=following-sibling::span[1]"
)

RESULTS_NAME = "results.html"

# Maximum time (milliseconds) to wait for the table rows on the standings page.
STANDINGS_WAIT_MS = 15000

# Number of passes for the match pages that did not load.
HALFTIME_PASSES = 3

# Write a progress line after this number of match pages.
HALFTIME_PROGRESS_INTERVAL = 15

# Maximum time (milliseconds) to wait for the halftime score on a match page.
HALFTIME_WAIT_MS = 15000

# Extra time (milliseconds) to wait for the halftime score after the kick-off
# time is on the page. Measured on 50 match pages (Ghana, 2023/2024 and
# 2010/2011): the kick-off time appeared after 0.05 to 0.5 seconds. When a
# halftime score existed (24 pages), it appeared 0.9 to 2.0 seconds after the
# kick-off time (median 1.1, p95 1.6). 5 seconds is 2.5 times the maximum.
HALFTIME_AFTER_KICKOFF_MS = 5000

# Soccerway has no halftime scores for most old seasons. If this number of
# loaded match pages of a season has no halftime score (and no page has one),
# the adapter waits only for the kick-off time on the other pages of the
# season. Each page then takes approximately 3 seconds, not 17.
NO_HALFTIME_SAMPLE = 20

# Pause (seconds) between two match pages. This decreases the load on the site.
DEFAULT_DELAY = (1.0, 2.0)


class SoccerwayAdapter:
    """
    Get and parse Soccerway pages for one league season.

    Use the adapter as an async context manager. The context manager
    starts the browser and makes sure that the browser stops.

    Attributes:
        name:          The source name, 'soccerway'.
        network_errors: The number of page loads that failed with a
                        network error or a timeout during the last fetch.
        missing_halftime: The URLs of the match pages that had no halftime
                          score after the last fetch: the pages that loaded
                          without a halftime score and the pages that did
                          not load.
        missing_standings: The URLs of the standings pages that the last
                          fetch could not get (no table rows or a network
                          error), and the URLs of the stored pages that
                          parse_tables could not read. The run does not
                          fail for these pages.
    """

    name = SOURCE_NAME

    def __init__(
        self,
        logger: PipelineLogger,
        headless: bool = True,
        delay: tuple[float, float] = DEFAULT_DELAY,
        browser: Browser | None = None,
    ) -> None:
        """
        Args:
            logger:   The pipeline logger.
            headless: Run the browser without a window. Use False to see it.
            delay:    The minimum and maximum pause between two match pages.
                      The tests use (0, 0).
            browser:  Optional open Playwright browser to reuse. When given,
                      this adapter does not launch or close the browser.
        """
        self.logger = logger
        self.headless = headless
        self.delay = delay
        self.network_errors = 0
        self.missing_halftime: list[str] = []
        self.missing_standings: list[str] = []
        # The halftime counts of the match pages that loaded in this fetch.
        self._with_halftime = 0
        self._without_halftime: list[str] = []
        self._playwright: Playwright | None = None
        self._browser: Browser | None = browser
        self._owns_browser = browser is None
        # The parsed match pages, by sha256. A real match page has approximately
        # 450 KB of HTML and takes approximately 150 ms to parse. fetch and
        # parse both read the match pages, thus the cache prevents a second
        # parse. The sha256 identifies the content, thus the cache is safe.
        # Cleared at the start of each fetch() and after parse() finishes.
        self._match_pages: dict[str, MatchPage] = {}

    async def __aenter__(self) -> "SoccerwayAdapter":
        if self._browser is None:
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=self.headless
            )
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._owns_browser:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None
            if self._playwright is not None:
                await self._playwright.stop()
                self._playwright = None

    # -----------------------------------------------------------------------
    # Step 1: discover_seasons
    # -----------------------------------------------------------------------

    async def discover_seasons(self, league: LeagueConfig) -> list[SeasonRecord]:
        """Return the seasons of the league in the Soccerway archive."""
        async with SeasonDiscoverer(
            league, self.logger, self.headless, browser=self._browser
        ) as discoverer:
            return await discoverer.discover()

    # -----------------------------------------------------------------------
    # Step 2: fetch
    # -----------------------------------------------------------------------

    async def fetch(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        store: RawStore,
        refresh: bool = False,
    ) -> list[RawDocument]:
        """
        Get the pages of one season and keep them in the store.

        The pages are the results page, the standings page and (if the
        league needs halftime scores) the match pages. A missing standings
        page does not stop the run: see missing_standings.

        Args:
            league:  The league configuration.
            season:  The season. It must have a results URL.
            store:   The raw store for this season.
            refresh: If True, get all pages again. If False, use the
                     complete pages that the store has.

        Returns:
            All documents in the store.

        Raises:
            RuntimeError: The adapter is not in an `async with` block.
            ValueError: The season has no URL.
        """
        if self._browser is None:
            raise RuntimeError("Use 'async with SoccerwayAdapter(...)' before fetch().")
        if not season.url:
            raise ValueError(f"Season {season.season} has no URL.")

        self.network_errors = 0
        self.missing_halftime = []
        self.missing_standings = []
        self._with_halftime = 0
        self._without_halftime = []
        self._match_pages.clear()
        timezone = league.timezone

        # Show dates and kick-off times in the local timezone of the league.
        page = await self._browser.new_page(timezone_id=timezone)
        try:
            results = await self._fetch_results_page(
                page, season.url, store, timezone, refresh
            )
            await self._fetch_standings_page(
                page, standings_url(season.url), store, timezone, refresh
            )
            if league.fetch_halftime:
                targets = self._match_page_targets(league, season, store.load(results))
                pending = [
                    t
                    for t in targets
                    if refresh or not self._is_complete(store, t[1], timezone)
                ]
                self.logger.log(
                    f"Match pages: {len(targets)} needed, "
                    f"{len(targets) - len(pending)} complete in the raw store, "
                    f"{len(pending)} to get"
                )
                for pass_num in range(1, HALFTIME_PASSES + 1):
                    if not pending:
                        break
                    if pass_num > 1:
                        await asyncio.sleep(3 if self.delay[1] > 0 else 0)
                    pending = await self._fetch_match_pages(
                        page, store, pending, timezone, pass_num
                    )
                self.missing_halftime = self._without_halftime + [
                    url for _, url in pending
                ]
        finally:
            await page.close()

        return store.documents()

    def parse_tables(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        documents: list[RawDocument],
        store: RawStore,
    ) -> list[SourceTableRow]:
        """
        Read the final tables from the stored standings page.

        The stage of a table with no name is the league name. A season
        with no stored standings page gives an empty list. If one row is
        not readable, the function writes a warning, adds the URL to
        missing_standings and gives an empty list: a partial table must
        never be loaded. The matches of the run still load.
        """
        if not season.url:
            return []
        url = standings_url(season.url)
        document = next((d for d in documents if d.url == url), None)
        if document is None:
            return []
        try:
            return parse_standings_page(
                store.load(document),
                league_code=league.code,
                season=season.season,
                default_stage=league.name,
            )
        except ValueError as e:
            self.logger.log(
                f"Standings page not read, no table for this run: {e}",
                level="WARNING",
            )
            self.missing_standings.append(url)
            return []

    async def _fetch_results_page(
        self,
        page: Page,
        url: str,
        store: RawStore,
        timezone: str,
        refresh: bool,
    ) -> RawDocument:
        """Return the stored results page. Get it if the store does not have it."""
        stored = store.get(url)
        if stored is not None and not refresh and store.has(url, timezone):
            self.logger.log("Results page: complete in the raw store")
            return stored

        self.logger.log(f"Loading: {url}")
        await page.goto(url, timeout=60000)
        await page.wait_for_load_state("networkidle")
        await self._load_all_matches(page)
        return store.save(url, RESULTS_NAME, await page.content(), timezone)

    async def _fetch_standings_page(
        self,
        page: Page,
        url: str,
        store: RawStore,
        timezone: str,
        refresh: bool,
    ) -> None:
        """
        Get the standings page and keep it in the store.

        Soccerway redirects the page to another address. The store key is
        the address that standings_url gives, not the redirected address.
        If the table rows do not come, the function writes a warning, does
        not keep the page, and adds the URL to missing_standings.
        """
        if not refresh and store.has(url, timezone):
            self.logger.log("Standings page: complete in the raw store")
            return

        self.logger.log(f"Loading: {url}")
        try:
            await page.goto(url, timeout=60000)
            await page.wait_for_selector(STANDINGS_ROW, timeout=STANDINGS_WAIT_MS)
        except PlaywrightTimeoutError:
            self.logger.log(f"Standings page has no table rows: {url}", level="WARNING")
            self.missing_standings.append(url)
            return
        except Exception as e:
            if "timeout" in str(e).lower() or "network" in str(e).lower():
                self.network_errors += 1
            self.logger.log(f"Standings page failed: {url}: {e}", level="WARNING")
            self.missing_standings.append(url)
            return
        store.save(url, STANDINGS_NAME, await page.content(), timezone)

    async def _load_all_matches(self, page: Page) -> None:
        """Click 'Show more matches' until all matches are on the page."""
        clicks = 0
        rows = page.locator(MATCH_ROW)
        while True:
            try:
                button = page.locator(SHOW_MORE_BUTTON)
                if await button.count() == 0:
                    break
                before = await rows.count()
                await button.first.scroll_into_view_if_needed()
                await self._pause()
                await button.first.click()
                clicks += 1
                await self._pause(2)
                # Stop if the button stays on the page but gives no new rows.
                if await rows.count() <= before:
                    self.logger.log(
                        "'Show more' click loaded no new matches; stopping",
                        level="WARNING",
                    )
                    break
            except Exception as e:
                self.logger.log(f"Error clicking show more: {e}", level="INFO")
                break
        self.logger.log(
            f"Loaded {await rows.count()} matches ({clicks} clicks)", level="SUCCESS"
        )

    def _match_page_targets(
        self, league: LeagueConfig, season: SeasonRecord, results_html: str
    ) -> list[tuple[str, str]]:
        """
        Return (match_id, url) for each match page that the pipeline needs.

        The pipeline needs the match page of each match that has a URL and
        is not awarded. An awarded match has no halftime score.
        """
        targets = []
        for row in parse_results_page(results_html):
            if not row.url:
                continue
            match = self._to_source_match(league, season, row, None, ())
            if match is not None and match.status is not MatchStatus.AWARDED:
                targets.append((row.match_id, row.url))
        return targets

    def _is_complete(self, store: RawStore, url: str, timezone: str) -> bool:
        """
        Return True if the store has the match page and the page loaded.

        A page loaded if it has a halftime score or a kick-off time. A page
        that loaded without a halftime score is complete: the source has no
        halftime score for the match. fetch(refresh=True) gets all pages again.
        """
        document = store.get(url)
        if document is None or not store.has(url, timezone):
            return False
        try:
            match_page = self._match_page(store, document)
        except RawStoreError:
            return False
        return match_page.halftime is not None or match_page.kickoff is not None

    def _season_has_no_halftime(self) -> bool:
        """Return True if the loaded pages show that the season has no halftime."""
        return (
            self._with_halftime == 0
            and len(self._without_halftime) >= NO_HALFTIME_SAMPLE
        )

    def _match_page(self, store: RawStore, document: RawDocument) -> MatchPage:
        """Return the parsed match page. Parse each page content one time only."""
        page = self._match_pages.get(document.sha256)
        if page is None:
            page = parse_match_page(store.load(document))
            self._match_pages[document.sha256] = page
        return page

    async def _fetch_match_pages(
        self,
        page: Page,
        store: RawStore,
        targets: list[tuple[str, str]],
        timezone: str,
        pass_num: int,
    ) -> list[tuple[str, str]]:
        """
        Get the match pages and keep them in the store.

        The function keeps a page also if it has no halftime score, because
        the page can contain the kick-off time. A page that loaded (it has a
        halftime score or a kick-off time) is not tried again. A page that
        did not load is tried again in the next pass.

        The function waits for the kick-off time, then for the halftime score
        for HALFTIME_AFTER_KICKOFF_MS. When the first NO_HALFTIME_SAMPLE
        loaded pages of the season have no halftime score, the function waits
        only for the kick-off time on the other pages.

        Returns:
            The targets that did not load in this pass.
        """
        pending = []
        total = len(targets)
        for count, (match_id, url) in enumerate(targets, 1):
            try:
                await self._pause()
                # Do not wait for the full page load. Ads and trackers can keep
                # the page busy for more than 30 seconds.
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await self._wait_for_page(page)
                document = store.save(
                    url, f"matches/{match_id}.html", await page.content(), timezone
                )
                match_page = self._match_page(store, document)
                if match_page.halftime is not None:
                    self._with_halftime += 1
                elif match_page.kickoff is not None:
                    had_halftime_wait = not self._season_has_no_halftime()
                    self._without_halftime.append(url)
                    if had_halftime_wait and self._season_has_no_halftime():
                        self.logger.log(
                            f"No halftime score in the first {NO_HALFTIME_SAMPLE} "
                            "match pages: the source has no halftime scores for "
                            "this season. Wait only for the kick-off time."
                        )
                else:
                    pending.append((match_id, url))
            except Exception as e:
                if "timeout" in str(e).lower() or "network" in str(e).lower():
                    self.network_errors += 1
                pending.append((match_id, url))

            # Show progress at each interval and at the last page.
            if count % HALFTIME_PROGRESS_INTERVAL == 0 or count == total:
                self.logger.log(
                    f"Halftime pass {pass_num}: {count}/{total} matches done, "
                    f"{len(pending)} failed"
                )
        return pending

    async def _wait_for_page(self, page: Page) -> None:
        """
        Wait until the match page shows its content.

        The kick-off time shows that the page loaded. Then the halftime score
        gets only HALFTIME_AFTER_KICKOFF_MS more, because it appears soon
        after the kick-off time or not at all. When the season has no
        halftime scores, the function does not wait for the halftime score.
        When the kick-off time does not appear, the function waits for the
        halftime score for HALFTIME_WAIT_MS.
        """
        try:
            await page.locator(KICKOFF_TIME).first.wait_for(timeout=HALFTIME_WAIT_MS)
        except PlaywrightTimeoutError:
            try:
                await page.locator(HALFTIME_SCORE).first.wait_for(
                    timeout=HALFTIME_WAIT_MS
                )
            except PlaywrightTimeoutError:
                pass
            return
        if self._season_has_no_halftime():
            return
        try:
            await page.locator(HALFTIME_SCORE).first.wait_for(
                timeout=HALFTIME_AFTER_KICKOFF_MS
            )
        except PlaywrightTimeoutError:
            pass

    async def _pause(self, factor: float = 1) -> None:
        low, high = self.delay
        if high > 0:
            # Non-cryptographic jitter to space out page loads politely.
            await asyncio.sleep(random.uniform(low * factor, high * factor))  # noqa: S311

    # -----------------------------------------------------------------------
    # Step 3: parse
    # -----------------------------------------------------------------------

    def parse(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        documents: list[RawDocument],
        store: RawStore,
    ) -> list[SourceMatch]:
        """
        Read the stored pages and return one SourceMatch for each match.

        The function uses the match pages only if the league has
        fetch_halftime: true. A row that does not give a valid SourceMatch
        is not included. The log shows the row.

        Raises:
            ValueError: The documents do not contain the results page.
        """
        try:
            by_url = {document.url: document for document in documents}
            results = by_url.get(season.url or "")
            if results is None:
                raise ValueError(f"No stored results page for {season.season}.")

            rows = parse_results_page(store.load(results))
            rows_by_stage: dict[str, list[ResultRow]] = {}
            for row in rows:
                rows_by_stage.setdefault(row.stage, []).append(row)

            pages: list[MatchPage | None] = []
            row_raw_docs: list[tuple[str, ...]] = []
            kickoffs: dict[str, date] = {}
            for row in rows:
                page = None
                raw_documents: tuple[str, ...] = (results.sha256,)
                match_document = by_url.get(row.url or "")
                if league.fetch_halftime and match_document is not None:
                    page = self._match_page(store, match_document)
                    raw_documents += (match_document.sha256,)
                    if page.kickoff is not None:
                        kickoffs[row.match_id] = page.kickoff.date()
                pages.append(page)
                row_raw_docs.append(raw_documents)

            windows = {
                stage: stage_date_window(stage_rows, season.season, kickoffs=kickoffs)
                for stage, stage_rows in rows_by_stage.items()
            }

            matches = []
            # Keep the last seen date per stage as fallback when no stage window applies.
            near_by_stage: dict[str, date | None] = {}
            for row, page, raw_documents in zip(rows, pages, row_raw_docs, strict=True):
                match = self._to_source_match(
                    league,
                    season,
                    row,
                    page,
                    raw_documents,
                    near_by_stage.get(row.stage),
                    date_window=windows[row.stage],
                )
                if match is not None and match.match_date is not None:
                    near_by_stage[row.stage] = match.match_date
                if match is None:
                    self.logger.log(
                        f"Skipping unparseable match row {row.match_id}",
                        level="WARNING",
                    )
                    continue
                matches.append(match)
            return fix_stage_explicit_year_typos(matches, season.season)
        finally:
            self._match_pages.clear()

    def _to_source_match(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        row: ResultRow,
        page: MatchPage | None,
        raw_documents: tuple[str, ...],
        near: date | None = None,
        *,
        date_window: tuple[int, int] | None = None,
    ) -> SourceMatch | None:
        """Call to_source_match. Return None if the data breaks a rule."""
        try:
            return to_source_match(
                row,
                page,
                league_code=league.code,
                season=season.season,
                timezone=league.timezone,
                raw_documents=raw_documents,
                near=near,
                date_window=date_window,
            )
        except ValidationError as e:
            self.logger.log(
                f"Match row {row.match_id} breaks a SourceMatch rule: "
                f"{e.errors()[0]['msg']}",
                level="WARNING",
            )
            return None
