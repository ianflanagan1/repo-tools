"""github visibility <repo> public|private"""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools.github import api

_DESCRIPTION = """\
Makes a GitHub repo public or private. repo is owner/name, or a name owned by the account gh is
logged in as. Skipped when the repo already has that visibility.

Making a repo private drops its stars and watchers, and leaves any public forks public. It's a
command of its own, rather than part of `github edit`, so that edit can stay allowed where this
can't.
"""


@final
class _Arguments(argparse.Namespace):
    """visibility's arguments, the repo and the visibility, which argparse always gives as they're
    required."""

    repo: str
    visibility: str

    def __init__(self, *, repo: str, visibility: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.repo = repo
        self.visibility = visibility


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "visibility",
        "make a repo public or private",
        _DESCRIPTION,
        _Arguments,
        lambda args: set_visibility(args.repo, args.visibility),
    )
    _ = parser.add_argument("repo", help="owner/name, or a name owned by you")
    _ = parser.add_argument("visibility", choices=["public", "private"])


def set_visibility(name: str, visibility: str) -> Done | NothingToDo:
    repo = api.full_name(name)
    if not api.exists(repo):
        raise Precondition(f"gh can't see a repo {repo}.")
    if api.visibility(repo) == visibility:
        return NothingToDo(f"{repo} is already {visibility}.")
    api.set_visibility(repo, visibility)
    return Done(f"Made {visibility}.", f"https://github.com/{repo}")
