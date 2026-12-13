"""GitHub as a GitHostApi, read through gh.

Deployments are GitHub's deployments API, which Actions fills when a job names an environment,
and each one's status is its latest deployment status. GitHub marks a successful deployment
inactive once a newer one to the same environment succeeds, so inactive counts as succeeded.
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import final, override

from cli_kit.outcome import Failure, Precondition
from cli_kit.proc import output

from repo_tools.git_host_api import Commit, Deployment, GitHostApi, PullRequest, Status
from repo_tools.github import api
from repo_tools.loose import array, dig, json_value, table

PAGE = 100

STATUSES = {
    "SUCCESS": Status.SUCCEEDED,
    "INACTIVE": Status.SUCCEEDED,
    "FAILURE": Status.FAILED,
    "ERROR": Status.FAILED,
    "PENDING": Status.IN_PROGRESS,
    "QUEUED": Status.IN_PROGRESS,
    "IN_PROGRESS": Status.IN_PROGRESS,
    "WAITING": Status.IN_PROGRESS,
}

DEPLOYMENTS = """
query($owner: String!, $name: String!, $environments: [String!], $after: String) {
  repository(owner: $owner, name: $name) {
    deployments(environments: $environments, first: 100, after: $after,
                orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        databaseId environment createdAt commitOid
        latestStatus { state createdAt logUrl }
      }
    }
  }
}
"""

# GitHub can't order pull requests by when they merged, so they're read by when they last
# changed, which is never before they merged, until one changed before since.
MERGED = """
query($owner: String!, $name: String!, $base: String, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: MERGED, baseRefName: $base, first: 100, after: $after,
                 orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url createdAt mergedAt updatedAt baseRefName
        author { login }
        mergeCommit { oid }
      }
    }
  }
}
"""


@final
class GitHub(GitHostApi):
    name = "GitHub"

    @override
    def full_name(self, repo: str) -> str:
        return api.full_name(repo)

    @override
    def url(self, repo: str) -> str:
        return api.ssh_url(repo)

    @override
    def main_branch(self, repo: str) -> str:
        self._must_exist(repo)
        return output("gh", "api", f"repos/{repo}", "--jq", ".default_branch")

    @override
    def file(self, repo: str, revision: str, path: str) -> str | None:
        self._must_exist(repo)
        try:
            return output(
                "gh",
                "api",
                f"repos/{repo}/contents/{path}?ref={revision}",
                "--header",
                "Accept: application/vnd.github.raw",
            )
        except Failure as failure:
            if any("HTTP 404" in line for line in failure.details):
                return None
            raise

    @override
    def environments(self, repo: str) -> list[str]:
        self._must_exist(repo)
        return _environments(repo)

    @override
    def deployments(self, repo: str, environment: str, since: datetime) -> list[Deployment]:
        self._must_exist(repo)
        # GitHub matches the environment exactly, so it's named as GitHub has it.
        named = {name.casefold(): name for name in _environments(repo)}
        environment = named.get(environment.casefold(), environment)
        found: list[Deployment] = []
        for node in self._nodes(repo, DEPLOYMENTS, "deployments", {"environments": [environment]}):
            started = _time(_text(node.get("createdAt"), "createdAt"))
            if started < since:
                break
            found.append(_deployment(repo, node))
        return found

    @override
    def merged_pull_requests(
        self, repo: str, since: datetime, base: str | None = None
    ) -> list[PullRequest]:
        self._must_exist(repo)
        found: list[PullRequest] = []
        for node in self._nodes(repo, MERGED, "pullRequests", {"base": base}):
            if _time(_text(node.get("updatedAt"), "updatedAt")) < since:
                break
            if _time(_text(node.get("mergedAt"), "mergedAt")) >= since:
                found.append(_pull_request(node))
        return sorted(found, key=lambda pull: pull.merged_at, reverse=True)

    @override
    def commits_between(self, repo: str, base: str, head: str) -> list[Commit]:
        self._must_exist(repo)
        jq = (
            ".commits[] | {sha, date: .commit.author.date, message: .commit.message,"
            " parents: (.parents | length)}"
        )
        listing = output(
            "gh",
            "api",
            f"repos/{repo}/compare/{base}...{head}?per_page={PAGE}",
            "--paginate",
            "--jq",
            jq,
        )
        commits = [table(json_value(line)) for line in listing.splitlines()]
        # GitHub lists them oldest first.
        return [
            Commit(
                _text(c.get("sha"), "sha"),
                _time(_text(c.get("date"), "date")),
                _text(c.get("message"), "message").partition("\n")[0],
                merge=_number(c.get("parents"), "parents") > 1,
            )
            for c in reversed(commits)
        ]

    def _must_exist(self, repo: str) -> None:
        if not api.exists(repo):
            raise Precondition(f"gh can't see a repo {repo}.")

    def _nodes(
        self, repo: str, query: str, connection: str, variables: dict[str, object]
    ) -> Iterator[dict[str, object]]:
        """Each node of the repository's connection, page by page, read only as far as the
        caller iterates. variables are the query's own, besides the repository and the page."""
        owner, name = repo.split("/", 1)
        after: object = None
        while True:
            body = {
                "query": query,
                "variables": {"owner": owner, "name": name, "after": after, **variables},
            }
            page = json_value(
                output("gh", "api", "graphql", "--input", "-", stdin=json.dumps(body))
            )
            found = table(dig(page, "data", "repository", connection))
            yield from (table(node) for node in array(found.get("nodes")))
            if not dig(found, "pageInfo", "hasNextPage"):
                return
            after = dig(found, "pageInfo", "endCursor")


def _environments(repo: str) -> list[str]:
    jq = ".environments[].name"
    return output("gh", "api", f"repos/{repo}/environments", "--jq", jq).splitlines()


def _deployment(repo: str, node: dict[str, object]) -> Deployment:
    latest = table(node.get("latestStatus"))
    state = latest.get("state", "")
    known = STATUSES.get(state, Status.STOPPED) if isinstance(state, str) else Status.STOPPED
    status = known if latest else Status.IN_PROGRESS
    finished = (
        _time(_text(latest.get("createdAt"), "latestStatus.createdAt"))
        if status != Status.IN_PROGRESS
        else None
    )
    environment = _text(node.get("environment"), "environment")
    url = latest.get("logUrl") or f"https://github.com/{repo}/deployments/{environment}"
    if "databaseId" not in node:
        msg = "GitHub's answer has no databaseId."
        raise Failure(msg)
    return Deployment(
        id=str(node["databaseId"]),
        environment=environment,
        commit=_text(node.get("commitOid"), "commitOid"),
        status=status,
        started_at=_time(_text(node.get("createdAt"), "createdAt")),
        finished_at=finished,
        url=_text(url, "latestStatus.logUrl"),
    )


def _pull_request(node: dict[str, object]) -> PullRequest:
    merge_commit = table(node.get("mergeCommit")).get("oid")
    return PullRequest(
        number=_number(node.get("number"), "number"),
        title=_text(node.get("title"), "title"),
        author=_text(table(node.get("author")).get("login", "ghost"), "author.login"),
        base=_text(node.get("baseRefName"), "baseRefName"),
        opened_at=_time(_text(node.get("createdAt"), "createdAt")),
        merged_at=_time(_text(node.get("mergedAt"), "mergedAt")),
        merge_commit=None if merge_commit is None else _text(merge_commit, "mergeCommit.oid"),
        url=_text(node.get("url"), "url"),
    )


def _text(value: object, field: str) -> str:
    """value, a field of GitHub's answer, which must be text. Raises Failure when it isn't."""
    if not isinstance(value, str):
        msg = f"GitHub's answer has no {field}."
        raise Failure(msg)
    return value


def _number(value: object, field: str) -> int:
    """value, a field of GitHub's answer, which must be a whole number. Raises Failure when it
    isn't."""
    if not isinstance(value, int) or isinstance(value, bool):
        msg = f"GitHub's answer has no {field}."
        raise Failure(msg)
    return value


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)
