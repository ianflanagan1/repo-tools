"""👻 Commits on a detached HEAD, reachable from no branch or remote. Left for you."""

from dataclasses import dataclass
from typing import final, override

from repo_list.git import git, run
from repo_list.plugin import Log, Problem, count
from repo_list.scan import Directory, Plugin


@dataclass(frozen=True)
class DetachedCommits:
    commits: int

    def describe(self) -> str:
        return f"👻 {count(self.commits, 'commit')} on detached HEAD"


@final
class Detached(Plugin):
    name = "detached"

    @override
    def check(self, directory: Directory) -> list[Problem]:
        if run(directory.path, "symbolic-ref", "--quiet", "HEAD").returncode == 0:
            return []
        commits = int(
            git(directory.path, "rev-list", "--count", "HEAD", "--not", "--branches", "--remotes")
        )
        return [DetachedCommits(commits)] if commits else []

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        return True
