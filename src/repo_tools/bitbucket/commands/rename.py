"""bitbucket rename <dir> <new-name>"""

import argparse
import re
from pathlib import Path
from typing import final

from cli_kit import cli, outcome
from cli_kit.outcome import Done, NothingToDo, Precondition
from cli_kit.proc import output

from repo_tools import clone, manifest
from repo_tools.bitbucket import api
from repo_tools.packagist import api as packagist

NAME = re.compile(r"^[A-Za-z0-9._-]+$")


_DESCRIPTION = """\
Renames the Bitbucket repo that a clone's origin names, keeping its workspace, and everything
that names it. Each step is skipped when already done, so it is safe to re-run after a failure.

    1. Rename the Bitbucket repo, which gives it the new name's slug
    2. Point the origin remote at the new slug
    3. Point the package on Packagist at the new URL, when the clone is a Composer package that
       Packagist has from this repo. This needs the Packagist main token (see the README).

Bitbucket doesn't redirect the old slug, for git or its API, so other clones must be pointed
at the new one. The clone's directory keeps its name.
"""


@final
class _Arguments(argparse.Namespace):
    """rename's arguments, the directory and the new name, which argparse always gives as they're
    required."""

    directory: Path
    name: str

    def __init__(self, *, directory: Path, name: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.directory = directory
        self.name = name


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "rename",
        "rename the repo, its origin remote and its Packagist URL",
        _DESCRIPTION,
        _Arguments,
        lambda args: rename(args.directory, args.name),
    )
    _ = parser.add_argument("directory", metavar="dir", type=Path)
    _ = parser.add_argument("name", metavar="new-name", help="the new name, without the workspace")


def rename(directory: Path, new_name: str) -> Done | NothingToDo:
    if not directory.is_dir():
        raise Precondition(f"No such directory: {directory}.")
    if "/" in new_name:
        raise Precondition("Give the new name without the workspace; a rename keeps it.")
    if not NAME.match(new_name):
        raise Precondition("Give a name of letters, digits, dots, dashes and underscores.")
    origin = clone.origin_url(directory)
    if origin is None:
        raise Precondition("No origin remote.", "Run `bitbucket publish` first.")
    named = api.repo_from_url(origin).lower()
    target = f"{named.split('/')[0]}/{new_name.lower()}"

    client = api.connect()
    current = client.repository(named)
    if current is None and client.repository(target) is None:
        raise Precondition(f"No Bitbucket repo {named} or {target}, or the token can't see it.")

    # 1. Bitbucket
    if current is not None and str(current.get("full_name")).lower() != target:
        renamed = client.rename(named, new_name).lower()
        if renamed != target:
            raise Precondition(f"Bitbucket named it {renamed}, not {target}.")
        outcome.changed(f"Renamed {named} to {target}")

    # 2. Origin
    if named != target:
        url = api.renamed_url(origin, target)
        _ = output("git", "-C", str(directory), "remote", "set-url", "origin", url)
        outcome.changed(f"Pointed origin at {target}")

    # 3. Packagist
    url = api.web_url(target)
    if (
        (package := manifest.composer_name(directory))
        and (stored := packagist.repository(package))
        and "bitbucket.org" in stored
        and api.repo_from_url(stored).lower() != target
    ):
        packagist.edit_repository(package, url)
        outcome.changed(f"Pointed {package} on Packagist at {url}")

    if not outcome.changes():
        return NothingToDo(f"Already named {target}.")
    return Done("Renamed.", url)
