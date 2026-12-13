"""Behaviour of repo-fix's running of the plugins' fixes, with the plugins faked."""

from collections.abc import Callable
from pathlib import Path
from typing import final

from repo_list import fix, scan
from repo_list.plugin import Stage
from repo_list.sample_projects import FakePlugin
from repo_list.scan import Directory


def surveyed(*plugins: FakePlugin) -> Directory:
    directory = Directory(Path("repo"), is_repo=True)
    scan.check_all(directory, list(plugins))
    return directory


@final
class _Logged:
    """A log that keeps whether each line it's given was done, and the line."""

    def __init__(self) -> None:
        self.lines: list[tuple[bool, str]] = []

    def done(self, line: str, *_details: str) -> None:
        self.lines.append((True, line))

    def failed(self, line: str, *_details: str) -> None:
        self.lines.append((False, line))

    def begin(self, _line: str) -> None:
        pass


def run(directory: Directory, *plugins: FakePlugin) -> list[tuple[bool, str]]:
    """Runs the fixes, returning what they logged."""
    logged = _Logged()
    fix.fix(directory, list(Stage), list(plugins), logged)
    return logged.lines


def fixes(calls: list[str]) -> list[str]:
    return [call for call in calls if call.startswith("fix")]


def test_fixes_run_stage_by_stage_whatever_order_the_plugins_are_in(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    plugins = [
        plugin("tell", stage=Stage.AFTER_PUSH, finds=("t",)),
        plugin("push", stage=Stage.SYNC, finds=("p",)),
        plugin("commit", stage=Stage.COMMIT, finds=("c",)),
    ]
    _ = run(surveyed(*plugins), *plugins)
    assert fixes(calls) == ["fix commit: c", "fix push: p", "fix tell: t"]


def test_a_plugin_is_given_what_its_own_check_found(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    a = plugin("a", stage=Stage.COMMIT, finds=("one", "two"))
    b = plugin("b", stage=Stage.COMMIT, finds=("three",))
    _ = run(surveyed(a, b), a, b)
    assert fixes(calls) == ["fix a: one, two", "fix b: three"]


def test_a_plugin_that_found_nothing_is_not_fixed(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    a = plugin("a", stage=Stage.COMMIT)
    _ = run(surveyed(a), a)
    assert fixes(calls) == []


def test_a_plugin_without_a_stage_only_checks(plugin: Callable[..., FakePlugin], calls: list[str]):
    a = plugin("a", finds=("x",))
    _ = run(surveyed(a), a)
    assert fixes(calls) == []


def test_a_failed_fix_stops_the_directory_there(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    commit = plugin("commit", stage=Stage.COMMIT, finds=("c",))
    push = plugin("push", stage=Stage.SYNC, finds=("p",))
    commit.fails = True
    _ = run(surveyed(commit, push), commit, push)
    assert fixes(calls) == ["fix commit: c"]


def test_once_a_fix_has_run_each_later_plugin_checks_again_before_its_fix(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    commit = plugin("commit", stage=Stage.COMMIT, finds=("work",))
    push = plugin("push", stage=Stage.SYNC)
    directory = surveyed(commit, push)
    commit.then = lambda: setattr(push, "finds", ("new commits",))
    calls.clear()
    _ = run(directory, commit, push)
    assert calls == ["fix commit: work", "check push", "fix push: new commits"]


def test_until_a_fix_has_run_nothing_is_checked_again(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    commit = plugin("commit", stage=Stage.COMMIT)
    tell = plugin("tell", stage=Stage.AFTER_PUSH, finds=("t",))
    directory = surveyed(commit, tell)
    calls.clear()
    _ = run(directory, commit, tell)
    assert calls == ["fix tell: t"]


def test_a_directory_git_could_not_read_is_not_fixed(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    a = plugin("a", stage=Stage.COMMIT, finds=("x",))
    b = plugin("b", stage=Stage.SYNC)
    b.git_fails = True
    _ = run(surveyed(a, b), a, b)
    assert fixes(calls) == []


def test_git_failing_to_read_the_directory_after_a_fix_stops_the_directory_there(
    plugin: Callable[..., FakePlugin], calls: list[str]
):
    commit = plugin("commit", stage=Stage.COMMIT, finds=("c",))
    push = plugin("push", stage=Stage.SYNC, finds=("p",))
    tell = plugin("tell", stage=Stage.AFTER_PUSH, finds=("t",))
    directory = surveyed(commit, push, tell)
    push.git_fails = True
    _ = run(directory, commit, push, tell)
    assert fixes(calls) == ["fix commit: c"]
    assert [p.describe() for p in directory.problems] == ["💥 git failed"]
