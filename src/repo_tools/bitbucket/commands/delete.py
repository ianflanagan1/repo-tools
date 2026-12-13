"""bitbucket delete <repo>"""

import argparse
from typing import final

from cli_kit import cli, terminal
from cli_kit.credentials import Token
from cli_kit.outcome import Done, Precondition

from repo_tools.bitbucket import api
from repo_tools.bitbucket.git_host_api import Bitbucket

DELETE_TOKEN = Token(
    service="bitbucket-delete-token",
    name="Bitbucket delete token",
    username="atlassian-email",
    create="Create an API token with scopes at"
    + " https://id.atlassian.com/manage-profile/security/api-tokens, choosing Bitbucket and only"
    + " the delete:repository:bitbucket scope.",
    confirm_each_read=True,
)


_DESCRIPTION = """\
Deletes a Bitbucket repo, after you type its full name at the terminal to confirm. This can't be
undone. repo is workspace/name, or a name in the workspace set in config.toml. The local clone,
if any, is left alone.

The everyday API token never has the delete scope. Deleting uses a separate token that has
only that, stored in the system credential store as bitbucket-delete-token (see the README),
which is read only after you confirm. On macOS, store it so the keychain asks you each time
it's read.
"""


@final
class _Arguments(argparse.Namespace):
    """delete's one argument, the repo, which argparse always gives as it's required."""

    repo: str

    def __init__(self, *, repo: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.repo = repo


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "delete",
        "delete a repo, after typed confirmation",
        _DESCRIPTION,
        _Arguments,
        lambda args: delete(args.repo),
    )
    _ = parser.add_argument("repo", help="workspace/name, or a name in the configured workspace")


def delete(name: str) -> Done:
    git_host = Bitbucket()
    repo = git_host.full_name(name).lower()
    existing = git_host.client.repository(repo)
    if existing is None:
        raise Precondition(f"No Bitbucket repo {repo}, or the token can't see it.")

    visibility = "private" if existing.get("is_private") else "public"
    typed = terminal.ask(
        f"Delete {api.web_url(repo)} ({visibility})? This can't be undone.\n"
        + f"Type {repo} to confirm: "
    )
    if typed != repo:
        raise Precondition("Not confirmed, so nothing was deleted.")

    api.Bitbucket(DELETE_TOKEN.read()).delete(repo)
    return Done("Deleted.", repo)
