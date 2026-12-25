"""
http.py: get Global Sports Archive (GSA) pages politely, with retries.

This client sends one request at a time and keeps a minimum interval
between two requests (DEFAULT_INTERVAL). It sends a User-Agent header
that names the client. For AJAX widget POST requests, it sends the
X-Requested-With: XMLHttpRequest header.

The client retries transient errors (network errors, HTTP 429, and HTTP
5xx) with increasing waits. It does not retry permanent 4xx client errors.
"""

import time
from collections.abc import Callable

import requests

from african_football import __version__

BASE_URL = "https://globalsportsarchive.com/"

# Minimum time between two requests, in seconds.
DEFAULT_INTERVAL = 2.0

# Waits before retries, in seconds.
RETRY_WAITS = (2.0, 5.0, 15.0, 45.0)

TIMEOUT = 30.0

USER_AGENT = (
    f"african-football-pipeline/{__version__} "
    "(historical football data; one request every few seconds)"
)

AJAX_HEADERS = {"X-Requested-With": "XMLHttpRequest"}


class GsaError(Exception):
    """A GSA page could not be read."""


class GsaClientError(GsaError):
    """The server returned a permanent 4xx client error for a GSA page."""


class GsaPageNotFound(GsaClientError):
    """The server returned 404 for a GSA page."""


def _decode_page(data: bytes) -> str:
    """Decode response bytes as UTF-8, then Windows-1252, then Latin-1."""
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


class GsaHttp:
    """
    Get GSA pages and widget fragments one at a time, with retries.

    Tests can replace session, sleep, and clock to run without network
    access and without real waits.
    """

    def __init__(
        self,
        interval: float = DEFAULT_INTERVAL,
        retry_waits: tuple[float, ...] = RETRY_WAITS,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval = interval
        self.retry_waits = retry_waits
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self.requests_sent = 0

    def get(self, url: str) -> str:
        """Send a GET request and return the decoded HTML text.

        Raises GsaPageNotFound for 404, GsaClientError for other 4xx
        errors except 429, and GsaError after all retries fail.
        """
        return self._request("GET", url)

    def post(self, url: str, data: dict[str, str] | None = None) -> str:
        """Send an AJAX POST request and return the decoded HTML text.

        Raises GsaPageNotFound for 404, GsaClientError for other 4xx
        errors except 429, and GsaError after all retries fail.
        """
        return self._request("POST", url, data=data, headers=AJAX_HEADERS)

    def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        last_error: Exception | None = None
        for wait in (0.0, *self.retry_waits):
            if wait:
                self._sleep(wait)
            try:
                return self._request_once(method, url, data=data, headers=headers)
            except GsaClientError:
                raise
            except (requests.RequestException, GsaError) as error:
                last_error = error
        raise GsaError(
            f"{url}: no page after {1 + len(self.retry_waits)} requests"
        ) from last_error

    def _request_once(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        self._wait_for_interval()
        self.requests_sent += 1
        if method == "GET":
            response = self.session.get(url, timeout=TIMEOUT)
        else:
            response = self.session.post(
                url, data=data, headers=headers, timeout=TIMEOUT
            )
        self._last_request = self._clock()
        if response.status_code == 404:
            raise GsaPageNotFound(f"{url}: 404")
        if response.status_code == 429:
            raise GsaError(f"{url}: rate limited (429)")
        if 400 <= response.status_code < 500:
            raise GsaClientError(f"{url}: client error {response.status_code}")
        if response.status_code >= 500:
            raise GsaError(f"{url}: server error {response.status_code}")
        response.raise_for_status()
        return _decode_page(response.content)

    def _wait_for_interval(self) -> None:
        """Wait until interval seconds passed after the last request."""
        if self._last_request is None:
            return
        remaining = self.interval - (self._clock() - self._last_request)
        if remaining > 0:
            self._sleep(remaining)
