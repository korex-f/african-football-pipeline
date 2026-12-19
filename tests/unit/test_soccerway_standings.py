"""Tests for the Soccerway standings parser (standings.py)."""

from pathlib import Path

import pytest

from african_football.models.source_table import SourceTableRow
from african_football.sources.soccerway.standings import (
    parse_standings_page,
    standings_url,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "soccerway"


def _parse(name: str, season: str = "2023/2024") -> list[SourceTableRow]:
    html = (FIXTURES / name).read_text(encoding="utf-8")
    return parse_standings_page(
        html, league_code="gha-premier", season=season, default_stage="Premier League"
    )


def _sums(rows: list[SourceTableRow]) -> tuple[int, ...]:
    return (
        sum(r.goals_for for r in rows),
        sum(r.goals_against for r in rows),
        sum(r.played for r in rows),
        sum(r.won for r in rows),
        sum(r.drawn for r in rows),
        sum(r.lost for r in rows),
    )


class TestStandingsUrl:
    def test_replaces_results(self):
        url = "https://ng.soccerway.com/ghana/premier-league-2017/results/"
        assert standings_url(url) == (
            "https://ng.soccerway.com/ghana/premier-league-2017/standings/"
        )

    def test_not_a_results_page(self):
        with pytest.raises(ValueError, match="Not a Soccerway results page"):
            standings_url("https://ng.soccerway.com/ghana/premier-league-2017/")


class TestSingleTable:
    def test_rows_and_stage(self):
        rows = _parse("standings.html")
        assert len(rows) == 18
        assert {r.stage for r in rows} == {"Premier League"}
        assert {r.source for r in rows} == {"soccerway"}
        assert [r.row_number for r in rows] == list(range(1, 19))

    def test_sums(self):
        assert _sums(_parse("standings.html")) == (628, 628, 612, 230, 152, 230)

    def test_first_row(self):
        first = _parse("standings.html")[0]
        assert (first.position, first.team_raw) == (1, "Samartex")
        assert (first.played, first.won, first.drawn, first.lost) == (34, 19, 4, 11)
        assert (first.goals_for, first.goals_against, first.points) == (45, 28, 61)
        assert first.note == "Promotion - CAF Champions League (Qualification)"

    def test_last_row(self):
        last = _parse("standings.html")[-1]
        assert (last.position, last.team_raw) == (18, "Real Tamale")
        assert (last.goals_for, last.goals_against, last.points) == (31, 63, 31)
        assert last.note == "Relegation - Division One League"

    def test_middle_row_has_no_note(self):
        assert {r.note for r in _parse("standings.html")[5:10]} == {None}


class TestFixture2017:
    def test_rows_and_sums(self):
        rows = _parse("standings_2017.html", "2017")
        assert len(rows) == 16
        assert {r.stage for r in rows} == {"Premier League"}
        assert _sums(rows) == (530, 530, 480, 179, 122, 179)

    def test_first_and_last_row(self):
        rows = _parse("standings_2017.html", "2017")
        first, last = rows[0], rows[-1]
        assert (first.position, first.team_raw) == (1, "Aduana")
        assert (first.played, first.won, first.drawn, first.lost) == (30, 16, 9, 5)
        assert (first.goals_for, first.goals_against, first.points) == (45, 25, 57)
        assert first.note == "Promotion - CAF Champions League (Qualification)"
        assert (last.position, last.team_raw) == (16, "Bolga AllStars")
        assert (last.goals_for, last.goals_against, last.points) == (21, 78, 12)
        assert last.note == "Relegation"


class TestGroups:
    def test_two_stages(self):
        rows = _parse("standings_groups.html")
        assert len(rows) == 14
        assert [r.stage for r in rows] == ["Group A"] * 7 + ["Group B"] * 7
        assert _sums(rows) == (170, 170, 168, 66, 36, 66)

    def test_numbers_restart(self):
        rows = _parse("standings_groups.html")
        assert [r.position for r in rows] == list(range(1, 8)) * 2
        assert [r.row_number for r in rows] == list(range(1, 8)) * 2

    def test_first_and_last_of_each_group(self):
        rows = _parse("standings_groups.html")
        group_a, group_b = rows[:7], rows[7:]
        assert group_a[0].team_raw == "Etoile Sahel"
        assert group_a[0].points == 25
        assert group_a[0].note == (
            "Promotion - Ligue Professionnelle 1 (Championship Group)"
        )
        assert group_a[-1].team_raw == "Soliman"
        assert group_a[-1].note == "Ligue Professionnelle 1 (Relegation Group)"
        assert group_b[0].team_raw == "Esperance Tunis"
        assert group_b[0].points == 32
        assert group_b[-1].team_raw == "AS Marsa"
        assert group_b[-1].note == "Ligue Professionnelle 1 (Relegation Group)"


def _row_html(points_wrapper: str = "", goals: str = "45:28", team: str = "Samartex"):
    """Build a table with one row, from the first row of the Ghana fixture."""
    points = (
        '<span class="table__cell table__cell--value table__cell--points">58</span>'
    )
    if points_wrapper:
        points = f'<div class="table__cell" title="{points_wrapper}">{points}</div>'
    return f"""
    <div class="ui-table">
      <div class="ui-table__header">
        <div class="table__headerCell--participant">Team</div>
      </div>
      <div class="ui-table__body">
        <div class="ui-table__row">
          <div class="table__cell"><div class="tableCellRank"
            title="Promotion - CAF Champions League (Qualification)">1.</div></div>
          <div class="table__cell"><a class="tableCellParticipant__name">{team}</a></div>
          <span class="table__cell table__cell--value">34</span>
          <span class="table__cell table__cell--value">19</span>
          <span class="table__cell table__cell--value">4</span>
          <span class="table__cell table__cell--value">11</span>
          <span class="table__cell table__cell--value">{goals}</span>
          <span class="table__cell table__cell--value">17</span>
          {points}
        </div>
      </div>
    </div>"""


def _one(html: str) -> list[SourceTableRow]:
    return parse_standings_page(
        html, league_code="gha-premier", season="2023/2024", default_stage="PL"
    )


class TestNote:
    def test_points_deduction_joins_both_texts(self):
        rows = _one(_row_html("-3 points (Federation decision)"))
        assert rows[0].points == 58
        assert rows[0].note == (
            "Promotion - CAF Champions League (Qualification); "
            "-3 points (Federation decision)"
        )

    def test_no_deduction(self):
        rows = _one(_row_html())
        assert rows[0].note == "Promotion - CAF Champions League (Qualification)"


class TestErrors:
    def test_empty_page(self):
        assert _one("<html><body></body></html>") == []

    def test_goals_without_colon(self):
        with pytest.raises(ValueError, match=r"2023/2024.*'PL'.*row 1.*Samartex"):
            _one(_row_html(goals="45-28"))

    def test_bad_number(self):
        with pytest.raises(ValueError, match="row 1"):
            _one(_row_html(goals="x:28"))

    def test_missing_cell(self):
        html = _row_html().replace(
            '<span class="table__cell table__cell--value">17</span>', ""
        )
        with pytest.raises(ValueError, match="6 value cells"):
            _one(html)

    def test_model_rejects_row(self):
        html = _row_html().replace(">19<", ">20<")
        with pytest.raises(ValueError, match="is not played"):
            _one(html)


# ---------------------------------------------------------------------------
# SoccerwayAdapter.parse_tables
# ---------------------------------------------------------------------------

RESULTS_URL = "https://ng.soccerway.com/ghana/premier-league-2023-2024/results/"


class _Logger:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def log(self, message: str, level: str = "INFO", to_console: bool = True) -> None:
        self.messages.append((level, message))

    def log_section(self, title: str) -> None:
        pass


def _adapter_inputs(tmp_path, html: str | None):
    from african_football.models.league_model import LeagueConfig
    from african_football.models.season_model import SeasonRecord, SeasonStatus
    from african_football.sources.raw_store import RawStore
    from african_football.sources.soccerway.adapter import SoccerwayAdapter

    league = LeagueConfig(
        code="gha-premier",
        name="Ghana Premier League",
        country="ghana",
        slug="premier-league",
        fetch_halftime=False,
        timezone="UTC",
    )
    season = SeasonRecord(
        "2023/2024", 2023, 2024, SeasonStatus.COMPLETED, url=RESULTS_URL
    )
    store = RawStore(tmp_path, "soccerway", league.code, season.season)
    documents = []
    if html is not None:
        documents.append(
            store.save(standings_url(RESULTS_URL), "standings.html", html, "UTC")
        )
    logger = _Logger()
    adapter = SoccerwayAdapter(logger)  # type: ignore[arg-type]
    return adapter, league, season, documents, store, logger


def test_parse_tables_gives_the_rows_with_the_league_name_as_stage(tmp_path):
    html = (FIXTURES / "standings.html").read_text(encoding="utf-8")
    adapter, league, season, documents, store, _ = _adapter_inputs(tmp_path, html)

    rows = adapter.parse_tables(league, season, documents, store)

    assert len(rows) == 18
    assert {r.stage for r in rows} == {"Ghana Premier League"}
    assert adapter.missing_standings == []


def test_parse_tables_without_a_standings_document_gives_nothing(tmp_path):
    adapter, league, season, documents, store, _ = _adapter_inputs(tmp_path, None)

    assert adapter.parse_tables(league, season, documents, store) == []


def test_parse_tables_with_an_unreadable_page_gives_nothing_and_warns(tmp_path):
    html = (FIXTURES / "standings.html").read_text(encoding="utf-8")
    # Break the goals of the first row: no colon.
    broken = html.replace("45:28", "45-28", 1)
    assert broken != html
    adapter, league, season, documents, store, logger = _adapter_inputs(
        tmp_path, broken
    )

    assert adapter.parse_tables(league, season, documents, store) == []
    assert adapter.missing_standings == [standings_url(RESULTS_URL)]
    assert any(level == "WARNING" for level, _ in logger.messages)


def test_duplicate_unnamed_tables_get_distinct_stages():
    html = (FIXTURES / "standings.html").read_text(encoding="utf-8")
    rows = parse_standings_page(
        html + html,
        league_code="gha-premier",
        season="2023/2024",
        default_stage="Premier League",
    )

    assert len(rows) == 36
    assert {r.stage for r in rows} == {"Premier League", "Premier League (2)"}
    assert len({(r.stage, r.row_number) for r in rows}) == 36
