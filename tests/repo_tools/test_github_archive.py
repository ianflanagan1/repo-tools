"""github archive, with GitHub replaced by fakes."""

from typing import final

import pytest
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools.github import api
from repo_tools.github.commands.archive import archive


@final
class Fakes:
    def __init__(self) -> None:
        self.archived: set[str] = set()
        self.archive_calls: list[str] = []


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Fakes:
    fakes = Fakes()

    def archive_repo(repo: str) -> None:
        fakes.archive_calls.append(repo)
        fakes.archived.add(repo)

    def fake_current_user() -> str:
        return "me"

    monkeypatch.setattr(api, "current_user", fake_current_user)

    def fake_exists(repo: str) -> bool:
        return repo == "me/thing"

    monkeypatch.setattr(api, "exists", fake_exists)

    def fake_is_archived(repo: str) -> bool:
        return repo in fakes.archived

    monkeypatch.setattr(api, "is_archived", fake_is_archived)
    monkeypatch.setattr(api, "archive", archive_repo)
    return fakes


def test_archives_the_repo_and_gives_its_url(fakes: Fakes):
    result = archive("me/thing")
    assert fakes.archive_calls == ["me/thing"]
    assert isinstance(result, Done)
    assert (result.summary, result.details) == ("Archived.", ("https://github.com/me/thing",))


def test_archives_a_repo_given_by_bare_name_under_the_current_user(fakes: Fakes):
    _ = archive("thing")
    assert fakes.archive_calls == ["me/thing"]


def test_has_nothing_to_do_for_a_repo_that_is_already_archived(fakes: Fakes):
    fakes.archived.add("me/thing")
    result = archive("me/thing")
    assert fakes.archive_calls == []
    assert isinstance(result, NothingToDo)
    assert result.summary == "me/thing is already archived."


def test_fails_for_a_repo_gh_cannot_see(fakes: Fakes):
    with pytest.raises(Precondition, match="can't see a repo me/missing"):
        _ = archive("me/missing")
    assert fakes.archive_calls == []
