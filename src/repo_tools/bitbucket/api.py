"""Bitbucket Cloud's REST API (2.0), for the bitbucket commands and the Bitbucket git host API.

It signs in with your Atlassian email and a scoped API token, by basic auth: Bitbucket no
longer takes app passwords. Git itself goes over SSH, with your own key, so the token never
pushes. A repo is named workspace/slug, the slug being the lower-case name in its URLs.
"""

import base64
import json
import re
import urllib.parse
from collections.abc import Iterator
from http import HTTPStatus
from typing import final

from cli_kit.credentials import Credential, Token
from cli_kit.outcome import Failure, Precondition

from repo_tools import web
from repo_tools.loose import array, as_table, dig, json_value, table

BASE_URL = "https://api.bitbucket.org/2.0"
PAGE = 50  # the most the pull requests endpoint allows; others allow 100
# characters. Bitbucket documents no limit on a repo's description; this is GitHub's, so a
# description stays one short line in either.
DESCRIPTION_MAX_LENGTH = 350

SCOPES = (
    "read:repository:bitbucket",
    "admin:repository:bitbucket",
    "read:pullrequest:bitbucket",
    "write:pullrequest:bitbucket",
    "read:pipeline:bitbucket",
)

TOKEN = Token(
    service="bitbucket-api-token",
    name="Bitbucket API token",
    username="atlassian-email",
    create="Create an API token with scopes at"
    + " https://id.atlassian.com/manage-profile/security/api-tokens, choosing Bitbucket and only"
    + f" these scopes: {', '.join(SCOPES)}.",
)


class NotFound(Failure):
    """Bitbucket answered 404: there's no such thing, or the token can't see it."""


class Forbidden(Failure):
    """Bitbucket answered 403: the token lacks a scope it needs, or the account lacks access."""


@final
class Bitbucket:
    def __init__(self, credential: Credential) -> None:
        pair = f"{credential.username}:{credential.token}".encode()
        self.authorization: str = f"Basic {base64.b64encode(pair).decode()}"

    # Repositories

    def repository(self, repo: str) -> dict[str, object] | None:
        """The repo, or None when there's none the token can see."""
        try:
            return self._send("GET", self._url("repositories", repo), None)
        except NotFound:
            return None

    def create(self, repo: str, *, private: bool, description: str, project: str | None) -> None:
        """Creates the repo, in the workspace's project with key project, or in its default
        project when None."""
        body: dict[str, object] = {"scm": "git", "is_private": private, "description": description}
        if project:
            body["project"] = {"key": project}
        _ = self._send("POST", self._url("repositories", repo), body)

    def rename(self, repo: str, new_name: str) -> str:
        """Renames the repo, which gives it the slug of the new name, and returns its new
        workspace/slug."""
        renamed = self._send("PUT", self._url("repositories", repo), {"name": new_name})
        return _text(renamed, "full_name")

    def delete(self, repo: str) -> None:
        """Deletes the repo. The token needs the delete:repository:bitbucket scope."""
        _ = self._send("DELETE", self._url("repositories", repo), None)

    # Pipelines

    def pipelines_enabled(self, repo: str) -> bool:
        """Whether Pipelines is on. A repo that has never configured it answers 404: off."""
        try:
            config = self._send("GET", self._url("repositories", repo, "pipelines_config"), None)
        except NotFound:
            return False
        return bool(config.get("enabled"))

    def enable_pipelines(self, repo: str) -> None:
        url = self._url("repositories", repo, "pipelines_config")
        _ = self._send("PUT", url, {"enabled": True})

    def pipeline_for(self, repo: str, commit: str) -> dict[str, object] | None:
        """The latest pipeline run on commit, or None while there's none."""
        query = urllib.parse.urlencode(
            {"target.commit.hash": commit, "sort": "-created_on", "pagelen": 1}
        )
        page = self._send("GET", self._url("repositories", repo, "pipelines") + "?" + query, None)
        return next((table(value) for value in array(page.get("values"))), None)

    def pipelines(self, repo: str) -> Iterator[dict[str, object]]:
        """The repo's pipeline runs, newest first, read only as far as the caller iterates."""
        return self._pages(self._url("repositories", repo, "pipelines") + "?sort=-created_on")

    def pipeline(self, repo: str, uuid: str) -> dict[str, object]:
        return self._send("GET", self._url("repositories", repo, "pipelines", uuid), None)

    def failed_step_log(self, repo: str, pipeline: str) -> str:
        """The log of the pipeline's first failed step, or "" when no step failed."""
        steps = self._pages(self._url("repositories", repo, "pipelines", pipeline, "steps"))
        for step in steps:
            result = dig(step, "state", "result", "name")
            if result in {"FAILED", "ERROR"}:
                uuid = _text(step, "uuid")
                url = self._url("repositories", repo, "pipelines", pipeline, "steps", uuid)
                return self._send_for_text("GET", url + "/log")
        return ""

    # Files

    def file(self, repo: str, revision: str, path: str) -> str | None:
        """The file at path in revision, a branch, tag or commit, or None when it has none."""
        try:
            return self._send_for_text(
                "GET", self._url("repositories", repo, "src", revision, path)
            )
        except NotFound:
            return None

    # Delivery

    def environments(self, repo: str) -> list[dict[str, object]]:
        return list(self._pages(self._url("repositories", repo, "environments") + "/"))

    def deployments(self, repo: str) -> Iterator[dict[str, object]]:
        """Every deployment Bitbucket still lists, in its own order. It drops those whose
        pipeline's artifacts have expired."""
        return self._pages(self._url("repositories", repo, "deployments") + "/")

    def merged_pull_requests(
        self, repo: str, updated_since: str, base: str | None
    ) -> Iterator[dict[str, object]]:
        """Merged pull requests last updated at or after updated_since, an ISO 8601 time, into
        base or any branch, most recently updated first."""
        clauses = ['state = "MERGED"', f"updated_on >= {updated_since}"]
        if base:
            clauses.append(f"destination.branch.name = {json.dumps(base)}")
        query = urllib.parse.urlencode(
            {"q": " AND ".join(clauses), "sort": "-updated_on", "state": "MERGED"}
        )
        return self._pages(self._url("repositories", repo, "pullrequests") + "?" + query)

    def open_pull_requests(self, repo: str, branch: str) -> int:
        """How many open pull requests the repo has from branch."""
        clauses = [f"source.branch.name = {json.dumps(branch)}", 'state = "OPEN"']
        query = urllib.parse.urlencode({"q": " AND ".join(clauses)})
        url = self._url("repositories", repo, "pullrequests") + "?" + query
        return len(list(self._pages(url)))

    def create_draft_pull_request(
        self, repo: str, branch: str, base: str, title: str, body: str
    ) -> str:
        """Opens a draft pull request from branch into base, and returns its URL. The token
        needs the write:pullrequest:bitbucket scope."""
        created = self._send(
            "POST",
            self._url("repositories", repo, "pullrequests"),
            {
                "title": title,
                "description": body,
                "source": {"branch": {"name": branch}},
                "destination": {"branch": {"name": base}},
                "draft": True,
            },
        )
        return _text(table(dig(created, "links", "html")), "href")

    def commit(self, repo: str, revision: str) -> dict[str, object]:
        return self._send("GET", self._url("repositories", repo, "commit", revision), None)

    def commits(self, repo: str, include: str, exclude: str) -> Iterator[dict[str, object]]:
        """The commits reachable from include and not from exclude, newest first."""
        query = urllib.parse.urlencode({"include": include, "exclude": exclude})
        return self._pages(self._url("repositories", repo, "commits") + "?" + query)

    # Plumbing

    def _pages(self, url: str) -> Iterator[dict[str, object]]:
        """Every value in each page of the answer to url, following each page's next link, read
        only as far as the caller iterates."""
        separator = "&" if "?" in url else "?"
        next_url: object = f"{url}{separator}pagelen={PAGE}"
        while isinstance(next_url, str) and next_url:
            page = self._send("GET", next_url, None)
            yield from (table(value) for value in array(page.get("values")))
            next_url = page.get("next")

    def _send(self, method: str, url: str, body: dict[str, object] | None) -> dict[str, object]:
        """Sends body as JSON, and returns Bitbucket's JSON answer, {} for none, raising as
        _exchange does."""
        content = self._exchange(method, url, body, "application/json")
        return table(json_value(content)) if content.strip() else {}

    def _send_for_text(self, method: str, url: str) -> str:
        """Bitbucket's answer as text, raising as _exchange does."""
        return self._exchange(method, url, None, "text/plain, */*")

    def _exchange(self, method: str, url: str, body: dict[str, object] | None, accept: str) -> str:
        """Sends body as JSON, and returns Bitbucket's answer as text.

        Raises Precondition when Bitbucket refuses the token, NotFound when it answers 404, and
        Failure, with Bitbucket's message, for any other error or when it can't be reached.
        """
        headers = {"Authorization": self.authorization, "Accept": accept}
        if body is not None:
            headers["Content-Type"] = "application/json"
        data = None if body is None else json.dumps(body).encode()
        try:
            response = web.deliver(web.Request(method, url, headers, data))
        except OSError as error:
            host = urllib.parse.urlsplit(url).netloc
            raise Failure(f"Can't reach {host}.", str(error)) from None
        if response.ok():
            return response.body.decode(errors="replace")
        messages = _messages(response.body.decode(errors="replace"))
        if response.status == HTTPStatus.UNAUTHORIZED:
            raise _refused()
        if response.status == HTTPStatus.FORBIDDEN:
            raise Forbidden(
                "Bitbucket answered 403.",
                *messages,
                f"The token needs the scopes {', '.join(SCOPES)}, and your account access.",
            )
        kind = NotFound if response.status == HTTPStatus.NOT_FOUND else Failure
        raise kind(f"Bitbucket answered {response.status}.", *messages)

    @staticmethod
    def _url(*path: str) -> str:
        """The API URL of path, where workspace/slug counts as two parts."""
        parts = [part for segment in path for part in segment.split("/")]
        return BASE_URL + "/" + "/".join(urllib.parse.quote(part, safe="{}") for part in parts)


def connect() -> Bitbucket:
    return Bitbucket(TOKEN.read())


def repo_from_url(url: str) -> str:
    """The workspace/slug of a Bitbucket remote URL, in SSH or HTTPS form."""
    match = re.search(r"bitbucket\.org[:/](.+?)(?:\.git)?/?$", url)
    if not match:
        raise Precondition(f"{url} is not a Bitbucket repo.")
    return match.group(1)


def renamed_url(url: str, repo: str) -> str:
    """The Bitbucket remote URL url, in the same SSH or HTTPS form, naming repo instead."""
    return re.sub(r"(bitbucket\.org[:/]).+?((?:\.git)?)$", rf"\g<1>{repo}\g<2>", url)


def ssh_url(repo: str) -> str:
    """The URL git reaches the repo at over SSH: on ssh.bitbucket.org, as bitbucket.org itself no
    longer takes SSH connections."""
    return f"git@ssh.bitbucket.org:{repo}.git"


def web_url(repo: str) -> str:
    return f"https://bitbucket.org/{repo}"


def _refused() -> Precondition:
    return Precondition(
        "Bitbucket refused the API token.",
        "It must be an API token with scopes, stored under the email you sign in to Atlassian"
        + " with, and not expired. Delete it from the credential store and run again to see how"
        + " to store a new one.",
    )


def _messages(body: str) -> list[str]:
    """Bitbucket's error message and detail, or the body as it is when it isn't its JSON."""
    try:
        answer = as_table(json_value(body))
    except ValueError:
        answer = None
    if answer is None:
        return [body.strip()] if body.strip() else []
    error = table(answer.get("error", {}))
    return [str(error[key]) for key in ("message", "detail") if error.get(key)]


def _text(answer: dict[str, object], key: str) -> str:
    """The text at key in Bitbucket's answer. Raises Failure when it has none."""
    value = answer.get(key)
    if not isinstance(value, str):
        msg = f"Bitbucket's answer has no {key}."
        raise Failure(msg)
    return value
