"""📁 A directory with a devbox.json in no repository, which repo-fix makes one with
`git init`, unless it holds repositories."""

from dataclasses import dataclass
from typing import final, override

from repo_list.git import git
from repo_list.plugin import Log, Problem, Stage
from repo_list.scan import Directory, Plugin


@dataclass(frozen=True)
class NotARepo:
    """A directory with a devbox.json in no repository."""

    def describe(self) -> str:
        return "📁 not a git repository"


@final
class Init(Plugin):
    name = "init"
    stage = Stage.INIT
    checks_directories = True

    @override
    def check(self, directory: Directory) -> list[Problem]:
        return [] if directory.is_repo or directory.holds_repositories else [NotARepo()]

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        _ = git(directory.path, "init", "--quiet")
        directory.is_repo = True
        log.done("Initialised a git repository")
        return True
