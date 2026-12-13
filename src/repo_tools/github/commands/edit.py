"""github edit <repo> [--description <text>] [--add-topic <topic>]..."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, NothingToDo, Precondition

from repo_tools.github import api

_DESCRIPTION = """\
Sets a GitHub repo's description and adds topics to it. repo is owner/name, or a name owned by
the account gh is logged in as. Only what differs is sent, and nothing is done when the repo
already matches.

It changes nothing else: not the visibility, the name or the settings, which `gh repo edit`
could also change.
"""


@final
class _Arguments(argparse.Namespace):
    """edit's arguments: the repo, which argparse always gives as it's required, and the topics,
    which it gives as a list, empty unless --add-topic is."""

    repo: str
    description: str | None = None
    topics: list[str]

    def __init__(self, *, repo: str, topics: list[str], **parsed: object) -> None:
        super().__init__(**parsed)
        self.repo = repo
        self.topics = topics


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "edit",
        "set a repo's description and add topics",
        _DESCRIPTION,
        _Arguments,
        lambda args: edit(args.repo, args.description, args.topics),
    )
    _ = parser.add_argument("repo", help="owner/name, or a name owned by you")
    _ = parser.add_argument("--description", help="the repo's new description")
    _ = parser.add_argument(
        "--add-topic",
        dest="topics",
        action="append",
        default=[],
        metavar="topic",
        help="a topic to add; repeat for more",
    )


def edit(name: str, description: str | None, topics: list[str]) -> Done | NothingToDo:
    if description is None and not topics:
        raise Precondition("Nothing to change: give --description or --add-topic.")
    if description is not None and len(description) > api.DESCRIPTION_MAX_LENGTH:
        raise Precondition(
            f"The description is {len(description)} characters;"
            + f" GitHub allows at most {api.DESCRIPTION_MAX_LENGTH}."
        )
    repo = api.full_name(name)
    if not api.exists(repo):
        raise Precondition(f"gh can't see a repo {repo}.")
    current = api.details(repo)
    new_description = None if description == current.description else description
    new_topics = tuple(topic for topic in dict.fromkeys(topics) if topic not in current.topics)
    if new_description is None and not new_topics:
        return NothingToDo(f"{repo} already has that description and those topics.")
    api.edit(repo, new_description, new_topics)
    return Done("Edited.", f"https://github.com/{repo}")
