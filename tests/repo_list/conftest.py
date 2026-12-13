"""Fixtures shared by the tests.

Every test starts with HOME pointed inside the test's temporary directory, so no real git config
is read, and an empty `~/projects`, `projects.root`, to be searched. Tests run from outside it.
Bare remotes go in `projects.remotes`, outside the searched directory. The project's config.toml is
`projects.config`, naming the Packagist vendor `me` and the npm scope `@me`, and no private email
until `projects.private_emails` names some. Git commits as test@example.com. Each repository
made sets its integration, direct, in a committed .config/ianf-repo-tools.toml;
`projects.integration` sets another, or none, for the repositories made after it. A repository
made with no remote also puts origin on GitHub there, as [remotes.origin] git-host, public, as its
visibility; `projects.git_host` sets another, or none, and `projects.visibility` another
visibility, or none. A pushed one names no git host, as its origin is a
path. Packagist and npm are faked: see `packagist` and `npm`. So is the terminal a choice is made
on: with no answers given to `terminal`, there's none, as when an agent runs the command.
Plugins can be faked too: see `plugin`. And no test's git sees the variables a git hook sets.
"""

from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from cli_kit import terminal as cli_terminal
from cli_kit.colour import Style

from repo_list import config
from repo_list.__main__ import main as repo_list_main
from repo_list.sample_projects import FakePlugin, Npm, Packagist, Projects, Report, Terminal, git
from repo_tools.npmjs import api as npm_api
from repo_tools.packagist import api as packagist_api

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
"""The variables a git hook runs with, which point git at the repository being committed and fix
the commit's author and date. Inside the hook they would reach the tests' own repositories."""


@pytest.fixture(autouse=True)
def projects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Projects:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    for name in GIT_HOOK_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    git("config", "--global", "user.name", "test")
    git("config", "--global", "user.email", "test@example.com")
    git("config", "--global", "commit.gpgsign", "false")
    git("config", "--global", "init.defaultBranch", "main")
    projects = Projects(tmp_path, home)
    monkeypatch.setattr(config, "CONFIG", projects.config)
    monkeypatch.chdir(tmp_path)
    return projects


@pytest.fixture(autouse=True)
def packagist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Packagist:
    packagist = Packagist(tmp_path / "packagist.json")
    monkeypatch.setattr(packagist_api, "lacks", packagist.lacks)
    return packagist


@pytest.fixture(autouse=True)
def npm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Npm:
    npm = Npm(tmp_path / "npm.json")
    monkeypatch.setattr(npm_api, "lacks", npm.lacks)
    return npm


@pytest.fixture(autouse=True)
def terminal(monkeypatch: pytest.MonkeyPatch) -> Terminal:
    terminal = Terminal()
    monkeypatch.setattr(cli_terminal, "choose", terminal.choose)
    monkeypatch.setattr(cli_terminal, "style", lambda: Style(enabled=terminal.colour))
    return terminal


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Callable[..., Report]:
    """Run repo-list with the given arguments and return its report."""

    def run(*args: str | Path) -> Report:
        status = repo_list_main([str(a) for a in args])
        listing, _, summary = capsys.readouterr().out.rstrip("\n").rpartition("\n\n")
        return Report(listing.splitlines(), summary, status)

    return run


@pytest.fixture
def calls() -> list[str]:
    """Each check and fix of the plugins plugin makes, in order."""
    return []


@pytest.fixture
def plugin(calls: list[str]) -> Callable[..., FakePlugin]:
    """Makes fake plugins that record their checks and fixes in calls."""

    return partial(FakePlugin, calls=calls)
