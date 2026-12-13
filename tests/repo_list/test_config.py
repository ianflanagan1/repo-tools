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


def test_without_a_config_file_every_setting_takes_its_default(file: Path):
    assert config.load(file) == Config(root="~/projects", packagist_vendor=None)


def test_the_root_and_packagist_vendor_are_read_from_the_file(file: Path):
    _ = file.write_text('root = "~/code"\n\n[packagist]\nvendor = "me"\n')
    assert config.load(file) == Config(root="~/code", packagist_vendor="me")


def test_a_setting_left_out_takes_its_default(file: Path):
    _ = file.write_text('[packagist]\nvendor = "me"\n')
    assert config.load(file) == Config(root="~/projects", packagist_vendor="me")


def test_the_integration_is_not_a_setting_as_each_repository_sets_its_own(file: Path):
    _ = file.write_text('integration = "direct"\n')
    with pytest.raises(config.ConfigError, match="unknown setting integration"):
        _ = config.load(file)


def test_the_npm_scope_is_read_from_the_file(file: Path):
    _ = file.write_text('[npm]\nscope = "@me"\n')
    assert config.load(file).npm_scope == "@me"


def test_without_an_npm_scope_none_is_set(file: Path):
    _ = file.write_text('root = "~/code"\n')
    assert config.load(file).npm_scope is None


def test_an_npm_scope_without_its_at_sign_is_an_error(file: Path):
    _ = file.write_text('[npm]\nscope = "me"\n')
    with pytest.raises(config.ConfigError, match=r"npm.scope must start with @"):
        _ = config.load(file)


def test_an_unknown_npm_setting_is_an_error_naming_it(file: Path):
    _ = file.write_text('[npm]\nuser = "me"\n')
    with pytest.raises(config.ConfigError, match=r"unknown setting npm.user"):
        _ = config.load(file)


def test_a_file_that_is_not_toml_is_an_error_naming_the_file(file: Path):
    _ = file.write_text("root = \n")
    with pytest.raises(config.ConfigError, match=f"^{file}: "):
        _ = config.load(file)


def test_a_setting_of_the_wrong_type_is_an_error_naming_it(file: Path):
    _ = file.write_text("[packagist]\nvendor = 1\n")
    with pytest.raises(config.ConfigError, match=r"packagist.vendor must be a string"):
        _ = config.load(file)


def test_an_unknown_setting_is_an_error_naming_it(file: Path):
    _ = file.write_text('rot = "~/code"\n')
    with pytest.raises(config.ConfigError, match="unknown setting rot"):
        _ = config.load(file)


def test_the_bitbucket_workspace_is_read_from_the_file(file: Path):
    _ = file.write_text('[bitbucket]\nworkspace = "team"\n')
    assert config.load(file).bitbucket_workspace == "team"


def test_without_a_bitbucket_workspace_none_is_set(file: Path):
    _ = file.write_text('root = "~/code"\n')
    assert config.load(file).bitbucket_workspace is None


def test_an_unknown_bitbucket_setting_is_an_error_naming_it(file: Path):
    _ = file.write_text('[bitbucket]\nworkspce = "team"\n')
    with pytest.raises(config.ConfigError, match=r"unknown setting bitbucket.workspce"):
        _ = config.load(file)


def test_without_a_description_provider_claude_writes_descriptions(file: Path):
    _ = file.write_text('root = "~/code"\n')
    assert config.load(file).description_provider is Provider.CLAUDE


def test_the_description_provider_is_read_from_the_file(file: Path):
    _ = file.write_text('[description]\nprovider = "gemini"\n')
    assert config.load(file).description_provider is Provider.GEMINI


def test_the_description_provider_none_means_no_one_writes_descriptions(file: Path):
    _ = file.write_text('[description]\nprovider = "none"\n')
    assert config.load(file).description_provider is None


def test_an_unknown_description_provider_is_an_error_naming_the_choices(file: Path):
    _ = file.write_text('[description]\nprovider = "eliza"\n')
    with pytest.raises(
        config.ConfigError,
        match=r"description.provider must be one of claude, openai, gemini, mistral, none",
    ):
        _ = config.load(file)


def test_an_unknown_description_setting_is_an_error_naming_it(file: Path):
    _ = file.write_text('[description]\nmodel = "claude"\n')
    with pytest.raises(config.ConfigError, match=r"unknown setting description.model"):
        _ = config.load(file)


def test_private_emails_are_read_from_the_file_in_lower_case(file: Path):
    _ = file.write_text('[email]\nprivate = ["Me@Example.com", "old@example.com"]\n')
    assert config.load(file).private_emails == ("me@example.com", "old@example.com")


def test_without_private_emails_none_are_set(file: Path):
    _ = file.write_text("")
    assert config.load(file).private_emails == ()


def test_private_emails_that_are_not_a_list_of_addresses_are_an_error(file: Path):
    _ = file.write_text('[email]\nprivate = "me@example.com"\n')
    with pytest.raises(config.ConfigError, match=r"email.private must be a list of email"):
        _ = config.load(file)


def test_repositories_on_bitbucket_are_checked_for_a_private_email_by_default(file: Path):
    _ = file.write_text('[email]\nprivate = ["me@example.com"]\n')
    assert config.load(file).check_bitbucket_emails is True


def test_checking_repositories_on_bitbucket_for_a_private_email_can_be_turned_off(file: Path):
    _ = file.write_text('[email]\nprivate = ["me@example.com"]\ncheck-bitbucket = false\n')
    assert config.load(file).check_bitbucket_emails is False


def test_check_bitbucket_that_is_not_true_or_false_is_an_error(file: Path):
    _ = file.write_text('[email]\ncheck-bitbucket = "no"\n')
    with pytest.raises(config.ConfigError, match=r"email.check-bitbucket must be true or false"):
        _ = config.load(file)


def test_an_unknown_email_setting_is_an_error_naming_it(file: Path):
    _ = file.write_text('[email]\npublic = ["me@example.com"]\n')
    with pytest.raises(config.ConfigError, match=r"unknown setting email.public"):
        _ = config.load(file)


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
