"""
wiki_crosscheck.py — Cross-check football league seasons with Wikipedia.

This standalone CLI tool queries the MediaWiki API on English, French, or
Arabic Wikipedia. It is not part of the automated pipeline.

Two modes are available:
- Search mode (--search): find matching Wikipedia articles and print their
  titles and URLs.
- Page mode (--page): read the parsed HTML and external links of one article,
  check whether the article cites RSSSF (circular source), extract league
  standings tables, and extract N x N home-away results cross-tables.

Usage:
    uv run python tools/wiki_crosscheck.py --search "2020-21 Nigeria Professional Football League"
    uv run python tools/wiki_crosscheck.py --page "2020–21 Nigeria Professional Football League"
    uv run python tools/wiki_crosscheck.py --lang fr --page "Championnat d'Algérie de football 2020-2021" --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterator, Sequence
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, Tag

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

SUPPORTED_LANGS: tuple[str, ...] = ("en", "fr", "ar")
USER_AGENT = (
    "AfricanFootballPipeline/2.0 (https://github.com/korex-f/african-football-pipeline)"
)
DEFAULT_TIMEOUT = 20.0
DEFAULT_SEARCH_LIMIT = 10

_MAX_SPAN = 200

_RSSSF_HOST_RE = re.compile(
    r"(?:^|[/.])rsssf\.(?:org|com)(?:[/:?#]|$)",
    re.IGNORECASE,
)
_RSSSF_TEXT_URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s\"'<>()]*rsssf\.(?:org|com)[^\s\"'<>()]*",
    re.IGNORECASE,
)
_RSSSF_NAME_RE = re.compile(
    r"\brsssf(?:\.(?:org|com))?\b"
    r"|rec\.?\s*sport\.?\s*soccer\s+statistics\s+foundation",
    re.IGNORECASE,
)
_RSSSF_SOURCE_LINE_RE = re.compile(
    r"(?:sources?|المصادر?|المصدر)\s*[:：][^\n]{0,120}\brsssf\b",
    re.IGNORECASE,
)

_DASH_CHARS = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_DASH_TRANSLATION = str.maketrans(dict.fromkeys(_DASH_CHARS, "-"))

_SCORE_RE = re.compile(
    rf"^\s*(\d{{1,2}})\s*[-{_DASH_CHARS}]\s*(\d{{1,2}})"
    r"(?:\s*(?:\*+|\([^)]{1,15}\)))?\s*$"
)
_COMBINED_GOALS_RE = re.compile(
    rf"^\s*(\d{{1,3}})\s*[:\-{_DASH_CHARS}/]\s*(\d{{1,3}})\s*$"
)
_LEADING_INT_RE = re.compile(r"^[+-]?\d+")
_FOOTNOTE_SUP_RE = re.compile(
    r"^\[.*\]$|^(?:note|notes|ref|nb|\*+)\b",
    re.IGNORECASE,
)
_TEAM_STATUS_SUFFIX_RE = re.compile(
    r"\s*\((?:[CRQPOTWA]|هـ|ب)(?:\s*,\s*(?:[CRQPOTWA]|هـ|ب))*\)\s*$"
)
_TRAILING_BRACKET_NOTE_RE = re.compile(r"(?:\s*\[[^\]]{1,12}\])+\s*$")

_IGNORED_CLASSES = frozenset(
    {"navbar", "mw-editsection", "noprint", "reference", "sortkey"}
)

_POSITION_HEADERS = frozenset(
    {
        "pos",
        "#",
        "rank",
        "no",
        "rang",
        "pl",
        "clt",
        "clas",
        "n°",
        "م",
        "المركز",
        "ترتيب",
        "الترتيب",
    }
)
_TEAM_HEADERS = frozenset(
    {
        "team",
        "teams",
        "club",
        "clubs",
        "équipe",
        "equipe",
        "équipes",
        "equipes",
        "الفريق",
        "النادي",
        "فريق",
        "نادي",
    }
)
_EXPLICIT_PLAYED_HEADERS = frozenset(
    {
        "pld",
        "mp",
        "gp",
        "played",
        "j",
        "mj",
        "joués",
        "joues",
        "لعب",
        "ل",
        "مباريات",
    }
)
_WON_HEADERS = frozenset(
    {
        "w",
        "won",
        "wins",
        "g",
        "v",
        "victoires",
        "gagnés",
        "gagnes",
        "ف",
        "فاز",
        "فوز",
    }
)
_EXPLICIT_DRAWN_HEADERS = frozenset(
    {"drw", "drawn", "draws", "n", "nul", "nuls", "تعادل"}
)
_EXPLICIT_LOST_HEADERS = frozenset(
    {
        "l",
        "lost",
        "losses",
        "défaites",
        "defaites",
        "perdus",
        "خ",
        "خسر",
        "خسارة",
        "هـ",
    }
)
_GOALS_FOR_HEADERS = frozenset(
    {
        "gf",
        "f",
        "for",
        "goals for",
        "bp",
        "buts pour",
        "له",
        "أهداف له",
        "سجل",
        "أل",
    }
)
_GOALS_AGAINST_HEADERS = frozenset(
    {
        "ga",
        "a",
        "against",
        "goals against",
        "bc",
        "buts contre",
        "عليه",
        "أهداف عليه",
        "استقبل",
        "أع",
    }
)
_GOALS_COMBINED_HEADERS = frozenset(
    {"goals", "gf-ga", "gf/ga", "f-a", "buts", "الأهداف", "أهداف"}
)
_GOAL_DIFF_HEADERS = frozenset(
    {
        "gd",
        "+/-",
        "+ / -",
        "+-",
        "±",
        "diff",
        "db",
        "goal difference",
        "goal diff",
        "فارق الأهداف",
        "فارق",
        "فأ",
    }
)
_POINTS_HEADERS = frozenset({"pts", "pt", "points", "نقاط", "ن", "النقاط"})
_FRENCH_INDICATOR_HEADERS = frozenset(
    {
        "j",
        "mj",
        "joués",
        "joues",
        "équipe",
        "equipe",
        "équipes",
        "equipes",
        "rang",
        "clt",
        "bp",
        "bc",
    }
)
_NON_TEAM_CROSS_HEADERS = frozenset(
    {
        "date",
        "time",
        "score",
        "scores",
        "result",
        "results",
        "agg",
        "1st leg",
        "2nd leg",
        "leg 1",
        "leg 2",
        "venue",
        "stadium",
        "attendance",
        "round",
        "match",
        "report",
        "notes",
        "qualification",
    }
)


class WikiCrosscheckError(Exception):
    """Base error for Wikipedia cross-check failures."""


class WikiHttpError(WikiCrosscheckError):
    """HTTP, network, or MediaWiki API error."""


class WikiPageNotFoundError(WikiCrosscheckError):
    """Requested Wikipedia article does not exist."""


@dataclass(frozen=True)
class SearchHit:
    """One Wikipedia search result."""

    title: str
    url: str
    pageid: int | None = None
    snippet: str = ""


@dataclass(frozen=True)
class CircularSourceCheck:
    """Result of the RSSSF circular-source inspection."""

    cites_rsssf: bool
    rsssf_urls: list[str]
    rsssf_mentions: list[str]


@dataclass(frozen=True)
class StandingsRow:
    """One team row from a Wikipedia league standings table."""

    position: int
    team: str
    played: int
    won: int | None
    drawn: int | None
    lost: int | None
    goals_for: int | None
    goals_against: int | None
    goal_diff: int | None
    points: int


@dataclass(frozen=True)
class StandingsTable:
    """One league standings table from a Wikipedia article."""

    title: str | None
    rows: list[StandingsRow]


@dataclass(frozen=True)
class CrossTableMatch:
    """One played match from an N x N home-away results cross-table."""

    home: str
    away: str
    score: str

    def as_tuple(self) -> tuple[str, str, str]:
        """Give (home, away, score) as a 3-tuple."""
        return (self.home, self.away, self.score)


@dataclass(frozen=True)
class CrossTable:
    """One N x N home-away results matrix from a Wikipedia article."""

    title: str | None
    teams: list[str]
    matches: list[CrossTableMatch]


@dataclass(frozen=True)
class PageCrosscheck:
    """Extracted cross-check data for one Wikipedia article."""

    lang: str
    title: str
    display_title: str
    url: str
    circular_source: CircularSourceCheck
    standings: list[StandingsTable]
    cross_tables: list[CrossTable]

    def to_dict(self) -> dict[str, Any]:
        """Convert the report to a JSON-serializable dictionary."""
        return {
            "lang": self.lang,
            "title": self.title,
            "display_title": self.display_title,
            "url": self.url,
            "cites_rsssf": self.circular_source.cites_rsssf,
            "rsssf_urls": list(self.circular_source.rsssf_urls),
            "circular_source": asdict(self.circular_source),
            "standings": [asdict(table) for table in self.standings],
            "cross_tables": [asdict(table) for table in self.cross_tables],
        }


@dataclass
class _GridRow:
    tr: Tag
    cells: list[Tag]
    all_th: bool


def _validate_lang(lang: str) -> None:
    if lang not in SUPPORTED_LANGS:
        allowed = ", ".join(SUPPORTED_LANGS)
        raise ValueError(f"Unsupported language '{lang}'. Choose from: {allowed}.")


def api_url(lang: str) -> str:
    """Give the MediaWiki API endpoint URL for a language code."""
    _validate_lang(lang)
    return f"https://{lang}.wikipedia.org/w/api.php"


def article_url(lang: str, title: str) -> str:
    """Give the canonical Wikipedia article URL for a language and title."""
    _validate_lang(lang)
    normalized = title.strip().replace(" ", "_")
    return f"https://{lang}.wikipedia.org/wiki/{quote(normalized, safe='/:')}"


def _api_get(
    lang: str,
    params: dict[str, str | int],
    *,
    timeout: float = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Send one GET request to the MediaWiki API and return the JSON object."""
    url = api_url(lang)
    cm = nullcontext(session) if session is not None else requests.Session()
    with cm as active:
        active.headers["User-Agent"] = USER_AGENT
        active.headers["Accept"] = "application/json"
        try:
            response = active.get(url, params=params, timeout=timeout)
        except requests.Timeout as error:
            raise WikiHttpError(
                f"Request to {lang}.wikipedia.org timed out after {timeout:g}s."
            ) from error
        except requests.RequestException as error:
            raise WikiHttpError(
                f"Network error from {lang}.wikipedia.org: {error}"
            ) from error

    if response.status_code == 404:
        raise WikiPageNotFoundError(f"HTTP 404 from {lang}.wikipedia.org.")
    if response.status_code >= 400:
        raise WikiHttpError(
            f"HTTP {response.status_code} error from {lang}.wikipedia.org."
        )

    try:
        payload: Any = response.json()
    except ValueError as error:
        raise WikiHttpError(
            f"Invalid JSON response from {lang}.wikipedia.org."
        ) from error

    if not isinstance(payload, dict):
        raise WikiHttpError(f"Unexpected JSON payload from {lang}.wikipedia.org.")

    api_error = payload.get("error")
    if isinstance(api_error, dict):
        code = str(api_error.get("code", "unknown"))
        info = str(api_error.get("info", "MediaWiki API error"))
        if code in {"missingtitle", "invalidtitle"}:
            raise WikiPageNotFoundError(
                f"Page not found on {lang}.wikipedia.org ({code}): {info}"
            )
        raise WikiHttpError(
            f"MediaWiki API error from {lang}.wikipedia.org ({code}): {info}"
        )

    return payload


def _strip_html(raw: str) -> str:
    """Remove HTML tags and collapse whitespace."""
    if not raw:
        return ""
    text = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    return " ".join(text.split())


def parse_search_response(
    payload: dict[str, Any], *, lang: str = "en"
) -> list[SearchHit]:
    """Read SearchHit items from a MediaWiki query+search JSON payload."""
    _validate_lang(lang)
    query_obj = payload.get("query")
    if not isinstance(query_obj, dict):
        return []
    raw_items = query_obj.get("search")
    if not isinstance(raw_items, list):
        return []

    hits: list[SearchHit] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        clean_title = title.strip()
        raw_pageid = item.get("pageid")
        pageid = raw_pageid if isinstance(raw_pageid, int) else None
        raw_snippet = item.get("snippet")
        snippet = _strip_html(raw_snippet) if isinstance(raw_snippet, str) else ""
        hits.append(
            SearchHit(
                title=clean_title,
                url=article_url(lang, clean_title),
                pageid=pageid,
                snippet=snippet,
            )
        )
    return hits


def search_wikipedia(
    query: str,
    *,
    lang: str = "en",
    limit: int = DEFAULT_SEARCH_LIMIT,
    timeout: float = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> list[SearchHit]:
    """Search Wikipedia articles with action=query&list=search."""
    _validate_lang(lang)
    clean_query = query.strip()
    if not clean_query:
        raise ValueError("Search query must not be empty.")
    if limit < 1:
        raise ValueError("Search limit must be at least 1.")

    payload = _api_get(
        lang,
        {
            "action": "query",
            "list": "search",
            "srsearch": clean_query,
            "srlimit": limit,
            "format": "json",
        },
        timeout=timeout,
        session=session,
    )
    return parse_search_response(payload, lang=lang)


def is_rsssf_url(url: str) -> bool:
    """Return True when a URL points to rsssf.org or rsssf.com."""
    return bool(_RSSSF_HOST_RE.search(url.strip()))


def check_circular_rsssf(
    externallinks: Sequence[str], html: str = ""
) -> CircularSourceCheck:
    """Check external links and reference text for RSSSF citations."""
    urls: list[str] = []
    seen_urls: set[str] = set()

    def _add_url(candidate: str) -> None:
        cleaned = candidate.strip()
        if not cleaned or not is_rsssf_url(cleaned):
            return
        if cleaned not in seen_urls:
            seen_urls.add(cleaned)
            urls.append(cleaned)

    for link in externallinks:
        if isinstance(link, str):
            _add_url(link)

    mentions: list[str] = []
    seen_mentions: set[str] = set()

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for anchor in soup.find_all("a"):
            if not isinstance(anchor, Tag):
                continue
            href = anchor.get("href")
            if isinstance(href, str):
                _add_url(href)

        full_text = soup.get_text("\n")
        for match in _RSSSF_TEXT_URL_RE.finditer(full_text):
            _add_url(match.group(0).rstrip(".,;:)]"))

        ref_selectors = (
            "ol.references li, .reflist li, cite, .citation, "
            ".reference-text, .sports-table-notes"
        )
        for node in soup.select(ref_selectors):
            text = " ".join(node.get_text(" ", strip=True).split())
            if text and _RSSSF_NAME_RE.search(text) and text not in seen_mentions:
                seen_mentions.add(text)
                mentions.append(text)

        for match in _RSSSF_SOURCE_LINE_RE.finditer(full_text):
            line = " ".join(match.group(0).split())
            if line and line not in seen_mentions:
                seen_mentions.add(line)
                mentions.append(line)

    return CircularSourceCheck(
        cites_rsssf=bool(urls or mentions),
        rsssf_urls=urls,
        rsssf_mentions=mentions,
    )


def _tag_classes(tag: Tag) -> set[str]:
    raw = tag.get("class")
    if isinstance(raw, list):
        return {str(item) for item in raw}
    if isinstance(raw, str):
        return set(raw.split())
    return set()


def _is_hidden_style(tag: Tag) -> bool:
    style = tag.get("style")
    if not isinstance(style, str):
        return False
    compact = style.replace(" ", "").lower()
    return "display:none" in compact


def _iter_clean_pieces(
    node: PageElement, *, preserve_br: bool = False
) -> Iterator[str]:
    if isinstance(node, NavigableString):
        yield str(node)
        return
    if not isinstance(node, Tag):
        return
    if node.name in {"style", "script"}:
        return
    if node.name == "br":
        yield "\n" if preserve_br else " "
        return
    classes = _tag_classes(node)
    if classes & _IGNORED_CLASSES or _is_hidden_style(node):
        return
    if node.name == "sup":
        sup_text = node.get_text(strip=True)
        if _FOOTNOTE_SUP_RE.match(sup_text):
            return
    for child in node.children:
        yield from _iter_clean_pieces(child, preserve_br=preserve_br)


def _clean_cell_text(cell: Tag, *, preserve_br: bool = False) -> str:
    """Extract visible text from a table cell without footnotes or hidden nodes."""
    raw = "".join(_iter_clean_pieces(cell, preserve_br=preserve_br)).replace(
        "\xa0", " "
    )
    if preserve_br:
        lines = [" ".join(part.split()) for part in raw.splitlines()]
        return "\n".join(line for line in lines if line)
    return " ".join(raw.split())


def _clean_team_name(text: str) -> str:
    """Remove trailing footnote brackets and status codes such as (C) or (R)."""
    cleaned = _TRAILING_BRACKET_NOTE_RE.sub("", text.strip())
    cleaned = _TEAM_STATUS_SUFFIX_RE.sub("", cleaned)
    return cleaned.strip()


def _span_int(raw: Any, *, default: int = 1) -> int:
    if not isinstance(raw, str):
        return default
    digits = re.match(r"^\s*(\d+)", raw)
    if not digits:
        return default
    value = int(digits.group(1))
    if value < 1:
        return default
    return min(value, _MAX_SPAN)


def _direct_rows(table: Tag) -> list[Tag]:
    rows: list[Tag] = []
    for child in table.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "tr":
            rows.append(child)
        elif child.name in {"thead", "tbody", "tfoot"}:
            for sub in child.children:
                if isinstance(sub, Tag) and sub.name == "tr":
                    rows.append(sub)
    return rows


def _expand_table_grid(table: Tag) -> list[_GridRow]:
    """Expand colspan and rowspan attributes into aligned 2D rows."""
    grid: list[_GridRow] = []
    pending: dict[int, tuple[Tag, int]] = {}

    for tr in _direct_rows(table):
        direct_cells = [
            child
            for child in tr.children
            if isinstance(child, Tag) and child.name in {"th", "td"}
        ]
        if not direct_cells and not pending:
            continue

        row_cells: list[Tag] = []
        next_pending: dict[int, tuple[Tag, int]] = {}
        col = 0
        cell_iter = iter(direct_cells)

        while True:
            if col in pending:
                p_cell, remaining = pending[col]
                row_cells.append(p_cell)
                if remaining > 1:
                    next_pending[col] = (p_cell, remaining - 1)
                col += 1
                continue

            cell = next(cell_iter, None)
            if cell is None:
                higher = [c for c in pending if c >= col]
                if not higher:
                    break
                next_col = min(higher)
                while col < next_col and row_cells:
                    row_cells.append(row_cells[-1])
                    col += 1
                col = next_col
                continue

            colspan = _span_int(cell.get("colspan"), default=1)
            rowspan = _span_int(cell.get("rowspan"), default=1)
            for _ in range(colspan):
                row_cells.append(cell)
                if rowspan > 1:
                    next_pending[col] = (cell, rowspan - 1)
                col += 1

        pending = next_pending
        if row_cells:
            all_th = all(c.name == "th" for c in row_cells)
            grid.append(_GridRow(tr=tr, cells=row_cells, all_th=all_th))

    return grid


def _find_table_title(table: Tag, banner_title: str | None = None) -> str | None:
    """Find a caption, banner row title, or preceding section heading for a table."""
    for child in table.children:
        if isinstance(child, Tag) and child.name == "caption":
            caption_text = _clean_cell_text(child)
            if caption_text:
                return caption_text

    if banner_title:
        return banner_title

    heading = table.find_previous(["h2", "h3", "h4"])
    if isinstance(heading, Tag):
        heading_text = _clean_cell_text(heading)
        if heading_text:
            return heading_text
    return None


def _norm_header(raw: str) -> str:
    """Normalize a column header token across English, French, and Arabic."""
    lowered = raw.casefold().translate(_DASH_TRANSLATION).strip()
    lowered = lowered.removesuffix(" v t e").removesuffix(" vte").strip()
    lowered = lowered.strip(".:;()[]")
    if lowered != "+/-" and lowered != "+ / -":
        lowered = lowered.replace(".", "")
    return " ".join(lowered.split())


def _map_standings_columns(headers: Sequence[str]) -> dict[str, int] | None:
    """Map standings column names to indices, or return None if not a standings row."""
    tokens = [_norm_header(h) for h in headers]
    is_french = any(tok in _FRENCH_INDICATOR_HEADERS for tok in tokens)
    has_explicit_played = any(tok in _EXPLICIT_PLAYED_HEADERS for tok in tokens)
    has_explicit_drawn = any(tok in _EXPLICIT_DRAWN_HEADERS for tok in tokens)

    cols: dict[str, int] = {}
    for idx, tok in enumerate(tokens):
        if not tok:
            continue
        if "position" not in cols and (
            tok in _POSITION_HEADERS or (tok == "ت" and idx == 0)
        ):
            cols["position"] = idx
        elif "team" not in cols and tok in _TEAM_HEADERS:
            cols["team"] = idx
        elif "played" not in cols and (
            tok in _EXPLICIT_PLAYED_HEADERS
            or (tok == "p" and not has_explicit_played and not is_french)
        ):
            cols["played"] = idx
        elif "won" not in cols and tok in _WON_HEADERS:
            cols["won"] = idx
        elif "drawn" not in cols and (
            tok in _EXPLICIT_DRAWN_HEADERS
            or (tok == "d" and not has_explicit_drawn and not is_french)
            or (tok == "ت" and ("played" in cols or "won" in cols or idx > 0))
        ):
            cols["drawn"] = idx
        elif "lost" not in cols and (
            tok in _EXPLICIT_LOST_HEADERS
            or (tok == "p" and (has_explicit_played or is_french))
            or (tok == "d" and (has_explicit_drawn or is_french))
        ):
            cols["lost"] = idx
        elif "goals_for" not in cols and tok in _GOALS_FOR_HEADERS:
            cols["goals_for"] = idx
        elif "goals_against" not in cols and tok in _GOALS_AGAINST_HEADERS:
            cols["goals_against"] = idx
        elif "goals_combined" not in cols and tok in _GOALS_COMBINED_HEADERS:
            cols["goals_combined"] = idx
        elif "goal_diff" not in cols and tok in _GOAL_DIFF_HEADERS:
            cols["goal_diff"] = idx
        elif "points" not in cols and tok in _POINTS_HEADERS:
            cols["points"] = idx

    has_goals = any(
        key in cols
        for key in ("goals_for", "goals_against", "goal_diff", "goals_combined")
    )
    if "played" not in cols or "points" not in cols or not has_goals:
        return None

    if "team" not in cols:
        for idx in range(cols["played"]):
            if not tokens[idx] and idx != cols.get("position"):
                cols["team"] = idx
                break

    if "team" not in cols:
        return None
    return cols


def _parse_int(text: str) -> int | None:
    """Parse a signed integer from a standings cell."""
    normalized = text.translate(_DASH_TRANSLATION).strip()
    normalized = normalized.replace(" ", "")
    match = _LEADING_INT_RE.match(normalized)
    if not match:
        return None
    try:
        return int(match.group(0))
    except ValueError:
        return None


def _select_header_row(grid: Sequence[_GridRow]) -> tuple[int, str | None] | None:
    """Find the header row index and optional single-cell banner title."""
    if not grid:
        return None

    banner_title: str | None = None
    header_indices: list[int] = []
    for idx, row in enumerate(grid):
        if row.all_th:
            header_indices.append(idx)
            if idx == 0 and len({id(c) for c in row.cells}) == 1:
                text = _clean_cell_text(row.cells[0])
                if text:
                    banner_title = text
        else:
            break

    if header_indices:
        return header_indices[-1], banner_title
    return 0, None


def _opt_cell_int(cells: Sequence[Tag], cols: dict[str, int], key: str) -> int | None:
    col_idx = cols.get(key)
    if col_idx is None or col_idx >= len(cells):
        return None
    return _parse_int(_clean_cell_text(cells[col_idx]))


def _extract_standings_from_table(
    table: Tag, grid: Sequence[_GridRow]
) -> StandingsTable | None:
    selected = _select_header_row(grid)
    if selected is None:
        return None
    header_idx, banner_title = selected

    cols: dict[str, int] | None = None
    chosen_header_idx = header_idx
    for candidate_idx in range(header_idx, -1, -1):
        headers = [_clean_cell_text(c) for c in grid[candidate_idx].cells]
        cols = _map_standings_columns(headers)
        if cols is not None:
            chosen_header_idx = candidate_idx
            break

    if cols is None:
        return None

    required_max_col = max(cols["team"], cols["played"], cols["points"])
    rows: list[StandingsRow] = []

    for data_row in grid[chosen_header_idx + 1 :]:
        if data_row.all_th:
            continue
        cells = data_row.cells
        if len(cells) <= required_max_col:
            continue
        if len({id(c) for c in cells[: required_max_col + 1]}) == 1:
            continue

        team = _clean_team_name(_clean_cell_text(cells[cols["team"]]))
        played = _parse_int(_clean_cell_text(cells[cols["played"]]))
        points = _parse_int(_clean_cell_text(cells[cols["points"]]))
        if not team or played is None or points is None:
            continue

        pos_val: int | None = None
        if "position" in cols and cols["position"] < len(cells):
            pos_val = _parse_int(_clean_cell_text(cells[cols["position"]]))
        position = pos_val if pos_val is not None else len(rows) + 1

        won = _opt_cell_int(cells, cols, "won")
        drawn = _opt_cell_int(cells, cols, "drawn")
        lost = _opt_cell_int(cells, cols, "lost")
        goals_for = _opt_cell_int(cells, cols, "goals_for")
        goals_against = _opt_cell_int(cells, cols, "goals_against")
        goal_diff = _opt_cell_int(cells, cols, "goal_diff")

        if (
            (goals_for is None or goals_against is None)
            and "goals_combined" in cols
            and cols["goals_combined"] < len(cells)
        ):
            combined_text = _clean_cell_text(cells[cols["goals_combined"]])
            combined_match = _COMBINED_GOALS_RE.match(combined_text)
            if combined_match:
                goals_for = int(combined_match.group(1))
                goals_against = int(combined_match.group(2))

        if goal_diff is None and goals_for is not None and goals_against is not None:
            goal_diff = goals_for - goals_against

        rows.append(
            StandingsRow(
                position=position,
                team=team,
                played=played,
                won=won,
                drawn=drawn,
                lost=lost,
                goals_for=goals_for,
                goals_against=goals_against,
                goal_diff=goal_diff,
                points=points,
            )
        )

    if not rows:
        return None

    return StandingsTable(
        title=_find_table_title(table, banner_title=banner_title),
        rows=rows,
    )


def normalize_score(text: str) -> str | None:
    """Normalize a match score such as '2–0' or '2 - 0' to '2-0', or return None."""
    match = _SCORE_RE.match(text.strip())
    if not match:
        return None
    return f"{int(match.group(1))}-{int(match.group(2))}"


def _extract_scores_from_cell(cell: Tag) -> list[str]:
    """Extract one or more normalized scores from a cross-table cell."""
    single_line = _clean_cell_text(cell, preserve_br=False)
    single_score = normalize_score(single_line)
    if single_score is not None:
        return [single_score]

    multi_line = _clean_cell_text(cell, preserve_br=True)
    if "\n" not in multi_line:
        return []
    parts = [part.strip() for part in multi_line.splitlines() if part.strip()]
    if len(parts) < 2:
        return []
    parsed: list[str] = []
    for part in parts:
        score = normalize_score(part)
        if score is None:
            return []
        parsed.append(score)
    return parsed


def _extract_cell_title_attr(cell: Tag) -> str:
    """Read an <abbr title='...'> or <a title='...'> value inside a header cell."""
    for tag_name in ("abbr", "a"):
        found = cell.find(tag_name)
        if isinstance(found, Tag):
            title = found.get("title")
            if isinstance(title, str) and title.strip():
                return _clean_team_name(title.strip())
    own_title = cell.get("title")
    if isinstance(own_title, str) and own_title.strip():
        return _clean_team_name(own_title.strip())
    return ""


def _alnum_lower(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _is_subsequence(short: str, full: str) -> bool:
    if not short or len(short) > len(full):
        return False
    it = iter(full)
    return all(ch in it for ch in short)


def _header_matches_team(label: str, title_attr: str, team: str) -> bool:
    """Check whether a column header name or abbreviation corresponds to a team."""
    label_cf = label.casefold().strip()
    team_cf = team.casefold().strip()
    if not label_cf or not team_cf:
        return False
    if label_cf == team_cf:
        return True

    if title_attr:
        title_cf = title_attr.casefold().strip()
        if title_cf == team_cf or team_cf in title_cf or title_cf in team_cf:
            return True
        title_words = {w for w in re.split(r"\W+", title_cf) if len(w) >= 3}
        team_words = {w for w in re.split(r"\W+", team_cf) if len(w) >= 3}
        if title_words & team_words:
            return True

    label_alnum = _alnum_lower(label)
    team_alnum = _alnum_lower(team)
    if not label_alnum or not team_alnum:
        return False
    if team_alnum.startswith(label_alnum):
        return True
    if _is_subsequence(label_alnum, team_alnum):
        return True
    return False


def _is_non_team_header(header: str) -> bool:
    tok = _norm_header(header)
    return (
        not tok
        or tok in _NON_TEAM_CROSS_HEADERS
        or tok in _POSITION_HEADERS
        or tok in _TEAM_HEADERS
        or tok in _EXPLICIT_PLAYED_HEADERS
        or tok in _POINTS_HEADERS
        or tok in _GOALS_FOR_HEADERS
        or tok in _GOALS_AGAINST_HEADERS
        or tok in _GOAL_DIFF_HEADERS
    )


def _resolve_cross_table_columns(
    col_labels: Sequence[str],
    col_titles: Sequence[str],
    row_teams: Sequence[str],
    data_rows: Sequence[_GridRow],
) -> list[int] | None:
    """Map each cross-table column j (0..N-1) to its row index in row_teams."""
    count = len(row_teams)
    if len(col_labels) != count or count < 2:
        return None

    # 1. Exact case-insensitive match on visible label or title attribute.
    by_exact: dict[str, list[int]] = {}
    for r_idx, team in enumerate(row_teams):
        by_exact.setdefault(team.casefold(), []).append(r_idx)

    exact_map: list[int] = []
    used_rows: set[int] = set()
    for c_idx in range(count):
        candidates = by_exact.get(col_labels[c_idx].casefold(), [])
        if not candidates and col_titles[c_idx]:
            candidates = by_exact.get(col_titles[c_idx].casefold(), [])
        available = [r for r in candidates if r not in used_rows]
        if len(available) == 1:
            r_idx = available[0]
            if _extract_scores_from_cell(data_rows[r_idx].cells[c_idx + 1]):
                exact_map = []
                break
            exact_map.append(r_idx)
            used_rows.add(r_idx)
        else:
            exact_map = []
            break

    if len(exact_map) == count:
        return exact_map

    # 2. Standard diagonal-aligned N x N matrix (row i is column i).
    for idx in range(count):
        diag_cell = data_rows[idx].cells[idx + 1]
        if _extract_scores_from_cell(diag_cell):
            return None

    matched_headers = sum(
        1
        for idx in range(count)
        if _header_matches_team(col_labels[idx], col_titles[idx], row_teams[idx])
    )
    if matched_headers * 2 >= count:
        return list(range(count))

    # 3. Unambiguous 1-to-1 abbreviation matching for permuted columns.
    perm_map: list[int] = []
    used_perm: set[int] = set()
    for c_idx in range(count):
        matches = [
            r_idx
            for r_idx in range(count)
            if r_idx not in used_perm
            and _header_matches_team(
                col_labels[c_idx], col_titles[c_idx], row_teams[r_idx]
            )
            and not _extract_scores_from_cell(data_rows[r_idx].cells[c_idx + 1])
        ]
        if len(matches) != 1:
            return None
        perm_map.append(matches[0])
        used_perm.add(matches[0])
    return perm_map


def _extract_cross_table_from_table(
    table: Tag, grid: Sequence[_GridRow]
) -> CrossTable | None:
    selected = _select_header_row(grid)
    if selected is None:
        return None
    header_idx, banner_title = selected

    header_cells = grid[header_idx].cells
    if len(header_cells) < 3:
        return None

    col_cells = header_cells[1:]
    team_count = len(col_cells)
    col_labels = [_clean_team_name(_clean_cell_text(c)) for c in col_cells]
    col_titles = [_extract_cell_title_attr(c) for c in col_cells]

    if any(_is_non_team_header(label) for label in col_labels):
        return None

    data_rows: list[_GridRow] = []
    row_teams: list[str] = []
    for row in grid[header_idx + 1 :]:
        if row.all_th:
            continue
        if len(row.cells) < team_count + 1:
            continue
        if len({id(c) for c in row.cells[: team_count + 1]}) == 1:
            continue
        team_name = _clean_team_name(_clean_cell_text(row.cells[0]))
        if not team_name:
            continue
        data_rows.append(row)
        row_teams.append(team_name)

    if len(data_rows) != team_count:
        return None

    col_to_row = _resolve_cross_table_columns(
        col_labels, col_titles, row_teams, data_rows
    )
    if col_to_row is None:
        return None

    matches: list[CrossTableMatch] = []
    for r_idx, row in enumerate(data_rows):
        home_team = row_teams[r_idx]
        for c_idx in range(team_count):
            away_row_idx = col_to_row[c_idx]
            if away_row_idx == r_idx:
                continue
            away_team = row_teams[away_row_idx]
            for score in _extract_scores_from_cell(row.cells[c_idx + 1]):
                matches.append(
                    CrossTableMatch(home=home_team, away=away_team, score=score)
                )

    if not matches:
        return None

    return CrossTable(
        title=_find_table_title(table, banner_title=banner_title),
        teams=row_teams,
        matches=matches,
    )


def _candidate_tables(soup: BeautifulSoup) -> list[Tag]:
    """Return candidate HTML tables, preferring leaf tables without nested wikitables."""
    tables: list[Tag] = []
    for node in soup.find_all("table"):
        if not isinstance(node, Tag):
            continue
        if node.find("table") is not None and "wikitable" not in _tag_classes(node):
            continue
        tables.append(node)
    return tables


def _extract_tables(html: str) -> tuple[list[StandingsTable], list[CrossTable]]:
    """Extract both standings tables and N x N cross-tables in one HTML pass."""
    if not html:
        return [], []
    soup = BeautifulSoup(html, "html.parser")
    standings: list[StandingsTable] = []
    cross_tables: list[CrossTable] = []

    for table in _candidate_tables(soup):
        grid = _expand_table_grid(table)
        if not grid:
            continue
        standings_table = _extract_standings_from_table(table, grid)
        if standings_table is not None:
            standings.append(standings_table)
            continue
        cross_table = _extract_cross_table_from_table(table, grid)
        if cross_table is not None:
            cross_tables.append(cross_table)

    return standings, cross_tables


def extract_standings_tables(html: str) -> list[StandingsTable]:
    """Extract all league standings tables from Wikipedia HTML."""
    standings, _ = _extract_tables(html)
    return standings


def extract_cross_tables(html: str) -> list[CrossTable]:
    """Extract all N x N home-away results cross-tables from Wikipedia HTML."""
    _, cross_tables = _extract_tables(html)
    return cross_tables


def parse_page_response(
    payload: dict[str, Any],
    *,
    lang: str = "en",
    requested_title: str = "",
) -> PageCrosscheck:
    """Build a PageCrosscheck report from a MediaWiki action=parse JSON payload."""
    _validate_lang(lang)
    parse_obj = payload.get("parse")
    if not isinstance(parse_obj, dict):
        raise WikiPageNotFoundError(
            f"Page not found on {lang}.wikipedia.org: {requested_title}"
        )

    raw_title = parse_obj.get("title")
    title = (
        raw_title.strip()
        if isinstance(raw_title, str) and raw_title.strip()
        else requested_title.strip()
    )
    raw_display = parse_obj.get("displaytitle")
    display_title = (
        _strip_html(raw_display)
        if isinstance(raw_display, str) and _strip_html(raw_display)
        else title
    )

    text_field = parse_obj.get("text")
    if isinstance(text_field, dict):
        raw_html = text_field.get("*", "")
        html = raw_html if isinstance(raw_html, str) else ""
    elif isinstance(text_field, str):
        html = text_field
    else:
        html = ""

    raw_links = parse_obj.get("externallinks")
    externallinks = (
        [item for item in raw_links if isinstance(item, str)]
        if isinstance(raw_links, list)
        else []
    )

    circular = check_circular_rsssf(externallinks, html)
    standings, cross_tables = _extract_tables(html)

    return PageCrosscheck(
        lang=lang,
        title=title,
        display_title=display_title,
        url=article_url(lang, title),
        circular_source=circular,
        standings=standings,
        cross_tables=cross_tables,
    )


def fetch_page_crosscheck(
    title: str,
    *,
    lang: str = "en",
    timeout: float = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> PageCrosscheck:
    """Fetch a Wikipedia article via action=parse and extract cross-check data."""
    _validate_lang(lang)
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Page title must not be empty.")

    payload = _api_get(
        lang,
        {
            "action": "parse",
            "page": clean_title,
            "prop": "text|externallinks|displaytitle",
            "redirects": 1,
            "format": "json",
        },
        timeout=timeout,
        session=session,
    )
    return parse_page_response(payload, lang=lang, requested_title=clean_title)


def format_search_report(query: str, lang: str, hits: Sequence[SearchHit]) -> str:
    """Format search results as a human-readable report."""
    lines = [
        f"Wikipedia search ({lang}): {query}",
        "=" * 70,
    ]
    if not hits:
        lines.append("No matching articles found.")
        return "\n".join(lines)

    for idx, hit in enumerate(hits, start=1):
        lines.append(f"  {idx:2d}. {hit.title}")
        lines.append(f"      {hit.url}")
    return "\n".join(lines)


def _fmt_opt_int(value: int | None, *, signed: bool = False) -> str:
    if value is None:
        return "-"
    if signed and value > 0:
        return f"+{value}"
    return str(value)


def format_page_report(report: PageCrosscheck) -> str:
    """Format one PageCrosscheck report as human-readable text."""
    lines = [
        f"Wikipedia cross-check ({report.lang}): {report.display_title}",
        f"URL: {report.url}",
        "=" * 70,
    ]

    circ = report.circular_source
    if circ.cites_rsssf:
        if circ.rsssf_urls:
            count = len(circ.rsssf_urls)
            noun = "link" if count == 1 else "links"
            lines.append(
                f"Circular-source check (RSSSF): WARNING — article cites RSSSF ({count} {noun})"
            )
            for url in circ.rsssf_urls:
                lines.append(f"  - {url}")
        else:
            lines.append(
                "Circular-source check (RSSSF): WARNING — article cites RSSSF in reference text"
            )
            for mention in circ.rsssf_mentions:
                lines.append(f"  - {mention}")
    else:
        lines.append("Circular-source check (RSSSF): OK — no RSSSF links found")

    lines.append("")
    lines.append(f"Standings tables: {len(report.standings)}")
    if report.standings:
        lines.append("-" * 70)
        for idx, table in enumerate(report.standings, start=1):
            heading = table.title or f"Table {idx}"
            lines.append(f"[{idx}] {heading} ({len(table.rows)} teams)")
            team_width = max([len("Team"), *(len(r.team) for r in table.rows)])
            lines.append(
                f"  {'Pos':>3}  {'Team':<{team_width}}  {'Pld':>3}  {'W':>3}  "
                f"{'D':>3}  {'L':>3}  {'GF':>3}  {'GA':>3}  {'GD':>4}  {'Pts':>3}"
            )
            for row in table.rows:
                lines.append(
                    f"  {row.position:>3}  {row.team:<{team_width}}  {row.played:>3}  "
                    f"{_fmt_opt_int(row.won):>3}  {_fmt_opt_int(row.drawn):>3}  "
                    f"{_fmt_opt_int(row.lost):>3}  {_fmt_opt_int(row.goals_for):>3}  "
                    f"{_fmt_opt_int(row.goals_against):>3}  "
                    f"{_fmt_opt_int(row.goal_diff, signed=True):>4}  {row.points:>3}"
                )
            lines.append("")

    if lines[-1] != "":
        lines.append("")
    lines.append(f"Results cross-tables: {len(report.cross_tables)}")
    if report.cross_tables:
        lines.append("-" * 70)
        for idx, cross in enumerate(report.cross_tables, start=1):
            heading = cross.title or f"Cross-table {idx}"
            lines.append(
                f"[{idx}] {heading} ({len(cross.teams)} teams, {len(cross.matches)} matches)"
            )
            for match in cross.matches:
                lines.append(f"  {match.home} v {match.away}  {match.score}")
            lines.append("")

    return "\n".join(lines).rstrip()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(
        description=(
            "Cross-check football league seasons against the Wikipedia MediaWiki API."
        )
    )
    parser.add_argument(
        "--lang",
        choices=SUPPORTED_LANGS,
        default="en",
        help="Wikipedia language edition (default: en)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--search",
        metavar="QUERY",
        help="search Wikipedia articles and print matching titles and URLs",
    )
    mode.add_argument(
        "--page",
        metavar="TITLE",
        help="fetch one Wikipedia article and extract standings and cross-tables",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_SEARCH_LIMIT,
        help=f"maximum search results for --search (default: {DEFAULT_SEARCH_LIMIT})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT:g})",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="write machine-readable JSON output",
    )
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    session: requests.Session | None = None,
) -> int:
    """Run the CLI command and return an exit code."""
    args = parse_args(argv)

    try:
        if args.search is not None:
            hits = search_wikipedia(
                args.search,
                lang=args.lang,
                limit=args.limit,
                timeout=args.timeout,
                session=session,
            )
            if args.as_json:
                output = {
                    "lang": args.lang,
                    "query": args.search,
                    "results": [asdict(hit) for hit in hits],
                }
                print(json.dumps(output, ensure_ascii=False, indent=2))
            else:
                print(format_search_report(args.search, args.lang, hits))
            return 0

        report = fetch_page_crosscheck(
            args.page,
            lang=args.lang,
            timeout=args.timeout,
            session=session,
        )
        if args.as_json:
            print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(format_page_report(report))
        return 0
    except (WikiCrosscheckError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
