"""Behaviour of repo_list.py."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest
from cli_kit.outcome import Failure

from repo_list.__main__ import main as repo_list_main
from repo_list.sample_projects import Npm, Packagist, Projects, Report
from repo_tools.npmjs import api as npm_api
from repo_tools.packagist import api as packagist_api

pytestmark = pytest.mark.integration

# --- A repository's state


def test_a_repository_with_everything_committed_and_pushed_is_clean(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("a")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_uncommitted_files_are_reported_whether_changed_or_untracked(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / "f").write_text("change\n")
    _ = (a / "g").write_text("new\n")
    assert run().listing == ["🏠 ❔    a  main  ✘ 📝 2 uncommitted files"]


def test_counts_of_one_are_singular(projects: Projects, run: Callable[..., Report]):
    a = projects.pushed_repo("a")
    _ = (a / "g").write_text("new\n")
    assert run().listing == ["🏠 ❔    a  main  ✘ 📝 1 uncommitted file"]


def test_with_direct_integration_the_trunk_reports_commits_to_push_and_other_branches_work_to_land(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.commit(a, "one")
    projects.git("-C", a, "checkout", "--quiet", "-b", "feature")
    projects.commit(a, "two")
    projects.git("-C", a, "checkout", "--quiet", "main")
    assert run().listing == ["🏠 ❔    a  main  ✘ 📤 1 unpushed on main  🛬 1 unmerged on feature"]


def test_with_pr_integration_commits_on_the_trunk_belong_on_a_branch_and_other_branches_are_pushed(
    projects: Projects, run: Callable[..., Report]
):
    projects.integration("pr-merge")
    a = projects.pushed_repo("a")
    projects.commit(a, "one")
    projects.git("-C", a, "checkout", "--quiet", "-b", "feature")
    projects.commit(a, "two")
    projects.git("-C", a, "checkout", "--quiet", "main")
    assert run().listing == ["🔀 ❔    a  main  ✘ ⛔ 1 commit on main  📤 2 unpushed on feature"]


def test_a_repositorys_settings_file_sets_its_own_integration(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / ".config" / "ianf-repo-tools.toml").write_text(
        'version = 2\nintegration = "pr-rebase"\nskip-fix = false\n'
    )
    projects.git("-C", a, "add", "--all")
    projects.git("-C", a, "commit", "--quiet", "--message", "settings")
    assert run().listing == ["📏 ❔    a  main  ✘ ⛔ 1 commit on main"]


def test_a_repository_with_no_integration_set_anywhere_reports_that_alone(
    projects: Projects, run: Callable[..., Report]
):
    projects.integration(None)
    a = projects.pushed_repo("a")
    projects.commit(a, "local")
    assert run().listing == [
        "🔧 ❔    a  main  ✘ 🔧 Set `integration` in .config/ianf-repo-tools.toml"
    ]


def test_an_integration_the_settings_file_names_wrongly_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / ".config" / "ianf-repo-tools.toml").write_text(
        'version = 2\nintegration = "yolo"\nskip-fix = false\n'
    )
    assert run().listing == [
        "🔧 ❔    a  main  ✘ 🔧 .config/ianf-repo-tools.toml: integration must be one of direct, "
        + "pr-rebase, pr-merge"
    ]


def test_a_repository_whose_settings_file_sets_skip_fix_is_marked(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / ".config" / "ianf-repo-tools.toml").write_text(
        'version = 2\nintegration = "direct"\nskip-fix = true\n'
    )
    assert run("--all").listing == ["🏠 ❔    a  main  💤 repo-fix skips  ✘ 📝 1 uncommitted file"]


def test_a_skip_fix_that_is_not_true_or_false_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / ".config" / "ianf-repo-tools.toml").write_text(
        'version = 2\nintegration = "direct"\nskip-fix = "yes"\n'
    )
    assert run().listing == [
        "🏠 ❔    a  main  ✘ 🔧 .config/ianf-repo-tools.toml: skip-fix must be true or false"
    ]


def test_a_settings_file_that_does_not_say_whether_to_skip_it_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / ".config" / "ianf-repo-tools.toml").write_text('version = 2\nintegration = "direct"\n')
    assert run().listing == [
        "🏠 ❔    a  main  ✘ 🔧 .config/ianf-repo-tools.toml: skip-fix must be true or false"
    ]


def test_a_settings_file_without_a_version_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / ".config" / "ianf-repo-tools.toml").write_text('integration = "direct"\n')
    listing = run().listing
    assert listing[0].startswith(
        "🔧 ❔    a  main  ✘ 🔧 No version in .config/ianf-repo-tools.toml. Add version = 2"
    )


def test_a_branch_without_an_upstream_is_clean_when_its_commits_are_on_a_remote(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "branch", "copy")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_a_repository_without_a_remote_is_reported_once_rather_than_every_commit_as_unpushed(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.local_repo("a")
    projects.commit(a, "one")
    assert run().listing == ["🏠 🔌    a  main  ✘ 🔌 no remote"]


def test_commits_only_on_a_detached_head_are_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "checkout", "--quiet", "--detach")
    projects.commit(a, "lost")
    head = projects.short_head(a)
    assert run().listing == [f"🏠 ❔    a  @{head}  ✘ 👻 1 commit on detached HEAD"]


def test_the_branch_checked_out_is_shown_without_needing_attention(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "checkout", "--quiet", "-b", "spike")
    assert run("--all").listing == ["🏠 ❔    a  spike  ✔"]


def test_a_worktree_shows_its_own_branch(projects: Projects, run: Callable[..., Report]):
    a = projects.pushed_repo("a")
    _ = projects.worktree(a, "a-wt", "-b", "feature")
    assert run("--all").listing == ["🏠 ❔    a     main     ✔", "🏠 ❔    a-wt  feature  ✔"]


# --- Private emails

PRIVATE = "me@private.example"
DATE = "2001-02-03T04:05:06+00:00"


def test_unpushed_commits_whose_author_is_a_private_email_are_reported(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    a = projects.pushed_repo("a")
    projects.commit_as(a, "one", PRIVATE, "test@example.com", DATE)
    projects.commit_as(a, "two", PRIVATE, "test@example.com", DATE)
    assert run().listing == [
        "🏠 ❔    a  main  ✘ 📧 2 commits on main show a private email  📤 2 unpushed on main"
    ]


def test_an_unpushed_commit_whose_committer_is_a_private_email_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    a = projects.pushed_repo("a")
    projects.commit_as(a, "one", "test@example.com", PRIVATE, DATE)
    assert run().listing == [
        "🏠 ❔    a  main  ✘ 📧 1 commit on main shows a private email  📤 1 unpushed on main"
    ]


def test_a_private_email_matches_whatever_its_case(projects: Projects, run: Callable[..., Report]):
    projects.private_emails("Me@Private.Example")
    a = projects.pushed_repo("a")
    projects.commit_as(a, "one", PRIVATE.upper(), "test@example.com", DATE)
    assert run().listing == [
        "🏠 ❔    a  main  ✘ 📧 1 commit on main shows a private email  📤 1 unpushed on main"
    ]


def test_commits_already_on_a_remote_are_not_reported_as_showing_a_private_email(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    a = projects.pushed_repo("a")
    projects.commit_as(a, "one", PRIVATE, PRIVATE, DATE)
    projects.git("-C", a, "push", "--quiet")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_every_commit_of_a_repository_without_a_remote_is_checked_for_a_private_email(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    a = projects.local_repo("a")
    projects.commit_as(a, "one", PRIVATE, "test@example.com", DATE)
    assert run().listing == [
        "🏠 🔌    a  main  ✘ 🔌 no remote  📧 1 commit on main shows a private email"
    ]


def test_a_repository_kept_on_this_computer_only_is_not_checked_for_a_private_email(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    projects.git_host("none")
    a = projects.local_repo("a")
    projects.commit_as(a, "one", PRIVATE, PRIVATE, DATE)
    assert run("--all").listing == ["🏠 💻    a  main  ✔"]


def test_a_repository_on_bitbucket_is_checked_for_a_private_email_unless_told_not_to(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    projects.git_host("bitbucket")
    a = projects.local_repo("a")
    projects.commit_as(a, "one", PRIVATE, "test@example.com", DATE)
    assert "📧 1 commit on main shows a private email" in run().listing[0]


def test_a_repository_on_bitbucket_is_not_checked_for_a_private_email_when_told_not_to(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    projects.check_bitbucket_emails(check=False)
    projects.git_host("bitbucket")
    a = projects.local_repo("a")
    projects.git("-C", a, "config", "user.email", PRIVATE)
    projects.commit_as(a, "one", PRIVATE, PRIVATE, DATE)
    assert "📧" not in run().listing[0]


def test_a_repository_on_github_is_checked_for_a_private_email_when_bitbucket_is_not(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    projects.check_bitbucket_emails(check=False)
    projects.git_host("github")
    a = projects.local_repo("a")
    projects.commit_as(a, "one", PRIVATE, "test@example.com", DATE)
    assert "📧 1 commit on main shows a private email" in run().listing[0]


def test_a_repository_where_git_commits_as_a_private_email_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    projects.private_emails(PRIVATE)
    a = projects.pushed_repo("a")
    projects.git("-C", a, "config", "user.email", PRIVATE)
    assert run().listing == ["🏠 ❔    a  main  ✘ 📧 git commits here as a private email"]


def test_without_private_emails_set_no_email_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "config", "user.email", PRIVATE)
    projects.commit_as(a, "one", PRIVATE, PRIVATE, DATE)
    assert run().listing == ["🏠 ❔    a  main  ✘ 📤 1 unpushed on main"]


# --- Worktrees


def test_a_linked_worktree_does_not_report_the_trunk_its_main_worktree_reports(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.commit(a, "local")
    wt = projects.worktree(a, "a-wt", "--detach")
    assert run("--all").listing == [
        "🏠 ❔    a     main      ✘ 📤 1 unpushed on main",
        f"🏠 ❔    a-wt  @{projects.short_head(wt)}  ✔",
    ]


def test_a_branch_checked_out_in_a_linked_worktree_is_reported_there_alone(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    wt = projects.worktree(a, "a-wt", "-b", "feature")
    projects.commit(wt, "feature work")
    assert run("--all").listing == [
        "🏠 ❔    a     main     ✔",
        "🏠 ❔    a-wt  feature  ✘ 🛬 1 unmerged on feature",
    ]


def test_the_main_worktree_reports_branches_no_worktree_has_checked_out(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    wt = projects.worktree(a, "a-wt", "-b", "feature")
    projects.commit(wt, "feature work")
    projects.git("-C", wt, "checkout", "--quiet", "--detach")
    assert run().listing == ["🏠 ❔    a  main  ✘ 🛬 1 unmerged on feature"]


def test_a_worktree_behind_the_trunk_says_how_far(projects: Projects, run: Callable[..., Report]):
    a = projects.pushed_repo("a")
    wt = projects.worktree(a, "a-wt", "--detach")
    projects.commit(a, "more")
    projects.git("-C", a, "push", "--quiet")
    assert run().listing == [f"🏠 ❔    a-wt  @{projects.short_head(wt)}  ✘ 🔄 1 behind main"]


def test_a_worktree_whose_catching_up_would_conflict_says_so(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    wt = projects.worktree(a, "a-wt", "-b", "feature")
    projects.commit(wt, "feature work")
    projects.commit(a, "more")
    projects.git("-C", a, "push", "--quiet")
    assert run().listing == [
        "🏠 ❔    a-wt  feature  ✘ 🛬 1 unmerged on feature  ⚡ conflicts with main"
    ]


def test_with_pr_integration_a_branch_is_measured_against_the_trunk_on_the_remote(
    projects: Projects, run: Callable[..., Report]
):
    projects.integration("pr-rebase")
    a = projects.pushed_repo("a")
    _ = projects.worktree(a, "a-wt", "-b", "feature")
    projects.push_from_elsewhere(a)
    assert run("--fetch").listing == [
        "📏 ❔    a     main     ✘ 📥 1 behind on main",
        "📏 ❔    a-wt  feature  ✘ 🔄 1 behind origin/main",
    ]


def test_a_directory_a_claude_code_session_is_busy_in_is_marked(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.claude_session(a, "s1", "busy")
    assert run("--all").listing == ["🏠 ❔    a  main  🤖 Claude working  ✔"]


def test_an_idle_claude_code_session_is_not_marked(projects: Projects, run: Callable[..., Report]):
    a = projects.pushed_repo("a")
    projects.claude_session(a, "s1", "idle")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_a_detached_worktree_with_no_commits_of_its_own_is_clean(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "worktree", "add", "--quiet", "--detach", projects.root / "a-wt")
    assert run("--all").listing == [
        "🏠 ❔    a     main      ✔",
        f"🏠 ❔    a-wt  @{projects.short_head(a)}  ✔",
    ]


def test_stashes_are_reported(projects: Projects, run: Callable[..., Report]):
    a = projects.pushed_repo("a")
    _ = (a / "f").write_text("change\n")
    projects.git("-C", a, "stash", "--quiet")
    assert run().listing == ["🏠 ❔    a  main  ✘ 📦 1 stash"]


def test_a_branch_behind_its_upstream_by_the_last_fetch_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.push_from_elsewhere(a)
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"], "without a fetch, nothing is known"
    projects.git("-C", a, "fetch", "--quiet")
    assert run().listing == ["🏠 ❔    a  main  ✘ 📥 1 behind on main"]


def test_fetching_first_finds_a_branch_behind_its_upstream(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.push_from_elsewhere(a)
    assert run("--fetch").listing == ["🏠 ❔    a  main  ✘ 📥 1 behind on main"]


def test_a_failed_fetch_is_reported(projects: Projects, run: Callable[..., Report]):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "remote", "set-url", "origin", projects.remotes / "missing.git")
    assert run("--fetch").listing == ["🏠 ❔    a  main  ✘ 📡 fetch failed"]


def test_a_broken_repository_is_reported(projects: Projects, run: Callable[..., Report]):
    (projects.root / "a").mkdir()
    _ = (projects.root / "a" / ".git").write_text("not a repository\n")
    assert run().listing == ["a  ✘ 💥 git failed"]


def test_problems_line_up_after_the_longest_path(projects: Projects, run: Callable[..., Report]):
    _ = projects.local_repo("a")
    _ = projects.pushed_repo("bbb")
    _ = projects.local_repo("cc")
    assert run("--all").listing == [
        "🏠 🔌    a    main  ✘ 🔌 no remote",
        "🏠 ❔    bbb  main  ✔",
        "🏠 🔌    cc   main  ✘ 🔌 no remote",
    ]


def test_problems_line_up_after_the_branches_even_for_a_directory_without_one(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.local_repo("a")
    _ = projects.devbox_project("notes")
    assert run().listing == [
        "🏠 🔌    a      main  ✘ 🔌 no remote",
        "         notes        ✘ 📁 not a git repository",
    ]


# --- Finding repositories


def test_repositories_are_listed_by_path_from_the_root_in_name_order(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("b")
    _ = projects.pushed_repo("a")
    (projects.root / "group").mkdir()
    _ = projects.pushed_repo("group/c")
    assert run("--all").listing == [
        "🏠 ❔    a        main  ✔",
        "🏠 ❔    b        main  ✔",
        "🏠 ❔    group/c  main  ✔",
    ]


def test_a_directory_with_a_devbox_json_in_no_repository_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.devbox_project("notes")
    assert run().listing == ["notes  ✘ 📁 not a git repository"]


def test_a_directory_of_files_without_a_devbox_json_is_searched_rather_than_reported(
    projects: Projects, run: Callable[..., Report]
):
    (projects.root / "notes").mkdir()
    _ = (projects.root / "notes" / "todo").write_text("x\n")
    _ = projects.devbox_project("notes/draft")
    assert run().listing == ["notes/draft  ✘ 📁 not a git repository"]


def test_files_beside_repositories_are_ignored(projects: Projects, run: Callable[..., Report]):
    (projects.root / "go").mkdir()
    _ = (projects.root / "go" / "shared.go.work").write_text("go 1.24\n")
    _ = projects.pushed_repo("go/a")
    assert run("--all").listing == ["🏠 ❔    go/a  main  ✔"]


def test_a_directory_with_a_devbox_json_and_devbox_projects_below_it_is_one_project(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.devbox_project("notes")
    _ = projects.devbox_project("notes/tests/fixture")
    assert run().listing == ["notes  ✘ 📁 not a git repository"]


def test_a_directory_with_a_devbox_json_holding_a_repository_is_reported_beside_it(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.devbox_project("notes")
    _ = projects.pushed_repo("notes/a")
    assert run("--all").listing == [
        "         notes          ✘ 📂 project holding repositories",
        "🏠 ❔    notes/a  main  ✔",
    ]


def test_a_directory_holding_only_directories_is_searched_rather_than_reported(
    projects: Projects, run: Callable[..., Report]
):
    (projects.root / "group" / "sub").mkdir(parents=True)
    _ = (projects.root / "group" / ".DS_Store").write_text("x\n")
    _ = projects.pushed_repo("group/sub/a")
    assert run("--all").listing == ["🏠 ❔    group/sub/a  main  ✔"]


def test_empty_directories_are_skipped(projects: Projects, run: Callable[..., Report]):
    (projects.root / "empty" / "inner").mkdir(parents=True)
    _ = projects.pushed_repo("a")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_repositories_inside_a_repository_are_not_searched_for(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("init", "--quiet", a / "inner")
    with (a / ".git" / "info" / "exclude").open("a") as exclude:
        _ = exclude.write("inner\n")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_hidden_directories_and_symlinks_are_skipped(
    projects: Projects, run: Callable[..., Report]
):
    (projects.root / ".hidden").mkdir()
    _ = (projects.root / ".hidden" / "f").write_text("x\n")
    _ = projects.pushed_repo("a")
    (projects.root / "link").symlink_to(projects.root / "a")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_a_root_without_repositories_says_so(projects: Projects, run: Callable[..., Report]):
    assert run().summary == f"No repositories under {projects.root.resolve()}"


# --- Packagist


def test_with_the_packagist_flag_a_package_packagist_is_up_to_date_on_is_clean(
    projects: Projects, packagist: Packagist, run: Callable[..., Report]
):
    _ = projects.package("a")
    packagist.has("me/a")
    assert run("--all", "--packagist").listing == ["🏠 ❔    🐘 a  main  ✔"]


def test_with_the_packagist_flag_a_package_not_on_packagist_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.package("a")
    assert run("--packagist").listing == ["🏠 ❔    🐘 a  main  ✘ 🐘 not on Packagist"]


def test_with_the_packagist_flag_what_packagist_lacks_of_a_package_is_reported(
    projects: Projects, packagist: Packagist, run: Callable[..., Report]
):
    _ = projects.package("a")
    packagist.has("me/a", lacking=["main", "v0.2.0"])
    assert run("--packagist").listing == ["🏠 ❔    🐘 a  main  ✘ 🐘 Packagist lacks main, v0.2.0"]


def test_a_package_packagist_could_not_be_checked_for_is_reported(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    def unreachable(_package: str, _directory: Path) -> NoReturn:
        raise Failure("Couldn't reach Packagist.")

    _ = projects.package("a")
    monkeypatch.setattr(packagist_api, "lacks", unreachable)
    assert run("--packagist").listing == ["🏠 ❔    🐘 a  main  ✘ 🐘 Packagist check failed"]


def test_without_the_packagist_flag_packagist_is_not_checked(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.package("a")
    assert run("--all", "--fetch").listing == ["🏠 ❔    🐘 a  main  ✔"]


def test_a_package_of_another_vendor_is_not_checked(projects: Projects, run: Callable[..., Report]):
    _ = projects.package("a", vendor="someone")
    assert run("--all", "--packagist").listing == ["🏠 ❔    🐘 a  main  ✔"]


def test_a_composer_project_of_the_vendor_is_an_app_and_is_not_checked(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    _ = (a / "composer.json").write_text('{"name": "me/a", "type": "project"}')
    projects.git("-C", a, "add", "--all")
    projects.git("-C", a, "commit", "--quiet", "--message", "composer.json")
    projects.git("-C", a, "push", "--quiet")
    assert run("--all", "--packagist").listing == ["🏠 ❔    a  main  ✔"]


def test_a_package_whose_fetch_failed_is_not_checked(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.package("a")
    projects.git("-C", a, "remote", "set-url", "origin", projects.remotes / "missing.git")
    assert run("--fetch", "--packagist").listing == ["🏠 ❔    🐘 a  main  ✘ 📡 fetch failed"]


def test_the_packagist_flag_without_a_vendor_in_the_config_is_a_usage_error(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.config.write_text('root = "~/projects"\n')
    with pytest.raises(SystemExit) as exited:
        _ = run("--packagist")
    assert exited.value.code == 2


# --- npm


def test_with_the_npm_flag_a_package_npm_is_up_to_date_on_is_clean(
    projects: Projects, npm: Npm, run: Callable[..., Report]
):
    _ = projects.npm_package("a", {"name": "@me/a"})
    npm.has("@me/a", lacking=[])
    assert run("--all", "--npm").listing == ["🏠 ❔    🔴 a  main  ✔"]


def test_with_the_npm_flag_a_package_not_on_npm_is_reported(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.npm_package("a", {"name": "@me/a"})
    assert run("--npm").listing == ["🏠 ❔    🔴 a  main  ✘ 🔴 not on npm"]


def test_with_the_npm_flag_the_version_tags_npm_lacks_are_reported(
    projects: Projects, npm: Npm, run: Callable[..., Report]
):
    _ = projects.npm_package("a", {"name": "@me/a"})
    npm.has("@me/a", lacking=["v0.2.0", "v0.3.0"])
    assert run("--npm").listing == ["🏠 ❔    🔴 a  main  ✘ 🔴 npm lacks v0.2.0, v0.3.0"]


def test_a_package_npm_could_not_be_checked_for_is_reported(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    def unreachable(_package: str, _directory: Path) -> NoReturn:
        raise Failure("Couldn't reach npm.")

    _ = projects.npm_package("a", {"name": "@me/a"})
    monkeypatch.setattr(npm_api, "lacks", unreachable)
    assert run("--npm").listing == ["🏠 ❔    🔴 a  main  ✘ 🔴 npm check failed"]


def test_a_private_package_is_not_checked(projects: Projects, run: Callable[..., Report]):
    _ = projects.npm_package("a", {"name": "@me/a", "private": True})
    assert run("--all", "--npm").listing == ["🏠 ❔    a  main  ✔"]


def test_a_package_outside_the_scope_is_not_checked(projects: Projects, run: Callable[..., Report]):
    _ = projects.npm_package("a", {"name": "@someone/a"})
    _ = projects.npm_package("b", {"name": "b"})
    assert run("--all", "--npm").listing == ["🏠 ❔    🔴 a  main  ✔", "🏠 ❔    🔴 b  main  ✔"]


def test_without_the_npm_flag_npm_is_not_checked(projects: Projects, run: Callable[..., Report]):
    _ = projects.npm_package("a", {"name": "@me/a"})
    assert run("--all").listing == ["🏠 ❔    🔴 a  main  ✔"]


def test_the_npm_flag_without_a_scope_in_the_config_is_a_usage_error(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.config.write_text('root = "~/projects"\n')
    with pytest.raises(SystemExit) as exited:
        _ = run("--npm")
    assert exited.value.code == 2


# --- Releasing and upgrading your packages


def test_with_a_package_flag_commits_since_the_latest_version_are_reported(
    projects: Projects, packagist: Packagist, run: Callable[..., Report]
):
    a = projects.package("a")
    packagist.has("me/a")
    projects.commit(a, "one")
    projects.commit(a, "two")
    assert run("--packagist").listing == [
        "🏠 ❔    🐘 a  main  ✘ 📤 2 unpushed on main  🔖 2 commits since v1.0.0"
    ]


def test_with_a_package_flag_a_lock_file_behind_on_a_package_of_yours_is_reported(
    projects: Projects, packagist: Packagist, run: Callable[..., Report]
):
    kit = projects.package("kit")
    packagist.has("me/kit")
    projects.tag(kit, "v1.0.1")
    app = projects.pushed_repo("app")
    _ = (app / "composer.json").write_text(
        json.dumps({"name": "me/app", "type": "project", "require": {"me/kit": "^1"}})
    )
    _ = (app / "composer.lock").write_text(
        json.dumps({"packages": [{"name": "me/kit", "version": "v1.0.0"}]})
    )
    projects.git("-C", app, "add", "--all")
    projects.git("-C", app, "commit", "--quiet", "--message", "Require me/kit")
    projects.git("-C", app, "push", "--quiet")
    assert run("--packagist").listing == ["🏠 ❔    app  main  ✘ 🔗 composer.lock behind on me/kit"]


def test_with_a_package_flag_a_package_never_released_is_reported(
    projects: Projects, packagist: Packagist, run: Callable[..., Report]
):
    a = projects.package("a")
    projects.untag(a, "v1.0.0")
    packagist.has("me/a")
    assert run("--packagist").listing == ["🏠 ❔    🐘 a  main  ✘ 🔖 never released"]


def test_the_packages_flag_without_every_setting_it_needs_is_a_usage_error(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.config.write_text('[packagist]\nvendor = "me"\n')
    with pytest.raises(SystemExit) as exited:
        _ = run("--dependencies")
    assert exited.value.code == 2


# --- The root


def test_the_root_is_projects_in_the_home_directory_wherever_it_is_run_from(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    (projects.root / "group").mkdir()
    a = projects.pushed_repo("group/a")
    _ = projects.pushed_repo("b")
    monkeypatch.chdir(a)
    assert run("--all").listing == ["🏠 ❔    b        main  ✔", "🏠 ❔    group/a  main  ✔"]


def test_a_root_given_is_searched_instead(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    (projects.root / "group").mkdir()
    _ = projects.pushed_repo("group/a")
    _ = projects.pushed_repo("b")
    monkeypatch.chdir("/")
    assert run("--all", projects.root / "group").listing == ["🏠 ❔    a  main  ✔"]


def test_a_path_to_a_repository_lists_only_that_repository(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("a")
    b = projects.pushed_repo("b")
    (b / "src").mkdir()
    _ = (b / "src" / "code").write_text("x\n")
    projects.commit(b, "code")
    projects.git("-C", b, "push", "--quiet")
    assert run("--all", b).listing == ["🏠 ❔    b  main  ✔"]


def test_a_root_holding_a_file_beside_its_repositories_is_searched_rather_than_taken_as_one(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("a")
    _ = (projects.root / "stray").write_text("x\n")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_the_root_in_the_config_is_the_default_instead(
    projects: Projects, run: Callable[..., Report]
):
    (projects.root / "group").mkdir()
    _ = projects.pushed_repo("group/a")
    _ = projects.pushed_repo("b")
    text = projects.config.read_text().replace("~/projects", str(projects.root / "group"))
    _ = projects.config.write_text(text)
    assert run("--all").listing == ["🏠 ❔    a  main  ✔"]


def test_a_config_that_cannot_be_read_is_a_usage_error(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.config.write_text("root = \n")
    with pytest.raises(SystemExit) as exited:
        _ = run()
    assert exited.value.code == 2


def test_a_root_that_is_not_a_directory_is_a_usage_error(run: Callable[..., Report]):
    with pytest.raises(SystemExit) as exited:
        _ = run("missing")
    assert exited.value.code == 2


# --- Colour


def test_on_a_terminal_the_parent_path_name_and_problems_are_coloured_apart(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("FORCE_COLOR", "1")
    (projects.root / "group").mkdir()
    _ = projects.local_repo("group/a")
    assert run().listing == [
        "🏠 🔌    \x1b[38;5;246mgroup/\x1b[0m\x1b[1ma\x1b[0m  "
        + "\x1b[38;5;246mmain\x1b[0m  \x1b[31m✘\x1b[0m \x1b[33m🔌 no remote\x1b[0m"
    ]


def test_on_a_terminal_the_trunk_is_grey_and_any_other_stands_out(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("FORCE_COLOR", "1")
    a = projects.pushed_repo("a")
    projects.git("-C", a, "worktree", "add", "--quiet", "-b", "feature", projects.root / "b")
    assert run("--all").listing == [
        "🏠 ❔    \x1b[1ma\x1b[0m  \x1b[38;5;246mmain\x1b[0m     \x1b[32m✔\x1b[0m",
        "🏠 ❔    \x1b[1mb\x1b[0m  feature  \x1b[32m✔\x1b[0m",
    ]


def test_no_color_turns_colour_off_even_when_forced(
    projects: Projects, run: Callable[..., Report], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("NO_COLOR", "1")
    _ = projects.local_repo("a")
    assert run().listing == ["🏠 🔌    a  main  ✘ 🔌 no remote"]


# --- Clean repositories


def test_clean_repositories_are_left_out_of_the_listing(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("a")
    _ = projects.local_repo("b")
    assert run().listing == ["🏠 🔌    b  main  ✘ 🔌 no remote"]


def test_the_all_flag_lists_clean_repositories_too(projects: Projects, run: Callable[..., Report]):
    _ = projects.pushed_repo("a")
    _ = projects.local_repo("b")
    assert run("--all").listing == ["🏠 ❔    a  main  ✔", "🏠 🔌    b  main  ✘ 🔌 no remote"]
    assert run("--all").listing == ["🏠 ❔    a  main  ✔", "🏠 🔌    b  main  ✘ 🔌 no remote"]


def test_columns_line_up_with_only_the_repositories_listed(
    projects: Projects, run: Callable[..., Report]
):
    a = projects.pushed_repo("a")
    projects.git("-C", a, "checkout", "--quiet", "-b", "a-long-branch")
    _ = projects.pushed_repo("a-long-name")
    _ = projects.local_repo("b")
    assert run().listing == ["🏠 🔌    b  main  ✘ 🔌 no remote"]


def test_when_all_are_clean_only_the_summary_is_shown(
    projects: Projects, capsys: pytest.CaptureFixture[str]
):
    _ = projects.pushed_repo("a")
    _ = projects.pushed_repo("b")
    assert repo_list_main([]) == 0
    assert capsys.readouterr().out == "✔ All 2 clean\n"


# --- The summary


def test_the_summary_counts_the_repositories_needing_attention(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("a")
    _ = projects.local_repo("b")
    c = projects.pushed_repo("c")
    _ = (c / "f").write_text("change\n")
    assert run().summary == "✘ 2 of 3 need attention"


def test_the_summary_says_when_all_are_clean(projects: Projects, run: Callable[..., Report]):
    _ = projects.pushed_repo("a")
    _ = projects.pushed_repo("b")
    assert run().summary == "✔ All 2 clean"


def test_the_exit_status_is_0_when_all_are_clean_and_1_otherwise(
    projects: Projects, run: Callable[..., Report]
):
    _ = projects.pushed_repo("a")
    assert run().status == 0
    _ = projects.local_repo("b")
    assert run().status == 1


# --- Nix flakes, with the real Nix


needs_nix = pytest.mark.skipif(shutil.which("nix") is None, reason="needs Nix")


@needs_nix
def test_a_flake_with_an_output_for_others_is_shown_and_its_dependant_s_lock_reported_behind(
    projects: Projects, run: Callable[..., Report]
):
    kit, _ = projects.kit_and_app()
    projects.commit(kit, "ahead")
    projects.git("-C", kit, "push", "--quiet")
    behind = projects.origin(kit).with_suffix("")
    assert run("--all", "--nix").listing == [
        f"🏠 ❔       app  main  ✘ 🔗 flake.lock behind on {behind}",
        "🏠 ❔    ⛄ kit  main  ✔",
    ]
