"""📌 A project's lock files, upgraded in full by repo-fix, with what they hold installed.

On the trunk with direct integration, each lock file whose tool would change it, upgrading every
package as far as the manifest's constraints allow, is upgraded, and tidied where the upgrade
leaves it untidy, as Go's leaves the old versions' sums in go.sum; what it then holds is
installed. A project with a `check` task has it run next: if that fails, the lock files go back
as they were, and so does what's installed. Otherwise they're committed together and pushed, but
for one git ignores, as a library's composer.lock is, which is left upgraded but not committed. A
push that fails leaves the commit, to push next time, and stops the repository there, so nothing
is released on top of it.

Only the trunk is upgraded: an upgrade on each branch would conflict when they land, and where work
goes by pull request nothing is committed on the trunk. The upgrade comes after the branch is level
with its upstream, so the commit goes on top of what's there. repo-fix fixes each repository after
those it pins, so an upgrade finds what they just released.

In any worktree, dependencies that were installed but differ from what the lock file holds, as
after a fast-forward brought in an upgrade made elsewhere, are installed again. Ones never installed
are left so. Go's are never behind, as its module cache is shared, and fills as each project builds.

Only lock files at the top of the repository count, and each tool runs from the project's devbox,
but for Nix, which devbox itself runs on, so is the machine's own.
A go.mod beside a go.work doesn't count, as the workspace builds from local modules instead.
The upgrade check reads the network. It's skipped for a repository whose fetch failed, as nothing
could be pushed there.
"""

import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import final, override

from repo_list import ecosystems
from repo_list.git import git, in_progress, run
from repo_list.plugin import Log, Problem, Stage, count
from repo_list.plugins.sync import gather, push_all
from repo_list.scan import Directory, Plugin
from repo_tools.dependencies import Ecosystem
from repo_tools.loose import array, dig, json_value

DEVBOX = "devbox"
MESSAGE = "Upgrade the locked dependencies"
CHECK_TASK = "check"
CHECK_LINES_SHOWN = 20
"""How many of the last lines a failed check task wrote are shown."""


@dataclass(frozen=True)
class Upgradable:
    ecosystem: Ecosystem
    upgrades: tuple[str, ...]
    """Each package the upgrade would change, as the tool says so, such as "Update ruff v0.1.0 ->
    v0.2.0"."""

    def describe(self) -> str:
        lock_file = ecosystems.lock_file(self.ecosystem)
        return f"📌 {count(len(self.upgrades), 'upgrade')} for {lock_file}"


@dataclass(frozen=True)
class InstallBehind:
    """What's installed differs from what the lock file holds."""

    ecosystem: Ecosystem

    def describe(self) -> str:
        lock_file = ecosystems.lock_file(self.ecosystem)
        return f"📌 {ecosystems.install_dir(self.ecosystem)} behind {lock_file}"


@dataclass(frozen=True)
class NoDevbox:
    ecosystem: Ecosystem

    def describe(self) -> str:
        return f"📌 no devbox.json to run {ecosystems.tool(self.ecosystem)} in"


@dataclass(frozen=True)
class LockCheckFailed:
    """The tool couldn't tell what an upgrade would change."""

    ecosystem: Ecosystem
    reason: str
    """The last line the tool wrote, which says why, such as that the upgrade needs a newer Go
    than the project's devbox has; or "" if it wrote nothing."""

    def describe(self) -> str:
        failed = f"📌 {ecosystems.lock_file(self.ecosystem)} check failed"
        return f"{failed}: {self.reason}" if self.reason else failed


@final
class Lock(Plugin):
    name = "lock"
    stage = Stage.LOCK

    def __init__(self, own_go_modules: Sequence[str]) -> None:
        self.own_go_modules = own_go_modules
        """The path of each Go module here, which an upgrade asks its repository for directly."""

    @override
    def check(self, directory: Directory) -> list[Problem]:
        """For each lock file, what upgrading it would change, when the trunk is checked out here
        with direct integration, and whether what's installed differs from what it holds."""
        repo = directory.path
        trunk = on_direct_trunk(directory)
        has_devbox = (repo / "devbox.json").is_file()
        found: list[Problem] = []
        for ecosystem in _locked_ecosystems(repo):
            if not has_devbox and ecosystems.runs_in_devbox(ecosystem):
                found.extend([NoDevbox(ecosystem)] if trunk else [])
                continue
            if trunk:
                found.extend(self._upgradable(repo, ecosystem))
            if _installed_behind(repo, ecosystem):
                found.append(InstallBehind(ecosystem))
        return found

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        """Upgrades the lock files, installs what they hold, runs the check task, then commits them
        and pushes the trunk; and installs again what's behind a lock file that wasn't upgraded.
        Says whether that worked."""
        place = directory.place
        upgradable = [p.ecosystem for p in problems if isinstance(p, Upgradable)]
        behind = [p.ecosystem for p in problems if isinstance(p, InstallBehind)]
        if upgradable and place is not None and place.integration is not None:
            if not ready_to_commit(directory, "upgrading the lock files", log):
                return False
            if not self._upgrade(directory.path, upgradable, log):
                return False
            if not push_all(directory, place.integration, log):
                return False
        return all(_install(directory.path, e, log) for e in behind if e not in upgradable)

    def _upgradable(self, repo: Path, ecosystem: Ecosystem) -> list[Problem]:
        """What upgrading the lock file would change, from a dry run."""
        lock_file = ecosystems.lock_file(ecosystem)
        before = (repo / lock_file).read_text()
        with tempfile.TemporaryDirectory() as scratch_dir:
            scratch = Path(scratch_dir)
            for name in ecosystems.dry_run_copies(ecosystem):
                if (repo / name).is_file():
                    _ = shutil.copy(repo / name, scratch / name)
            command = ecosystems.dry_run_command(ecosystem, self.own_go_modules, scratch)
            result = _run_tool(repo, ecosystem, command)
            copy = scratch / lock_file
            after = copy.read_text() if copy.is_file() else before
        if result.returncode != 0:
            said = (result.stdout + result.stderr).strip().splitlines()
            return [LockCheckFailed(ecosystem, said[-1].strip() if said else "")]
        found = ecosystems.changes(ecosystem, result.stderr, before, after)
        return [Upgradable(ecosystem, tuple(found))] if found else []

    def _upgrade(self, repo: Path, upgradable: list[Ecosystem], log: Log) -> bool:
        """Upgrades the lock files, installs what they hold, runs the check task and commits them,
        but for those git ignores, as a library's composer.lock. Leaves the lock files and what's
        installed as they were if any of that fails, and says whether it didn't."""
        before = {e: (repo / ecosystems.lock_file(e)).read_text() for e in upgradable}
        saved = _snapshot(repo, upgradable)
        said: dict[Ecosystem, str] = {}
        for ecosystem in upgradable:
            command = ecosystems.upgrade_command(ecosystem, self.own_go_modules)
            tidy = ecosystems.tidy_command(ecosystem)
            log.begin(f"Running `{shlex.join(command)}`")
            result = _run_tool(repo, ecosystem, command)
            said[ecosystem] = result.stderr
            if result.returncode == 0 and tidy is not None:
                log.begin(f"Running `{shlex.join(tidy)}`")
                result = _run_tool(repo, ecosystem, tidy)
            if result.returncode != 0:
                lock_file = ecosystems.lock_file(ecosystem)
                details = (result.stderr + result.stdout).strip().splitlines()
                log.failed(f"{ecosystems.tool(ecosystem)} failed to upgrade {lock_file}", *details)
                _restore(repo, saved)
                return False
        changed = _changed(repo, saved)
        upgraded = [e for e in upgradable if set(ecosystems.lock_files(e)) & set(changed)]
        if not upgraded:
            return True
        if not all(_install(repo, e, log) for e in upgraded):
            _restore(repo, saved)
            return False
        if not _passes_check(repo, log):
            _restore(repo, saved)
            for ecosystem in upgraded:
                _ = _install(repo, ecosystem, log)
            return False
        done = [
            line
            for e in upgraded
            for line in ecosystems.changes(
                e, said[e], before[e], (repo / ecosystems.lock_file(e)).read_text()
            )
        ]
        committing = [f for f in changed if not _ignored(repo, f)]
        if not committing:
            ignored = ", ".join(changed)
            log.done(f"Upgraded {ignored}, which git ignores, so nothing was committed", *done)
            return True
        # One the upgrade made, such as a go.sum, has to be added before it can be committed.
        _ = run(repo, "add", "--", *committing)
        body = ["--message", "\n".join(done)] if done else []
        committed = run(repo, "commit", "--quiet", "--message", MESSAGE, *body, "--", *committing)
        if committed.returncode != 0:
            log.failed("Commit of the lock files failed", *committed.stderr.strip().splitlines())
            return False
        log.done(f"Committed {git(repo, 'log', '-1', '--format=%h %s')}", *done)
        return True


def on_direct_trunk(directory: Directory) -> bool:
    """Whether the directory has the trunk checked out with direct integration, where repo-fix
    commits to the trunk and pushes it, and its fetch didn't fail, so it can be pushed."""
    place = directory.place
    if directory.fetch_failed or place is None or place.integration is None:
        return False
    return (
        not place.integration.by_pull_request
        and place.head is not None
        and (place.head == place.trunk)
    )


def ready_to_commit(directory: Directory, doing: str, log: Log) -> bool:
    """Whether a commit can go on top of what's checked out: no operation is in progress, and the
    branch isn't behind its upstream. Logs why not, as "Not {doing}: ..."."""
    repo = directory.path
    if operation := in_progress(repo):
        log.failed(f"Not {doing}: {operation} is in progress")
        return False
    facts = gather(directory)
    if behind := next((b for b in facts.branches if b.here and b.behind), None):
        upstream = facts.upstreams[behind.name]
        log.failed(f"Not {doing}: {behind.name} is behind {upstream}")
        return False
    return True


def in_devbox(repo: Path, *command: str) -> subprocess.CompletedProcess[str]:
    """Runs command from the project's devbox, in the project. What it wrote leaves out the line
    devbox adds when the command fails, so the command's own last line says why."""
    run_in_devbox = [DEVBOX, "run", "--quiet", "--config", str(repo), "--", *command]
    result = subprocess.run(run_in_devbox, cwd=repo, capture_output=True, check=False, text=True)
    stderr = _without_devbox_failure(result.stderr)
    return subprocess.CompletedProcess(run_in_devbox, result.returncode, result.stdout, stderr)


def _without_devbox_failure(said: str) -> str:
    """What a command run from devbox wrote, without the line devbox adds when it fails, such as
    'Error: error running script "go" in Devbox: exit status 1', which says nothing of why."""
    lines = said.splitlines(keepends=True)
    return "".join(line for line in lines if not _is_devbox_failure(line))


def _is_devbox_failure(line: str) -> bool:
    return line.startswith("Error: error running script ") and " in Devbox: exit status " in line


def _run_tool(
    repo: Path, ecosystem: Ecosystem, command: list[str]
) -> subprocess.CompletedProcess[str]:
    """Runs the ecosystem's command in the project: from its devbox, or for a tool that's the
    machine's own, as it is."""
    if ecosystems.runs_in_devbox(ecosystem):
        return in_devbox(repo, *command)
    return subprocess.run(command, cwd=repo, capture_output=True, check=False, text=True)


def task_names(listing: str) -> set[str]:
    """The name of each task in what `task --list-all --json` wrote, or none if it can't be
    parsed."""
    try:
        tasks = dig(json_value(listing), "tasks")
    except ValueError:
        return set()
    return {name for task in array(tasks) if isinstance(name := dig(task, "name"), str)}


def _locked_ecosystems(repo: Path) -> list[Ecosystem]:
    """Each ecosystem with a lock file here, but Go in a workspace: a go.work, or a symlink to
    one, puts local modules in place of what go.mod requires, which may not be published, so
    there's nothing in go.mod to check or upgrade."""
    in_workspace = (repo / "go.work").exists()
    return [
        e
        for e in Ecosystem
        if (repo / ecosystems.lock_file(e)).is_file() and not (e == Ecosystem.GO and in_workspace)
    ]


def _installed_behind(repo: Path, ecosystem: Ecosystem) -> bool:
    """Whether the dependencies were installed, and differ from what the lock file holds."""
    where = ecosystems.install_dir(ecosystem)
    if where is None or not (repo / where).is_dir():
        return False
    lock = (repo / ecosystems.lock_file(ecosystem)).read_text()
    if record := ecosystems.installed_record(ecosystem):
        path = repo / where / record
        return not path.is_file() or ecosystems.installed_behind(ecosystem, lock, path.read_text())
    command = ecosystems.check_command(ecosystem)
    return command is not None and in_devbox(repo, *command).returncode != 0


def _install(repo: Path, ecosystem: Ecosystem, log: Log) -> bool:
    """Installs what the lock file holds, and says whether that worked."""
    lock_file = ecosystems.lock_file(ecosystem)
    command = ecosystems.install_command(ecosystem)
    log.begin(f"Running `{shlex.join(command)}`")
    result = _run_tool(repo, ecosystem, command)
    if result.returncode != 0:
        details = (result.stderr + result.stdout).strip().splitlines()
        log.failed(f"{ecosystems.tool(ecosystem)} failed to install {lock_file}", *details)
        return False
    log.done(f"Installed {lock_file}")
    return True


def _passes_check(repo: Path, log: Log) -> bool:
    """Whether the project's check task passes, or it has none. Logs the end of what it wrote if
    it fails."""
    listed = in_devbox(repo, "task", "--list-all", "--json")
    if listed.returncode != 0 or CHECK_TASK not in task_names(listed.stdout):
        return True
    log.begin(f"Running `task {CHECK_TASK}`")
    result = in_devbox(repo, "task", CHECK_TASK)
    if result.returncode == 0:
        return True
    said = (result.stdout + result.stderr).strip().splitlines()[-CHECK_LINES_SHOWN:]
    log.failed(f"task {CHECK_TASK} failed after the upgrade, so it was undone", *said)
    return False


def _snapshot(repo: Path, upgraded: list[Ecosystem]) -> dict[str, str | None]:
    """The text of each of the ecosystems' lock files, by its name, or None for one that isn't
    there. It is read, not taken from HEAD, as git ignores some lock files, such as a library's."""
    files = [f for e in upgraded for f in ecosystems.lock_files(e)]
    return {f: _text(repo / f) for f in files}


def _text(path: Path) -> str | None:
    return path.read_text() if path.is_file() else None


def _changed(repo: Path, saved: dict[str, str | None]) -> list[str]:
    """Each lock file that differs from its text in the snapshot, or is new."""
    return [f for f, text in saved.items() if _text(repo / f) != text]


def _restore(repo: Path, saved: dict[str, str | None]) -> None:
    """Puts each lock file back as the snapshot has it, removing any it lacks."""
    for name, text in saved.items():
        path = repo / name
        if text is not None:
            _ = path.write_text(text)
        elif path.is_file():
            path.unlink()


def _ignored(repo: Path, name: str) -> bool:
    """Whether git ignores the file, and doesn't track it."""
    return run(repo, "check-ignore", "--quiet", "--", name).returncode == 0
