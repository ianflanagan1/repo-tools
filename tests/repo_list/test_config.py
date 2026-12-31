"""Behaviour of the settings read from the project's config.toml."""

import sys
from pathlib import Path

import pytest
from cli_kit.models import Provider

from repo_list import config
from repo_list.config import Config


@pytest.fixture
def file(tmp_path: Path) -> Path:
    return tmp_path / "settings.toml"


SETTINGS = {
    "root": '"~/projects"',
    "packagist.vendor": '""',
    "npm.scope": '""',
    "bitbucket.workspace": '""',
    "description.provider": '"none"',
    "email.private": "[]",
    "email.check-bitbucket": "true",
}
"""Every setting, as TOML, each saying none where it can."""


def write(file: Path, changes: dict[str, str]) -> None:
    """Writes a file with every setting, changed as changes says."""
    _ = file.write_text("".join(f"{k} = {v}\n" for k, v in (SETTINGS | changes).items()))


def error(file: Path) -> str:
    with pytest.raises(config.ConfigError) as raised:
        _ = config.load(file)
    return str(raised.value)


def test_without_a_config_file_it_says_to_copy_the_example(file: Path):
    assert error(file) == f"No {file}: copy config.example.toml there and edit it"


def test_each_setting_may_say_there_is_none(file: Path):
    write(file, {})
    assert config.load(file) == Config(
        root="~/projects",
        packagist_vendor=None,
        bitbucket_workspace=None,
        description_provider=None,
        npm_scope=None,
        private_emails=(),
        check_bitbucket_emails=True,
    )


@pytest.mark.parametrize("setting", list(SETTINGS))
def test_a_setting_left_out_is_an_error_naming_it(file: Path, setting: str):
    kept = {k: v for k, v in SETTINGS.items() if k != setting}
    _ = file.write_text("".join(f"{k} = {v}\n" for k, v in kept.items()))
    assert error(file) == f"{file}: set {setting}, as config.example.toml shows"


def test_each_setting_is_read_from_the_file(file: Path):
    write(
        file,
        {
            "root": '"~/code"',
            "packagist.vendor": '"me"',
            "npm.scope": '"@me"',
            "bitbucket.workspace": '"team"',
            "description.provider": '"gemini"',
            "email.private": '["Me@Example.com", "old@example.com"]',
            "email.check-bitbucket": "false",
        },
    )
    assert config.load(file) == Config(
        root="~/code",
        packagist_vendor="me",
        bitbucket_workspace="team",
        description_provider=Provider.GEMINI,
        npm_scope="@me",
        private_emails=("me@example.com", "old@example.com"),
        check_bitbucket_emails=False,
    )


def test_a_file_that_is_not_toml_is_an_error_naming_the_file(file: Path):
    _ = file.write_text("root = \n")
    assert error(file).startswith(f"{file}: ")


@pytest.mark.parametrize(
    "setting",
    [
        "rot",
        "integration",
        "packagist.user",
        "npm.user",
        "bitbucket.workspce",
        "description.model",
        "email.public",
    ],
)
def test_an_unknown_setting_is_an_error_naming_it(file: Path, setting: str):
    write(file, {setting: '"me"'})
    assert error(file) == f"{file}: unknown setting {setting}"


@pytest.mark.parametrize(
    ("setting", "value", "problem"),
    [
        ("root", '""', "root must be a directory"),
        ("packagist.vendor", "1", "packagist.vendor must be a string"),
        ("bitbucket.workspace", "1", "bitbucket.workspace must be a string"),
        ("npm.scope", '"me"', 'npm.scope must start with @, such as @me, or be "" for none'),
        (
            "description.provider",
            '"eliza"',
            "description.provider must be one of claude, openai, gemini, mistral, none",
        ),
        ("email.private", '"me@example.com"', "email.private must be a list of email addresses"),
        ("email.check-bitbucket", '"no"', "email.check-bitbucket must be true or false"),
    ],
)
def test_a_setting_with_a_wrong_value_is_an_error_naming_it(
    file: Path, setting: str, value: str, problem: str
):
    write(file, {setting: value})
    assert error(file) == f"{file}: {problem}"


def test_the_example_config_is_valid_and_names_placeholders():
    example = Path(sys.prefix).parent / "config.example.toml"
    assert config.load(example) == Config(
        root="~/projects",
        packagist_vendor="your-vendor",
        bitbucket_workspace="your-workspace",
        npm_scope="@your-scope",
        description_provider=Provider.CLAUDE,
        private_emails=("you@example.com",),
        check_bitbucket_emails=True,
    )
