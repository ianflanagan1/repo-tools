"""packagist publish from start to finish, with GitHub and Packagist replaced by fakes."""

import subprocess
from pathlib import Path
from typing import final

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools import clone
from repo_tools.github import api as github
from repo_tools.packagist import api as packagist
from repo_tools.packagist.commands.publish import publish

pytestmark = pytest.mark.integration


@final
class Services:
    def __init__(self) -> None:
        self.visibility = "public"
        self.packages: set[str] = set()
        self.hooks: list[str] = []


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> Services:
    services = Services()

    def add_hook(_repo: str, url: str, _secret: str) -> None:
        services.hooks.append(url)

    def fake_origin_url(_directory: Path) -> str | None:
        return "git@github.com:me/thing.git"

    monkeypatch.setattr(clone, "origin_url", fake_origin_url)

    def fake_visibility(_repo: str) -> str:
        return services.visibility

    monkeypatch.setattr(github, "visibility", fake_visibility)

    def fake_hook_urls(_repo: str) -> list[str]:
        return services.hooks

    monkeypatch.setattr(github, "hook_urls", fake_hook_urls)
    monkeypatch.setattr(github, "add_hook", add_hook)

    def fake_package_exists(package: str) -> bool:
        return package in services.packages

    monkeypatch.setattr(packagist, "package_exists", fake_package_exists)

    def fake_submit(_url: str) -> None:
        services.packages.add("me/thing")

    monkeypatch.setattr(packagist, "submit", fake_submit)

    def fake_github_hook() -> tuple[str, str]:
        return ("https://packagist.org/api/github?username=me", "s")

    monkeypatch.setattr(packagist, "github_hook", fake_github_hook)
    outcome.reset()
    return services


@pytest.fixture
def package(tmp_path: Path) -> Path:
    _ = (tmp_path / "composer.json").write_text('{"name": "me/thing"}')
    _ = subprocess.run(
        ["git", "init", "--quiet", "--initial-branch", "main", str(tmp_path)], check=True
    )
    return tmp_path


@pytest.mark.usefixtures("services")
def test_publishing_submits_the_package_and_adds_the_webhook(package: Path):
    result = publish(package)
    assert outcome.changes() == ["Submitted me/thing", "Added the Packagist webhook"]
    assert isinstance(result, Done)
    assert result.details == ("https://packagist.org/packages/me/thing",)


@pytest.mark.usefixtures("services")
def test_publishing_again_has_nothing_to_do(package: Path):
    _ = publish(package)
    outcome.reset()
    result = publish(package)
    assert isinstance(result, NothingToDo)
    assert result.summary == "Already published: https://packagist.org/packages/me/thing"


def test_a_private_repo_is_refused_before_anything_changes(services: Services, package: Path):
    services.visibility = "private"
    with pytest.raises(Precondition, match="Packagist needs a public repo"):
        _ = publish(package)
    assert services.packages == set()
