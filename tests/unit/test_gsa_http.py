"""
Tests for sources/gsa/http.py.

A fake session returns responses, a fake clock reports time, and a fake
sleep records waits. Tests run without network access and without real waits.
"""

import pytest
import requests

from african_football.sources.gsa.http import (
    GsaClientError,
    GsaError,
    GsaHttp,
    GsaPageNotFound,
)


class FakeResponse:
    def __init__(self, status_code: int = 200, content: bytes = b"ok"):
        self.status_code = status_code
        self.content = content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeSession:
    """Return queued results in sequence and record calls."""

    def __init__(self, results: list):
        self.results = list(results)
        self.headers: dict[str, str] = {}
        self.calls: list[dict] = []

    def get(self, url: str, timeout: float):
        self.calls.append({"method": "GET", "url": url, "timeout": timeout})
        return self._next()

    def post(
        self,
        url: str,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
    ):
        self.calls.append(
            {
                "method": "POST",
                "url": url,
                "data": data,
                "headers": headers,
                "timeout": timeout,
            }
        )
        return self._next()

    def _next(self):
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.waits: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def _http(session: FakeSession, fake_time: FakeTime, **kwargs) -> GsaHttp:
    return GsaHttp(
        session=session,  # pyright: ignore[reportArgumentType]
        sleep=fake_time.sleep,
        clock=fake_time.clock,
        **kwargs,
    )


def test_get_decodes_utf8_and_sets_user_agent():
    session = FakeSession([FakeResponse(content="Difaâ Hassani El Jadida".encode())])
    http = _http(session, FakeTime())

    text = http.get("https://globalsportsarchive.com/competition/soccer/botola/")

    assert text == "Difaâ Hassani El Jadida"
    assert "african-football-pipeline" in session.headers["User-Agent"]
    assert http.requests_sent == 1


def test_post_sends_ajax_header_and_form_data():
    session = FakeSession([FakeResponse(content=b"<div>matches</div>")])
    http = _http(session, FakeTime())
    payload = {
        "sport": "soccer",
        "roundKey": "163774",
        "activeSubRoundKey": "163774_1",
        "competitionId": "81599",
        "user_timezone": "Africa/Casablanca",
    }

    text = http.post(
        "https://globalsportsarchive.com/en/widget/match_competition_round_gameweek",
        data=payload,
    )

    assert text == "<div>matches</div>"
    assert session.calls[0]["method"] == "POST"
    assert session.calls[0]["data"] == payload
    assert session.calls[0]["headers"] == {"X-Requested-With": "XMLHttpRequest"}


def test_get_decodes_windows_1252_and_latin1_fallback():
    session = FakeSession(
        [
            FakeResponse(content=b"F\xe8s"),
            FakeResponse(content=b"a\x81b"),
        ]
    )
    http = _http(session, FakeTime(), interval=0.0)

    assert http.get("https://globalsportsarchive.com/a") == "Fès"
    assert http.get("https://globalsportsarchive.com/b") == "a\x81b"


def test_interval_between_two_requests():
    fake_time = FakeTime()
    session = FakeSession([FakeResponse(), FakeResponse()])
    http = _http(session, fake_time, interval=2.5)

    http.get("https://globalsportsarchive.com/a")
    fake_time.now += 1.0
    http.get("https://globalsportsarchive.com/b")

    assert fake_time.waits == [1.5]


def test_retries_transient_5xx_429_and_network_errors():
    fake_time = FakeTime()
    session = FakeSession(
        [
            FakeResponse(status_code=503),
            FakeResponse(status_code=429),
            requests.ConnectionError("dns failure"),
            FakeResponse(status_code=200, content=b"recovered"),
        ]
    )
    http = _http(session, fake_time, interval=0.0, retry_waits=(1.0, 2.0, 4.0))

    assert http.get("https://globalsportsarchive.com/a") == "recovered"
    assert http.requests_sent == 4
    assert fake_time.waits == [1.0, 2.0, 4.0]


def test_raises_gsa_error_after_all_retries_fail():
    fake_time = FakeTime()
    session = FakeSession(
        [FakeResponse(status_code=500), FakeResponse(status_code=502)]
    )
    http = _http(session, fake_time, interval=0.0, retry_waits=(1.0,))

    with pytest.raises(GsaError, match="no page after 2 requests"):
        http.get("https://globalsportsarchive.com/a")

    assert http.requests_sent == 2
    assert fake_time.waits == [1.0]


@pytest.mark.parametrize("status_code", [400, 403, 404, 410])
def test_skips_retries_for_4xx_client_errors(status_code: int):
    fake_time = FakeTime()
    session = FakeSession([FakeResponse(status_code=status_code)])
    http = _http(session, fake_time, interval=0.0, retry_waits=(1.0, 2.0))

    exc_type = GsaPageNotFound if status_code == 404 else GsaClientError
    with pytest.raises(exc_type):
        http.get("https://globalsportsarchive.com/missing")

    assert http.requests_sent == 1
    assert fake_time.waits == []


def test_post_skips_retries_for_403():
    fake_time = FakeTime()
    session = FakeSession([FakeResponse(status_code=403)])
    http = _http(session, fake_time, interval=0.0, retry_waits=(1.0, 2.0))

    with pytest.raises(GsaClientError, match="403"):
        http.post("https://globalsportsarchive.com/en/widget/test", data={"a": "1"})

    assert http.requests_sent == 1
    assert fake_time.waits == []
