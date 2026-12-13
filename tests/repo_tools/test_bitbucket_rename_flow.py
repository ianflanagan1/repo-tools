"""bitbucket rename from start to finish, with Bitbucket and Packagist replaced by fakes."""

import subprocess
from pathlib import Path

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools.bitbucket.commands.rename import rename
from repo_tools.bitbucket.memory_workspace import FakeBitbucket
from repo_tools.packagist import api as packagist

pytestmark = pytest.mark.integration


def git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The repository URL of each package Packagist has."""
    stored: dict[str, str] = {}
    monkeypatch.setattr(packagist, "repository", stored.get)
    monkeypatch.setattr(packagist, "edit_repository", stored.__setitem__)
    return stored


@pytest.fixture
def clone(tmp_path: Path, bitbucket: FakeBitbucket) -> Path:
    bitbucket.repos["team/old"] = {"full_name": "team/old", "is_private": False}
    _ = git(tmp_path, "init", "--quiet", "--initial-branch", "main")
    _ = git(tmp_path, "remote", "add", "origin", "git@bitbucket.org:team/old.git")
    return tmp_path


@pytest.mark.usefixtures("stored")
def test_renames_the_repo_and_points_origin_at_it(bitbucket: FakeBitbucket, clone: Path):
    result = rename(clone, "new")
    assert bitbucket.renamed == [("team/old", "new")]
    assert git(clone, "remote", "get-url", "origin") == "git@bitbucket.org:team/new.git"
    assert isinstance(result, Done)
    assert result.details == ("https://bitbucket.org/team/new",)


@pytest.mark.usefixtures("bitbucket")
def test_points_the_package_on_packagist_at_the_new_url(clone: Path, stored: dict[str, str]):
    _ = (clone / "composer.json").write_text('{"name": "me/thing"}')
    stored["me/thing"] = "https://bitbucket.org/team/old"
    _ = rename(clone, "new")
    assert stored["me/thing"] == "https://bitbucket.org/team/new"


@pytest.mark.usefixtures("bitbucket")
def test_leaves_a_package_packagist_has_from_elsewhere(clone: Path, stored: dict[str, str]):
    _ = (clone / "composer.json").write_text('{"name": "me/thing"}')
    stored["me/thing"] = "https://github.com/me/thing"
    _ = rename(clone, "new")
    assert stored["me/thing"] == "https://github.com/me/thing"


@pytest.mark.usefixtures("stored")
def test_running_it_again_after_bitbucket_renamed_it_finishes_the_job(
    bitbucket: FakeBitbucket, clone: Path
):
    _ = bitbucket.rename("team/old", "new")
    bitbucket.renamed.clear()
    bitbucket.redirects.clear()
    _ = rename(clone, "new")
    assert bitbucket.renamed == []
    assert git(clone, "remote", "get-url", "origin") == "git@bitbucket.org:team/new.git"


@pytest.mark.usefixtures("bitbucket", "stored")
def test_running_it_again_when_done_has_nothing_to_do(clone: Path):
    _ = rename(clone, "new")
    outcome.reset()
    assert isinstance(rename(clone, "new"), NothingToDo)


@pytest.mark.usefixtures("bitbucket", "stored")
def test_a_name_with_the_workspace_is_refused(clone: Path):
    with pytest.raises(Precondition, match="without the workspace"):
        _ = rename(clone, "team/new")


@pytest.mark.usefixtures("stored")
def test_a_repo_bitbucket_does_not_have_stops_it(bitbucket: FakeBitbucket, clone: Path):
    bitbucket.repos.clear()
    with pytest.raises(Precondition, match="No Bitbucket repo team/old or team/new"):
        _ = rename(clone, "new")
