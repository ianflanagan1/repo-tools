"""📦 Stashes. Left for you."""

from dataclasses import dataclass
from typing import final, override

from repo_list.git import git
from repo_list.plugin import Log, Problem, count
from repo_list.scan import Directory, Plugin


@dataclass(frozen=True)
class Stashed:
    stashes: int

    def describe(self) -> str:
        return f"📦 {count(self.stashes, 'stash')}"


@final
class Stashes(Plugin):
    name = "stashes"

    @override
    def check(self, directory: Directory) -> list[Problem]:
        stashes = len(git(directory.path, "stash", "list").splitlines())
        return [Stashed(stashes)] if stashes else []

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        return True
