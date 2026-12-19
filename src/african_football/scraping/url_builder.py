"""
url_builder.py — Soccerway archive URL builder.

Provides the base Soccerway URL and archive page URL builder used by
SeasonDiscoverer.
"""

BASE_URL = "https://ng.soccerway.com"


def build_archive_url(country: str, slug: str) -> str:
    """Build the Soccerway archive URL for a league.

    Args:
        country: Country slug as it appears in Soccerway URLs.
        slug:    League slug as it appears in Soccerway URLs.

    Returns:
        A fully formed Soccerway archive URL string.
    """
    return f"{BASE_URL}/{country}/{slug}/archive/"
