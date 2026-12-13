"""What a plugin finds and when it fixes it. A plugin (see scan.Plugin) is a check of each
directory repo-list finds, and, optionally, a fix for what it finds, which repo-fix runs at the
plugin's stage.

repo-list runs every plugin's check, in the order the plugins are given, and shows what each
finds in that order. repo-fix runs the fixes stage by stage, so that work is committed before it
is pushed, and pushed before other services are told about it.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class Stage(Enum):
    """When repo-fix runs a plugin's fix. The stages run in this order."""

    INIT = "init"
    """Make a directory with a devbox.json a repository."""
    COMMIT = "commit"
    """Commit the work in the working tree."""
    BEFORE_PUSH = "before-push"
    """Change commits that are on no remote yet, which needs no force push."""
    PUBLISH = "publish"
    """Give the repository a remote."""
    SYNC = "sync"
    """Bring each branch level with its upstream."""
    LOCK = "lock"
    """Upgrade what the lock files hold, and push that."""
    RELEASE = "release"
    """Tag what was pushed as a new version."""
    AFTER_PUSH = "after-push"
    """Bring other services level with what was pushed."""


class Problem(Protocol):
    def describe(self) -> str:
        """The problem as repo-list shows it, marked by its emoji."""
        ...


@dataclass(frozen=True)
class Note:
    """A finding worth showing beside the directory that needs no attention, such as the branch
    checked out. A check's finding is one by subclassing this. repo-list shows notes in a column
    of their own, before the problems."""

    text: str
    quiet: bool = False
    """Whether it's dimmed, as the expected case."""

    def describe(self) -> str:
        return self.text


class Slot(Enum):
    """Where a badge goes in its column, in this order."""

    INTEGRATION = "integration"
    """The integration."""
    GIT_HOST = "git-host"
    """The git host of the remote repository, such as GitHub, or that there's none."""
    VISIBILITY = "visibility"
    """Who can see the remote repository."""
    DEPENDENCY = "dependency"
    """Each kind of dependency the repository is, such as Composer; left out of the listing when
    no directory in it is one."""


@dataclass(frozen=True)
class Badge:
    """An icon saying what kind of repository a directory is, shown in a column of its own
    between the mark and the path, and explained in the README. Each icon is two columns wide,
    and from Unicode 11 or earlier, the widths VS Code's terminal knows. Badges in the same slot
    are shown side by side."""

    slot: Slot
    icon: str

    def describe(self) -> str:
        return self.icon


class Log(Protocol):
    def done(self, line: str, /, *details: str) -> None:
        """Shows one thing a fix did, with any details quoted under it."""
        ...

    def failed(self, line: str, /, *details: str) -> None:
        """Shows one thing a fix failed to do, with any details quoted under it."""
        ...

    def begin(self, line: str, /) -> None:
        """Shows that a step that can take a while, such as committing with Claude, is starting,
        so the wait isn't silent."""
        ...


def count(n: int, noun: str) -> str:
    """'1 file', '2 files'."""
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"
