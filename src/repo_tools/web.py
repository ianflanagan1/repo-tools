"""HTTP requests to the registries' and git hosts' APIs, sent with http.client, whose answers are
typed, as urllib.request.urlopen sent them: with the same User-Agent, and following a redirect as
it does. Unlike urlopen, deliver returns an answer whatever its status, for the caller to judge.
"""

import http.client
import sys
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import final

_USER_AGENT = f"Python-urllib/{sys.version_info.major}.{sys.version_info.minor}"
"""What urlopen sent as the User-Agent."""
_MAX_REDIRECTS = 10
"""As many redirects as urlopen follows."""
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_CONTENT_HEADERS = frozenset({"content-length", "content-type"})
"""The headers a redirect leaves out, as it sends no body."""


@final
@dataclass(frozen=True)
class Request:
    method: str
    url: str
    headers: Mapping[str, str]
    data: bytes | None


@final
@dataclass(frozen=True)
class Response:
    status: int
    body: bytes

    def ok(self) -> bool:
        """Whether the status is a success, 2xx, as urlopen judged it."""
        return HTTPStatus.OK <= self.status < HTTPStatus.MULTIPLE_CHOICES


def get(url: str, headers: Mapping[str, str]) -> Response:
    """deliver's answer to a GET of url."""
    return deliver(Request("GET", url, headers, None))


def deliver(request: Request) -> Response:
    """Sends request over HTTPS, or HTTP for an http URL, and returns the answer, whatever its
    status. A redirect is followed as urlopen follows one: for a GET or HEAD, and for a POST
    answered 301, 302 or 303 as a GET, with the same headers but those of the body, up to ten
    times. Raises OSError when the host can't be reached."""
    for _ in range(_MAX_REDIRECTS):
        response, location = _send(request)
        method = request.method
        follows = (response.status in _REDIRECTS and method in {"GET", "HEAD"}) or (
            response.status in {301, 302, 303} and method == "POST"
        )
        if location is None or not follows:
            return response
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _CONTENT_HEADERS}
        url = urllib.parse.urljoin(request.url, location.replace(" ", "%20"))
        request = Request("HEAD" if method == "HEAD" else "GET", url, headers, None)
    return _send(request)[0]


def _send(request: Request) -> tuple[Response, str | None]:
    """The answer to request, and where it redirects to, if it says."""
    parts = urllib.parse.urlsplit(request.url)
    connection = (
        http.client.HTTPConnection(parts.netloc)
        if parts.scheme == "http"
        else http.client.HTTPSConnection(parts.netloc)
    )
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    headers = {"User-Agent": _USER_AGENT, **request.headers}
    try:
        connection.request(request.method, target, request.data, headers)
        answer = connection.getresponse()
        return Response(answer.status, answer.read()), answer.getheader("Location")
    except http.client.HTTPException as error:
        raise OSError(str(error)) from error
    finally:
        connection.close()
