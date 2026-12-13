"""The delivery commands every git host's tool lists, run against a fake GitHostApi."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import final, override

import msgspec
import pytest

from repo_tools import git_host_commands
from repo_tools.bitbucket import __main__ as bitbucket_main
from repo_tools.bitbucket.__main__ import main as bitbucket
from repo_tools.git_host_api import Commit, Deployment, GitHostApi, PullRequest, Status
from repo_tools.github import __main__ as github_main
from repo_tools.github.__main__ import main as github

T = datetime(2026, 9, 1, 12, tzinfo=UTC)


@final
class FakeGitHostApi(GitHostApi):
    name = "Fake"

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, str | datetime, str | datetime | None]] = []

    @override
    def full_name(self, repo: str) -> str:
        return repo if "/" in repo else f"me/{repo}"

    @override
    def url(self, repo: str) -> str:
        return f"git@fake.example:{repo}.git"

    @override
    def main_branch(self, repo: str) -> str:
        return "main"

    @override
    def file(self, repo: str, revision: str, path: str) -> str | None:
        return None

    @override
    def environments(self, repo: str) -> list[str]:
        return ["production"]

    @override
    def deployments(self, repo: str, environment: str, since: datetime) -> list[Deployment]:
        self.asked.append(("deployments", repo, environment, since))
        return [Deployment("1", "production", "a" * 40, Status.SUCCEEDED, T, T, "https://x/1")]

    @override
    def merged_pull_requests(
        self, repo: str, since: datetime, base: str | None = None
    ) -> list[PullRequest]:
        self.asked.append(("merged", repo, since, base))
        return [PullRequest(3, "Fix", "me", "main", T, T, "b" * 40, "https://x/3")]

    @override
    def commits_between(self, repo: str, base: str, head: str) -> list[Commit]:
        self.asked.append(("commits", repo, base, head))
        return [Commit("c" * 40, T, "Fix it", merge=False)]


@pytest.fixture
def git_host(monkeypatch: pytest.MonkeyPatch) -> FakeGitHostApi:
    fake = FakeGitHostApi()
    for module, listed in (
        (github_main, github_main.COMMANDS),
        (bitbucket_main, bitbucket_main.COMMANDS),
    ):
        commands = [c for c in listed if not isinstance(c, git_host_commands.Command)]
        monkeypatch.setattr(
            module, "COMMANDS", [*commands, *git_host_commands.commands(lambda: fake)]
        )
    return fake


def data(output: str) -> list[dict[str, object]]:
    return [
        msgspec.json.decode(line, type=dict[str, object])
        for line in output.splitlines()
        if line.startswith("{")
    ]


@pytest.mark.parametrize("main", [github, bitbucket])
def test_every_git_host_lists_the_same_delivery_commands(
    main: Callable[[list[str]], int], capsys: pytest.CaptureFixture[str]
):
    _ = main(["help"])
    listing = capsys.readouterr().out
    for command in ("url", "environments", "deployments", "merged", "commits"):
        assert f"  {command} " in listing or f"  {command}\n" in listing


@pytest.mark.usefixtures("git_host")
def test_prints_each_deployment_as_a_json_line_then_the_status_line(
    capsys: pytest.CaptureFixture[str],
):
    assert github(["deployments", "me/app", "production", "--since", "2026-08-01"]) == 0
    out = capsys.readouterr().out
    assert data(out) == [
        {
            "id": "1",
            "environment": "production",
            "commit": "a" * 40,
            "status": "succeeded",
            "started_at": "2026-09-01T12:00:00+00:00",
            "finished_at": "2026-09-01T12:00:00+00:00",
            "url": "https://x/1",
        }
    ]
    assert out.splitlines()[-1] == "➖ 1 deployment of me/app to production since 2026-08-01."


@pytest.mark.usefixtures("git_host")
def test_url_prints_the_repo_and_its_url_as_a_json_line_then_the_status_line(
    capsys: pytest.CaptureFixture[str],
):
    assert github(["url", "app"]) == 0
    out = capsys.readouterr().out
    assert data(out) == [{"repo": "me/app", "url": "git@fake.example:me/app.git"}]
    assert out.splitlines()[-1] == "➖ me/app is at git@fake.example:me/app.git."


def test_a_bare_repo_name_is_given_the_hosts_default_owner(git_host: FakeGitHostApi):
    _ = bitbucket(["commits", "app", "v1", "v2"])
    assert git_host.asked == [("commits", "me/app", "v1", "v2")]


def test_merged_passes_the_base_branch_on(
    git_host: FakeGitHostApi, capsys: pytest.CaptureFixture[str]
):
    _ = bitbucket(["merged", "me/app", "--base", "main", "--since", "2026-08-01"])
    assert git_host.asked[0][3] == "main"
    assert data(capsys.readouterr().out)[0]["merge_commit"] == "b" * 40


def test_since_is_thirty_days_ago_unless_given(git_host: FakeGitHostApi):
    _ = github(["deployments", "me/app", "production"])
    since = git_host.asked[0][3]
    assert isinstance(since, datetime)
    assert abs(datetime.now(UTC) - timedelta(days=30) - since) < timedelta(minutes=1)


def test_since_takes_a_date_as_midnight_utc():
    assert git_host_commands.parse_since("2026-07-01") == datetime(2026, 7, 1, tzinfo=UTC)


def test_since_takes_a_time_with_its_offset_converted_to_utc():
    assert git_host_commands.parse_since("2026-07-01T09:00+01:00") == datetime(
        2026, 7, 1, 8, tzinfo=UTC
    )


@pytest.mark.usefixtures("git_host")
def test_since_that_is_not_a_date_is_a_usage_error(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exited:
        _ = github(["deployments", "me/app", "production", "--since", "last week"])
    assert exited.value.code == 2
    assert "isn't a date" in capsys.readouterr().err
