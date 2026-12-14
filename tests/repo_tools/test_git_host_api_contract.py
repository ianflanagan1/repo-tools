"""Every GitHostApi adapter gives the same records for the same history, read from its git host's
own answers: GitHub's through faked gh calls, Bitbucket's through a faked API client.

The history is written once, as the records it should come back as, and each git host's fake
answers with it in that git host's shape.
"""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Protocol, final

import pytest
from cli_kit.outcome import Failure, Precondition

from repo_tools.bitbucket import git_host_api as bitbucket_git_host_api
from repo_tools.git_host_api import Commit, GitHostApi, Status
from repo_tools.github import api as github_api
from repo_tools.github import git_host_api as github_git_host_api
from repo_tools.loose import array, dig, json_value, table

REPO = "team/app"
T = datetime(2026, 9, 1, 12, tzinfo=UTC)
SINCE = T - timedelta(days=1)


def at(hours: float) -> datetime:
    return T + timedelta(hours=hours)


type DeploymentRow = tuple[str, str, Status, datetime, datetime | None]
type PullRow = tuple[int, str, datetime, datetime, str]

# (environment, commit, status, started, finished), newest first.
DEPLOYMENTS: list[DeploymentRow] = [
    ("Production", "c" * 40, Status.IN_PROGRESS, at(30), None),
    ("Production", "b" * 40, Status.FAILED, at(20), at(20.5)),
    ("Staging", "b" * 40, Status.SUCCEEDED, at(19), at(19.1)),
    ("Production", "a" * 40, Status.SUCCEEDED, at(10), at(10.2)),
    ("Production", "9" * 40, Status.SUCCEEDED, at(-48), at(-47.9)),
]

# (number, base, opened, merged, merge commit), newest merge first.
PULLS: list[PullRow] = [
    (12, "main", at(-30), at(25), "d" * 40),
    (11, "release", at(-5), at(15), "e" * 40),
    (10, "main", at(-6), at(8), "f" * 40),
    (9, "main", at(-100), at(-60), "0" * 40),
]

# base..head, newest first.
FILES = {("trunk", ".config/ianf-dora.toml"): 'version = 1\nproduction = "Production"\n'}

COMMITS = [
    Commit("2" * 40, at(19), "Merged in develop (pull request #4)", merge=True),
    Commit("b" * 40, at(18), "Fix the thing", merge=False),
    Commit("1" * 40, at(12), "Start the thing", merge=False),
]


class GitHostUnderTest(Protocol):
    """A git host's GitHostApi, with its git host faked, and the host its SSH URLs name."""

    ssh_host: str

    def api(self) -> GitHostApi: ...


@final
class GitHubGitHost:
    """gh, answering as GitHub would for the history."""

    ssh_host = "github.com"

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def exists(repo: str) -> bool:
            return repo == REPO

        monkeypatch.setattr(github_api, "exists", exists)
        monkeypatch.setattr(github_git_host_api, "output", self.gh)

    def api(self) -> GitHostApi:
        return github_git_host_api.GitHub()

    def gh(self, *args: str, stdin: str | None = None) -> str:
        if args[2:] == (f"repos/{REPO}", "--jq", ".default_branch"):
            return "trunk"
        if args[2].startswith(f"repos/{REPO}/contents/"):
            path, _, ref = args[2].removeprefix(f"repos/{REPO}/contents/").partition("?ref=")
            if (ref, path) in FILES:
                return FILES[(ref, path)]
            raise Failure("gh api repos/… failed.", "gh: Not Found (HTTP 404)")
        if args[2] == f"repos/{REPO}/environments":
            return "Production\nStaging"
        if args[2] == "graphql":
            request = json_value(stdin or "")
            query = dig(request, "query")
            variables = table(dig(request, "variables"))
            if isinstance(query, str) and "deployments(" in query:
                return json.dumps(self._deployments(variables))
            return json.dumps(self._pulls(variables))
        if args[2].startswith(f"repos/{REPO}/compare/a...b"):
            # GitHub lists a comparison's commits oldest first.
            return "\n".join(
                json.dumps(
                    {
                        "sha": c.sha,
                        "date": c.authored_at.isoformat(),
                        "message": c.summary,
                        "parents": 2 if c.merge else 1,
                    }
                )
                for c in reversed(COMMITS)
            )
        raise AssertionError(f"unexpected gh {args}")

    def _deployments(self, variables: dict[str, object]) -> dict[str, object]:
        # Exact environment names only, as GitHub matches them; one per page, to page through.
        environments = array(variables.get("environments"))
        matching = [d for d in DEPLOYMENTS if d[0] in environments]
        return self._page("deployments", matching, variables.get("after"), self._deployment)

    @staticmethod
    def _deployment(index: int, deployment: DeploymentRow) -> dict[str, object]:
        environment, commit, status, started, finished = deployment
        states = {
            Status.SUCCEEDED: "SUCCESS",
            Status.FAILED: "FAILURE",
            Status.IN_PROGRESS: "IN_PROGRESS",
        }
        return {
            "databaseId": index,
            "environment": environment,
            "createdAt": started.isoformat().replace("+00:00", "Z"),
            "commitOid": commit,
            "latestStatus": {
                "state": states[status],
                "createdAt": (finished or started).isoformat(),
                "logUrl": f"https://github.com/{REPO}/actions/runs/{index}",
            },
        }

    def _pulls(self, variables: dict[str, object]) -> dict[str, object]:
        matching = [p for p in PULLS if variables.get("base") in (None, p[1])]
        return self._page("pullRequests", matching, variables.get("after"), self._pull)

    @staticmethod
    def _pull(_index: int, pull: PullRow) -> dict[str, object]:
        number, base, opened, merged, merge_commit = pull
        return {
            "number": number,
            "title": f"PR {number}",
            "url": f"https://github.com/{REPO}/pull/{number}",
            "createdAt": opened.isoformat(),
            "mergedAt": merged.isoformat(),
            "updatedAt": (merged + timedelta(minutes=1)).isoformat(),
            "baseRefName": base,
            "author": {"login": "someone"},
            "mergeCommit": {"oid": merge_commit},
        }

    @staticmethod
    def _page[T](
        connection: str,
        items: list[T],
        after: object,
        render: Callable[[int, T], dict[str, object]],
    ) -> dict[str, object]:
        index = int(after) if isinstance(after, str) else 0
        nodes = [render(index, items[index])] if index < len(items) else []
        more = index + 1 < len(items)
        page_info = {"hasNextPage": more, "endCursor": str(index + 1)}
        return {"data": {"repository": {connection: {"nodes": nodes, "pageInfo": page_info}}}}


ENVIRONMENTS = {"Production": "{prod}", "Staging": "{stage}"}
"""Bitbucket's deployment environments, by name, with their uuids."""


def bitbucket_time(moment: datetime) -> str:
    """A time as Bitbucket writes a deployment's, in nanoseconds: 2026-10-14T18:21:15.336815045Z."""
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f") + "045Z"


@final
class BitbucketClient:
    """Bitbucket's API, answering as Bitbucket would for the history."""

    def repository(self, repo: str) -> dict[str, object] | None:
        if repo != REPO:
            return None
        return {"full_name": REPO, "is_private": True, "mainbranch": {"name": "trunk"}}

    @staticmethod
    def file(_repo: str, revision: str, path: str) -> str | None:
        return FILES.get((revision, path))

    @staticmethod
    def environments(_repo: str) -> list[dict[str, object]]:
        return [{"uuid": uuid, "name": name} for name, uuid in ENVIRONMENTS.items()]

    @staticmethod
    def deployments(_repo: str) -> Iterator[dict[str, object]]:
        uuids = ENVIRONMENTS
        # Bitbucket's own order isn't by time, and it lists deployments not yet started.
        yield {
            "uuid": "{waiting}",
            "environment": {"uuid": "{prod}"},
            "state": {"name": "UNDEPLOYED"},
        }
        for index, (environment, commit, status, started, finished) in reversed(
            list(enumerate(DEPLOYMENTS))
        ):
            state: dict[str, object]
            if status == Status.IN_PROGRESS or finished is None:
                state = {"name": "IN_PROGRESS", "started_on": bitbucket_time(started)}
            else:
                name = {Status.SUCCEEDED: "SUCCESSFUL", Status.FAILED: "FAILED"}[status]
                state = {
                    "name": "COMPLETED",
                    "status": {"name": name},
                    "started_on": bitbucket_time(started),
                    "completed_on": bitbucket_time(finished),
                    "url": f"https://bitbucket.org/{REPO}/pipelines/results/{index}",
                }
            yield {
                "uuid": f"{{{index}}}",
                "environment": {"uuid": uuids[environment]},
                "state": state,
                "release": {
                    "commit": {"hash": commit},
                    "created_on": (started - timedelta(minutes=5)).isoformat(),
                },
            }

    @staticmethod
    def merged_pull_requests(
        _repo: str, updated_since: str, base: str | None
    ) -> Iterator[dict[str, object]]:
        since = datetime.fromisoformat(updated_since)
        for number, branch, opened, merged, merge_commit in PULLS:
            if base in (None, branch) and merged + timedelta(minutes=1) >= since:
                yield {
                    "id": number,
                    "title": f"PR {number}",
                    "author": {"display_name": "someone"},
                    "destination": {"branch": {"name": branch}},
                    "created_on": opened.isoformat(),
                    "updated_on": (merged + timedelta(minutes=1)).isoformat(),
                    # Bitbucket gives a pull request's merge commit by its short hash.
                    "merge_commit": {"hash": merge_commit[:12]},
                    "links": {
                        "html": {"href": f"https://bitbucket.org/{REPO}/pull-requests/{number}"}
                    },
                }

    @staticmethod
    def commit(_repo: str, revision: str) -> dict[str, object]:
        merged = next(p[3] for p in PULLS if p[4].startswith(revision))
        return {
            "hash": next(p[4] for p in PULLS if p[4].startswith(revision)),
            "date": merged.isoformat(),
        }

    @staticmethod
    def commits(_repo: str, include: str, exclude: str) -> Iterator[dict[str, object]]:
        assert (include, exclude) == ("b", "a")
        for c in COMMITS:
            yield {
                "hash": c.sha,
                "date": c.authored_at.isoformat(),
                "message": f"{c.summary}\n\nMore.",
                "parents": [{"hash": "p" * 40}] * (2 if c.merge else 1),
            }


@final
class BitbucketGitHost:
    ssh_host = "ssh.bitbucket.org"

    def api(self) -> GitHostApi:
        return bitbucket_git_host_api.Bitbucket(BitbucketClient())


pytestmark = pytest.mark.parametrize("git_host_name", ["github", "bitbucket"])
"""Every test runs against each git host's GitHostApi."""


@pytest.fixture
def git_host(git_host_name: str, monkeypatch: pytest.MonkeyPatch) -> GitHostUnderTest:
    return GitHubGitHost(monkeypatch) if git_host_name == "github" else BitbucketGitHost()


def test_gives_the_ssh_url_git_reaches_a_repo_at_whether_or_not_it_exists(
    git_host: GitHostUnderTest,
):
    assert git_host.api().url(REPO) == f"git@{git_host.ssh_host}:{REPO}.git"
    assert git_host.api().url("team/new") == f"git@{git_host.ssh_host}:team/new.git"


def test_names_the_repos_main_branch(git_host: GitHostUnderTest):
    assert git_host.api().main_branch(REPO) == "trunk"


def test_reads_a_committed_file_at_a_revision(git_host: GitHostUnderTest):
    assert (
        git_host.api().file(REPO, "trunk", ".config/ianf-dora.toml")
        == FILES[("trunk", ".config/ianf-dora.toml")]
    )


def test_a_file_the_revision_does_not_have_is_none(git_host: GitHostUnderTest):
    assert git_host.api().file(REPO, "trunk", "missing.toml") is None


def test_lists_the_environments(git_host: GitHostUnderTest):
    assert git_host.api().environments(REPO) == ["Production", "Staging"]


def test_lists_the_deployments_to_an_environment_since_a_time_newest_first(
    git_host: GitHostUnderTest,
):
    found = git_host.api().deployments(REPO, "Production", SINCE)
    assert [(d.environment, d.commit, d.status, d.started_at, d.finished_at) for d in found] == [
        d for d in DEPLOYMENTS if d[0] == "Production" and d[3] >= SINCE
    ]


def test_matches_the_environment_ignoring_case(git_host: GitHostUnderTest):
    found = git_host.api().deployments(REPO, "production", SINCE)
    assert {d.environment for d in found} == {"Production"}


def test_every_deployment_links_to_where_it_ran(git_host: GitHostUnderTest):
    assert all(
        d.url.startswith("https://") for d in git_host.api().deployments(REPO, "Production", SINCE)
    )


def test_lists_the_pull_requests_merged_since_a_time_newest_first(git_host: GitHostUnderTest):
    found = git_host.api().merged_pull_requests(REPO, SINCE)
    assert [(p.number, p.base, p.opened_at, p.merged_at, p.merge_commit) for p in found] == [
        p for p in PULLS if p[3] >= SINCE
    ]


def test_lists_only_the_pull_requests_merged_into_a_base(git_host: GitHostUnderTest):
    found = git_host.api().merged_pull_requests(REPO, SINCE, base="main")
    assert [p.number for p in found] == [12, 10]


def test_lists_the_commits_between_two_revisions_newest_first_by_first_line(
    git_host: GitHostUnderTest,
):
    assert git_host.api().commits_between(REPO, "a", "b") == COMMITS


def test_a_repo_the_git_host_does_not_have_is_a_precondition(git_host: GitHostUnderTest):
    with pytest.raises(Precondition):
        _ = git_host.api().deployments("team/missing", "Production", SINCE)


def test_every_time_is_in_utc(git_host: GitHostUnderTest):
    api = git_host.api()
    times = [d.started_at for d in api.deployments(REPO, "Production", SINCE)]
    times += [p.merged_at for p in api.merged_pull_requests(REPO, SINCE)]
    assert all(t.tzinfo == UTC for t in times)
