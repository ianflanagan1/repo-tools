"""github publish from start to finish, with GitHub replaced: gh calls by fakes, and the
GitHub remote by a local bare repository, through git's url.<base>.insteadOf."""

import subprocess
from dataclasses import replace
from pathlib import Path
from typing import final

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_list import config
from repo_list.config import Config
from repo_list.sample_projects import CONFIG
from repo_tools.github import api
from repo_tools.github.__main__ import main
from repo_tools.github.commands import publish as publish_module
from repo_tools.github.commands.publish import publish

pytestmark = pytest.mark.integration


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout


@final
class GitHub:
    """What the fakes know: which repos exist, and the repos created."""

    def __init__(self) -> None:
        self.repos: dict[str, str] = {}
        self.created: list[tuple[str, str, str]] = []


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> GitHub:
    github = GitHub()

    def create(repo: str, visibility: str, description: str) -> None:
        github.created.append((repo, visibility, description))
        github.repos[repo] = visibility

    def fake_current_user() -> str:
        return "me"

    monkeypatch.setattr(api, "current_user", fake_current_user)

    def fake_exists(repo: str) -> bool:
        return repo in github.repos

    monkeypatch.setattr(api, "exists", fake_exists)

    def fake_visibility(repo: str) -> str:
        return github.repos[repo]

    monkeypatch.setattr(api, "visibility", fake_visibility)
    monkeypatch.setattr(api, "create", create)

    def fake_load() -> Config:
        return CONFIG

    monkeypatch.setattr(config, "load", fake_load)
    outcome.reset()
    return github


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A committed, tagged project whose github.com remote URL leads to a local bare repo."""
    project = tmp_path / "thing"
    remote = tmp_path / "remote.git"
    project.mkdir()
    _ = git(tmp_path, "init", "--quiet", "--bare", str(remote))
    _ = git(project, "init", "--quiet", "--initial-branch", "main")
    _ = git(project, "config", "user.name", "t")
    _ = git(project, "config", "user.email", "t@t")
    _ = git(project, "config", f"url.{remote}.insteadOf", "git@github.com:me/thing.git")
    _ = (project / "composer.json").write_text('{"description": "A thing"}')
    _ = git(project, "add", "--all")
    _ = git(project, "commit", "--quiet", "--message", "init")
    _ = git(project, "tag", "v1.0.0")
    return project


def test_publishing_a_new_project_creates_the_repo_adds_origin_and_pushes(
    github: GitHub, project: Path
):
    result = publish(project, "public", None, model=None)
    assert github.created == [("me/thing", "public", "A thing")]
    assert outcome.changes() == [
        "Created me/thing (public)",
        "Added origin me/thing",
        "Pushed main",
        "Pushed tags",
    ]
    assert isinstance(result, Done)
    assert (result.summary, result.details) == ("Published.", ("https://github.com/me/thing",))


def test_with_no_arguments_the_current_directory_is_published_as_public(
    github: GitHub, project: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(project)
    assert main(["publish"]) == 0
    assert github.created == [("me/thing", "public", "A thing")]


def test_the_private_flag_creates_a_private_repo(github: GitHub, project: Path):
    assert main(["publish", str(project), "--private"]) == 0
    assert github.created == [("me/thing", "private", "A thing")]


def test_a_repo_name_after_the_directory_names_the_repo(github: GitHub, project: Path):
    remote = project.parent / "remote.git"
    _ = git(project, "config", f"url.{remote}.insteadOf", "git@github.com:me/other.git")
    assert main(["publish", str(project), "other"]) == 0
    assert github.created == [("me/other", "public", "A thing")]


@pytest.mark.usefixtures("github")
def test_publishing_again_has_nothing_to_do(project: Path):
    _ = publish(project, "public", None, model=None)
    outcome.reset()
    result = publish(project, "public", None, model=None)
    assert isinstance(result, NothingToDo)
    assert result.summary == "Already published: https://github.com/me/thing"


@pytest.mark.usefixtures("github")
def test_a_new_commit_is_pushed_on_publishing_again(project: Path):
    _ = publish(project, "public", None, model=None)
    outcome.reset()
    _ = git(project, "commit", "--quiet", "--allow-empty", "--message", "more")
    assert isinstance(publish(project, "public", None, model=None), Done)
    assert outcome.changes() == ["Pushed main"]


def test_an_origin_for_another_repo_stops_it_before_creating_anything(
    github: GitHub, project: Path
):
    _ = git(project, "remote", "add", "origin", "git@github.com:someone/else.git")
    with pytest.raises(Precondition, match=r"origin is git@github.com:someone/else.git"):
        _ = publish(project, "public", None, model=None)
    assert github.created == []


def test_an_existing_repo_with_the_other_visibility_is_left_alone(github: GitHub, project: Path):
    github.repos["me/thing"] = "private"
    with pytest.raises(Precondition, match="already exists and is private, not public"):
        _ = publish(project, "public", None, model=None)
    assert outcome.changes() == []


@final
class Model:
    """Replies with reply, and records each prompt and purpose."""

    def __init__(self, reply: str | None) -> None:
        self.answer = reply
        self.prompts: list[str] = []
        self.purposes: list[str] = []

    def reply(self, prompt: str, purpose: str) -> str | None:
        self.prompts.append(prompt)
        self.purposes.append(purpose)
        return self.answer


@pytest.fixture
def undescribed(project: Path) -> Path:
    """The project, with no description in its manifest."""
    _ = (project / "composer.json").write_text("{}")
    _ = (project / "README.md").write_text("# Thing\nSorts socks.\n")
    _ = git(project, "add", "--all")
    _ = git(project, "commit", "--quiet", "--message", "undescribe")
    return project


def test_a_description_in_the_manifest_is_used_without_asking_the_model(
    github: GitHub, project: Path
):
    model = Model("Generated.")
    _ = publish(project, "public", None, model)
    assert github.created == [("me/thing", "public", "A thing")]
    assert model.prompts == []


def test_without_a_manifest_description_the_model_writes_one(
    github: GitHub, undescribed: Path, capsys: pytest.CaptureFixture[str]
):
    model = Model("Sorts socks.")
    _ = publish(undescribed, "public", None, model)
    assert github.created == [("me/thing", "public", "Sorts socks.")]
    [prompt] = model.prompts
    assert "Repository: thing" in prompt
    assert "Generated its description: Sorts socks." in capsys.readouterr().out


@pytest.mark.usefixtures("github")
def test_the_model_writes_for_the_repo_name_given(undescribed: Path):
    remote = undescribed.parent / "remote.git"
    _ = git(undescribed, "config", f"url.{remote}.insteadOf", "git@github.com:me/other.git")
    model = Model("Sorts socks.")
    _ = publish(undescribed, "public", "other", model)
    assert "Repository: other" in model.prompts[0]


def test_a_reply_over_githubs_limit_publishes_with_no_description(
    github: GitHub, undescribed: Path
):
    _ = publish(undescribed, "public", None, Model("x" * (api.DESCRIPTION_MAX_LENGTH + 1)))
    assert github.created == [("me/thing", "public", "")]


def test_a_model_that_cannot_reply_publishes_with_no_description(github: GitHub, undescribed: Path):
    _ = publish(undescribed, "public", None, Model(None))
    assert github.created == [("me/thing", "public", "")]


def test_with_no_model_it_publishes_with_no_description(github: GitHub, undescribed: Path):
    _ = publish(undescribed, "public", None, model=None)
    assert github.created == [("me/thing", "public", "")]


def test_the_configured_provider_none_publishes_with_no_description(
    github: GitHub, undescribed: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_load() -> Config:
        return replace(CONFIG, description_provider=None)

    monkeypatch.setattr(config, "load", fake_load)
    assert main(["publish", str(undescribed)]) == 0
    assert github.created == [("me/thing", "public", "")]


@pytest.fixture
def ci_waits(project: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Gives the project a CI workflow, and records each wait for a CI run instead of waiting."""
    workflows = project / ".github" / "workflows"
    workflows.mkdir(parents=True)
    _ = (workflows / "ci.yml").write_text("on: push\n")
    _ = git(project, "add", "--all")
    _ = git(project, "commit", "--quiet", "--message", "ci")
    waits: list[str] = []

    def fake_wait_for_ci_run(repo: str, _commit: str) -> None:
        waits.append(repo)

    monkeypatch.setattr(publish_module, "wait_for_ci_run", fake_wait_for_ci_run)
    return waits


@pytest.mark.usefixtures("github")
def test_a_project_with_a_workflow_waits_for_its_ci_run(
    project: Path, ci_waits: list[str], capsys: pytest.CaptureFixture[str]
):
    assert main(["publish", str(project)]) == 0
    assert ci_waits == ["me/thing"]
    assert capsys.readouterr().out.endswith("CI passed.\n")


@pytest.mark.usefixtures("github")
def test_the_no_ci_wait_flag_publishes_without_waiting_for_ci(
    project: Path, ci_waits: list[str], capsys: pytest.CaptureFixture[str]
):
    assert main(["publish", str(project), "--no-ci-wait"]) == 0
    assert ci_waits == []
    assert "CI passed." not in capsys.readouterr().out
