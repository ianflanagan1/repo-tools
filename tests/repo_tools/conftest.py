"""Fixtures shared by the bitbucket command tests. And no test's git sees the variables a git
hook sets."""

from dataclasses import replace

import pytest
from cli_kit import outcome

from repo_list import config
from repo_list.sample_projects import CONFIG
from repo_tools.bitbucket import api
from repo_tools.bitbucket.memory_workspace import FakeBitbucket

GIT_HOOK_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_EDITOR",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_COMMITTER_DATE",
)


@pytest.fixture(autouse=True)
def no_git_hook_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    """A git hook runs with variables that point git at the repository being committed, and fix
    the commit's author and date. Inside the hook they would reach the tests' own repositories."""
    for name in GIT_HOOK_VARIABLES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def bitbucket(monkeypatch: pytest.MonkeyPatch) -> FakeBitbucket:
    """A fake Bitbucket in the configured workspace team, which no command can sign in past."""
    fake = FakeBitbucket()
    monkeypatch.setattr(api, "connect", lambda: fake)
    monkeypatch.setattr(config, "load", lambda: replace(CONFIG, bitbucket_workspace="team"))
    outcome.reset()
    return fake
