"""Unit tests for Soccerway archive URL construction."""

from african_football.scraping.url_builder import BASE_URL, build_archive_url


class TestBuildArchiveUrl:
    """Tests for the archive URL builder."""

    def test_returns_correct_format(self):
        url = build_archive_url("south-africa", "betway-premiership")
        assert url == f"{BASE_URL}/south-africa/betway-premiership/archive/"
        assert "south-africa" in url
        assert "betway-premiership" in url
        assert url.endswith("/archive/")
