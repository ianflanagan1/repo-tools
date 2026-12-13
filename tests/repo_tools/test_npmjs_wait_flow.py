"""npmjs wait from start to finish, with npm replaced by a fake."""

import subprocess
from pathlib import Path
from typing import final

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, Failure, NothingToDo, Precondition

from repo_tools import clone
from repo_tools.npmjs import api as npm
from repo_tools.npmjs.commands import wait as wait_module
from repo_tools.npmjs.commands.wait import wait

pytestmark = pytest.mark.integration


@final
class Npm:
    def __init__(self) -> None:
        self.lacking: list[list[str] | None] = [[]]
        """What each look at the package finds it lacks; the last stays."""

    def lacks(self, _package: str, _directory: Path) -> list[str] | None:
        return self.lacking.pop(0) if len(self.lacking) > 1 else self.lacking[0]


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> Npm:
    services = Npm()

    def fake_origin_url(_directory: Path) -> str | None:
        return "git@github.com:me/thing.git"

    monkeypatch.setattr(clone, "origin_url", fake_origin_url)
    monkeypatch.setattr(npm, "lacks", services.lacks)
    monkeypatch.setattr(wait_module, "WAIT_SECONDS", 0.2)
    monkeypatch.setattr(wait_module, "POLL_SECONDS", 0)
    outcome.reset()
    return services


@pytest.fixture
def package(tmp_path: Path) -> Path:
    _ = (tmp_path / "package.json").write_text('{"name": "@me/thing"}')
    _ = subprocess.run(
        ["git", "init", "--quiet", "--initial-branch", "main", str(tmp_path)], check=True
    )
    return tmp_path


def test_a_version_npm_lacks_is_waited_for(services: Npm, package: Path):
    services.lacking = [["v0.2.0"], ["v0.2.0"], []]
    result = wait(package)
    assert isinstance(result, Done)
    assert (result.summary, result.details) == (
        "Published.",
        ("https://www.npmjs.com/package/@me/thing",),
    )


@pytest.mark.usefixtures("services")
def test_a_package_npm_is_up_to_date_on_has_nothing_to_do(package: Path):
    result = wait(package)
    assert isinstance(result, NothingToDo)
    assert result.summary == "Already published: https://www.npmjs.com/package/@me/thing"


def test_a_version_that_does_not_land_in_time_fails_saying_where_to_look(
    services: Npm, package: Path
):
    services.lacking = [["v0.2.0", "v0.3.0"]]
    with pytest.raises(Failure) as failure:
        _ = wait(package)
    assert failure.value.message == "npm still lacks v0.2.0, v0.3.0."
    assert failure.value.details == (
        "The publish workflow may still be running, or it failed. Its runs:",
        "https://github.com/me/thing/actions/workflows/publish.yml",
    )


def test_a_package_not_on_npm_is_refused(services: Npm, package: Path):
    services.lacking = [None]
    with pytest.raises(Precondition, match="@me/thing isn't on npm") as problem:
        _ = wait(package)
    assert problem.value.details == ("Run `npmjs publish` first.",)


@pytest.mark.usefixtures("services")
def test_a_package_without_an_origin_is_refused(package: Path, monkeypatch: pytest.MonkeyPatch):
    def fake_origin_url(_directory: Path) -> str | None:
        return None

    monkeypatch.setattr(clone, "origin_url", fake_origin_url)
    with pytest.raises(Precondition, match="No origin remote"):
        _ = wait(package)


@pytest.mark.usefixtures("services")
def test_a_missing_directory_is_refused(tmp_path: Path):
    with pytest.raises(Precondition, match="No such directory"):
        _ = wait(tmp_path / "missing")
