"""Bitbucket Cloud as a GitHostApi, read through its REST API.

Deployments are Bitbucket's deployments, which Pipelines records for each step that names a
deployment environment. Bitbucket stops listing a deployment once its pipeline's artifacts
expire, so older ones can't be read back: see the README's DORA section.

Bitbucket doesn't say when a pull request merged, so it's taken as the date of its merge
commit, which Bitbucket makes as it merges. That costs a request per pull request.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Protocol, final, override

from cli_kit.outcome import Failure, Precondition

from repo_list import config
from repo_tools.bitbucket import api
from repo_tools.git_host_api import Commit, Deployment, GitHostApi, PullRequest, Status
from repo_tools.loose import array, dig, table

STATUSES = {
    "SUCCESSFUL": Status.SUCCEEDED,
    "FAILED": Status.FAILED,
    "STOPPED": Status.STOPPED,
}


class Client(Protocol):
    """What the git host API reads through Bitbucket's API client, api.Bitbucket."""

    def repository(self, repo: str, /) -> dict[str, object] | None: ...

    def file(self, repo: str, revision: str, path: str, /) -> str | None: ...

    def environments(self, repo: str, /) -> list[dict[str, object]]: ...

    def deployments(self, repo: str, /) -> Iterator[dict[str, object]]: ...

    def merged_pull_requests(
        self, repo: str, updated_since: str, base: str | None, /
    ) -> Iterator[dict[str, object]]: ...

    def commit(self, repo: str, revision: str, /) -> dict[str, object]: ...

    def commits(self, repo: str, /, include: str, exclude: str) -> Iterator[dict[str, object]]: ...


@final
class Bitbucket(GitHostApi):
    name = "Bitbucket"

    def __init__(self, client: Client | None = None) -> None:
        self._client: Client | None = client

    @property
    def client(self) -> Client:
        """The API client, signed in on first use, so a command that fails its own checks never
        reads the token."""
        if self._client is None:
            self._client = api.connect()
        return self._client

    @override
    def full_name(self, repo: str) -> str:
        if "/" in repo:
            return repo
        workspace = config.load().bitbucket_workspace
        if not workspace:
            raise Precondition(
                f"Name the repo as workspace/{repo}.",
                f"Or set bitbucket.workspace in {config.CONFIG} for repos given by bare name.",
            )
        return f"{workspace}/{repo}"

    @override
    def url(self, repo: str) -> str:
        return api.ssh_url(repo)

    @override
    def main_branch(self, repo: str) -> str:
        found = self.client.repository(repo)
        if found is None:
            raise Precondition(f"No Bitbucket repo {repo}, or the token can't see it.")
        return _text(dig(found, "mainbranch", "name"), "mainbranch.name")

    @override
    def file(self, repo: str, revision: str, path: str) -> str | None:
        self._must_exist(repo)
        return self.client.file(repo, revision, path)

    @override
    def environments(self, repo: str) -> list[str]:
        self._must_exist(repo)
        return [_text(e.get("name"), "name") for e in self.client.environments(repo)]

    @override
    def deployments(self, repo: str, environment: str, since: datetime) -> list[Deployment]:
        self._must_exist(repo)
        environments = self.client.environments(repo)
        uuid = next(
            (
                e.get("uuid")
                for e in environments
                if _text(e.get("name"), "name").casefold() == environment.casefold()
            ),
            None,
        )
        if uuid is None:
            names = ", ".join(_text(e.get("name"), "name") for e in environments) or "none"
            raise Precondition(f"{repo} has no environment {environment}.", f"It has: {names}.")
        name = next(_text(e.get("name"), "name") for e in environments if e.get("uuid") == uuid)

        found: list[Deployment] = []
        for raw in self.client.deployments(repo):
            if dig(raw, "environment", "uuid") != uuid:
                continue
            deployment = _deployment(repo, raw, name)
            if deployment is not None and deployment.started_at >= since:
                found.append(deployment)
        return sorted(found, key=lambda d: d.started_at, reverse=True)

    @override
    def merged_pull_requests(
        self, repo: str, since: datetime, base: str | None = None
    ) -> list[PullRequest]:
        self._must_exist(repo)
        found: list[PullRequest] = []
        for raw in self.client.merged_pull_requests(repo, since.isoformat(), base):
            merge = dig(raw, "merge_commit", "hash")
            if not merge:
                continue
            commit = self.client.commit(repo, _text(merge, "merge_commit.hash"))
            merged_at = _time(_text(commit.get("date"), "date"))
            if merged_at >= since:
                found.append(_pull_request(raw, _text(commit.get("hash"), "hash"), merged_at))
        return sorted(found, key=lambda pull: pull.merged_at, reverse=True)

    @override
    def commits_between(self, repo: str, base: str, head: str) -> list[Commit]:
        self._must_exist(repo)
        return [
            Commit(
                _text(c.get("hash"), "hash"),
                _time(_text(c.get("date"), "date")),
                _text(c.get("message", ""), "message").partition("\n")[0],
                merge=len(array(c.get("parents", []))) > 1,
            )
            for c in self.client.commits(repo, include=head, exclude=base)
        ]

    def _must_exist(self, repo: str) -> None:
        if self.client.repository(repo) is None:
            raise Precondition(f"No Bitbucket repo {repo}, or the token can't see it.")


def _deployment(repo: str, raw: dict[str, object], environment: str) -> Deployment | None:
    """The deployment, or None for one Bitbucket lists that hasn't started, such as a manual
    step not yet run. Its times are started_on and completed_on, as Bitbucket sends them,
    though its API reference names them start_date and completion_date."""
    state = table(raw.get("state", {}))
    match state.get("name"):
        case "COMPLETED":
            status_name = table(state.get("status", {})).get("name", "")
            status = STATUSES.get(_text(status_name, "state.status.name"), Status.STOPPED)
            completed = state.get("completed_on")
            finished = _time(_text(completed, "state.completed_on")) if completed else None
        case "IN_PROGRESS":
            status, finished = Status.IN_PROGRESS, None
        case _:
            return None
    release = table(raw.get("release", {}))
    started = state.get("started_on") or release.get("created_on")
    url = state.get("url") or release.get("url") or f"{api.web_url(repo)}/deployments"
    return Deployment(
        id=_text(raw.get("uuid"), "uuid"),
        environment=environment,
        commit=_text(table(release.get("commit", {})).get("hash", ""), "release.commit.hash"),
        status=status,
        started_at=_time(_text(started, "release.created_on")),
        finished_at=finished,
        url=_text(url, "url"),
    )


def _pull_request(raw: dict[str, object], merge_commit: str, merged_at: datetime) -> PullRequest:
    number = raw.get("id")
    if not isinstance(number, int):
        msg = "Bitbucket's answer has no id."
        raise Failure(msg)
    return PullRequest(
        number=number,
        title=_text(raw.get("title"), "title"),
        author=_text(table(raw.get("author")).get("display_name", ""), "author.display_name"),
        base=_text(dig(raw, "destination", "branch", "name"), "destination.branch.name"),
        opened_at=_time(_text(raw.get("created_on"), "created_on")),
        merged_at=merged_at,
        merge_commit=merge_commit,
        url=_text(dig(raw, "links", "html", "href"), "links.html.href"),
    )


def _text(value: object, field: str) -> str:
    """value, a field of Bitbucket's answer, which must be text. Raises Failure when it isn't."""
    if not isinstance(value, str):
        msg = f"Bitbucket's answer has no {field}."
        raise Failure(msg)
    return value


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)
