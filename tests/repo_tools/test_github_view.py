"""github view, with GitHub replaced by fakes."""

import msgspec
import pytest
from cli_kit.outcome import NothingToDo, Precondition

from repo_tools.github import api
from repo_tools.github.api import Details
from repo_tools.github.commands.view import view


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_current_user() -> str:
        return "me"

    monkeypatch.setattr(api, "current_user", fake_current_user)

    def fake_exists(repo: str) -> bool:
        return repo == "me/thing"

    monkeypatch.setattr(api, "exists", fake_exists)
    found = api.Details("A Claude Code skill.", "public", ("claude-code", "claude-skills"))

    def fake_details(_repo: str) -> Details:
        return found

    monkeypatch.setattr(api, "details", fake_details)


def test_prints_the_repos_details_as_one_json_object(capsys: pytest.CaptureFixture[str]):
    _ = view("me/thing")
    assert msgspec.json.decode(capsys.readouterr().out, type=dict[str, object]) == {
        "repo": "me/thing",
        "visibility": "public",
        "description": "A Claude Code skill.",
        "topics": ["claude-code", "claude-skills"],
    }


def test_ends_with_a_summary_and_changes_nothing():
    result = view("thing")
    assert isinstance(result, NothingToDo)
    assert result.summary == "me/thing is public, with 2 topics."


def test_fails_for_a_repo_gh_cannot_see():
    with pytest.raises(Precondition, match="can't see a repo me/missing"):
        _ = view("me/missing")
