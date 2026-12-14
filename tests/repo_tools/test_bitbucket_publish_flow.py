"""bitbucket publish from start to finish, with Bitbucket's API replaced by a fake and its git
remote by a local bare repository, through git's url.<base>.insteadOf."""

import subprocess
import time
from pathlib import Path
from typing import final

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, Failure, NothingToDo, Precondition

from repo_tools.bitbucket import api
from repo_tools.bitbucket.commands.publish import publish
from repo_tools.bitbucket.memory_workspace import FakeBitbucket

pytestmark = pytest.mark.integration


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    def sleep(_seconds: float) -> None:
        pass

    monkeypatch.setattr(time, "sleep", sleep)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A committed, tagged project whose bitbucket.org remote URL leads to a local bare repo."""
    project = tmp_path / "Thing"
    remote = tmp_path / "remote.git"
    project.mkdir()
    _ = git(tmp_path, "init", "--quiet", "--bare", str(remote))
    _ = git(project, "init", "--quiet", "--initial-branch", "main")
    _ = git(project, "config", "user.name", "t")
    _ = git(project, "config", "user.email", "t@t")
    _ = git(project, "config", f"url.{remote}.insteadOf", "git@ssh.bitbucket.org:team/thing.git")
    _ = (project / "composer.json").write_text('{"description": "A thing"}')
    _ = git(project, "add", "--all")
    _ = git(project, "commit", "--quiet", "--message", "init")
    _ = git(project, "tag", "v1.0.0")
    return project


def with_pipelines(project: Path) -> None:
    _ = (project / "bitbucket-pipelines.yml").write_text("pipelines: {}\n")
    _ = git(project, "add", "--all")
    _ = git(project, "commit", "--quiet", "--message", "Add pipelines")


def test_publishing_creates_the_repo_in_the_workspace_with_a_lower_case_slug(
    bitbucket: FakeBitbucket, project: Path
):
    result = publish(project, private=False, name=None, model=None)
    assert bitbucket.created == [("team/thing", False, "A thing", None)]
    assert isinstance(result, Done)
    assert (result.summary, result.details) == ("Published.", ("https://bitbucket.org/team/thing",))


@pytest.mark.usefixtures("bitbucket")
def test_publishing_adds_origin_over_ssh_and_pushes_the_branch_and_tags(project: Path):
    _ = publish(project, private=False, name=None, model=None)
    assert (
        git(project, "config", "remote.origin.url").strip()
        == "git@ssh.bitbucket.org:team/thing.git"
    )
    assert git(project, "ls-remote", "--tags", "origin", "v1.0.0")


def test_a_project_key_puts_the_repo_in_that_project(bitbucket: FakeBitbucket, project: Path):
    _ = publish(project, private=True, name=None, model=None, project="PROJ")
    assert bitbucket.created == [("team/thing", True, "A thing", "PROJ")]


@pytest.mark.usefixtures("bitbucket")
def test_publishing_again_has_nothing_to_do(project: Path):
    _ = publish(project, private=False, name=None, model=None)
    outcome.reset()
    assert isinstance(publish(project, private=False, name=None, model=None), NothingToDo)


def test_an_existing_repo_of_other_visibility_stops_it_before_any_change(
    bitbucket: FakeBitbucket, project: Path
):
    bitbucket.repos["team/thing"] = {"full_name": "team/thing", "is_private": True}
    with pytest.raises(Precondition, match="already exists and is private, not public"):
        _ = publish(project, private=False, name=None, model=None)


@pytest.mark.usefixtures("bitbucket")
def test_an_origin_naming_another_repo_stops_it(project: Path):
    _ = git(project, "remote", "add", "origin", "git@bitbucket.org:team/other.git")
    with pytest.raises(Precondition, match=r"origin is .* not team/thing"):
        _ = publish(project, private=False, name=None, model=None)


def test_pipelines_is_turned_on_before_pushing_and_its_run_waited_for(
    bitbucket: FakeBitbucket, project: Path
):
    with_pipelines(project)
    result = publish(project, private=False, name=None, model=None)
    assert bitbucket.pipelines_on == {"team/thing"}
    assert isinstance(result, Done)
    assert result.details[-1] == "Pipeline passed."


def test_a_failed_pipeline_fails_with_its_url_and_the_failed_steps_log(
    bitbucket: FakeBitbucket, project: Path
):
    with_pipelines(project)
    bitbucket.pipeline_result = "FAILED"
    with pytest.raises(Failure) as failure:
        _ = publish(project, private=False, name=None, model=None)
    assert "https://bitbucket.org/team/thing/pipelines/results/7" in failure.value.message
    assert failure.value.details == ("step 1", "boom")


def test_no_pipeline_starting_says_why(bitbucket: FakeBitbucket, project: Path):
    with_pipelines(project)
    bitbucket.pipeline_runs = False
    with pytest.raises(Failure, match="No pipeline started") as failure:
        _ = publish(project, private=False, name=None, model=None)
    assert "push a new commit" in failure.value.details[0]


def test_no_ci_wait_skips_the_pipeline_but_still_turns_it_on(
    bitbucket: FakeBitbucket, project: Path
):
    with_pipelines(project)
    bitbucket.pipeline_runs = False
    result = publish(project, private=False, name=None, model=None, wait_for_ci=False)
    assert bitbucket.pipelines_on == {"team/thing"}
    assert isinstance(result, Done)


def test_uncommitted_changes_stop_it_before_any_change(bitbucket: FakeBitbucket, project: Path):
    _ = (project / "new.txt").write_text("x")
    with pytest.raises(Precondition, match="Uncommitted changes"):
        _ = publish(project, private=False, name=None, model=None)
    assert bitbucket.created == []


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
    bitbucket: FakeBitbucket, project: Path
):
    model = Model("Generated.")
    _ = publish(project, private=False, name=None, model=model)
    assert bitbucket.created == [("team/thing", False, "A thing", None)]
    assert model.prompts == []


def test_without_a_manifest_description_the_model_writes_one(
    bitbucket: FakeBitbucket, undescribed: Path, capsys: pytest.CaptureFixture[str]
):
    model = Model("Sorts socks.")
    _ = publish(undescribed, private=False, name=None, model=model)
    assert bitbucket.created == [("team/thing", False, "Sorts socks.", None)]
    assert "Repository: Thing" in model.prompts[0]
    assert "Generated its description: Sorts socks." in capsys.readouterr().out


def test_a_reply_over_the_limit_publishes_with_no_description(
    bitbucket: FakeBitbucket, undescribed: Path
):
    model = Model("x" * (api.DESCRIPTION_MAX_LENGTH + 1))
    _ = publish(undescribed, private=False, name=None, model=model)
    assert bitbucket.created == [("team/thing", False, "", None)]
