"""
adapter.py: the Global Sports Archive (GSA) source adapter.

The adapter follows the SourceAdapter protocol:

    1. discover_seasons: read the competition page and return available
                         seasons from the page and its season dropdown.
    2. fetch:            store the competition page, each gameweek widget
                         response, and (when league.fetch_halftime is True)
                         match detail pages in RawStore.
    3. parse:            read stored gameweek documents (or the competition
                         page if no gameweek documents exist) into
                         deduplicated SourceMatch records with optional
                         halftime enrichment.
    4. parse_tables:     read standings from the stored competition page
                         into SourceTableRow records.
"""

import asyncio
import re
from datetime import date
from urllib.parse import urljoin

from african_football.config.config_loader import parse_season_label
from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.models.source_table import SourceTableRow
from african_football.sources.base import RawDocument
from african_football.sources.gsa.http import BASE_URL, GsaHttp, GsaPageNotFound
from african_football.sources.gsa.parser import (
    SOURCE_NAME,
    fix_round_year_typos,
    parse_competition_meta,
    parse_halftime,
    parse_matches,
    parse_standings,
)
from african_football.sources.raw_store import RawStore
from african_football.utils.logger import PipelineLogger

COMPETITION_NAME = "competition.html"
COMPETITION_PATH = f"{COMPETITION_NAME}.gz"
GAMEWEEK_ENDPOINT = urljoin(BASE_URL, "en/widget/match_competition_round_gameweek")

_GAMEWEEK_PATH_RE = re.compile(r"^gameweeks/(\d+)_[^/]+\.html\.gz$")
_SAFE_KEY_RE = re.compile(r"[^A-Za-z0-9_-]+")


class GsaConfigError(Exception):
    """The configuration of a league or a season does not allow a GSA step."""


class GsaAdapter:
    """The SourceAdapter for Global Sports Archive."""

    name = SOURCE_NAME

    def __init__(
        self,
        logger: PipelineLogger,
        http: GsaHttp | None = None,
        today: date | None = None,
    ) -> None:
        self.logger = logger
        self.http = http or GsaHttp()
        self.today = today or date.today()

    async def discover_seasons(self, league: LeagueConfig) -> list[SeasonRecord]:
        """Return available seasons from league.gsa_url, oldest first.

        Returns an empty list when league.gsa_url is None. Seasons whose
        end_year is greater than today.year receive SeasonStatus.ONGOING;
        earlier seasons receive SeasonStatus.COMPLETED.
        """
        if league.gsa_url is None:
            return []

        html = await asyncio.to_thread(self.http.get, league.gsa_url)
        meta = parse_competition_meta(html)
        seasons: dict[str, SeasonRecord] = {}

        if meta.current_season is not None:
            record = self._make_season_record(meta.current_season, league.gsa_url)
            if record is not None:
                seasons[record.season] = record

        for link in meta.seasons:
            if link.label in seasons:
                continue
            record = self._make_season_record(link.label, link.url)
            if record is not None:
                seasons[record.season] = record

        return sorted(seasons.values(), key=lambda s: (s.start_year, s.end_year))

    async def fetch(
        self, league: LeagueConfig, season: SeasonRecord, store: RawStore
    ) -> list[RawDocument]:
        """Fetch competition, gameweek, and optional match detail pages.

        Cached pages in store are reused without network requests. Match
        detail pages are fetched only when league.fetch_halftime is True.
        """
        if not season.url:
            raise GsaConfigError(f"Season {season.season} has no GSA URL")

        documents: list[RawDocument] = []
        comp_doc, comp_html = await self._fetch_get(
            season.url, COMPETITION_NAME, league.timezone, store
        )
        documents.append(comp_doc)

        meta = parse_competition_meta(comp_html)
        match_sources: list[tuple[str, str]] = []

        if meta.competition_id and meta.round_key and meta.weeks:
            ordered_weeks = sorted(meta.weeks.items(), key=lambda item: item[1])
            for sub_round_key, week_num in ordered_weeks:
                gw_url = (
                    f"{GAMEWEEK_ENDPOINT}?competitionId={meta.competition_id}"
                    f"&roundKey={meta.round_key}&activeSubRoundKey={sub_round_key}"
                )
                safe_key = _SAFE_KEY_RE.sub("_", sub_round_key)
                gw_name = f"gameweeks/{week_num:02d}_{safe_key}.html"
                payload = {
                    "sport": meta.sport,
                    "roundKey": meta.round_key,
                    "activeSubRoundKey": sub_round_key,
                    "competitionId": meta.competition_id,
                    "user_timezone": league.timezone,
                }
                gw_doc, gw_html = await self._fetch_post(
                    GAMEWEEK_ENDPOINT,
                    gw_url,
                    gw_name,
                    payload,
                    league.timezone,
                    store,
                )
                documents.append(gw_doc)
                if league.fetch_halftime:
                    match_sources.append((gw_url, gw_html))
        elif league.fetch_halftime:
            match_sources.append((season.url, comp_html))

        if league.fetch_halftime:
            seen_match_ids: set[str] = set()
            for source_url, page_html in match_sources:
                parsed = parse_matches(
                    page_html,
                    league_code=league.code,
                    season=season.season,
                    timezone=league.timezone,
                    source_url=source_url,
                    stage=meta.stage,
                )
                for match in parsed:
                    if match.status is not MatchStatus.PLAYED or not match.source_url:
                        continue
                    match_id = match.source_match_id.removeprefix(f"{SOURCE_NAME}:")
                    if match_id in seen_match_ids:
                        continue
                    if "/match/" not in match.source_url:
                        continue
                    seen_match_ids.add(match_id)
                    safe_id = _SAFE_KEY_RE.sub("_", match_id)
                    try:
                        match_doc, _ = await self._fetch_get(
                            match.source_url,
                            f"matches/{safe_id}.html",
                            league.timezone,
                            store,
                        )
                        documents.append(match_doc)
                    except GsaPageNotFound:
                        self.logger.log(
                            f"GSA {season.season}: match page not found: "
                            f"{match.source_url}",
                            level="WARNING",
                        )

        return documents

    def parse(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        documents: list[RawDocument],
        store: RawStore,
    ) -> list[SourceMatch]:
        """Parse stored GSA documents into deduplicated SourceMatch records."""
        if not documents:
            raise GsaConfigError(f"Season {season.season}: no stored page")

        comp_doc = next((d for d in documents if d.path == COMPETITION_PATH), None)
        gw_docs = [d for d in documents if d.path.startswith("gameweeks/")]
        match_docs = [d for d in documents if d.path.startswith("matches/")]

        stage: str | None = None
        if comp_doc is not None:
            meta = parse_competition_meta(store.load(comp_doc))
            stage = meta.stage

        halftime_by_id: dict[str, tuple[int, int, str]] = {}
        for match_doc in match_docs:
            ht = parse_halftime(store.load(match_doc))
            if ht is None:
                continue
            match_id = match_doc.path.removeprefix("matches/").removesuffix(".html.gz")
            halftime_by_id[f"{SOURCE_NAME}:{match_id}"] = (
                ht[0],
                ht[1],
                match_doc.sha256,
            )

        parse_targets = gw_docs if gw_docs else ([comp_doc] if comp_doc else [])
        matches_by_id: dict[str, SourceMatch] = {}

        for doc in parse_targets:
            round_match = _GAMEWEEK_PATH_RE.match(doc.path)
            round_number = int(round_match.group(1)) if round_match else None
            round_name = f"Round {round_number}" if round_number else None
            parsed = parse_matches(
                store.load(doc),
                league_code=league.code,
                season=season.season,
                timezone=league.timezone,
                source_url=doc.url,
                stage=stage,
                round_name=round_name,
                round_number=round_number,
                raw_documents=(doc.sha256,),
            )
            for match in parsed:
                existing = matches_by_id.get(match.source_match_id)
                if existing is not None:
                    if (
                        existing.status is MatchStatus.PLAYED
                        or match.status is not MatchStatus.PLAYED
                    ):
                        continue
                if (
                    match.status is MatchStatus.PLAYED
                    and match.home_goals is not None
                    and match.source_match_id in halftime_by_id
                ):
                    ht_home, ht_away, ht_sha = halftime_by_id[match.source_match_id]
                    data = match.model_dump()
                    data["ht_home"] = ht_home
                    data["ht_away"] = ht_away
                    data["raw_documents"] = (*match.raw_documents, ht_sha)
                    match = SourceMatch(**data)
                matches_by_id[match.source_match_id] = match

        return fix_round_year_typos(list(matches_by_id.values()), season.season)

    def parse_tables(
        self,
        league: LeagueConfig,
        season: SeasonRecord,
        documents: list[RawDocument],
        store: RawStore,
    ) -> list[SourceTableRow]:
        """Parse standings tables from the stored GSA competition page."""
        comp_doc = next((d for d in documents if d.path == COMPETITION_PATH), None)
        if comp_doc is None:
            return []
        html = store.load(comp_doc)
        meta = parse_competition_meta(html)
        return parse_standings(
            html,
            league_code=league.code,
            season=season.season,
            source_url=comp_doc.url,
            stage=meta.stage,
            raw_documents=(comp_doc.sha256,),
        )

    def _make_season_record(self, label: str, url: str) -> SeasonRecord | None:
        """Build a SeasonRecord from a normalized season label and URL."""
        try:
            start_year, end_year = parse_season_label(label)
        except ValueError:
            return None
        status = (
            SeasonStatus.ONGOING
            if end_year > self.today.year
            else SeasonStatus.COMPLETED
        )
        return SeasonRecord(
            season=label,
            start_year=start_year,
            end_year=end_year,
            status=status,
            url=url,
        )

    async def _fetch_get(
        self, url: str, name: str, timezone: str, store: RawStore
    ) -> tuple[RawDocument, str]:
        """Return a cached document or fetch it via GET and save it."""
        if store.has(url, timezone):
            document = store.get(url)
            if document is None:
                raise RuntimeError(f"RawStore has {url} but get() returned None")
            return document, store.load(document)
        self.logger.log(f"GSA: get {url}")
        html = await asyncio.to_thread(self.http.get, url)
        return store.save(url, name, html, timezone), html

    async def _fetch_post(
        self,
        post_url: str,
        cache_url: str,
        name: str,
        data: dict[str, str],
        timezone: str,
        store: RawStore,
    ) -> tuple[RawDocument, str]:
        """Return a cached document or fetch it via AJAX POST and save it."""
        if store.has(cache_url, timezone):
            document = store.get(cache_url)
            if document is None:
                raise RuntimeError(f"RawStore has {cache_url} but get() returned None")
            return document, store.load(document)
        self.logger.log(f"GSA: post {cache_url}")
        html = await asyncio.to_thread(self.http.post, post_url, data)
        return store.save(cache_url, name, html, timezone), html
