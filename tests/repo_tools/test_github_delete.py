"""github delete, with the terminal, GitHub and the credential store replaced by fakes."""

from typing import final

import pytest
from cli_kit import credentials, terminal
from cli_kit.credentials import Credential, Token
from cli_kit.outcome import Precondition

from repo_tools.github import api
from repo_tools.github.commands.delete import DELETE_TOKEN, delete


@final
class Fakes:
    def __init__(self) -> None:
        self.answer = "me/thing"
        self.prompts: list[str] = []
        self.tokens_read: list[Token] = []
        self.deleted: list[tuple[str, str]] = []


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Fakes:
    fakes = Fakes()

    def ask(prompt: str) -> str:
        fakes.prompts.append(prompt)
        return fakes.answer

    def read(token: Token) -> Credential:
        fakes.tokens_read.append(token)
        return Credential("me", "delete-token")

    def fake_current_user() -> str:
        return "me"

    monkeypatch.setattr(api, "current_user", fake_current_user)

    def fake_exists(repo: str) -> bool:
        return repo == "me/thing"

    monkeypatch.setattr(api, "exists", fake_exists)

    def fake_visibility(_repo: str) -> str:
        return "public"

    monkeypatch.setattr(api, "visibility", fake_visibility)

    def fake_delete(repo: str, token: str) -> None:
        fakes.deleted.append((repo, token))

    monkeypatch.setattr(api, "delete", fake_delete)
    monkeypatch.setattr(terminal, "ask", ask)
    monkeypatch.setattr(credentials.Token, "read", read)
    return fakes


def test_deletes_with_the_delete_token_once_the_full_name_is_typed(fakes: Fakes):
    assert delete("me/thing").summary == "Deleted."
    assert fakes.tokens_read == [DELETE_TOKEN]
    assert fakes.deleted == [("me/thing", "delete-token")]


def test_the_delete_token_is_stored_so_macos_asks_for_your_password_on_each_read():
    assert DELETE_TOKEN.confirm_each_read


def test_asks_for_the_full_name_of_a_repo_given_by_bare_name(fakes: Fakes):
    _ = delete("thing")
    assert "Type me/thing to confirm" in fakes.prompts[0]
    assert fakes.deleted == [("me/thing", "delete-token")]


def test_the_prompt_names_the_repo_url_and_visibility(fakes: Fakes):
    _ = delete("me/thing")
    assert "Delete https://github.com/me/thing (public)?" in fakes.prompts[0]


def test_deletes_nothing_and_reads_no_token_when_another_name_is_typed(fakes: Fakes):
    fakes.answer = "thing"
    with pytest.raises(Precondition, match="Not confirmed"):
        _ = delete("me/thing")
    assert fakes.tokens_read == []
    assert fakes.deleted == []


def test_deletes_nothing_without_a_terminal(fakes: Fakes, monkeypatch: pytest.MonkeyPatch):
    def no_terminal(_prompt: str) -> str:
        raise Precondition("No terminal to confirm at.")

    monkeypatch.setattr(terminal, "ask", no_terminal)
    with pytest.raises(Precondition, match="No terminal"):
        _ = delete("me/thing")
    assert fakes.tokens_read == []
    assert fakes.deleted == []


def test_asks_nothing_for_a_repo_gh_cannot_see(fakes: Fakes):
    with pytest.raises(Precondition, match="can't see a repo me/missing"):
        _ = delete("me/missing")
    assert fakes.prompts == []
