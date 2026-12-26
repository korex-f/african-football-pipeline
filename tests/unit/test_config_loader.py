"""
test_config_loader.py — Unit tests for the league configuration loader.

Uses pytest's tmp_path fixture to avoid touching real config files.
Tests cover valid configs, missing files, malformed YAML structures,
and incomplete league entries.
"""

import re
from datetime import date

import psycopg
import pytest

from african_football import __version__
from african_football.config.config_loader import load_leagues, parse_season_label
from african_football.db.queries import connect_db, require_database_url
from african_football.models.league_model import LeagueConfig, SwappedMatch
from african_football.pipeline.source_manager import PIPELINE_VERSION
from african_football.sources.rsssf.http import USER_AGENT
from tests.helpers import write_yaml


class TestLoadLeagues:
    """Test for the load_leagues function."""

    def test_returns_list_of_league_configs(self, tmp_path, sample_league_yaml_data):
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        result = load_leagues(config_file)
        assert isinstance(result, list)
        assert len(result) == 1
        assert isinstance(result[0], LeagueConfig)

    def test_loads_correct_field_values(self, tmp_path, sample_league_yaml_data):
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        league = load_leagues(config_file)[0]
        assert league.code == "npfl"
        assert league.name == "Nigeria Professional Football League"
        assert league.country == "nigeria"
        assert league.slug == "npfl"
        assert league.fetch_halftime is True

    def test_rsssf_fields_default_to_empty(self, tmp_path, sample_league_yaml_data):
        league = load_leagues(write_yaml(tmp_path, sample_league_yaml_data))[0]
        assert (league.rsssf_index, league.rsssf_section, league.rsssf_league) == (
            "",
            "",
            "",
        )

    def test_rsssf_fields_load_when_present(self, tmp_path, sample_league_yaml_data):
        data = sample_league_yaml_data.copy()
        data["leagues"][0].update(
            {
                "rsssf_index": "tablesa/angchamp.html",
                "rsssf_section": "National League",
                "rsssf_league": "Girabola|Campeonato Nacional",
            }
        )
        league = load_leagues(write_yaml(tmp_path, data))[0]
        assert league.rsssf_league == "Girabola|Campeonato Nacional"
        assert league.rsssf_section == "National League"

    def test_rsssf_section_list_loads_as_tuple(self, tmp_path, sample_league_yaml_data):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["rsssf_section"] = [
            "before independence",
            "since independence",
        ]
        league = load_leagues(write_yaml(tmp_path, data))[0]
        assert league.rsssf_section == ("before independence", "since independence")

    def test_season_links_default_to_empty(self, tmp_path, sample_league_yaml_data):
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        assert load_leagues(config_file)[0].season_links == ()

    def test_season_links_load_as_tuples_of_text(
        self, tmp_path, sample_league_yaml_data
    ):
        # YAML reads the unquoted 2023 as a number. The label must be text.
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["season_links"] = [[2023, "2022/2023"]]
        config_file = write_yaml(tmp_path, data)
        assert load_leagues(config_file)[0].season_links == (("2023", "2022/2023"),)

    @pytest.mark.parametrize("pair", [["2023"], ["2023", "2022/2023", "2024"]])
    def test_raises_value_error_for_a_pair_without_2_labels(
        self, tmp_path, sample_league_yaml_data, pair
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["season_links"] = [pair]
        config_file = write_yaml(tmp_path, data)
        with pytest.raises(ValueError, match="2 labels"):
            load_leagues(config_file)

    @pytest.mark.parametrize("pair", [["2023", "2023"], [2023, "2023"]])
    def test_raises_value_error_for_a_pair_with_one_label_two_times(
        self, tmp_path, sample_league_yaml_data, pair
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["season_links"] = [pair]
        config_file = write_yaml(tmp_path, data)
        with pytest.raises(ValueError, match="same label"):
            load_leagues(config_file)

    def test_rsssf_labels_load_as_text(self, tmp_path, sample_league_yaml_data):
        # YAML reads the unquoted 2022 as a number. The label must be text.
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["rsssf_labels"] = {2022: "2021/2022"}
        league = load_leagues(write_yaml(tmp_path, data))[0]
        assert league.rsssf_labels == {"2022": "2021/2022"}

    @pytest.mark.parametrize(
        ("labels", "message"),
        [
            ({"2022": "2021/22"}, "not a season label"),
            ({"2022": "2020/2022"}, "not a season label"),
            ({"x": "2021/2022"}, "not a season label"),
            ({"2022": "2022"}, "same label"),
            ({"2022": "2021/2022", "2021": "2021/2022"}, "two labels"),
            (["2022", "2021/2022"], "mapping"),
        ],
    )
    def test_raises_value_error_for_wrong_rsssf_labels(
        self, tmp_path, sample_league_yaml_data, labels, message
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["rsssf_labels"] = labels
        with pytest.raises(ValueError, match=message):
            load_leagues(write_yaml(tmp_path, data))

    def test_expected_matches_default_to_empty(self, tmp_path, sample_league_yaml_data):
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        assert load_leagues(config_file)[0].expected_matches == {}

    def test_expected_matches_without_values_are_empty(
        self, tmp_path, sample_league_yaml_data
    ):
        # 'expected_matches:' without values is None in YAML.
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["expected_matches"] = None
        assert load_leagues(write_yaml(tmp_path, data))[0].expected_matches == {}

    def test_expected_matches_load_with_text_labels(
        self, tmp_path, sample_league_yaml_data
    ):
        # YAML reads the unquoted 2019 as a number. The label must be text.
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["expected_matches"] = {2019: 90, "2020/2021": 0}
        league = load_leagues(write_yaml(tmp_path, data))[0]
        assert league.expected_matches == {"2019": 90, "2020/2021": 0}

    @pytest.mark.parametrize("number", [-1, 240.5, "240", True, None])
    def test_raises_value_error_for_a_number_that_is_not_whole(
        self, tmp_path, sample_league_yaml_data, number
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["expected_matches"] = {"2017": number}
        with pytest.raises(ValueError, match="whole number"):
            load_leagues(write_yaml(tmp_path, data))

    def test_raises_value_error_for_a_label_two_times(
        self, tmp_path, sample_league_yaml_data
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["expected_matches"] = {2017: 240, "2017": 240}
        with pytest.raises(ValueError, match="two times"):
            load_leagues(write_yaml(tmp_path, data))

    def test_raises_value_error_for_expected_matches_that_are_a_list(
        self, tmp_path, sample_league_yaml_data
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["expected_matches"] = [["2017", 240]]
        with pytest.raises(ValueError, match="mapping"):
            load_leagues(write_yaml(tmp_path, data))

    def test_incomplete_seasons_load_with_text_labels(
        self, tmp_path, sample_league_yaml_data
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["incomplete_seasons"] = {1958: " only the known results "}
        league = load_leagues(write_yaml(tmp_path, data))[0]
        assert league.incomplete_seasons == {"1958": "only the known results"}

    def test_incomplete_seasons_default_to_empty(
        self, tmp_path, sample_league_yaml_data
    ):
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        assert load_leagues(config_file)[0].incomplete_seasons == {}

    @pytest.mark.parametrize("reason", ["", "  ", None, 1])
    def test_raises_value_error_for_an_incomplete_season_without_a_reason(
        self, tmp_path, sample_league_yaml_data, reason
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["incomplete_seasons"] = {"1958": reason}
        with pytest.raises(ValueError, match="must have a reason"):
            load_leagues(write_yaml(tmp_path, data))

    def test_raises_value_error_for_incomplete_seasons_that_are_a_list(
        self, tmp_path, sample_league_yaml_data
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0]["incomplete_seasons"] = ["1958"]
        with pytest.raises(ValueError, match="mapping"):
            load_leagues(write_yaml(tmp_path, data))

    def test_swapped_matches_load(self, tmp_path, sample_league_yaml_data):
        data = sample_league_yaml_data.copy()
        entry = {
            "date": date(2021, 5, 9),
            "home": "Enyimba",
            "away": "Enugu Rangers",
            "reason": "two times at home",
        }
        data["leagues"][0]["swapped_matches"] = {"2020/2021": [entry]}
        league = load_leagues(write_yaml(tmp_path, data))[0]
        assert league.swapped_matches == {
            "2020/2021": (
                SwappedMatch(
                    date(2021, 5, 9), "Enyimba", "Enugu Rangers", "two times at home"
                ),
            )
        }

    @pytest.mark.parametrize(
        "change", [{"reason": " "}, {"date": "9 May"}, {"extra": "x"}]
    )
    def test_raises_value_error_for_a_wrong_swapped_match(
        self, tmp_path, sample_league_yaml_data, change
    ):
        data = sample_league_yaml_data.copy()
        entry = {"date": date(2021, 5, 9), "home": "A", "away": "B", "reason": "r"}
        data["leagues"][0]["swapped_matches"] = {"2020/2021": [entry | change]}
        with pytest.raises(ValueError, match="swapped_matches"):
            load_leagues(write_yaml(tmp_path, data))

    def test_loads_multiple_leagues(self, tmp_path, sample_league_yaml_data):
        data = sample_league_yaml_data.copy()
        data["leagues"].append(
            {
                "code": "gh_pl",
                "name": "Ghana Premier League",
                "country": "ghana",
                "slug": "premier-league",
                "fetch_halftime": False,
                "timezone": "Africa/Accra",
                "submission_code": "gh1",
            }
        )
        config_file = write_yaml(tmp_path, data)
        result = load_leagues(config_file)
        assert len(result) == 2
        assert result[0].code == "npfl"
        assert result[1].code == "gh_pl"

    def test_raises_file_not_found_for_missing_config(self, tmp_path):
        missing_path = tmp_path / "zilch.yaml"
        with pytest.raises(FileNotFoundError):
            load_leagues(missing_path)

    def test_raises_value_error_for_missing_leagues_key(self, tmp_path):
        config_file = write_yaml(tmp_path, {"nothing_leagues": []})
        with pytest.raises(ValueError):
            load_leagues(config_file)

    def test_raises_value_error_for_missing_required_field(
        self, tmp_path, sample_league_yaml_data
    ):
        data = sample_league_yaml_data.copy()
        data["leagues"][0] = {"code": "npfl", "name": "NPFL"}
        config_file = write_yaml(tmp_path, data)

        with pytest.raises(ValueError) as error:
            load_leagues(config_file)
        # Error message should tell what is missing
        assert "missing required fields" in str(error.value)

    def test_loads_timezone(self, tmp_path, sample_league_yaml_data):
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        assert load_leagues(config_file)[0].timezone == "Africa/Lagos"

    def test_raises_value_error_for_missing_timezone(
        self, tmp_path, sample_league_yaml_data
    ):
        del sample_league_yaml_data["leagues"][0]["timezone"]
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        with pytest.raises(ValueError, match="timezone"):
            load_leagues(config_file)

    def test_raises_value_error_for_unknown_timezone(
        self, tmp_path, sample_league_yaml_data
    ):
        sample_league_yaml_data["leagues"][0]["timezone"] = "Africa/Atlantis"
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        with pytest.raises(ValueError, match="unknown timezone"):
            load_leagues(config_file)

    def test_real_config_has_valid_timezones(self):
        for league in load_leagues("config/leagues.yaml"):
            assert league.timezone.startswith(("Africa/", "Indian/", "Atlantic/")), (
                league.code
            )

    def test_real_config_has_valid_season_override_labels(self):
        for league in load_leagues("config/leagues.yaml"):
            for label in (
                *league.expected_matches,
                *league.incomplete_seasons,
                *league.swapped_matches,
            ):
                start, end = parse_season_label(label)
                assert start <= end, (league.code, label)

    def test_real_config_has_valid_and_unique_gsa_urls(self):
        gsa_url_re = re.compile(
            r"https://globalsportsarchive\.com/en/soccer/competition/[a-z0-9-]+/\d+"
        )
        leagues = load_leagues("config/leagues.yaml")
        gsa_entries = [
            (league.code, league.gsa_url)
            for league in leagues
            if league.gsa_url is not None
        ]
        # Every top-flight league in config/leagues.yaml has a verified GSA URL;
        # only second-tier nnl is not indexed on GSA (decision 72).
        expected_codes = {league.code for league in leagues if league.code != "nnl"}
        assert {code for code, _ in gsa_entries} == expected_codes
        assert len(gsa_entries) == 48
        for code, url in gsa_entries:
            assert url.startswith(
                "https://globalsportsarchive.com/en/soccer/competition/"
            ), (code, url)
            assert gsa_url_re.fullmatch(url), (code, url)
        assert len({url for _, url in gsa_entries}) == len(gsa_entries)

    def test_real_config_za_psl_has_playoff_expected_matches(self):
        leagues = {
            league.code: league for league in load_leagues("config/leagues.yaml")
        }
        expected = {
            "2011/2012": 246,
            "2012/2013": 246,
            "2013/2014": 246,
            "2014/2015": 246,
            "2015/2016": 246,
            "2016/2017": 246,
            "2017/2018": 246,
            "2018/2019": 246,
            "2019/2020": 246,
            "2020/2021": 242,
            "2021/2022": 246,
            "2022/2023": 246,
            "2023/2024": 246,
        }
        assert leagues["za_psl"].expected_matches == expected

    def test_empty_leagues_list(self, tmp_path):
        config_file = write_yaml(tmp_path, {"leagues": []})
        result = load_leagues(config_file)
        assert result == []

    def test_raises_value_error_for_invalid_rsssf_league_regex(
        self, tmp_path, sample_league_yaml_data
    ):
        sample_league_yaml_data["leagues"][0]["rsssf_league"] = "[unclosed"
        config_file = write_yaml(tmp_path, sample_league_yaml_data)
        with pytest.raises(ValueError, match="invalid rsssf_league regex"):
            load_leagues(config_file)


def test_parse_season_label_validates_single_and_split_years():
    assert parse_season_label("2021") == (2021, 2021)
    assert parse_season_label("2020/2021") == (2020, 2021)
    with pytest.raises(ValueError, match="not a valid season label"):
        parse_season_label("2020/2022")
    with pytest.raises(ValueError, match="not a season label"):
        parse_season_label("2020/21")


def test_require_database_url_reads_env_or_exits(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    assert require_database_url() == "postgresql://example"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        require_database_url()


def test_connect_db_retries_operational_error_with_keepalives(monkeypatch):
    calls: list[dict] = []

    def fake_connect(url: str, **kwargs):
        calls.append({"url": url, **kwargs})
        if len(calls) < 2:
            raise psycopg.OperationalError("Neon compute waking up")
        return "connected"

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    result = connect_db(
        "postgresql://example",
        autocommit=True,
        retry_waits=(0.0, 0.0),
    )

    assert result == "connected"
    assert len(calls) == 2
    assert calls[0]["keepalives"] == 1
    assert calls[0]["keepalives_idle"] == 30
    assert calls[0]["autocommit"] is True


def test_package_version_is_consistent_across_modules():
    assert PIPELINE_VERSION == __version__
    assert f"african-football-pipeline/{__version__}" in USER_AGENT


def test_gsa_url_defaults_to_none(tmp_path, sample_league_yaml_data):
    league = load_leagues(write_yaml(tmp_path, sample_league_yaml_data))[0]
    assert league.gsa_url is None


def test_gsa_url_loads_when_present(tmp_path, sample_league_yaml_data):
    data = sample_league_yaml_data.copy()
    data["leagues"][0]["gsa_url"] = (
        "  https://globalsportsarchive.com/competition/soccer/npfl/123/  "
    )
    league = load_leagues(write_yaml(tmp_path, data))[0]
    assert (
        league.gsa_url == "https://globalsportsarchive.com/competition/soccer/npfl/123/"
    )


@pytest.mark.parametrize("bad_url", ["", "   ", 123])
def test_gsa_url_rejects_invalid_values(tmp_path, sample_league_yaml_data, bad_url):
    data = sample_league_yaml_data.copy()
    data["leagues"][0]["gsa_url"] = bad_url
    with pytest.raises(ValueError, match="gsa_url"):
        load_leagues(write_yaml(tmp_path, data))
