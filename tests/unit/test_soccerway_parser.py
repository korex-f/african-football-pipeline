"""
Tests for the Soccerway parser in sources/soccerway/parser.py.

These tests read the saved fixture pages as text. They do not use a
browser or the network.
"""

from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from african_football.models.league_model import LeagueConfig
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.models.source_match import MatchStatus, SourceMatch
from african_football.sources.base import RawDocument
from african_football.sources.soccerway.adapter import SoccerwayAdapter
from african_football.sources.soccerway.parser import (
    MatchPage,
    ResultRow,
    fix_stage_explicit_year_typos,
    parse_kickoff,
    parse_match_page,
    parse_results_page,
    parse_round,
    row_datetime,
    stage_date_window,
    to_source_match,
)
from african_football.utils.logger import PipelineLogger

FIXTURES = Path(__file__).parent.parent / "fixtures" / "soccerway"


def _convert(
    row: ResultRow,
    page: MatchPage | None = None,
    raw_documents: tuple[str, ...] = (),
) -> SourceMatch | None:
    """Call to_source_match with the league context of the tests."""
    return to_source_match(
        row,
        page,
        league_code="npfl",
        season="2023/2024",
        timezone="Africa/Lagos",
        raw_documents=raw_documents,
    )


def _match(
    row: ResultRow,
    page: MatchPage | None = None,
    raw_documents: tuple[str, ...] = (),
) -> SourceMatch:
    """Call _convert, and make sure that the result is a SourceMatch."""
    m = _convert(row, page, raw_documents)
    assert m is not None
    return m


def _read(name: str) -> str:
    return (FIXTURES / name).read_text()


@pytest.fixture(scope="module")
def league_rows() -> list[ResultRow]:
    return parse_results_page(_read("league_results.html"))


@pytest.fixture(scope="module")
def cup_rows() -> list[ResultRow]:
    return parse_results_page(_read("cup_results.html"))


def _row(**changes) -> ResultRow:
    """Make a played league row. Use `changes` to replace fields."""
    fields: dict[str, Any] = dict(
        match_id="h4zYGtCC",
        url="https://ng.soccerway.com/match/a/b/?mid=h4zYGtCC",
        stage="NPFL",
        round_name="Round 38",
        round_number=38,
        date="23.06.2024",
        indicator=None,
        home_team="Akwa United",
        away_team="Rivers United",
        home_score="3",
        away_score="1",
        home_pen=None,
        away_pen=None,
    )
    fields.update(changes)
    return ResultRow(**fields)


# ---------------------------------------------------------------------------
# parse_results_page
# ---------------------------------------------------------------------------


def test_results_page_regular_row(league_rows):
    first = league_rows[0]
    assert first.match_id == "h4zYGtCC"
    assert first.url.startswith("https://ng.soccerway.com/match/")
    assert (first.stage, first.round_name, first.round_number) == (
        "NPFL",
        "Round 38",
        38,
    )
    assert first.date == "23.06.2024"
    assert (first.home_team, first.away_team) == ("Akwa United", "Rivers United")
    assert (first.home_score, first.away_score) == ("3", "1")


def test_results_page_keeps_round_for_later_rows(league_rows):
    # Each row gets the round of the last round marker before it.
    # The fixture has two rows in Round 38, then one row in Round 35.
    assert [r.round_number for r in league_rows] == [38, 38, 35]


def test_results_page_penalty_row(cup_rows):
    final = next(r for r in cup_rows if r.round_name == "Final")
    assert (final.home_score, final.away_score) == ("0", "0")
    assert (final.home_pen, final.away_pen) == ("3", "4")
    assert final.round_number is None


def test_results_page_walkover_row(cup_rows):
    wo = next(r for r in cup_rows if r.round_name == "1/16-finals")
    assert wo.indicator == "WO"
    assert wo.home_score is None or not wo.home_score.isdigit()


def test_results_page_without_stages():
    assert parse_results_page("<html><body></body></html>") == []


# ---------------------------------------------------------------------------
# parse_match_page
# ---------------------------------------------------------------------------


def test_match_page_halftime_and_kickoff():
    page = parse_match_page(_read("match_page.html"))
    assert page.halftime == (2, 1)
    assert page.kickoff == datetime(2024, 6, 23, 16, 0)


def test_match_page_without_data():
    page = parse_match_page("<html><body><p>Not found</p></body></html>")
    assert page == MatchPage(halftime=None, kickoff=None)


# ---------------------------------------------------------------------------
# to_source_match
# ---------------------------------------------------------------------------


def test_played_match_with_match_page():
    page = MatchPage(halftime=(2, 1), kickoff=datetime(2024, 6, 23, 16, 0))
    m = _match(_row(), page, raw_documents=("aa", "bb"))
    assert m.status is MatchStatus.PLAYED
    assert (m.home_goals, m.away_goals) == (3, 1)
    assert (m.ht_home, m.ht_away) == (2, 1)
    assert m.match_date == date(2024, 6, 23)
    assert m.kickoff_local == time(16, 0)
    assert m.timezone == "Africa/Lagos"
    assert m.source == "soccerway"
    assert m.source_match_id == "h4zYGtCC"
    assert m.raw_documents == ("aa", "bb")


def test_date_from_row_when_no_match_page():
    m = _match(_row())
    assert m.match_date == date(2024, 6, 23)
    assert m.kickoff_local is None
    assert m.ht_home is None


def test_awarded_match_without_match_page_gets_the_short_row_date():
    # Ghana 2025/2026: the rows of the current season have no year
    # ('03.04. 15:00'), and an awarded match has no match page.
    row = _row(indicator="Awrd", home_score="3", away_score="0", date="03.04. 15:00")
    m = to_source_match(
        row,
        None,
        league_code="gh_pl",
        season="2025/2026",
        timezone="Africa/Accra",
        near=date(2026, 4, 5),
    )
    assert m is not None
    assert m.status is MatchStatus.AWARDED
    assert m.match_date == date(2026, 4, 3)
    assert m.kickoff_local == time(15, 0)


@pytest.mark.parametrize(
    ("text", "season", "near", "expected"),
    [
        ("23.06.2024", "2023/2024", None, (date(2024, 6, 23), None)),
        ("23.05. 15:00", "2025/2026", date(2026, 5, 24), (date(2026, 5, 23), time(15))),
        # A season over two years: the year nearest to the row above.
        ("20.12. 16:00", "2025/2026", date(2026, 1, 3), (date(2025, 12, 20), time(16))),
        # Without a row above: a month from July is in the first year.
        ("20.08.", "2025/2026", None, (date(2025, 8, 20), None)),
        ("20.03.", "2025/2026", None, (date(2026, 3, 20), None)),
        # A season in one year.
        ("20.03. 15:00", "2019", None, (date(2019, 3, 20), time(15))),
        # 29 February exists only in a leap year.
        ("29.02.", "2023/2024", None, (date(2024, 2, 29), None)),
        ("Postp.", "2025/2026", None, (None, None)),
        (None, "2025/2026", None, (None, None)),
    ],
)
def test_row_datetime(text, season, near, expected):
    assert row_datetime(text, season, near) == expected


def test_penalty_shootout_keeps_goals_and_penalties_apart():
    row = _row(home_score="0", away_score="0", home_pen="3", away_pen="4")
    m = _match(row)
    assert (m.home_goals, m.away_goals) == (0, 0)
    assert (m.pen_home, m.pen_away) == (3, 4)
    assert m.status is MatchStatus.PLAYED


def test_walkover_without_score():
    row = _row(indicator="WO", home_score="-", away_score="-")
    m = _match(row)
    assert m.status is MatchStatus.AWARDED
    assert m.home_goals is None and m.away_goals is None


def test_awarded_match_with_score():
    row = _row(indicator="AWRD", home_score="3", away_score="0")
    m = _match(row)
    assert m.status is MatchStatus.AWARDED
    assert (m.home_goals, m.away_goals) == (3, 0)


@pytest.mark.parametrize(
    "changes",
    [
        {"home_team": None},
        {"away_team": ""},
        {"home_score": "-", "away_score": "-"},
        {"away_score": None},
    ],
)
def test_unusable_row_gives_none(changes):
    assert _convert(_row(**changes)) is None


def test_bad_penalty_data_is_an_error():
    # A shootout after a 2-1 result is not possible.
    row = _row(home_score="2", away_score="1", home_pen="4", away_pen="3")
    with pytest.raises(ValidationError, match="needs a draw"):
        _convert(row)


def test_fixture_pages_give_valid_source_matches(league_rows, cup_rows):
    # All rows in the fixtures must give a valid SourceMatch, or None.
    for row in league_rows + cup_rows:
        _convert(row)


# ---------------------------------------------------------------------------
# parse_round and parse_kickoff
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Round 12", 12), ("round 1", 1), ("Semi-finals", None), ("Round A", None)],
)
def test_parse_round(text, expected):
    assert parse_round(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("15.09.2023 19:30", "15.09.2023 19:30"),
        ("  15.09.2023\n19:30 ", "15.09.2023 19:30"),
        ("15.09.2023", None),
        ("Postponed", None),
        (None, None),
    ],
)
def test_parse_kickoff(text, expected):
    assert parse_kickoff(text) == expected


@pytest.mark.parametrize("bad_kickoff", ["31.02.2024 15:00", "12.03.2024 25:00"])
def test_parse_match_page_ignores_invalid_kickoff(bad_kickoff):
    html = f'<div class="duelParticipant__startTime"><div>{bad_kickoff}</div></div>'
    page = parse_match_page(html)
    assert page.kickoff is None


def test_row_datetime_ignores_invalid_clock_time():
    assert row_datetime("15.09.2023 25:00", "2023/2024") == (date(2023, 9, 15), None)


def test_row_datetime_with_date_window_and_leap_day_fallback():
    assert row_datetime("18.07.", "2025/2026", date_window=(11, 2025)) == (
        date(2026, 7, 18),
        None,
    )
    assert row_datetime("08.11.", "2025/2026", date_window=(11, 2025)) == (
        date(2025, 11, 8),
        None,
    )
    # 29 February in 2023/2024 falls back to the valid leap-year candidate.
    assert row_datetime("29.02.", "2023/2024", date_window=(7, 2022)) == (
        date(2024, 2, 29),
        None,
    )


def test_stage_date_window_returns_none_for_single_year_or_explicit_years():
    rows = [_row(match_id="m1", date="20.03.")]
    assert stage_date_window(rows, "2024") is None
    explicit = [_row(match_id="m2", date="20.03.2024")]
    assert stage_date_window(explicit, "2023/2024") is None


def test_stage_date_window_sl_pl_2025_2026_newest_first():
    # Bug A (sl_pl 2025/2026): newest-first rows from Round 34 (18.07.) down to
    # Round 1 (08.11.). Every Jan-Jul row must get 2026 and Nov-Dec must get 2025.
    rows = [
        _row(match_id="r34", round_name="Round 34", round_number=34, date="18.07."),
        _row(match_id="r33", round_name="Round 33", round_number=33, date="11.07."),
        _row(match_id="r30", round_name="Round 30", round_number=30, date="20.06."),
        _row(match_id="r20", round_name="Round 20", round_number=20, date="15.03."),
        _row(match_id="r9", round_name="Round 9", round_number=9, date="02.01."),
        _row(match_id="r8", round_name="Round 8", round_number=8, date="28.12."),
        _row(match_id="r1", round_name="Round 1", round_number=1, date="08.11."),
    ]
    window = stage_date_window(rows, "2025/2026")
    assert window is not None
    dates = {
        r.match_id: row_datetime(r.date, "2025/2026", date_window=window)[0]
        for r in rows
    }
    assert dates == {
        "r34": date(2026, 7, 18),
        "r33": date(2026, 7, 11),
        "r30": date(2026, 6, 20),
        "r20": date(2026, 3, 15),
        "r9": date(2026, 1, 2),
        "r8": date(2025, 12, 28),
        "r1": date(2025, 11, 8),
    }


def test_stage_date_window_za_psl_2000_2001_postponed_matches():
    # Bug B (za_psl 2000/2001): Round 3 (Aug 2000) contains postponed matches
    # played on 14.02. and 17.01. (both must be 2001, not 2000).
    rows = [
        _row(match_id="r34", round_name="Round 34", round_number=34, date="09.06."),
        _row(match_id="r20", round_name="Round 20", round_number=20, date="10.02."),
        _row(match_id="r10", round_name="Round 10", round_number=10, date="18.11."),
        _row(match_id="r4", round_name="Round 4", round_number=4, date="19.08."),
        _row(match_id="r3p2", round_name="Round 3", round_number=3, date="14.02."),
        _row(match_id="r3p1", round_name="Round 3", round_number=3, date="17.01."),
        _row(match_id="r3", round_name="Round 3", round_number=3, date="12.08."),
        _row(match_id="r1", round_name="Round 1", round_number=1, date="08.08."),
    ]
    window = stage_date_window(rows, "2000/2001")
    assert window is not None
    dates = {
        r.match_id: row_datetime(r.date, "2000/2001", date_window=window)[0]
        for r in rows
    }
    assert dates["r3p2"] == date(2001, 2, 14)
    assert dates["r3p1"] == date(2001, 1, 17)
    assert dates["r3"] == date(2000, 8, 12)
    assert dates["r1"] == date(2000, 8, 8)
    assert dates["r34"] == date(2001, 6, 9)


def test_stage_date_window_uses_kickoff_anchors():
    rows = [
        _row(
            match_id="r34_awrd", round_name="Round 34", round_number=34, date="18.07."
        ),
        _row(
            match_id="r34_played", round_name="Round 34", round_number=34, date="18.07."
        ),
        _row(match_id="r1", round_name="Round 1", round_number=1, date="08.11."),
    ]
    window = stage_date_window(
        rows,
        "2025/2026",
        kickoffs={"r34_played": date(2026, 7, 18)},
    )
    assert window is not None
    assert row_datetime("18.07.", "2025/2026", date_window=window)[0] == date(
        2026, 7, 18
    )


def test_adapter_parse_infers_stage_window_from_newest_first_results(tmp_path):
    def _html_row(match_id: str, date_text: str) -> str:
        return (
            f'<div class="event__match" id="g_1_{match_id}">'
            f'<a class="eventRowLink" href="/match/a/b/?mid={match_id}"></a>'
            f'<div data-testid="wcl-stageTime">'
            f'<span class="wcl-dateContent_abc">{date_text}</span>'
            f"</div>"
            f'<div class="event__homeParticipant"><span class="wcl-name_abc">Team A</span></div>'
            f'<div class="event__awayParticipant"><span class="wcl-name_abc">Team B</span></div>'
            f'<span class="event__score--home">2</span>'
            f'<span class="event__score--away">1</span>'
            f"</div>"
        )

    results_html = (
        '<div class="headerLeague__wrapper">'
        '<div class="headerLeague__title-text">Premier League</div></div>'
        '<div class="event__round">Round 34</div>'
        + _html_row("r34", "18.07.")
        + '<div class="event__round">Round 30</div>'
        + _html_row("r30", "20.06.")
        + '<div class="event__round">Round 9</div>'
        + _html_row("r9", "02.01.")
        + '<div class="event__round">Round 8</div>'
        + _html_row("r8", "28.12.")
        + '<div class="event__round">Round 1</div>'
        + _html_row("r1", "08.11.")
    )
    results_url = (
        "https://ng.soccerway.com/sierra-leone/premier-league-2025-2026/results/"
    )
    doc = RawDocument(
        source="soccerway",
        url=results_url,
        path="results.html",
        sha256="abc123",
        fetched_at=datetime(2026, 7, 20, 12, 0),
        timezone="Africa/Freetown",
    )

    class _StubStore:
        def load(self, document: RawDocument) -> str:
            assert document.url == results_url
            return results_html

    league = LeagueConfig(
        country="sierra_leone",
        code="sl_pl",
        name="Premier League",
        slug="premier-league",
        timezone="Africa/Freetown",
        fetch_halftime=False,
    )
    season = SeasonRecord(
        season="2025/2026",
        start_year=2025,
        end_year=2026,
        status=SeasonStatus.COMPLETED,
        url=results_url,
    )
    adapter = SoccerwayAdapter(PipelineLogger(tmp_path / "logs"))
    matches = adapter.parse(league, season, [doc], _StubStore())  # type: ignore[arg-type]
    by_id = {m.source_match_id: m.match_date for m in matches}
    assert by_id == {
        "r34": date(2026, 7, 18),
        "r30": date(2026, 6, 20),
        "r9": date(2026, 1, 2),
        "r8": date(2025, 12, 28),
        "r1": date(2025, 11, 8),
    }


def test_fix_stage_explicit_year_typos_repairs_za_psl_2000_2001():
    def _sm(match_id: str, round_number: int, match_date: date) -> SourceMatch:
        return SourceMatch(
            source="soccerway",
            source_match_id=match_id,
            league_code="za_psl",
            season="2000/2001",
            stage="PSL",
            round_name=f"Round {round_number}",
            round_number=round_number,
            match_date=match_date,
            timezone="Africa/Johannesburg",
            home_team_raw="Home",
            away_team_raw="Away",
            home_goals=1,
            away_goals=0,
            status=MatchStatus.PLAYED,
        )

    matches = [
        _sm("r1_a", 1, date(2000, 8, 8)),
        _sm("r1_b", 1, date(2000, 8, 9)),
        _sm("r3_norm", 3, date(2000, 8, 18)),
        _sm("r3_sundowns", 3, date(2000, 1, 17)),
        _sm("r3_hellenic", 3, date(2000, 2, 14)),
        _sm("r34_end", 34, date(2001, 6, 9)),
    ]
    fixed = fix_stage_explicit_year_typos(matches, "2000/2001")
    by_id = {m.source_match_id: m.match_date for m in fixed}
    assert by_id == {
        "r1_a": date(2000, 8, 8),
        "r1_b": date(2000, 8, 9),
        "r3_norm": date(2000, 8, 18),
        "r3_sundowns": date(2001, 1, 17),
        "r3_hellenic": date(2001, 2, 14),
        "r34_end": date(2001, 6, 9),
    }


def test_fix_stage_explicit_year_typos_keeps_legitimate_july_and_single_year():
    def _sm(match_id: str, season: str, rn: int, match_date: date) -> SourceMatch:
        return SourceMatch(
            source="soccerway",
            source_match_id=match_id,
            league_code="za_psl",
            season=season,
            stage="PSL",
            round_name=f"Round {rn}",
            round_number=rn,
            match_date=match_date,
            timezone="Africa/Johannesburg",
            home_team_raw="Home",
            away_team_raw="Away",
            home_goals=1,
            away_goals=0,
            status=MatchStatus.PLAYED,
        )

    multi = [
        _sm("early_jul", "2000/2001", 1, date(2000, 7, 15)),
        _sm("r1_a", "2000/2001", 1, date(2000, 8, 8)),
        _sm("r1_b", "2000/2001", 1, date(2000, 8, 9)),
        _sm("r34_end", "2000/2001", 34, date(2001, 6, 9)),
    ]
    assert fix_stage_explicit_year_typos(multi, "2000/2001") == multi

    single = [
        _sm("r1_a", "2024", 1, date(2024, 8, 8)),
        _sm("r1_b", "2024", 1, date(2024, 8, 9)),
        _sm("r3_jan", "2024", 3, date(2024, 1, 17)),
    ]
    assert fix_stage_explicit_year_typos(single, "2024") == single


def test_fix_stage_explicit_year_typos_skips_shift_past_season_end_window():
    def _sm(match_id: str, rn: int, match_date: date) -> SourceMatch:
        return SourceMatch(
            source="soccerway",
            source_match_id=match_id,
            league_code="za_psl",
            season="2000/2001",
            stage="PSL",
            round_name=f"Round {rn}",
            round_number=rn,
            match_date=match_date,
            timezone="Africa/Johannesburg",
            home_team_raw="Home",
            away_team_raw="Away",
            home_goals=1,
            away_goals=0,
            status=MatchStatus.PLAYED,
        )

    matches = [
        _sm("r1_a", 1, date(2000, 8, 8)),
        _sm("r1_b", 1, date(2000, 8, 9)),
        _sm("too_late", 3, date(2000, 3, 20)),
        _sm("end", 20, date(2001, 1, 5)),
    ]
    assert fix_stage_explicit_year_typos(matches, "2000/2001") == matches


def test_adapter_parse_repairs_explicit_year_typos_in_za_psl_2000_2001(tmp_path):
    def _html_row(match_id: str, date_text: str) -> str:
        return (
            f'<div class="event__match" id="g_1_{match_id}">'
            f'<a class="eventRowLink" href="/match/a/b/?mid={match_id}"></a>'
            f'<div data-testid="wcl-stageTime">'
            f'<span class="wcl-dateContent_abc">{date_text}</span>'
            f"</div>"
            f'<div class="event__homeParticipant"><span class="wcl-name_abc">Team A</span></div>'
            f'<div class="event__awayParticipant"><span class="wcl-name_abc">Team B</span></div>'
            f'<span class="event__score--home">2</span>'
            f'<span class="event__score--away">1</span>'
            f"</div>"
        )

    results_html = (
        '<div class="headerLeague__wrapper">'
        '<div class="headerLeague__title-text">PSL</div></div>'
        '<div class="event__round">Round 34</div>'
        + _html_row("r34", "09.06.2001")
        + '<div class="event__round">Round 3</div>'
        + _html_row("r3norm", "18.08.2000")
        + _html_row("r3sundowns", "17.01.2000")
        + _html_row("r3hellenic", "14.02.2000")
        + '<div class="event__round">Round 1</div>'
        + _html_row("r1a", "08.08.2000")
        + _html_row("r1b", "09.08.2000")
    )
    results_url = "https://ng.soccerway.com/south-africa/psl-2000-2001/results/"
    doc = RawDocument(
        source="soccerway",
        url=results_url,
        path="results.html",
        sha256="def456",
        fetched_at=datetime(2001, 6, 10, 12, 0),
        timezone="Africa/Johannesburg",
    )

    class _StubStore:
        def load(self, document: RawDocument) -> str:
            assert document.url == results_url
            return results_html

    league = LeagueConfig(
        country="south_africa",
        code="za_psl",
        name="PSL",
        slug="psl",
        timezone="Africa/Johannesburg",
        fetch_halftime=False,
    )
    season = SeasonRecord(
        season="2000/2001",
        start_year=2000,
        end_year=2001,
        status=SeasonStatus.COMPLETED,
        url=results_url,
    )
    adapter = SoccerwayAdapter(PipelineLogger(tmp_path / "logs"))
    matches = adapter.parse(league, season, [doc], _StubStore())  # type: ignore[arg-type]
    by_id = {m.source_match_id: m.match_date for m in matches}
    assert by_id == {
        "r34": date(2001, 6, 9),
        "r3norm": date(2000, 8, 18),
        "r3sundowns": date(2001, 1, 17),
        "r3hellenic": date(2001, 2, 14),
        "r1a": date(2000, 8, 8),
        "r1b": date(2000, 8, 9),
    }
