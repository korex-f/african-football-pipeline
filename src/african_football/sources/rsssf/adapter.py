"""
adapter.py: the RSSSF source adapter (roadmap step 4).

RSSSF (https://www.rsssf.org/) has tables and results of many African
leagues, also for old seasons that Soccerway does not have. The pages are
static HTML, thus the adapter uses plain HTTP, not a browser.

    1. discover_seasons: read the list of champions of the league
                         (rsssf_index in leagues.yaml), and give one
                         SeasonRecord for each season page.
    2. fetch:            get the season page into the raw store. A page that
                         the store has is not fetched again.
    3. parse:            read the matches of the top league from the stored
                         page (parser.py). The lines that the parser could
                         not read are in `problems`, and in the log.
    4. parse_tables:     read the final tables of the top league (tables.py).
                         It is a method of the SourceAdapter Protocol
                         (decision 38).

The season labels come from season_label(), thus a season has the same label
as from Soccerway (decision 20). The text of the link gives the years, not
the file name (decision 21). The list can give a season over two years by
its last year ('2018' for the page 'Botswana 2017/18'). Then the title of
the page gives the label '2017/2018' (decision 54).

The RSSSF pages are the work of their authors. Each page names them. The
licence of the pages permits copies if the authors are acknowledged.
"""

import asyncio
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from urllib.parse import urldefrag, urljoin

from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import (
    SeasonRecord,
    SeasonStatus,
    season_label,
)
from african_football.models.source_match import SourceMatch
from african_football.models.source_table import SourceTableRow
from african_football.sources.base import RawDocument
from african_football.sources.raw_store import RawStore
from african_football.sources.rsssf.competitions import (
    LeagueChoice,
    anchored_page,
    choose_league,
    split_competitions,
)
from african_football.sources.rsssf.http import BASE_URL, RsssfHttp
from african_football.sources.rsssf.index import (
    IndexEntry,
    parse_index,
    select_section,
)
from african_football.sources.rsssf.parser import (
    parse_page,
    swap_teams,
    title_years,
)
from african_football.sources.rsssf.tables import parse_tables
from african_football.utils.logger import PipelineLogger

# A champion text that tells that the season had no champion. The page of
# such a season can have results, but the season did not finish.
_NO_WINNER = re.compile(
    r"^(abandoned|not finished|not held|cancell?ed|annulled|void)\b",
    re.IGNORECASE,
)


class RsssfConfigError(Exception):
    """The configuration of a league or a season does not permit an RSSSF step."""


class RsssfAdapter:
    """
    The SourceAdapter for RSSSF.

    The adapter needs no browser, thus it is not a context manager. http can
    be replaced in the tests. today gives the date for the ONGOING status,
    and can also be replaced in the tests. raw_root is the root folder of
    the raw store: discover_seasons() keeps there the pages that it reads
    for their titles, and fetch() then finds them. Without raw_root, the
    pages are not kept.
    """

    name = "rsssf"

    def __init__(
        self,
        logger: PipelineLogger,
        http: RsssfHttp | None = None,
        today: date | None = None,
        raw_root: Path | None = None,
    ) -> None:
        self.logger = logger
        self.http = http or RsssfHttp()
        self.today = today or date.today()
        self.raw_root = raw_root
        # The problems of the last parse(), for example the lines that look
        # like a result but that the parser could not read.
        self.problems: list[str] = []
        # The league choice of the last parse() (decision 24).
        self.league_choice: LeagueChoice | None = None

    async def discover_seasons(
        self,
        league: LeagueConfig,
        *,
        only_labels: set[str] | None = None,
        done_labels: set[str] | None = None,
    ) -> list[SeasonRecord]:
        """Give the seasons of the league that RSSSF has, oldest first.

        Only seasons with a page are in the result. An ONGOING season (no
        champion, and the season is not over) is not in the result.

        The list can give a season over two years by its last year. Thus
        for each season with one year that has a champion, the adapter reads
        the title of the page (decision 54). If the adapter cannot get the
        page, the season is not in the result: with the label of the list,
        the season could get a second row in the database.

        When ``only_labels`` is given (for example ``--season``), entries whose
        candidate labels are not requested are skipped without fetching their
        pages. When ``done_labels`` is given, past seasons already present in
        ``done_labels`` reuse their known label without fetching the page.
        """
        if not league.rsssf_index:
            raise RsssfConfigError(f"League '{league.code}' has no rsssf_index")
        index_url = urljoin(BASE_URL, league.rsssf_index)
        page = await asyncio.to_thread(self.http.get, index_url)

        entries = select_section(parse_index(page), league.rsssf_section)
        if not entries:
            raise RsssfConfigError(
                f"{index_url}: no season lines in the section {league.rsssf_section!r}"
            )

        seasons: dict[str, SeasonRecord] = {}
        for entry in entries:
            record = self._season_record(entry, index_url, league.rsssf_labels)
            if record is None:
                continue
            needs_title = self._needs_title(record)
            two_years = (
                season_label(record.end_year - 1, record.end_year)
                if needs_title
                else None
            )
            if only_labels is not None:
                candidates = {record.season}
                if two_years is not None:
                    candidates.add(two_years)
                if not (candidates & only_labels):
                    continue
            if needs_title:
                if (
                    done_labels is not None
                    and record.end_year < self.today.year
                    and two_years is not None
                    and two_years in done_labels
                ):
                    record = replace(
                        record,
                        season=two_years,
                        start_year=record.end_year - 1,
                    )
                elif (
                    done_labels is not None
                    and record.end_year < self.today.year
                    and record.season in done_labels
                ):
                    pass
                else:
                    try:
                        record = await self._title_record(record, league)
                    except Exception as e:
                        self.logger.log(
                            f"RSSSF: season {record.season}: cannot read the title "
                            f"of {record.url}, thus the season is not used: {e}",
                            level="WARNING",
                        )
                        continue
            if record.season in seasons:
                self.logger.log(
                    f"RSSSF: season {record.season} is in the list two times; "
                    f"the adapter keeps the first ({seasons[record.season].url})",
                    level="WARNING",
                )
                continue
            seasons[record.season] = record
        return sorted(seasons.values(), key=lambda s: (s.start_year, s.end_year))

    async def fetch(
        self, league: LeagueConfig, season: SeasonRecord, store: RawStore
    ) -> list[RawDocument]:
        """Get the season page into the raw store, and give its document.

        The page is stored without the anchor of the season URL: the page is
        the same for all its anchors. The parser gets the anchor from
        season.url.
        """
        if not season.url:
            raise RsssfConfigError(f"Season {season.season} has no RSSSF page")
        page_url, _anchor = urldefrag(season.url)

        if store.has(page_url, league.timezone):
            document = store.get(page_url)
            if document is None:
                raise RuntimeError(f"RawStore has {page_url} but get() returned None")
            return [document]

        self.logger.log(f"RSSSF: get {page_url}")
        page = await asyncio.to_thread(self.http.get, page_url)
        name = page_url.rsplit("/", 1)[-1]
        return [store.save(page_url, name, page, league.timezone)]

    def parse(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        documents: list[RawDocument],
        store: RawStore,
    ) -> list[SourceMatch]:
        """Read the matches of the top league from the season page.

        The page is the first document. For a page with many seasons, the
        anchor of season.url selects the part of the season.
        """
        if not documents:
            raise RsssfConfigError(f"Season {season.season}: no stored page")
        if not season.url:
            raise RsssfConfigError(f"Season {season.season} has no RSSSF page")
        document = documents[0]
        _page_url, anchor = urldefrag(season.url)
        page = store.load(document)
        self._log_league_choice(page, anchor, league, season)
        matches, self.problems = parse_page(
            page,
            league_code=league.code,
            season=season.season,
            start_year=season.start_year,
            end_year=season.end_year,
            timezone=league.timezone,
            source_url=season.url,
            raw_documents=(document.sha256,),
            anchor=anchor,
            league_pattern=league.rsssf_league,
        )
        matches, swap_problems = swap_teams(
            matches, league.swapped_matches.get(season.season, ())
        )
        self.problems = self.problems + swap_problems
        for problem in self.problems:
            self.logger.log(f"RSSSF {season.season}: {problem}", level="WARNING")
        return matches

    def parse_tables(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        documents: list[RawDocument],
        store: RawStore,
    ) -> list[SourceTableRow]:
        """Read the final tables of the top league from the season page.

        The problems (rows that were not read) are added to `problems`, and
        written to the log.
        """
        if not documents:
            raise RsssfConfigError(f"Season {season.season}: no stored page")
        if not season.url:
            raise RsssfConfigError(f"Season {season.season} has no RSSSF page")
        _page_url, anchor = urldefrag(season.url)
        rows, problems = parse_tables(
            store.load(documents[0]),
            league_code=league.code,
            season=season.season,
            anchor=anchor,
            league_pattern=league.rsssf_league,
        )
        self.problems = self.problems + problems
        for problem in problems:
            self.logger.log(f"RSSSF {season.season}: {problem}", level="WARNING")
        return rows

    def _log_league_choice(
        self, page: str, anchor: str, league: LeagueConfig, season: SeasonRecord
    ) -> None:
        """Write the competition that choose_league() took, why, and the
        other competitions, to the log (decision 24). Thus a wrong choice is
        visible, and rsssf_league in leagues.yaml can correct it."""
        anchored = anchored_page(page, anchor, league.rsssf_league)
        if anchored is None:
            return
        part, pattern = anchored
        self.league_choice = choose_league(split_competitions(part), pattern)
        name = (
            self.league_choice.competition.name
            if self.league_choice.competition
            else "no league"
        )
        others = "; ".join(self.league_choice.alternatives) or "none"
        self.logger.log(
            f"RSSSF {season.season}: league {name!r} ({self.league_choice.reason}); "
            f"other competitions: {others}"
        )

    def _needs_title(self, record: SeasonRecord) -> bool:
        """Tell if the page title can give the season another label.

        Only a season with one year, a champion and a page of its own: a
        page with an anchor has many seasons, and its title gives no season
        (decision 53). A label of rsssf_labels has two years, thus the
        adapter does not read its title.
        """
        return (
            record.start_year == record.end_year
            and record.is_scrapeable()
            and record.url is not None
            and not urldefrag(record.url)[1]
        )

    async def _title_record(
        self, record: SeasonRecord, league: LeagueConfig
    ) -> SeasonRecord:
        """Give the record with the label of the page title (decision 54).

        The label changes only if the title gives the year before and the
        year of the label: '2018' with the title 'Botswana 2017/18' gives
        '2017/2018'. Another title (one year, or other years) does not
        change the label.

        The page comes from the raw store if the store has it (in the folder
        of one of the two labels). Else the adapter gets the page and keeps
        it in the folder of the label that the title gives.
        """
        if record.url is None:
            raise RsssfConfigError(f"Season {record.season} has no RSSSF URL")
        page_url = urldefrag(record.url)[0]
        year = record.end_year
        two_years = season_label(year - 1, year)

        page = None
        if self.raw_root is not None:
            for label in (two_years, record.season):
                store = RawStore(self.raw_root, self.name, league.code, label)
                document = store.get(page_url)
                if document is not None and store.has(page_url, league.timezone):
                    page = store.load(document)
                    break
        fetched = page is None
        if page is None:
            self.logger.log(f"RSSSF: get {page_url} (for the title)")
            page = await asyncio.to_thread(self.http.get, page_url)

        years = title_years(page)
        label = two_years if years == (year - 1, year) else record.season
        if fetched and self.raw_root is not None:
            store = RawStore(self.raw_root, self.name, league.code, label)
            store.save(page_url, page_url.rsplit("/", 1)[-1], page, league.timezone)
        if label == record.season:
            return record
        self.logger.log(
            f"RSSSF: season {record.season} is {label} (title of {page_url})"
        )
        return SeasonRecord(
            season=label,
            start_year=year - 1,
            end_year=year,
            status=record.status,
            url=record.url,
            champion=record.champion,
        )

    def _season_record(
        self,
        entry: IndexEntry,
        index_url: str,
        labels: dict[str, str] | None = None,
    ) -> SeasonRecord | None:
        """Make a SeasonRecord from a line of the list, or give None.

        labels: the rsssf_labels of leagues.yaml. A label of the list that
        is in it gives the season its second label and years (decision 53).
        """
        label = season_label(entry.start_year, entry.end_year)
        if labels and label in labels:
            label = labels[label]
            start_year = int(label[:4])
            end_year = int(label[-4:])
        else:
            start_year, end_year = entry.start_year, entry.end_year
        champion = entry.champion
        if champion is not None and _NO_WINNER.match(champion):
            status = SeasonStatus.NO_WINNER
            champion = None
        elif champion is not None:
            status = SeasonStatus.COMPLETED
        elif end_year >= self.today.year:
            # No champion yet, and the season is not over.
            return None
        else:
            status = SeasonStatus.NO_WINNER

        return SeasonRecord(
            season=label,
            start_year=start_year,
            end_year=end_year,
            status=status,
            url=urljoin(index_url, entry.href),
            champion=champion,
        )
