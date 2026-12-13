"""github release from start to finish, with GitHub's releases replaced by fakes and the GitHub
remote by a local bare repository, through git's url.<base>.insteadOf."""

import subprocess
from pathlib import Path

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools.github import api
from repo_tools.github.commands.release import release

pytestmark = pytest.mark.integration


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def releases(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The GitHub releases created, as repo@tag."""
    created: list[str] = []

    def fake_release_exists(repo: str, tag: str) -> bool:
        return f"{repo}@{tag}" in created

    monkeypatch.setattr(api, "release_exists", fake_release_exists)

    def fake_create_release(repo: str, tag: str) -> None:
        created.append(f"{repo}@{tag}")

    monkeypatch.setattr(api, "create_release", fake_create_release)
    outcome.reset()
    return created


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    _ = git(tmp_path, "init", "--quiet", "--bare", str(remote))
    return remote


def clone_of(remote: Path, directory: Path) -> Path:
    """A clone whose origin is me/thing on GitHub, leading to remote."""
    directory.mkdir()
    _ = git(directory, "init", "--quiet", "--initial-branch", "main")
    _ = git(directory, "config", "user.name", "t")
    _ = git(directory, "config", "user.email", "t@t")
    _ = git(directory, "config", f"url.{remote}.insteadOf", "git@github.com:me/thing.git")
    _ = git(directory, "remote", "add", "origin", "git@github.com:me/thing.git")
    return directory


@pytest.fixture
def project(tmp_path: Path, remote: Path) -> Path:
    """A clone with one commit, pushed."""
    project = clone_of(remote, tmp_path / "thing")
    commit_and_push(project)
    return project


def commit_and_push(project: Path) -> None:
    _ = git(project, "commit", "--quiet", "--allow-empty", "--message", "change")
    _ = git(project, "push", "--quiet", "--set-upstream", "origin", "main")


def tags_on(remote: Path) -> list[str]:
    return git(remote, "tag").splitlines()


# --- The version


@pytest.mark.usefixtures("releases")
@pytest.mark.parametrize(
    ("level", "version"), [("patch", "v0.0.1"), ("minor", "v0.1.0"), ("major", "v1.0.0")]
)
def test_the_first_release_bumps_0_0_0(project: Path, remote: Path, level: str, version: str):
    _ = release(project, level)
    assert tags_on(remote) == [version]


@pytest.mark.usefixtures("releases")
@pytest.mark.parametrize(
    ("level", "version"), [("patch", "v0.2.4"), ("minor", "v0.3.0"), ("major", "v1.0.0")]
)
def test_a_release_bumps_the_highest_version_tag(
    project: Path, remote: Path, level: str, version: str
):
    _ = git(project, "tag", "v0.2.3")
    commit_and_push(project)
    _ = git(project, "tag", "v0.1.9")
    commit_and_push(project)
    _ = release(project, level)
    assert version in tags_on(remote)


@pytest.mark.usefixtures("releases")
def test_the_new_tag_keeps_the_highest_tags_style_without_a_v(project: Path, remote: Path):
    _ = git(project, "tag", "1.2.3")
    commit_and_push(project)
    _ = release(project, "patch")
    assert "1.2.4" in tags_on(remote)


@pytest.mark.usefixtures("releases")
def test_tags_that_are_not_release_versions_are_ignored(project: Path, remote: Path):
    _ = git(project, "tag", "v0.1.0")
    _ = git(project, "tag", "v9.0.0-beta1")
    _ = git(project, "tag", "latest")
    commit_and_push(project)
    _ = release(project, "patch")
    assert "v0.1.1" in tags_on(remote)


@pytest.mark.usefixtures("releases")
def test_a_tag_pushed_from_another_clone_is_counted(project: Path, remote: Path, tmp_path: Path):
    other = clone_of(remote, tmp_path / "other")
    _ = git(other, "pull", "--quiet", "origin", "main")
    _ = git(other, "tag", "v0.5.0")
    _ = git(other, "push", "--quiet", "origin", "v0.5.0")
    commit_and_push(project)
    _ = release(project, "patch")
    assert "v0.5.1" in tags_on(remote)


# --- What it does


def test_releasing_tags_head_pushes_the_tag_and_creates_the_github_release(
    releases: list[str], project: Path, remote: Path
):
    result = release(project, "minor")
    assert outcome.changes() == [
        "Tagged HEAD as v0.1.0",
        "Pushed v0.1.0",
        "Created the GitHub release v0.1.0",
    ]
    assert git(remote, "rev-parse", "v0.1.0^{commit}") == git(project, "rev-parse", "HEAD")
    assert git(project, "cat-file", "-t", "v0.1.0") == "tag", "an annotated tag"
    assert releases == ["me/thing@v0.1.0"]
    assert isinstance(result, Done)
    assert (result.summary, result.details) == (
        "Released v0.1.0.",
        ("https://github.com/me/thing/releases/tag/v0.1.0",),
    )


@pytest.mark.usefixtures("releases")
def test_releasing_a_commit_already_released_has_nothing_to_do(project: Path, remote: Path):
    _ = release(project, "minor")
    outcome.reset()
    result = release(project, "major")
    assert isinstance(result, NothingToDo)
    assert result.summary == "HEAD is already released as v0.1.0."
    assert tags_on(remote) == ["v0.1.0"]


@pytest.mark.usefixtures("releases")
def test_a_release_stopped_after_tagging_is_finished_on_running_again(project: Path, remote: Path):
    _ = git(project, "tag", "--annotate", "--message", "v0.1.0", "v0.1.0")
    _ = release(project, "major")
    assert outcome.changes() == ["Pushed v0.1.0", "Created the GitHub release v0.1.0"]
    assert tags_on(remote) == ["v0.1.0"]


# --- What it refuses


@pytest.mark.usefixtures("releases")
def test_uncommitted_changes_are_refused(project: Path, remote: Path):
    _ = (project / "f").write_text("x\n")
    with pytest.raises(Precondition, match="Uncommitted changes"):
        _ = release(project, "patch")
    assert tags_on(remote) == []


@pytest.mark.usefixtures("releases", "remote")
def test_commits_not_yet_pushed_are_refused(project: Path):
    _ = git(project, "commit", "--quiet", "--allow-empty", "--message", "local")
    with pytest.raises(Precondition, match="HEAD isn't on origin") as problem:
        _ = release(project, "patch")
    assert problem.value.details == ("Push it first, so the release is of what's on GitHub.",)
    assert git(project, "tag") == ""


@pytest.mark.usefixtures("releases")
def test_a_detached_head_is_refused(project: Path):
    _ = git(project, "checkout", "--quiet", "--detach")
    with pytest.raises(Precondition, match="HEAD is detached"):
        _ = release(project, "patch")


@pytest.mark.usefixtures("releases")
def test_a_clone_without_an_origin_is_refused(project: Path):
    _ = git(project, "remote", "remove", "origin")
    with pytest.raises(Precondition, match="No origin remote"):
        _ = release(project, "patch")
