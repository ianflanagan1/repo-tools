"""The schema of a repository's .config/ianf-repo-tools.toml, for editors to check it against."""

import re
from pathlib import Path

import jsonschema
import msgspec

from repo_list.git_hosts import LOCAL_ONLY, GitHost, Visibility
from repo_list.integration import Integration
from repo_tools.loose import dig, table

ROOT = Path(__file__).parent.parent.parent
SCHEMA = ROOT / "schema" / "ianf-repo-tools.v1.json"


def schema() -> dict[str, object]:
    return msgspec.json.decode(SCHEMA.read_text(), type=dict[str, object])


def test_the_schema_offers_every_integration():
    assert dig(schema(), "properties", "integration", "enum") == list(Integration)


def test_the_schema_offers_every_git_host_or_none_for_origin_and_no_other_remote_yet():
    remotes = dig(schema(), "properties", "remotes", "properties")
    assert list(table(remotes)) == ["origin"]
    assert dig(remotes, "origin", "properties", "git-host", "enum") == [*GitHost, LOCAL_ONLY]


def test_the_schema_offers_every_visibility_for_origin():
    origin = dig(schema(), "properties", "remotes", "properties", "origin")
    assert dig(origin, "properties", "visibility", "enum") == list(Visibility)


def test_the_readme_s_example_names_the_schema_and_meets_it():
    readme = (ROOT / "README.md").read_text()
    example = re.search(r"```toml\n(#:schema .*?)```", readme, re.DOTALL)
    assert example
    found = schema()
    assert example[1].splitlines()[0] == f"#:schema {found['$id']}"
    jsonschema.validate(msgspec.toml.decode(example[1], type=dict[str, object]), found)
