"""Offline unit tests for tools/wiki_crosscheck.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import requests

from tools.wiki_crosscheck import (
    USER_AGENT,
    CrossTableMatch,
    WikiHttpError,
    WikiPageNotFoundError,
    api_url,
    article_url,
    check_circular_rsssf,
    extract_cross_tables,
    extract_standings_tables,
    fetch_page_crosscheck,
    main,
    normalize_score,
    parse_search_response,
    search_wikipedia,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "tools" / "wiki_crosscheck.py"


class FakeResponse:
    """In-memory HTTP response double for requests.Session.get."""

    def __init__(
        self,
        payload: Any = None,
        *,
        status_code: int = 200,
        invalid_json: bool = False,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self._invalid_json = invalid_json

    def json(self) -> Any:
        if self._invalid_json:
            raise ValueError("No JSON object could be decoded")
        return self._payload


class FakeSession:
    """In-memory requests.Session double that records calls without network I/O."""

    def __init__(self, responses: list[FakeResponse | Exception]) -> None:
        self._responses = list(responses)
        self.headers: dict[str, str] = {}
        self.calls: list[tuple[str, dict[str, Any], float]] = []

    def get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        timeout: float = 0.0,
    ) -> FakeResponse:
        self.calls.append((url, dict(params or {}), timeout))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


# ---------------------------------------------------------------------------
# Standings table parsing (English, French, Arabic)
# ---------------------------------------------------------------------------


def test_extract_standings_english_wikitable_with_footnotes_and_rowspan() -> None:
    """English standings table extracts rows, cleans footnotes, and handles rowspan."""
    html = """
    <h2><span class="mw-headline">League table</span><span class="mw-editsection">[edit]</span></h2>
    <table class="wikitable" style="text-align:center;">
      <tbody>
        <tr>
          <th scope="col"><abbr title="Position">Pos</abbr></th>
          <th scope="col">Team<div class="navbar">v t e</div><style>.navbar{}</style></th>
          <th scope="col"><abbr title="Played">Pld</abbr></th>
          <th scope="col"><abbr title="Won">W</abbr></th>
          <th scope="col"><abbr title="Drawn">D</abbr></th>
          <th scope="col"><abbr title="Lost">L</abbr></th>
          <th scope="col"><abbr title="Goals for">GF</abbr></th>
          <th scope="col"><abbr title="Goals against">GA</abbr></th>
          <th scope="col"><abbr title="Goal difference">GD</abbr></th>
          <th scope="col"><abbr title="Points">Pts</abbr></th>
          <th scope="col">Qualification or relegation</th>
        </tr>
        <tr>
          <td>1</td>
          <th scope="row"><a href="/wiki/Akwa_United_F.C.">Akwa United</a> (C)</th>
          <td>38</td>
          <td>19</td>
          <td>14</td>
          <td>5</td>
          <td>53</td>
          <td>24</td>
          <td>+29</td>
          <td>71</td>
          <td rowspan="2">Qualification for CAF Champions League</td>
        </tr>
        <tr>
          <td>2</td>
          <th scope="row"><a href="/wiki/Enyimba_F.C.">Enyimba</a><sup class="reference">[1]</sup></th>
          <td>38</td>
          <td>18</td>
          <td>12</td>
          <td>8</td>
          <td>41</td>
          <td>33</td>
          <td>+8</td>
          <td>66<sup class="reference">[a]</sup></td>
        </tr>
        <tr>
          <td>20</td>
          <th scope="row">Adamawa United (R)</th>
          <td>38</td>
          <td>5</td>
          <td>10</td>
          <td>23</td>
          <td>20</td>
          <td>55</td>
          <td>−35</td>
          <td>25</td>
          <td>Relegation to NNL</td>
        </tr>
      </tbody>
    </table>
    """
    tables = extract_standings_tables(html)
    assert len(tables) == 1
    table = tables[0]
    assert table.title == "League table"
    assert len(table.rows) == 3

    first, second, last = table.rows
    assert first.position == 1
    assert first.team == "Akwa United"
    assert (first.played, first.won, first.drawn, first.lost) == (38, 19, 14, 5)
    assert (first.goals_for, first.goals_against, first.goal_diff) == (53, 24, 29)
    assert first.points == 71

    assert second.position == 2
    assert second.team == "Enyimba"
    assert second.points == 66

    assert last.position == 20
    assert last.team == "Adamawa United"
    assert last.goal_diff == -35
    assert last.points == 25


def test_extract_standings_french_headers_pts_before_j_g_n_p() -> None:
    """French standings table maps J to played and P to lost when Pts precedes J."""
    html = """
    <table class="wikitable">
      <caption>Classement</caption>
      <tr>
        <th>Rang</th>
        <th>Équipe</th>
        <th>Pts</th>
        <th>J</th>
        <th>G</th>
        <th>N</th>
        <th>P</th>
        <th>Bp</th>
        <th>Bc</th>
        <th>Diff</th>
      </tr>
      <tr>
        <td>1</td>
        <td><b>CR Belouizdad</b> (C)</td>
        <td>79</td>
        <td>38</td>
        <td>22</td>
        <td>13</td>
        <td>3</td>
        <td>71</td>
        <td>27</td>
        <td>+44</td>
      </tr>
      <tr>
        <td>2</td>
        <td>ES Sétif</td>
        <td>71</td>
        <td>38</td>
        <td>21</td>
        <td>8</td>
        <td>9</td>
        <td>69</td>
        <td>32</td>
        <td>+37</td>
      </tr>
    </table>
    """
    tables = extract_standings_tables(html)
    assert len(tables) == 1
    assert tables[0].title == "Classement"
    rows = tables[0].rows
    assert len(rows) == 2

    leader = rows[0]
    assert leader.position == 1
    assert leader.team == "CR Belouizdad"
    assert leader.points == 79
    assert (leader.played, leader.won, leader.drawn, leader.lost) == (38, 22, 13, 3)
    assert (leader.goals_for, leader.goals_against, leader.goal_diff) == (71, 27, 44)


def test_extract_standings_arabic_headers() -> None:
    """Arabic standings table maps Arabic played, W/D/L, goals, and points columns."""
    html = """
    <table class="wikitable">
      <caption>جدول الترتيب</caption>
      <tr>
        <th>م</th>
        <th>الفريق</th>
        <th>لعب</th>
        <th>ف</th>
        <th>ت</th>
        <th>خ</th>
        <th>له</th>
        <th>عليه</th>
        <th>ف.أ</th>
        <th>نقاط</th>
      </tr>
      <tr>
        <td>1</td>
        <td>الزمالك (ب)</td>
        <td>34</td>
        <td>24</td>
        <td>8</td>
        <td>2</td>
        <td>61</td>
        <td>21</td>
        <td>+40</td>
        <td>80</td>
      </tr>
      <tr>
        <td>2</td>
        <td>الأهلي</td>
        <td>34</td>
        <td>22</td>
        <td>10</td>
        <td>2</td>
        <td>72</td>
        <td>29</td>
        <td>+43</td>
        <td>76</td>
      </tr>
    </table>
    """
    tables = extract_standings_tables(html)
    assert len(tables) == 1
    assert tables[0].title == "جدول الترتيب"
    assert len(tables[0].rows) == 2
    first = tables[0].rows[0]
    assert first.team == "الزمالك"
    assert (first.played, first.won, first.drawn, first.lost) == (34, 24, 8, 2)
    assert (first.goals_for, first.goals_against, first.goal_diff, first.points) == (
        61,
        21,
        40,
        80,
    )


# ---------------------------------------------------------------------------
# Cross-table (home, away, score) extraction
# ---------------------------------------------------------------------------


def test_extract_cross_table_resolves_abbreviations_and_normalizes_dashes() -> None:
    """Cross-table parser maps column codes to full team names and normalizes scores."""
    html = """
    <h2>Results</h2>
    <table class="wikitable plainrowheaders" style="text-align:center">
      <tr>
        <th>Home \\ Away</th>
        <th><abbr title="Akwa United F.C.">AKW</abbr></th>
        <th><abbr title="Enyimba F.C.">ENY</abbr></th>
        <th><abbr title="Enugu Rangers">RAN</abbr></th>
      </tr>
      <tr>
        <th scope="row">Akwa United</th>
        <td>—</td>
        <td>1–0</td>
        <td>0-0</td>
      </tr>
      <tr>
        <th scope="row">Enyimba</th>
        <td>1−1</td>
        <td>–</td>
        <td>2–1<sup class="reference">[2]</sup></td>
      </tr>
      <tr>
        <th scope="row">Enugu Rangers</th>
        <td>Canc.</td>
        <td>2 – 0</td>
        <td></td>
      </tr>
    </table>
    """
    cross_tables = extract_cross_tables(html)
    assert len(cross_tables) == 1
    cross = cross_tables[0]
    assert cross.title == "Results"
    assert cross.teams == ["Akwa United", "Enyimba", "Enugu Rangers"]

    pairs = [m.as_tuple() for m in cross.matches]
    assert pairs == [
        ("Akwa United", "Enyimba", "1-0"),
        ("Akwa United", "Enugu Rangers", "0-0"),
        ("Enyimba", "Akwa United", "1-1"),
        ("Enyimba", "Enugu Rangers", "2-1"),
        ("Enugu Rangers", "Enyimba", "2-0"),
    ]
    assert CrossTableMatch("Enugu Rangers", "Enyimba", "2-0") in cross.matches


def test_extract_cross_table_handles_plain_codes_and_ignores_non_cross_tables() -> None:
    """Plain column codes without <abbr> work, and fixture tables are skipped."""
    html = """
    <table class="wikitable">
      <tr>
        <th>Team 1</th><th>Agg.</th><th>Team 2</th>
      </tr>
      <tr>
        <td>Hearts of Oak</td><td>3–1</td><td>Asante Kotoko</td>
      </tr>
      <tr>
        <td>Medeama</td><td>2–2</td><td>Aduana Stars</td>
      </tr>
    </table>
    <table class="wikitable">
      <caption>Résultats</caption>
      <tr>
        <th>Résultats (▼ dom., ► ext.)</th>
        <th>HOA</th>
        <th>KOT</th>
      </tr>
      <tr>
        <th>Hearts of Oak</th>
        <td>-</td>
        <td>1–0</td>
      </tr>
      <tr>
        <th>Asante Kotoko</th>
        <td>0–0</td>
        <td>—</td>
      </tr>
    </table>
    """
    cross_tables = extract_cross_tables(html)
    assert len(cross_tables) == 1
    assert [m.as_tuple() for m in cross_tables[0].matches] == [
        ("Hearts of Oak", "Asante Kotoko", "1-0"),
        ("Asante Kotoko", "Hearts of Oak", "0-0"),
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2-0", "2-0"),
        ("2–0", "2-0"),
        ("2—0", "2-0"),
        ("2−0", "2-0"),
        ("1 - 1", "1-1"),
        ("3–0*", "3-0"),
        ("—", None),
        ("–", None),
        ("-", None),
        ("", None),
        ("2020–21", None),
        ("Postp.", None),
    ],
)
def test_normalize_score(raw: str, expected: str | None) -> None:
    """normalize_score converts valid score strings and rejects dashes or years."""
    assert normalize_score(raw) == expected


# ---------------------------------------------------------------------------
# Circular RSSSF source detection
# ---------------------------------------------------------------------------


def test_circular_rsssf_detection_positive_externallinks_and_archive_urls() -> None:
    """RSSSF links in externallinks (including web.archive.org wrappers) are flagged."""
    externallinks = [
        "https://npfl.ng/standings",
        "http://www.rsssf.com/tablesn/nig2021.html",
        "https://web.archive.org/web/20220101/https://www.rsssf.org/tablesn/nig2021.html",
    ]
    result = check_circular_rsssf(externallinks)
    assert result.cites_rsssf is True
    assert result.rsssf_urls == [
        "http://www.rsssf.com/tablesn/nig2021.html",
        "https://web.archive.org/web/20220101/https://www.rsssf.org/tablesn/nig2021.html",
    ]


def test_circular_rsssf_detection_positive_from_reference_html() -> None:
    """RSSSF mentions and links inside HTML references or table notes are flagged."""
    html = """
    <div class="sports-table-notes">Source: RSSSF</div>
    <ol class="references">
      <li id="cite_note-1">
        <cite class="citation web">
          <a href="https://www.rsssf.org/tablesg/gha2021.html">"Ghana 2020/21"</a>.
          Rec.Sport.Soccer Statistics Foundation.
        </cite>
      </li>
    </ol>
    """
    result = check_circular_rsssf([], html)
    assert result.cites_rsssf is True
    assert result.rsssf_urls == ["https://www.rsssf.org/tablesg/gha2021.html"]
    assert len(result.rsssf_mentions) >= 1


def test_circular_rsssf_detection_negative_rejects_lookalike_domains() -> None:
    """Articles without RSSSF links or mentions report cites_rsssf=False."""
    externallinks = [
        "https://npfl.ng/",
        "https://www.cafonline.com/",
        "https://notrsssf.org/article",
        "https://rsssf.org.example.com/fake",
    ]
    html = """
    <ol class="references">
      <li><cite><a href="https://punchng.com/npfl-report">NPFL matchday report</a></cite></li>
    </ol>
    """
    result = check_circular_rsssf(externallinks, html)
    assert result.cites_rsssf is False
    assert result.rsssf_urls == []
    assert result.rsssf_mentions == []


# ---------------------------------------------------------------------------
# Search parsing, HTTP client behavior, and CLI main()
# ---------------------------------------------------------------------------


def test_parse_search_response_and_http_headers() -> None:
    """search_wikipedia sends the polite User-Agent and builds article URLs."""
    payload = {
        "query": {
            "search": [
                {
                    "ns": 0,
                    "title": "2020–21 Nigeria Professional Football League",
                    "pageid": 662345,
                    "snippet": 'The <span class="searchmatch">2020–21</span> season',
                },
                {
                    "ns": 0,
                    "title": "Nigeria Premier Football League",
                    "pageid": 12345,
                    "snippet": "Top division",
                },
            ]
        }
    }
    session = FakeSession([FakeResponse(payload)])
    hits = search_wikipedia(
        "2020-21 Nigeria Professional Football League",
        lang="en",
        limit=5,
        timeout=12.5,
        session=session,  # pyright: ignore[reportArgumentType]
    )

    assert session.headers["User-Agent"] == USER_AGENT
    assert len(session.calls) == 1
    called_url, called_params, called_timeout = session.calls[0]
    assert called_url == "https://en.wikipedia.org/w/api.php"
    assert called_params == {
        "action": "query",
        "list": "search",
        "srsearch": "2020-21 Nigeria Professional Football League",
        "srlimit": 5,
        "format": "json",
    }
    assert called_timeout == 12.5

    assert len(hits) == 2
    assert hits[0].title == "2020–21 Nigeria Professional Football League"
    assert hits[0].url == article_url(
        "en", "2020–21 Nigeria Professional Football League"
    )
    assert hits[0].pageid == 662345
    assert hits[0].snippet == "The 2020–21 season"
    assert parse_search_response({}, lang="fr") == []


def test_api_url_supports_en_fr_ar_and_rejects_unknown_lang() -> None:
    """api_url builds endpoints for en, fr, ar and raises ValueError otherwise."""
    assert api_url("en") == "https://en.wikipedia.org/w/api.php"
    assert api_url("fr") == "https://fr.wikipedia.org/w/api.php"
    assert api_url("ar") == "https://ar.wikipedia.org/w/api.php"
    with pytest.raises(ValueError, match="Unsupported language"):
        api_url("es")


def test_fetch_page_crosscheck_missing_page_and_http_errors() -> None:
    """Missing titles raise WikiPageNotFoundError and network failures raise WikiHttpError."""
    missing_payload = {
        "error": {
            "code": "missingtitle",
            "info": "The page you specified doesn't exist.",
        }
    }
    session_missing = FakeSession([FakeResponse(missing_payload)])
    with pytest.raises(WikiPageNotFoundError, match="missingtitle"):
        fetch_page_crosscheck(
            "Nonexistent Season",
            lang="en",
            session=session_missing,  # pyright: ignore[reportArgumentType]
        )

    session_503 = FakeSession([FakeResponse({}, status_code=503)])
    with pytest.raises(WikiHttpError, match="503"):
        fetch_page_crosscheck(
            "Some Page",
            lang="fr",
            session=session_503,  # pyright: ignore[reportArgumentType]
        )

    session_timeout = FakeSession([requests.Timeout("timed out")])
    with pytest.raises(WikiHttpError, match="timed out"):
        fetch_page_crosscheck(
            "Some Page",
            lang="ar",
            timeout=5.0,
            session=session_timeout,  # pyright: ignore[reportArgumentType]
        )

    session_bad_json = FakeSession([FakeResponse(invalid_json=True)])
    with pytest.raises(WikiHttpError, match="Invalid JSON"):
        fetch_page_crosscheck(
            "Some Page",
            session=session_bad_json,  # pyright: ignore[reportArgumentType]
        )


def test_main_search_json_and_human_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI main() prints clean human-readable and --json output in --search mode."""
    payload = {
        "query": {
            "search": [
                {
                    "title": "Championnat d'Algérie de football 2020-2021",
                    "pageid": 991,
                    "snippet": "Saison 2020-2021",
                }
            ]
        }
    }
    session_json = FakeSession([FakeResponse(payload)])
    code = main(
        ["--lang", "fr", "--search", "Algérie 2020-2021", "--json"],
        session=session_json,  # pyright: ignore[reportArgumentType]
    )
    assert code == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["lang"] == "fr"
    assert parsed["query"] == "Algérie 2020-2021"
    assert parsed["results"][0]["title"] == (
        "Championnat d'Algérie de football 2020-2021"
    )
    assert parsed["results"][0]["url"].startswith("https://fr.wikipedia.org/wiki/")

    session_text = FakeSession([FakeResponse(payload)])
    code = main(
        ["--lang", "fr", "--search", "Algérie 2020-2021"],
        session=session_text,  # pyright: ignore[reportArgumentType]
    )
    assert code == 0
    text_out = capsys.readouterr().out
    assert "Wikipedia search (fr): Algérie 2020-2021" in text_out
    assert "Championnat d'Algérie de football 2020-2021" in text_out


def test_main_page_json_human_and_error_exit_codes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI main() outputs standings, cross-tables, and RSSSF flags, or returns 1 on error."""
    html = """
    <table class="wikitable">
      <caption>League table</caption>
      <tr><th>Pos</th><th>Team</th><th>Pld</th><th>W</th><th>D</th><th>L</th><th>GF</th><th>GA</th><th>GD</th><th>Pts</th></tr>
      <tr><td>1</td><td>Enugu Rangers</td><td>2</td><td>1</td><td>0</td><td>1</td><td>3</td><td>2</td><td>+1</td><td>3</td></tr>
      <tr><td>2</td><td>Enyimba</td><td>2</td><td>1</td><td>0</td><td>1</td><td>2</td><td>3</td><td>-1</td><td>3</td></tr>
    </table>
    <table class="wikitable">
      <caption>Results</caption>
      <tr><th>Home \\ Away</th><th>RAN</th><th>ENY</th></tr>
      <tr><th>Enugu Rangers</th><td>—</td><td>2–0</td></tr>
      <tr><th>Enyimba</th><td>2–1</td><td>—</td></tr>
    </table>
    """
    api_payload = {
        "parse": {
            "title": "2020–21 Nigeria Professional Football League",
            "displaytitle": '<span class="mw-page-title-main">2020–21 Nigeria Professional Football League</span>',
            "externallinks": ["https://www.rsssf.org/tablesn/nig2021.html"],
            "text": {"*": html},
        }
    }

    session_json = FakeSession([FakeResponse(api_payload)])
    code = main(
        ["--page", "2020-21 Nigeria Professional Football League", "--json"],
        session=session_json,  # pyright: ignore[reportArgumentType]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["cites_rsssf"] is True
    assert data["rsssf_urls"] == ["https://www.rsssf.org/tablesn/nig2021.html"]
    assert len(data["standings"]) == 1
    assert data["standings"][0]["rows"][0]["team"] == "Enugu Rangers"
    assert len(data["cross_tables"]) == 1
    assert data["cross_tables"][0]["matches"] == [
        {"home": "Enugu Rangers", "away": "Enyimba", "score": "2-0"},
        {"home": "Enyimba", "away": "Enugu Rangers", "score": "2-1"},
    ]

    session_human = FakeSession([FakeResponse(api_payload)])
    code = main(
        ["--page", "2020-21 Nigeria Professional Football League"],
        session=session_human,  # pyright: ignore[reportArgumentType]
    )
    assert code == 0
    human_out = capsys.readouterr().out
    assert "WARNING — article cites RSSSF (1 link)" in human_out
    assert "https://www.rsssf.org/tablesn/nig2021.html" in human_out
    assert "Enugu Rangers v Enyimba  2-0" in human_out

    session_err = FakeSession(
        [FakeResponse({"error": {"code": "missingtitle", "info": "No such page"}})]
    )
    err_code = main(
        ["--page", "Missing Page"],
        session=session_err,  # pyright: ignore[reportArgumentType]
    )
    assert err_code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Page not found" in captured.err


def test_wiki_crosscheck_script_imports_from_outside_repo_root(
    tmp_path: Path,
) -> None:
    """tools/wiki_crosscheck.py loads cleanly when run directly from another directory."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    probe = (
        "import runpy, sys; "
        f"sys.path[0] = {str(SCRIPT_PATH.parent)!r}; "
        f"runpy.run_path({str(SCRIPT_PATH)!r}, run_name='loaded_tool')"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
