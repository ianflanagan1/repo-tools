"""deliver, with http.client's connections replaced by ones that answer each URL as the test
sets."""

import http.client
from collections.abc import Mapping
from typing import final

import pytest

from repo_tools import web


@final
class _Answer:
    def __init__(self, status: int, location: str | None, body: bytes) -> None:
        self.status = status
        self._location = location
        self._body = body

    def read(self) -> bytes:
        return self._body

    def getheader(self, name: str) -> str | None:
        return self._location if name == "Location" else None


@final
class _Sent:
    def __init__(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None):
        self.method = method
        self.url = url
        self.headers = headers
        self.body = body


@final
class _Hosts:
    """What each URL is answered with, and each request sent, in order."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.answers: dict[str, _Answer] = {}
        self.sent: list[_Sent] = []
        monkeypatch.setattr(http.client, "HTTPSConnection", self._connect("https"))
        monkeypatch.setattr(http.client, "HTTPConnection", self._connect("http"))

    def _connect(self, scheme: str) -> type:
        hosts = self

        @final
        class Connection:
            def __init__(self, netloc: str) -> None:
                self._netloc = netloc
                self._url = ""

            def request(
                self, method: str, target: str, body: bytes | None, headers: Mapping[str, str]
            ) -> None:
                self._url = f"{scheme}://{self._netloc}{target}"
                hosts.sent.append(_Sent(method, self._url, headers, body))

            def getresponse(self) -> _Answer:
                if self._url not in hosts.answers:
                    raise ConnectionRefusedError(self._url)
                return hosts.answers[self._url]

            def close(self) -> None:
                pass

        return Connection


@pytest.fixture
def hosts(monkeypatch: pytest.MonkeyPatch) -> _Hosts:
    return _Hosts(monkeypatch)


def test_an_answer_is_returned_whatever_its_status(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/gone"] = _Answer(410, None, b"gone")
    assert web.get("https://example.com/gone", {}) == web.Response(410, b"gone")


def test_a_get_follows_a_redirect_with_the_same_headers(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/old"] = _Answer(302, "/new", b"")
    hosts.answers["https://example.com/new"] = _Answer(200, None, b"here")
    response = web.get("https://example.com/old", {"Authorization": "Basic x"})
    assert response == web.Response(200, b"here")
    assert hosts.sent[1].method == "GET"
    assert hosts.sent[1].url == "https://example.com/new"
    assert hosts.sent[1].headers["Authorization"] == "Basic x"


def test_a_redirect_to_another_host_is_followed_there(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/log"] = _Answer(302, "http://logs.example.org/1", b"")
    hosts.answers["http://logs.example.org/1"] = _Answer(200, None, b"log")
    assert web.get("https://example.com/log", {}) == web.Response(200, b"log")


def test_a_post_redirected_by_303_is_followed_as_a_get_without_its_body(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/submit"] = _Answer(303, "/done", b"")
    hosts.answers["https://example.com/done"] = _Answer(200, None, b"ok")
    headers = {"Content-Type": "application/json", "Authorization": "Bearer x"}
    response = web.deliver(web.Request("POST", "https://example.com/submit", headers, b"{}"))
    assert response == web.Response(200, b"ok")
    followed = hosts.sent[1]
    assert (followed.method, followed.body) == ("GET", None)
    assert "Content-Type" not in followed.headers
    assert followed.headers["Authorization"] == "Bearer x"


def test_a_post_redirected_by_307_is_not_followed(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/submit"] = _Answer(307, "/elsewhere", b"")
    response = web.deliver(web.Request("POST", "https://example.com/submit", {}, b"{}"))
    assert response.status == 307
    assert len(hosts.sent) == 1


def test_it_gives_the_user_agent_urlopen_gave(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/"] = _Answer(200, None, b"")
    _ = web.get("https://example.com/", {})
    assert hosts.sent[0].headers["User-Agent"].startswith("Python-urllib/3.")


def test_an_empty_path_is_asked_for_as_the_root(hosts: _Hosts) -> None:
    hosts.answers["https://example.com/"] = _Answer(200, None, b"")
    _ = web.get("https://example.com", {})
    assert hosts.sent[0].url == "https://example.com/"


@pytest.mark.usefixtures("hosts")
def test_a_host_that_cannot_be_reached_raises_os_error() -> None:
    with pytest.raises(OSError, match=r"example\.com"):
        _ = web.get("https://example.com/down", {})
