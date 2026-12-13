"""🔴 A package of your scope's that npm lacks, or lacks version tags of, published there and
waited for with the npmjs command.

The check reads the network. It's skipped for a repository whose fetch failed, as what's on
origin to compare npm with isn't known.
"""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import final, override

from cli_kit.outcome import Failure

from repo_list.git import git
from repo_list.plugin import Log, Problem, Stage
from repo_list.scan import Directory, Plugin
from repo_tools import dependencies
from repo_tools.dependencies import NpmPackage
from repo_tools.npmjs import api as npm

NPMJS = str(Path(sys.prefix) / "bin" / "npmjs")


@dataclass(frozen=True)
class NotOnNpm:
    def describe(self) -> str:
        return "🔴 not on npm"


@dataclass(frozen=True)
class NpmBehind:
    """Version tags on origin that npm doesn't have yet."""

    lacking: tuple[str, ...]

    def describe(self) -> str:
        return f"🔴 npm lacks {', '.join(self.lacking)}"


@dataclass(frozen=True)
class NpmFailed:
    """npm, or the ls-remote of origin to compare it with, couldn't be read."""

    def describe(self) -> str:
        return "🔴 npm check failed"


@final
class Npm(Plugin):
    name = "npm"
    stage = Stage.AFTER_PUSH

    def __init__(self, scope: str) -> None:
        self.scope = scope

    @override
    def check(self, directory: Directory) -> list[Problem]:
        """What npm lacks of the repository, if it is a public package of the scope's with an
        origin."""
        repo = directory.path
        if directory.fetch_failed:
            return []
        package = package_name(repo, self.scope)
        if package is None or "origin" not in git(repo, "remote").split():
            return []
        try:
            lacking = npm.lacks(package, repo)
        except Failure:
            return [NpmFailed()]
        if lacking is None:
            return [NotOnNpm()]
        return [NpmBehind(tuple(lacking))] if lacking else []

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        match problems:
            case [NpmFailed()]:
                return True
            case [NotOnNpm()]:
                return publish(directory, log) and wait(directory, (), log)
            case [NpmBehind(lacking)]:
                return wait(directory, lacking, log)
            case _:
                return True


def package_name(repo: Path, scope: str) -> str | None:
    """The name of the repository's npm package, if it is one of scope's."""
    for package in dependencies.discover(repo, frozenset(), frozenset()):
        if isinstance(package, NpmPackage) and package.name.startswith(f"{scope}/"):
            return package.name
    return None


def publish(directory: Directory, log: Log) -> bool:
    """Runs `npmjs publish` with the terminal, as npm asks for one-time passwords. Says whether
    it worked."""
    log.begin("Running `npmjs publish`, which asks here for npm's one-time passwords")
    if subprocess.run([NPMJS, "publish", str(directory.path)], check=False).returncode != 0:
        log.failed("npm publish failed")
        return False
    log.done("Published on npm")
    return True


def wait(directory: Directory, lacking: tuple[str, ...], log: Log) -> bool:
    """Runs `npmjs wait` until npm has every version tag, and logs what it waited for. Says
    whether it worked."""
    log.begin("Running `npmjs wait`, which waits until npm has every version tag")
    result = subprocess.run(
        [NPMJS, "wait", str(directory.path)], capture_output=True, check=False, text=True
    )
    if result.returncode != 0:
        log.failed("npm wait failed", *(result.stderr + result.stdout).strip().splitlines())
        return False
    lines = result.stdout.splitlines()
    if lacking and any(line.startswith("✅") for line in lines):
        log.done(
            f"npm published {', '.join(lacking)}",
            *(line for line in lines if not line.startswith("✅")),
        )
    return True
