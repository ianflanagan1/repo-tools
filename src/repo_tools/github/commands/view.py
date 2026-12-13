"""github view <repo>"""

import argparse
import json
from typing import final

from cli_kit import cli
from cli_kit.outcome import NothingToDo, Precondition

from repo_tools.github import api

_DESCRIPTION = """\
Prints a GitHub repo's visibility, description and topics as one JSON object, then a status
line, so `grep '^{'` keeps only the data. repo is owner/name, or a name owned by the account gh
is logged in as. It changes nothing.
"""


@final
class _Arguments(argparse.Namespace):
    """view's one argument, the repo, which argparse always gives as it's required."""

    repo: str

    def __init__(self, *, repo: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.repo = repo


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "view",
        "show a repo's visibility, description and topics",
        _DESCRIPTION,
        _Arguments,
        lambda args: view(args.repo),
    )
    _ = parser.add_argument("repo", help="owner/name, or a name owned by you")


def view(name: str) -> NothingToDo:
    repo = api.full_name(name)
    if not api.exists(repo):
        raise Precondition(f"gh can't see a repo {repo}.")
    found = api.details(repo)
    print(
        json.dumps(
            {
                "repo": repo,
                "visibility": found.visibility,
                "description": found.description,
                "topics": list(found.topics),
            }
        )
    )
    topics = "1 topic" if len(found.topics) == 1 else f"{len(found.topics)} topics"
    return NothingToDo(f"{repo} is {found.visibility}, with {topics}.")
