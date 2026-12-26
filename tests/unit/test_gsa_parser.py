"""
Tests for sources/gsa/parser.py.

Fixtures mirror the real HTML structure observed on globalsportsarchive.com
competition pages, gameweek widget responses, and match detail pages.
"""

from datetime import date, time

from african_football.models.source_match import MatchStatus
from african_football.sources.gsa.parser import (
    fix_round_year_typos,
    parse_competition_meta,
    parse_halftime,
    parse_matches,
    parse_standings,
)

COMPETITION_HTML = """
<html>
<head>
  <title>Morocco - Botola Pro Inwi 1 2026/2027 - Standings, Fixtures &amp; Stats - Soccer | Global Sports Archive</title>
</head>
<body>
  <div class="gsa-comp-dropdown gsa-w-150">
    <div class="gsa-comp-dropdown__list">
      <div class="gsa-comp-dropdown__list-item" data-value="77373">
        <a href="https://globalsportsarchive.com/en/soccer/competition/botola-pro-inwi-1-2025-2026/77373">2025/2026</a>
      </div>
      <div class="gsa-comp-dropdown__list-item" data-value="73486">
        <a href="https://globalsportsarchive.com/en/soccer/competition/botola-pro-inwi-1-2024-2025/73486">2024/2025</a>
      </div>
      <div class="gsa-comp-dropdown__list-item" data-value="en">
        <a href="/en/soccer/competition/ignore-me">EN</a>
      </div>
    </div>
  </div>

  <div class="gsa-widget-match-competition-list__rounds-item__title"
       data-sport="soccer"
       data-round_key="163774"
       data-competition_id="81599"
       data-clear_on_collapse="false">
    Regular Season
  </div>

  <div class="gsa-comp-calendar gsa-border-top"
       data-sport="soccer"
       data-type="gameweek"
       data-mode="calendar"
       data-current="163774_11"
       data-competition_id="81599"
       data-weeks='{"163774_1":1,"163774_2":2,"163774_3":3}'>
  </div>

  <div class="gsa-widget-match-team-standing">
    <div class="gsa-widget-match-team-standing__swiper-title">Standings</div>
    <div class="gsa-comp-table">
      <div class="gsa-comp-table__header">Header</div>
      <div class="gsa-comp-table__row gsa-column-8 gsa-px-3">
        <div class="gsa-comp-table__row-ranking">1</div>
        <div class="gsa-flex-center"><img alt="logo of Pyramids FC" /></div>
        <a class="gsa-comp-table__row-item gsa-comp-table__row-team" href="/team/19787/">
          <div class="gsa-d-sm-md-none">Pyramids FC&nbsp;(CW)</div>
          <div class="gsa-d-sm-md-block gsa-d-none">Pyramids&nbsp;(CW)</div>
        </a>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_total">12</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_won">11</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_draw">1</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_lost">0</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-score_for">25</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-score_against">4</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-score_difference">21</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-points">34</div>
      </div>
      <div class="gsa-comp-table__row gsa-column-8 gsa-px-3">
        <div class="gsa-comp-table__row-ranking">2</div>
        <div class="gsa-flex-center"><img alt="logo of COD Meknès" /></div>
        <a class="gsa-comp-table__row-item gsa-comp-table__row-team" href="/team/16629/">
          <div class="gsa-d-sm-md-none">COD Meknès</div>
          <div class="gsa-d-sm-md-block gsa-d-none">COD Meknès</div>
        </a>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_total">10</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_won">6</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_draw">2</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-matches_lost">2</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-score_for">15</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-score_against">8</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-score_difference">7</div>
        <div class="gsa-comp-table__row-item gsa-comp-table__stat-points">20</div>
      </div>
    </div>
  </div>
</body>
</html>
"""

GAMEWEEK_HTML = """
<div class="gsa-widget-gameweek-round-content">
  <a href="https://globalsportsarchive.com/en/soccer/match/2026-09-24/us-amal-tiznit-vs-ir-tanger/4509762"
     class="gsa-match-row" data-match_id="4509762" data-sport="soccer">
    <p class="gsa-match-row__date">24.09.2026</p>
    <div class="gsa-match-row__body">
      <div class="gsa-match-row__team gsa-match-row__team--a">
        <span class="gsa-match-row__name gsa-match-row__name--full">US Amal Tiznit</span>
        <span class="gsa-match-row__name gsa-match-row__name--short">Amal Tiznit</span>
      </div>
      <div class="gsa-match-row__score">
        <div class="gsa-match-played">
          <div>1</div><div>&nbsp;:&nbsp;</div><div>3</div>
        </div>
      </div>
      <div class="gsa-match-row__team gsa-match-row__team--b">
        <span class="gsa-match-row__name gsa-match-row__name--full">IR Tanger</span>
      </div>
    </div>
  </a>
  <a href="https://globalsportsarchive.com/en/soccer/match/2026-12-24/as-far-vs-raja/4614506"
     class="gsa-match-row" data-match_id="4614506" data-sport="soccer">
    <p class="gsa-match-row__date">24.12.2026</p>
    <div class="gsa-match-row__body">
      <div class="gsa-match-row__team gsa-match-row__team--a">
        <span class="gsa-match-row__name gsa-match-row__name--full">AS FAR</span>
      </div>
      <div class="gsa-match-row__score">
        <p class="gsa-text-grey">19:00</p>
      </div>
      <div class="gsa-match-row__team gsa-match-row__team--b">
        <span class="gsa-match-row__name gsa-match-row__name--full">Raja Club Athletic</span>
      </div>
    </div>
  </a>
  <a href="https://globalsportsarchive.com/en/soccer/match/2026-12-24/el-ahly-vs-zamalek/4444276"
     class="gsa-match-row" data-match_id="4444276" data-sport="soccer">
    <p class="gsa-match-row__date">1'</p>
    <div class="gsa-match-row__body">
      <div class="gsa-match-row__team gsa-match-row__team--a">
        <span class="gsa-match-row__name gsa-match-row__name--full">El Ahly SC</span>
      </div>
      <div class="gsa-match-row__score">
        <div class="gsa-match-playing">
          <div>0</div><div>&nbsp;:&nbsp;</div><div>0</div>
        </div>
      </div>
      <div class="gsa-match-row__team gsa-match-row__team--b">
        <span class="gsa-match-row__name gsa-match-row__name--full">Zamalek SC</span>
      </div>
    </div>
  </a>
  <a href="/en/soccer/match/2026-10-01/a-vs-b/9001" class="gsa-match-row" data-match_id="9001">
    <p class="gsa-match-row__date">01.10.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">Team A</span>
    </div>
    <div class="gsa-match-row__score"><p>Postponed</p></div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">Team B</span>
    </div>
  </a>
  <a href="/en/soccer/match/2026-10-02/c-vs-d/9002" class="gsa-match-row" data-match_id="9002">
    <p class="gsa-match-row__date">02.10.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">Team C</span>
    </div>
    <div class="gsa-match-row__score"><p>Cancelled</p></div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">Team D</span>
    </div>
  </a>
  <a href="/en/soccer/match/2026-10-03/e-vs-f/9003" class="gsa-match-row" data-match_id="9003">
    <p class="gsa-match-row__date">03.10.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">Team E</span>
    </div>
    <div class="gsa-match-row__score"><p>3 : 0 AWD</p></div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">Team F</span>
    </div>
  </a>
  <a href="/en/soccer/match/2026-10-04/g-vs-h/9004" class="gsa-match-row" data-match_id="9004">
    <p class="gsa-match-row__date">04.10.2026</p>
    <div class="gsa-match-row__team gsa-match-row__team--a">
      <span class="gsa-match-row__name--full">Team G</span>
    </div>
    <div class="gsa-match-row__score"><p>Abandoned</p></div>
    <div class="gsa-match-row__team gsa-match-row__team--b">
      <span class="gsa-match-row__name--full">Team H</span>
    </div>
  </a>
</div>
"""

MATCH_DETAIL_HTML = """
<html>
<body>
  <div class="gsa-match-timeline">
    <div class="gsa-match-timeline__content-head">
      <div class="gsa-match-timeline__content-period">
        <div class="gsa-match-timeline__content-period__label">2nd Half  -</div>
      </div>
    </div>
    <div class="gsa-match-timeline__content-head">
      <div class="gsa-match-timeline__content-period">
        <div class="gsa-match-timeline__content-period__label">1st Half 1 - 0</div>
      </div>
    </div>
  </div>
</body>
</html>
"""


def test_parse_competition_meta_extracts_ids_weeks_stage_and_seasons():
    meta = parse_competition_meta(COMPETITION_HTML)

    assert meta.competition_id == "81599"
    assert meta.round_key == "163774"
    assert meta.weeks == {"163774_1": 1, "163774_2": 2, "163774_3": 3}
    assert meta.stage == "Regular Season"
    assert meta.sport == "soccer"
    assert meta.current_season == "2026/2027"
    assert len(meta.seasons) == 2
    assert meta.seasons[0].label == "2025/2026"
    assert meta.seasons[0].competition_id == "77373"
    assert meta.seasons[0].url.endswith("/botola-pro-inwi-1-2025-2026/77373")
    assert meta.seasons[1].label == "2024/2025"


def test_parse_competition_meta_handles_missing_widgets_and_bad_json():
    html = '<div class="gsa-comp-calendar" data-competition_id="1" data-weeks="not-json"></div>'
    meta = parse_competition_meta(html)

    assert meta.competition_id == "1"
    assert meta.round_key is None
    assert meta.weeks == {}
    assert meta.stage is None
    assert meta.seasons == ()


def test_parse_matches_handles_played_scheduled_live_and_status_markers():
    matches = parse_matches(
        GAMEWEEK_HTML,
        league_code="ma_botola",
        season="2026/2027",
        timezone="Africa/Casablanca",
        source_url="https://globalsportsarchive.com/en/widget/match_competition_round_gameweek",
        stage="Regular Season",
        round_name="Gameweek 1",
        round_number=1,
        raw_documents=("abc123",),
    )

    by_id = {m.source_match_id: m for m in matches}
    assert len(by_id) == 7

    played = by_id["gsa:4509762"]
    assert played.source == "gsa"
    assert played.match_date == date(2026, 9, 24)
    assert played.home_team_raw == "US Amal Tiznit"
    assert played.away_team_raw == "IR Tanger"
    assert (played.home_goals, played.away_goals) == (1, 3)
    assert played.status is MatchStatus.PLAYED
    assert played.stage == "Regular Season"
    assert played.round_name == "Gameweek 1"
    assert played.round_number == 1
    assert played.raw_documents == ("abc123",)

    scheduled = by_id["gsa:4614506"]
    assert scheduled.match_date == date(2026, 12, 24)
    assert scheduled.kickoff_local == time(19, 0)
    assert (scheduled.home_goals, scheduled.away_goals) == (None, None)
    assert scheduled.status is MatchStatus.UNKNOWN

    live = by_id["gsa:4444276"]
    assert live.match_date == date(2026, 12, 24)
    assert (live.home_goals, live.away_goals) == (None, None)
    assert live.status is MatchStatus.UNKNOWN

    assert by_id["gsa:9001"].status is MatchStatus.POSTPONED
    assert by_id["gsa:9001"].home_goals is None
    assert by_id["gsa:9001"].source_url == (
        "https://globalsportsarchive.com/en/soccer/match/2026-10-01/a-vs-b/9001"
    )

    assert by_id["gsa:9002"].status is MatchStatus.CANCELLED
    assert by_id["gsa:9002"].home_goals is None

    awarded = by_id["gsa:9003"]
    assert awarded.status is MatchStatus.AWARDED
    assert (awarded.home_goals, awarded.away_goals) == (3, 0)

    abandoned = by_id["gsa:9004"]
    assert abandoned.status is MatchStatus.ABANDONED
    assert (abandoned.home_goals, abandoned.away_goals) == (None, None)


def test_parse_standings_extracts_rows_and_splits_qualifier_notes():
    rows = parse_standings(
        COMPETITION_HTML,
        league_code="ma_botola",
        season="2026/2027",
        source_url="https://globalsportsarchive.com/competition/soccer/botola-pro-inwi-1-2026-2027/regular-season/163774/",
        stage="Regular Season",
        raw_documents=("sha256",),
    )

    assert len(rows) == 2

    first = rows[0]
    assert first.source == "gsa"
    assert first.league_code == "ma_botola"
    assert first.season == "2026/2027"
    assert first.stage == "Regular Season"
    assert first.row_number == 1
    assert first.position == 1
    assert first.team_raw == "Pyramids FC"
    assert first.note == "CW"
    assert (first.played, first.won, first.drawn, first.lost) == (12, 11, 1, 0)
    assert (first.goals_for, first.goals_against, first.points) == (25, 4, 34)

    second = rows[1]
    assert second.row_number == 2
    assert second.position == 2
    assert second.team_raw == "COD Meknès"
    assert second.note is None
    assert (second.played, second.won, second.drawn, second.lost) == (10, 6, 2, 2)


def test_parse_standings_uses_non_generic_group_heading():
    html = """
    <div class="gsa-widget-match-team-standing">
      <div class="gsa-widget-match-team-standing__swiper-title">Group A</div>
      <div class="gsa-comp-table">
        <div class="gsa-comp-table__row">
          <div class="gsa-comp-table__row-ranking">1</div>
          <a class="gsa-comp-table__row-team"><div class="gsa-d-sm-md-none">Club A</div></a>
          <div class="gsa-comp-table__stat-matches_total">2</div>
          <div class="gsa-comp-table__stat-matches_won">2</div>
          <div class="gsa-comp-table__stat-matches_draw">0</div>
          <div class="gsa-comp-table__stat-matches_lost">0</div>
          <div class="gsa-comp-table__stat-score_for">4</div>
          <div class="gsa-comp-table__stat-score_against">1</div>
          <div class="gsa-comp-table__stat-points">6</div>
        </div>
      </div>
    </div>
    """
    rows = parse_standings(html, league_code="eg_pl", season="2026/2027")
    assert len(rows) == 1
    assert rows[0].stage == "Group A"


def test_parse_standings_reads_per_table_standing_titles_for_multi_zone_pages():
    html = """
    <div class="gsa-widget-match-team-standing">
      <div class="gsa-widget-match-team-standing__swiper-title">Standings</div>
      <div class="gsa-match-standing">
        <div class="gsa-match-standing__title">Zone A</div>
        <div class="gsa-comp-table">
          <div class="gsa-comp-table__row">
            <div class="gsa-comp-table__row-ranking">1</div>
            <a class="gsa-comp-table__row-team"><div class="gsa-d-sm-md-none">Club A</div></a>
            <div class="gsa-comp-table__stat-matches_total">2</div>
            <div class="gsa-comp-table__stat-matches_won">2</div>
            <div class="gsa-comp-table__stat-matches_draw">0</div>
            <div class="gsa-comp-table__stat-matches_lost">0</div>
            <div class="gsa-comp-table__stat-score_for">4</div>
            <div class="gsa-comp-table__stat-score_against">1</div>
            <div class="gsa-comp-table__stat-points">6</div>
          </div>
        </div>
      </div>
      <div class="gsa-match-standing">
        <div class="gsa-match-standing__title">Zone B</div>
        <div class="gsa-comp-table">
          <div class="gsa-comp-table__row">
            <div class="gsa-comp-table__row-ranking">1</div>
            <a class="gsa-comp-table__row-team"><div class="gsa-d-sm-md-none">Club B</div></a>
            <div class="gsa-comp-table__stat-matches_total">2</div>
            <div class="gsa-comp-table__stat-matches_won">1</div>
            <div class="gsa-comp-table__stat-matches_draw">1</div>
            <div class="gsa-comp-table__stat-matches_lost">0</div>
            <div class="gsa-comp-table__stat-score_for">3</div>
            <div class="gsa-comp-table__stat-score_against">2</div>
            <div class="gsa-comp-table__stat-points">4</div>
          </div>
        </div>
      </div>
    </div>
    """
    rows = parse_standings(html, league_code="cg_l1", season="2026/2027")
    assert [(r.stage, r.row_number, r.team_raw) for r in rows] == [
        ("Zone A", 1, "Club A"),
        ("Zone B", 1, "Club B"),
    ]


def test_parse_standings_disambiguates_duplicate_unnamed_tables():
    row_html = """
        <div class="gsa-comp-table">
          <div class="gsa-comp-table__row">
            <div class="gsa-comp-table__row-ranking">1</div>
            <a class="gsa-comp-table__row-team"><div class="gsa-d-sm-md-none">Club X</div></a>
            <div class="gsa-comp-table__stat-matches_total">1</div>
            <div class="gsa-comp-table__stat-matches_won">1</div>
            <div class="gsa-comp-table__stat-matches_draw">0</div>
            <div class="gsa-comp-table__stat-matches_lost">0</div>
            <div class="gsa-comp-table__stat-score_for">2</div>
            <div class="gsa-comp-table__stat-score_against">0</div>
            <div class="gsa-comp-table__stat-points">3</div>
          </div>
        </div>
    """
    html = f"<div>{row_html}{row_html}</div>"
    rows = parse_standings(html, league_code="za_psl", season="2025/2026")
    assert [(r.stage, r.row_number) for r in rows] == [
        ("Regular Season", 1),
        ("Regular Season (2)", 1),
    ]


def _gsa_match(match_id: str, round_number: int, match_date: date | None):
    from african_football.models.source_match import SourceMatch

    return SourceMatch(
        source="gsa",
        source_match_id=f"gsa:{match_id}",
        league_code="bf_pl",
        season="2005/2006",
        stage="Regular Season",
        round_name=f"Round {round_number}",
        round_number=round_number,
        match_date=match_date,
        home_team_raw=f"Home {match_id}",
        away_team_raw=f"Away {match_id}",
        home_goals=1,
        away_goals=0,
        status=MatchStatus.PLAYED,
        timezone="Africa/Ouagadougou",
    )


def test_fix_round_year_typos_repairs_off_by_one_year_in_round():
    matches = [
        _gsa_match("1", 20, date(2006, 5, 6)),
        _gsa_match("2", 20, date(2006, 5, 6)),
        _gsa_match("3", 20, date(2006, 5, 7)),
        _gsa_match("4", 20, date(2006, 5, 7)),
        _gsa_match("5", 20, date(2007, 5, 6)),  # +1 year typo (bf_pl 2005/2006)
        _gsa_match("6", 20, date(2005, 5, 6)),  # -1 year typo
    ]
    repaired = fix_round_year_typos(matches, "2005/2006")
    assert [m.match_date for m in repaired] == [
        date(2006, 5, 6),
        date(2006, 5, 6),
        date(2006, 5, 7),
        date(2006, 5, 7),
        date(2006, 5, 6),
        date(2006, 5, 6),
    ]


def test_fix_round_year_typos_preserves_postponed_and_covid_resumed_rounds():
    matches = [
        # Normal round with one match postponed by 45 days (<= 240d): untouched
        _gsa_match("1", 10, date(2019, 11, 10)),
        _gsa_match("2", 10, date(2019, 11, 10)),
        _gsa_match("3", 10, date(2019, 12, 25)),
        # COVID resumed round where all matches share Oct 2020: untouched
        _gsa_match("4", 30, date(2020, 10, 20)),
        _gsa_match("5", 30, date(2020, 10, 21)),
        _gsa_match("6", 30, date(2020, 10, 24)),
        # Small round (< 3 dated matches): untouched
        _gsa_match("7", 31, date(2020, 5, 1)),
        _gsa_match("8", 31, date(2021, 5, 1)),
    ]
    repaired = fix_round_year_typos(matches, "2019/2020")
    assert [m.match_date for m in repaired] == [m.match_date for m in matches]


def test_parse_standings_skips_inconsistent_rows():
    html = """
    <div class="gsa-comp-table">
      <div class="gsa-comp-table__row">
        <div class="gsa-comp-table__row-ranking">1</div>
        <a class="gsa-comp-table__row-team">Bad Row FC</a>
        <div class="gsa-comp-table__stat-matches_total">10</div>
        <div class="gsa-comp-table__stat-matches_won">1</div>
        <div class="gsa-comp-table__stat-matches_draw">1</div>
        <div class="gsa-comp-table__stat-matches_lost">1</div>
        <div class="gsa-comp-table__stat-score_for">5</div>
        <div class="gsa-comp-table__stat-score_against">5</div>
        <div class="gsa-comp-table__stat-points">4</div>
      </div>
    </div>
    """
    assert parse_standings(html, league_code="ma_botola", season="2026/2027") == []


def test_parse_halftime_reads_first_half_label():
    assert parse_halftime(MATCH_DETAIL_HTML) == (1, 0)


def test_parse_halftime_returns_none_when_absent():
    html = """
    <html>
      <body>
        <div class="gsa-match-timeline__content-period__label">2nd Half  -</div>
        <div class="gsa-footer">1st Half 9 - 9</div>
      </body>
    </html>
    """
    assert parse_halftime(html) is None
