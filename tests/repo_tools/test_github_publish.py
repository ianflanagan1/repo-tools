"""The checks github publish makes before it touches GitHub."""

import subprocess
from pathlib import Path

import pytest
from cli_kit.outcome import Precondition

from repo_tools.github.__main__ import main
from repo_tools.github.commands.publish import publish


def git(directory: Path, *args: str) -> None:
    _ = subprocess.run(["git", "-C", str(directory), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "--initial-branch", "main")
    git(
        tmp_path,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "--allow-empty",
        "--message",
        "a",
    )
    return tmp_path


def test_fails_for_a_missing_directory(tmp_path: Path):
    with pytest.raises(Precondition, match="No such directory"):
        _ = publish(tmp_path / "missing", "public", None, model=None)


def test_fails_for_a_directory_that_is_not_a_git_repository(tmp_path: Path):
    with pytest.raises(Precondition, match="is not a git repository"):
        _ = publish(tmp_path, "public", None, model=None)


def test_fails_when_the_work_tree_has_uncommitted_changes(repo: Path):
    _ = (repo / "new.txt").write_text("x")
    with pytest.raises(Precondition, match="Uncommitted changes"):
        _ = publish(repo, "public", None, model=None)


def test_fails_when_head_is_detached(repo: Path):
    git(repo, "checkout", "--detach")
    with pytest.raises(Precondition, match="HEAD is detached"):
        _ = publish(repo, "public", None, model=None)


def test_reports_a_failure_on_stderr_with_exit_status_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert main(["publish", str(tmp_path / "missing")]) == 1
    assert capsys.readouterr().err.startswith("⚠️ No such directory")
