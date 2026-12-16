"""
models.py - Core data models for the African football pipeline.

Defines structured configuration objects used across the pipeline
to represent league metadata and scraping capabilties.
"""

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class SwappedMatch:
    """A match that RSSSF gives with the wrong home team (decision 52).

    Attributes:
        match_date: The date of the match on the RSSSF page.
        home:       The home team on the page (the true away team).
        away:       The away team on the page (the true home team).
        reason:     Why the page is wrong, with the proof.
    """

    match_date: date
    home: str
    away: str
    reason: str


@dataclass
class LeagueConfig:
    """
    Represents the configuration and scraping capabilities for a single football league.

    Attributes:
        code: Unique identifier for the league (e.g. 'npfl').
        name: Human-readable league name.
        country: Country slug as it appears in Soccerway URLs (e.g. 'nigeria').
        slug: League slug as it appears in Soccerway URLs (e.g. 'npfl').
              Empty: Soccerway has no page for the league.
        fetch_halftime: Whether halftime scores are available for this league.
        timezone:       The IANA timezone of the league, for example
                        'Africa/Accra'. The scraper shows all dates and
                        kick-off times in this timezone.
        fetch_venue:     Whether to scrape match venue (stadium). Defaults to False.
        fetch_lineups:   Whether to scrape match lineups. Defaults to False.
        fetch_scorers:   Whether to scrape goalscorers. Defaults to False.
        fetch_cards:     Whether to scrape bookings (yellow/red cards). Defaults to False.
        rsssf_index:     The RSSSF page with the list of champions, relative to
                         https://www.rsssf.org/, for example 'tablesn/nigchamp.html'.
                         Empty: the league has no RSSSF source.
        rsssf_section:   The heading of the list on rsssf_index that is this
                         league, for example 'National League'. Some pages have
                         lists of different competitions with the same seasons.
                         A tuple of headings: the league is in more than one
                         list, for example 'before independence' and 'since
                         independence'. Empty: use all the lists on the page.
        rsssf_league:    A regular expression for the name of the national
                         league on the RSSSF season pages, for example
                         'Girabola|Campeonato Nacional'. Empty: the rules of
                         choose_league() decide (decision 24). Use it only
                         when the rules choose wrongly for this league.
        rsssf_labels:    The season labels of the RSSSF list of champions that
                         are not the label of the season, for example
                         {'2021': '2020/2021'}: the list gives a season by its
                         last year (DR Congo, from 2014). The RSSSF adapter
                         gives the season the second label (decision 53).
                         Empty: the label of the list is correct.
        season_links:    Pairs of season labels of this league that are one
                         season, for example ('2023', '2022/2023'). Use a pair
                         only when the match dates cannot link the two
                         seasons (decision 35). Empty: the dates decide.
        expected_matches: The expected number of matches of some seasons,
                         by label, for example {'2019': 90}. Use it for a
                         season that is not a double round-robin of its
                         teams: groups, a season that stopped, a stray
                         match that adds teams (decision 37). A season
                         without a value expects n * (n - 1) matches.
        incomplete_seasons: The seasons that are not complete, by label,
                         with the reason, for example {'1958': 'RSSSF has
                         only the known results'}. Such a season gets no
                         submission file, also if its count of matches is
                         the expected count (decision 44).
        swapped_matches: The matches that RSSSF gives with the wrong home
                         team, by season label. The RSSSF adapter changes the
                         two teams and their scores (decision 52).
    """

    code: str
    name: str
    country: str
    slug: str
    fetch_halftime: bool
    timezone: str
    submission_code: str = ""
    fetch_venue: bool = False
    fetch_lineups: bool = False
    fetch_scorers: bool = False
    fetch_cards: bool = False
    rsssf_index: str = ""
    rsssf_section: str | tuple[str, ...] = ""
    rsssf_league: str = ""
    rsssf_labels: dict[str, str] = field(default_factory=dict)
    season_links: tuple[tuple[str, str], ...] = ()
    # A dict default must be a new dict for each object: one {} is shared
    # by all objects, and dataclass refuses it.
    expected_matches: dict[str, int] = field(default_factory=dict)
    incomplete_seasons: dict[str, str] = field(default_factory=dict)
    swapped_matches: dict[str, tuple[SwappedMatch, ...]] = field(default_factory=dict)
