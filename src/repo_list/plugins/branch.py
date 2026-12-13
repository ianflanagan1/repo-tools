"""Where HEAD is: the branch checked out, or the commit a detached HEAD is at, as @3f2a1c9.
Shown, not fixed, and never needing attention by itself: a detached HEAD's own commits are the
detached plugin's to report.

The trunk is dimmed, as the expected case, so that any other branch stands out.
"""

from dataclasses import dataclass
from typing import final, override

from repo_list.git import git
from repo_list.plugin import Log, Note, Problem
from repo_list.scan import Directory, Plugin


@dataclass(frozen=True)
class Head:
    branch: str | None
    """The branch checked out, or None for a detached HEAD."""
    commit: str
    """HEAD's abbreviated commit, or "" before the first commit."""
    trunk: str | None
    """The trunk, or None when it isn't known."""


def assess(head: Head) -> list[Problem]:
    """How HEAD is shown."""
    if head.branch is None:
        return [Note(f"@{head.commit}", quiet=False)]
    return [Note(head.branch, quiet=head.branch == head.trunk)]


@final
class Branch(Plugin):
    name = "branch"

    @override
    def check(self, directory: Directory) -> list[Problem]:
        repo = directory.path
        branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False) or None
        commit = git(repo, "rev-parse", "--quiet", "--short", "--verify", "HEAD", check=False)
        trunk = directory.place.trunk if directory.place else None
        return assess(Head(branch, commit, trunk))

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        return True
