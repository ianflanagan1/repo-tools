"""github archive <repo>"""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools.github import api

_DESCRIPTION = """\
Archives a GitHub repo, making it read-only. repo is owner/name, or a name owned by the account
gh is logged in as. Skipped when the repo is already archived.

It uses gh's own login: archiving needs no scope that publishing doesn't, and you can undo it
in the repo's settings.
"""


@final
class _Arguments(argparse.Namespace):
    """archive's one argument, the repo, which argparse always gives as it's required."""

    repo: str

    def __init__(self, *, repo: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.repo = repo


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "archive",
        "archive a repo, making it read-only",
        _DESCRIPTION,
        _Arguments,
        lambda args: archive(args.repo),
    )
    _ = parser.add_argument("repo", help="owner/name, or a name owned by you")


def archive(name: str) -> Done | NothingToDo:
    repo = api.full_name(name)
    if not api.exists(repo):
        raise Precondition(f"gh can't see a repo {repo}.")
    if api.is_archived(repo):
        return NothingToDo(f"{repo} is already archived.")
    api.archive(repo)
    return Done("Archived.", f"https://github.com/{repo}")
