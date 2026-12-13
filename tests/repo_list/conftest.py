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
Plugins can be faked too: see `plugin`.
"""

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import override

import pytest
from cli_kit import terminal as cli_terminal
from cli_kit.colour import Style

from repo_list import config
from repo_list.__main__ import main as repo_list_main
from repo_list.plugin import Log, Problem, Stage
from repo_list.scan import Directory, Plugin
from repo_tools.npmjs import api as npm_api
from repo_tools.packagist import api as packagist_api


def git(*args: str | Path) -> None:
    _ = subprocess.run(["git", *map(str, args)], check=True, capture_output=True)


CONFIG = '[packagist]\nvendor = "me"\n\n[npm]\nscope = "@me"\n'


class Projects:
    git = staticmethod(git)

    def __init__(self, tmp_path: Path, home: Path) -> None:
        self.root = home / "projects"
        self.remotes = tmp_path / "remotes"
        self.config = tmp_path / "config.toml"
        _ = self.config.write_text(CONFIG)
        self.next_integration: str | None = "direct"
        self.next_git_host: str | None = "github"
        self.next_visibility: str | None = "public"
        self.root.mkdir()
        self.remotes.mkdir()

    def integration(self, integration: str | None) -> None:
        """Sets the integration of the repositories made after this, or with None leaves
        it unset."""
        self.next_integration = integration

    def git_host(self, git_host: str | None) -> None:
        """Sets the git host of origin of the repositories made after this with no remote, or with
        None leaves it unset."""
        self.next_git_host = git_host

    def visibility(self, visibility: str | None) -> None:
        """Sets who can see origin of the repositories made after this with no remote on a git
        host, or with None leaves it unset."""
        self.next_visibility = visibility

    def worktree(self, repo: Path, name: str, *args: str) -> Path:
        """A linked worktree of repo under the root, added with args, such as --detach or
        -b feature."""
        path = self.root / name
        git("-C", repo, "worktree", "add", "--quiet", *args, path)
        return path

    @staticmethod
    def claude_session(directory: Path, session: str, state: str) -> None:
        """Records a Claude Code session in directory as the worktree-hooks plugin does, with this
        test's own process, which is running, as its pid."""
        git_dir = Path(
            subprocess.run(
                ["git", "-C", str(directory), "rev-parse", "--absolute-git-dir"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        sessions = git_dir / "claude-sessions"
        sessions.mkdir(exist_ok=True)
        record = {"pid": os.getpid(), "state": state}
        _ = (sessions / f"{session}.json").write_text(json.dumps(record))

    def devbox_project(self, name: str) -> Path:
        """A directory under the root with a devbox.json and a file, in no repository."""
        project = self.root / name
        project.mkdir(parents=True)
        _ = (project / "devbox.json").write_text("{}\n")
        _ = (project / "todo").write_text("x\n")
        return project

    def local_repo(self, name: str) -> Path:
        """A repository under the root with one commit and no remote."""
        return self._repo(name, self.next_git_host)

    def _repo(self, name: str, git_host: str | None) -> Path:
        """A repository under the root with one commit, whose settings put origin on git_host."""
        repo = self.root / name
        git("init", "--quiet", repo)
        lines = [f'integration = "{self.next_integration}"'] if self.next_integration else []
        lines += [f'\n[remotes.origin]\ngit-host = "{git_host}"'] if git_host else []
        hosted = git_host not in (None, "none") and self.next_visibility
        lines += [f'visibility = "{self.next_visibility}"'] if hosted else []
        if lines:
            (repo / ".config").mkdir()
            settings = "version = 1\n" + "\n".join(lines) + "\n"
            _ = (repo / ".config" / "ianf-repo-tools.toml").write_text(settings)
        self.commit(repo, "init")
        return repo

    def pushed_repo(self, name: str) -> Path:
        """A repository under the root with one commit, pushed to its own bare origin."""
        repo = self._repo(name, None)
        origin = self.origin(repo)
        git("init", "--quiet", "--bare", origin)
        git("-C", repo, "remote", "add", "origin", origin)
        git("-C", repo, "push", "--quiet", "--set-upstream", "origin", "main")
        return repo

    def origin(self, repo: Path) -> Path:
        return self.remotes / (repo.relative_to(self.root).as_posix().replace("/", "_") + ".git")

    def push_from_elsewhere(self, repo: Path) -> None:
        """Push a new commit to the repo's origin from another clone."""
        elsewhere = self.remotes.parent / "elsewhere"
        git("clone", "--quiet", self.origin(repo), elsewhere)
        self.commit(elsewhere, "ahead")
        git("-C", elsewhere, "push", "--quiet")

    def package(self, name: str, vendor: str = "me") -> Path:
        """A pushed repository whose composer.json names it vendor/name, released as v1.0.0."""
        repo = self.pushed_repo(name)
        _ = (repo / "composer.json").write_text(json.dumps({"name": f"{vendor}/{name}"}))
        git("-C", repo, "add", "--all")
        git("-C", repo, "commit", "--quiet", "--message", "composer.json")
        git("-C", repo, "push", "--quiet")
        self.tag(repo, "v1.0.0")
        return repo

    def npm_package(self, name: str, manifest: dict) -> Path:
        """A pushed repository whose package.json is manifest, released as v1.0.0."""
        repo = self.pushed_repo(name)
        _ = (repo / "package.json").write_text(json.dumps(manifest))
        git("-C", repo, "add", "--all")
        git("-C", repo, "commit", "--quiet", "--message", "package.json")
        git("-C", repo, "push", "--quiet")
        self.tag(repo, "v1.0.0")
        return repo

    @staticmethod
    def tag(repo: Path, version: str) -> None:
        """Tags HEAD as version and pushes the tag."""
        git("-C", repo, "tag", version)
        git("-C", repo, "push", "--quiet", "origin", version)

    @staticmethod
    def untag(repo: Path, version: str) -> None:
        """Deletes the version tag, here and on origin, as if it were never released."""
        git("-C", repo, "tag", "--delete", version)
        git("-C", repo, "push", "--quiet", "--delete", "origin", version)

    def python_project(self, name: str, pyproject: str) -> Path:
        """A pushed repository whose pyproject.toml is pyproject."""
        repo = self.pushed_repo(name)
        _ = (repo / "pyproject.toml").write_text(pyproject)
        git("-C", repo, "add", "--all")
        git("-C", repo, "commit", "--quiet", "--message", "pyproject.toml")
        git("-C", repo, "push", "--quiet")
        return repo

    def flake(self, name: str, flake_nix: str) -> Path:
        """A pushed repository whose flake.nix is flake_nix, locked by the real Nix."""
        repo = self.pushed_repo(name)
        _ = (repo / "flake.nix").write_text(flake_nix)
        git("-C", repo, "add", "flake.nix")
        nix = ["nix", "--extra-experimental-features", "nix-command flakes"]
        _ = subprocess.run([*nix, "flake", "lock"], cwd=repo, check=True, capture_output=True)
        git("-C", repo, "add", "--all")
        git("-C", repo, "commit", "--quiet", "--message", "Flake")
        git("-C", repo, "push", "--quiet")
        return repo

    def kit_and_app(self) -> tuple[Path, Path]:
        """A flake kit with an output for others, and a flake app with only a dev shell, which
        pins kit from its origin."""
        kit = self.flake("kit", "{ outputs = { self }: { lib.root = self.outPath; }; }\n")
        app = self.flake(
            "app",
            f'{{ inputs.kit.url = "git+file://{self.origin(kit)}";\n'
            + "  outputs = { self, kit }: { devShells = {}; }; }\n",
        )
        return kit, app

    @staticmethod
    def short_head(repo: Path) -> str:
        """HEAD's abbreviated commit, as repo-list shows a detached HEAD."""
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def private_emails(self, *emails: str) -> None:
        """Names emails as private in the project's config.toml."""
        listed = ", ".join(f'"{email}"' for email in emails)
        _ = self.config.write_text(CONFIG + f"\n[email]\nprivate = [{listed}]\n")

    def check_bitbucket_emails(self, check: bool) -> None:
        """Sets whether repositories on Bitbucket are checked for a private email, in the
        [email] table private_emails wrote, which this must follow."""
        with open(self.config, "a") as config:
            _ = config.write(f"check-bitbucket = {str(check).lower()}\n")

    @staticmethod
    def commit_as(repo: Path, message: str, author: str, committer: str, date: str) -> None:
        """Add a line to the repo's file f and commit it with author and committer as their
        emails, and date as the author date."""
        with open(repo / "f", "a") as f:
            _ = f.write(message + "\n")
        git("-C", repo, "add", "--all")
        git(
            "-C",
            repo,
            "-c",
            f"user.email={committer}",
            "commit",
            "--quiet",
            f"--author=test <{author}>",
            f"--date={date}",
            "--message",
            message,
        )

    @staticmethod
    def commit(repo: Path, message: str) -> None:
        """Add a line to the repo's file f and commit it."""
        with open(repo / "f", "a") as f:
            _ = f.write(message + "\n")
        git("-C", repo, "add", "--all")
        git("-C", repo, "commit", "--quiet", "--message", message)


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
    git("config", "--global", "user.name", "test")
    git("config", "--global", "user.email", "test@example.com")
    git("config", "--global", "commit.gpgsign", "false")
    git("config", "--global", "init.defaultBranch", "main")
    projects = Projects(tmp_path, home)
    monkeypatch.setattr(config, "CONFIG", projects.config)
    monkeypatch.chdir(tmp_path)
    return projects


class Packagist:
    """A fake of what Packagist lacks of each package it has, kept in a file so that a fake
    packagist command can change it too. A package not in the file isn't on Packagist."""

    def __init__(self, file: Path) -> None:
        self.file = file
        _ = self.file.write_text("{}")

    def lacking(self) -> dict[str, list[str]]:
        return json.loads(self.file.read_text())

    def has(self, package: str, lacking: list[str] | None = None) -> None:
        _ = self.file.write_text(json.dumps(self.lacking() | {package: lacking or []}))

    def lacks(self, package: str, directory: Path) -> list[str] | None:
        return self.lacking().get(package)


@pytest.fixture(autouse=True)
def packagist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Packagist:
    packagist = Packagist(tmp_path / "packagist.json")
    monkeypatch.setattr(packagist_api, "lacks", packagist.lacks)
    return packagist


class Npm:
    """A fake of the version tags npm lacks of each package it has, kept in a file so that a fake
    npmjs command can change it too. A package not in the file isn't on npm."""

    def __init__(self, file: Path) -> None:
        self.file = file
        _ = self.file.write_text("{}")

    def lacking(self) -> dict[str, list[str]]:
        return json.loads(self.file.read_text())

    def has(self, package: str, lacking: list[str]) -> None:
        _ = self.file.write_text(json.dumps(self.lacking() | {package: lacking}))

    def lacks(self, package: str, directory: Path) -> list[str] | None:
        return self.lacking().get(package)


@pytest.fixture(autouse=True)
def npm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Npm:
    npm = Npm(tmp_path / "npm.json")
    monkeypatch.setattr(npm_api, "lacks", npm.lacks)
    return npm


class Terminal:
    """Where repo-list and repo-fix would ask which option to choose. Given answers, it picks the
    option starting with each in turn; given none, there's no terminal, so nothing is chosen."""

    def __init__(self) -> None:
        self.answers: list[str] = []
        self.prompts: list[str] = []
        self.options: list[str] = []
        self.colour = False
        """Whether the terminal is coloured, as when NO_COLOR isn't set."""

    def answer(self, *answers: str) -> None:
        self.answers.extend(answers)

    def choose(self, prompt: str, options: list[str]) -> int | None:
        self.prompts.append(prompt)
        self.options = options
        if not self.answers:
            return None
        answer = self.answers.pop(0)
        return next(i for i, option in enumerate(options) if option.startswith(answer))


@pytest.fixture(autouse=True)
def terminal(monkeypatch: pytest.MonkeyPatch) -> Terminal:
    terminal = Terminal()
    monkeypatch.setattr(cli_terminal, "choose", terminal.choose)
    monkeypatch.setattr(cli_terminal, "style", lambda: Style(terminal.colour))
    return terminal


@dataclass
class Report:
    listing: list[str]
    """The per-repository lines."""
    summary: str
    """The line after them."""
    status: int


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]):
    """Run repo-list with the given arguments and return its report."""

    def run(*args: str | Path) -> Report:
        status = repo_list_main([str(a) for a in args])
        listing, _, summary = capsys.readouterr().out.rstrip("\n").rpartition("\n\n")
        return Report(listing.splitlines(), summary, status)

    return run


@dataclass(frozen=True)
class Found:
    what: str

    def describe(self) -> str:
        return self.what


class FakePlugin(Plugin):
    """Finds whatever is in finds, and records each check and fix in calls.

    Its fix fails if fails is set, and otherwise runs then, which may change what other fakes
    find.
    """

    def __init__(
        self,
        name: str,
        calls: list[str],
        stage: Stage | None = None,
        finds: tuple[str, ...] = (),
        checks_directories: bool = False,
    ) -> None:
        self.name = name
        self.calls = calls
        self.stage = stage
        self.finds = finds
        self.checks_directories = checks_directories
        self.git_fails = False
        self.fails = False
        self.then = lambda: None

    @override
    def check(self, directory: Directory) -> list[Problem]:
        self.calls.append(f"check {self.name}")
        if self.git_fails:
            raise subprocess.CalledProcessError(128, ["git"])
        return [Found(what) for what in self.finds]

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        self.calls.append(f"fix {self.name}: {', '.join(p.describe() for p in problems)}")
        if self.fails:
            return False
        self.then()
        return True


@pytest.fixture
def calls() -> list[str]:
    """Each check and fix of the plugins plugin makes, in order."""
    return []


@pytest.fixture
def plugin(calls: list[str]) -> Callable[..., FakePlugin]:
    """Makes fake plugins that record their checks and fixes in calls."""

    def plugin(name: str, **settings) -> FakePlugin:
        return FakePlugin(name, calls, **settings)

    return plugin
