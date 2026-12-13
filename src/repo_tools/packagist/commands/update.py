"""packagist update <dir>"""

import argparse
import time
from pathlib import Path
from typing import final

from cli_kit import cli, outcome
from cli_kit.outcome import Done, Failure, NothingToDo, Precondition

from repo_tools import clone
from repo_tools.packagist import api as packagist
from repo_tools.packagist.commands.publish import package_name

WAIT_SECONDS = 120
POLL_SECONDS = 5


_DESCRIPTION = """\
Asks Packagist to update a package it already has from its GitHub repo, then waits until it
offers every version tag and the latest commit of every branch on origin. Nothing is asked when
it already does, so it is safe to re-run.

The webhook `packagist publish` adds keeps Packagist up to date on each push; this is for when
it hasn't, such as a package published before its webhook was added.
"""


@final
class _Arguments(argparse.Namespace):
    """update's one argument, the directory, which argparse always gives as it's required."""

    directory: Path

    def __init__(self, *, directory: Path, **parsed: object) -> None:
        super().__init__(**parsed)
        self.directory = directory


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "update",
        "update the package from GitHub, and wait for it",
        _DESCRIPTION,
        _Arguments,
        lambda args: update(args.directory),
    )
    _ = parser.add_argument("directory", metavar="dir", type=Path)


def update(directory: Path) -> Done | NothingToDo:
    if not directory.is_dir():
        raise Precondition(f"No such directory: {directory}.")
    directory = directory.resolve()
    package = package_name(directory)
    if clone.origin_url(directory) is None:
        raise Precondition("No origin remote.", "Run `github publish` first.")

    lacking = packagist.lacks(package, directory)
    if lacking is None:
        raise Precondition(f"{package} isn't on Packagist.", "Run `packagist publish` first.")
    url = packagist.package_url(package)
    if not lacking:
        return NothingToDo(f"Already up to date: {url}")

    packagist.update(package)
    outcome.changed(f"Asked Packagist to update {package}")
    deadline = time.monotonic() + WAIT_SECONDS
    while lacking := packagist.lacks(package, directory):
        if time.monotonic() >= deadline:
            raise Failure(
                f"Packagist still lacks {', '.join(lacking)}.",
                "It may still be queued, or Packagist may have rejected it, such as for an invalid",
                "composer.json at that version. The package's page says which:",
                url,
            )
        time.sleep(POLL_SECONDS)
    return Done("Updated.", url)
