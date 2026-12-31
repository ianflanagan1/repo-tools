"""Settings from the project's config.toml.

The file is gitignored, so each clone keeps its own settings out of the repository, as a PHP
project keeps its .env; config.example.toml shows them. Every setting is
required, so the file shows all that applies.
"""

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import final

from cli_kit.models import Provider
from cli_kit.outcome import Precondition

from repo_list.integration import Integration
from repo_tools.loose import as_strings, as_table, toml_table

NO_PROVIDER = "none"

# The project root: .venv's parent, as `uv sync` builds it there.
CONFIG = Path(sys.prefix).parent / "config.toml"
EXAMPLE = "config.example.toml"

_KEYS = {
    "packagist": ("vendor",),
    "npm": ("scope",),
    "bitbucket": ("workspace",),
    "description": ("provider",),
    "email": ("private", "check-bitbucket"),
}
"""Each table's settings."""


@dataclass(frozen=True)
class Config:
    root: str
    """Where repo-list and repo-fix look when given no directory."""
    packagist_vendor: str | None
    """The vendor whose packages should be on Packagist; None checks no packages."""
    bitbucket_workspace: str | None
    """The Bitbucket workspace a repo given by bare name is in; None means one must be named."""
    description_provider: Provider | None
    """Who writes a new GitHub or Bitbucket repo's description when its manifest has none; None
    for no one."""
    npm_scope: str | None
    """The npm scope, such as @me, whose packages should be on npm; None checks no packages."""
    private_emails: tuple[str, ...]
    """Emails, in lower case, no commit should show once pushed; none checks no commits."""
    check_bitbucket_emails: bool
    """Whether repositories whose settings put origin on Bitbucket are checked for private_emails.
    Bitbucket has no address that hides yours, as GitHub's noreply one does, so a commit pushed
    there must show a real one."""


@final
@dataclass(frozen=True)
class Invalid:
    """A setting that can't be used, and why."""

    message: str


class ConfigError(Precondition):
    """config.toml can't be read as settings. The message names the file and what's wrong."""


def load(path: Path | None = None) -> Config:
    """The settings in path, by default the project's config.toml."""
    path = path or CONFIG
    try:
        settings = toml_table(path.read_text())
    except FileNotFoundError:
        raise ConfigError(f"No {path}: copy {EXAMPLE} there and edit it") from None
    except ValueError as error:
        raise ConfigError(f"{path}: {error}") from None

    tables: dict[str, dict[str, object]] = {}
    for name in _KEYS:
        table = as_table(settings.pop(name, {}))
        if table is None:
            raise ConfigError(f"{path}: {name} must be a table")
        tables[name] = table
    unknown = [
        *settings.keys() - {"root"},
        *(f"{name}.{key}" for name, keys in _KEYS.items() for key in tables[name].keys() - {*keys}),
    ]
    if unknown:
        raise ConfigError(f"{path}: unknown setting {', '.join(sorted(unknown))}")
    missing = [
        *(["root"] if "root" not in settings else []),
        *(
            f"{name}.{key}"
            for name, keys in _KEYS.items()
            for key in keys
            if key not in tables[name]
        ),
    ]
    if missing:
        raise ConfigError(f"{path}: set {', '.join(missing)}, as {EXAMPLE} shows")

    root = settings["root"]
    if not isinstance(root, str) or not root:
        raise ConfigError(f"{path}: root must be a directory")
    vendor = tables["packagist"]["vendor"]
    if not isinstance(vendor, str):
        raise ConfigError(f"{path}: packagist.vendor must be a string")
    workspace = tables["bitbucket"]["workspace"]
    if not isinstance(workspace, str):
        raise ConfigError(f"{path}: bitbucket.workspace must be a string")
    provider = tables["description"]["provider"]
    if provider != NO_PROVIDER and provider not in set(Provider):
        choices = ", ".join([*Provider, NO_PROVIDER])
        raise ConfigError(f"{path}: description.provider must be one of {choices}")
    scope = tables["npm"]["scope"]
    if not isinstance(scope, str) or (scope and not scope.startswith("@")):
        raise ConfigError(f'{path}: npm.scope must start with @, such as @me, or be "" for none')
    private = as_strings(tables["email"]["private"])
    if private is None or not all("@" in e for e in private):
        raise ConfigError(f"{path}: email.private must be a list of email addresses")
    check_bitbucket = tables["email"]["check-bitbucket"]
    if not isinstance(check_bitbucket, bool):
        raise ConfigError(f"{path}: email.check-bitbucket must be true or false")
    return Config(
        root=root,
        packagist_vendor=vendor or None,
        bitbucket_workspace=workspace or None,
        description_provider=None if provider == NO_PROVIDER else Provider(provider),
        npm_scope=scope or None,
        private_emails=tuple(e.lower() for e in private),
        check_bitbucket_emails=check_bitbucket,
    )


class Version(IntEnum):
    """The versions of a repository's .config/ianf-repo-tools.toml repo-tools reads."""

    V2 = 2


SCHEMA = (
    "https://raw.githubusercontent.com/ianflanagan1/repo-tools/main/schema/ianf-repo-tools.v2.json"
)
"""The JSON Schema of the version of .config/ianf-repo-tools.toml repo-tools writes."""


def integration_in(table: Mapping[str, object], where: str) -> Integration | Invalid | None:
    """The integration table names, None when it names none, or what's wrong with it.

    where says where the setting is, for the message, such as
    ".config/ianf-repo-tools.toml: integration". There's no default: a guess would push or
    rewrite the wrong things.
    """
    integration = table.get("integration")
    if integration is None:
        return None
    if integration not in set(Integration):
        return Invalid(f"{where} must be one of {', '.join(Integration)}")
    return Integration(integration)


def skip_fix_in(table: Mapping[str, object], where: str) -> bool | Invalid:
    """Whether table asks repo-fix to leave the repository alone, or what's wrong with it, as
    when it doesn't say.

    where says where the setting is, for the message, such as
    ".config/ianf-repo-tools.toml: skip-fix".
    """
    skip_fix = table.get("skip-fix")
    if not isinstance(skip_fix, bool):
        return Invalid(f"{where} must be true or false")
    return skip_fix
