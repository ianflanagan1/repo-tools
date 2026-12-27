"""Fix what repo-list reports, in one repository or in every one under a directory.

path is a repository, or a directory to search as repo-list does (default: root in config.toml,
or ~/projects).
Every repository is fetched first, once for all of its worktrees, and each directory that isn't
a repository but should be is made one. Then every question is asked, before anything slow, so a
run left alone needs no more answers but npm's one-time passwords: one that sets no
integration is asked for one, as repo-list asks; one with no remote whose settings name no git
host for origin is asked for that, and then, with a git host, who can see it, if they don't say;
one whose origin is on GitHub or Bitbucket is asked, on its trunk, who can see it, if its
settings don't say, offering first who the git host says can see it now, and the git host is set
with it. Then each is fixed, a repository's worktrees one after another, the one that updates its
trunk first, so the others catch up with the trunk as it now is. Repositories go in name order,
but each that another pins as a dependency, such as from git in its uv.lock or from Packagist in
its composer.lock, goes before it, and its own pinned dependencies before that; one read from a
path doesn't count, but for Composer, whose lock holds its commit. So a dependant's lock file can
upgrade to what its dependencies just pushed. Repositories that depend on each other are said to,
and go in name order. A dependant is fixed even when its dependency's fix failed. In each:

  📝 uncommitted files   committed by Claude Code's /ianf-commit skill, then checked: the work tree
                         must be clean, on the same branch or detached HEAD, with earlier
                         commits untouched; never on the trunk with PR integration, but
                         for a new repository's first commit
  🔌 no remote           published on the git host [remotes.origin] names in
                         .config/ianf-repo-tools.toml, with `github publish` or
                         `bitbucket publish`, public or private as its visibility
                         says; each asked for when it names none; never with
                         git-host none, which keeps it on this computer
  📥 behind              fast-forwarded to the upstream; with direct integration, a trunk checked
                         out here with commits of its own has them rebased onto it
  🔄 behind its base     rebased onto it, or with pr-merge integration the base merged in
  📤 unpushed            pushed to the upstream, or with no upstream to the only remote
  🔃 no pull request     opened as a draft, with PR integration
  📌 lock file          a composer.lock, package-lock.json, uv.lock or go.mod its tool would
                         change, on the trunk with direct integration: every package upgraded
                         in the project's devbox, what it holds installed, and the check task
                         run, if there is one; then committed and pushed, or if that fails, put
                         back as it was
  📌 installs behind     in any worktree, dependencies installed that differ from what the lock
                         file holds, as after a fast-forward: installed again
  🔖 unreleased commits  with a package flag, for a Composer or npm package of yours, on the
                         trunk with direct integration, once pushed: commits since its latest
                         version tag that change more than lock files, or a package never
                         released, are released as the next patch version with `github release`
                         or `bitbucket release`
  📁 not a repository    a directory with a devbox.json: initialised before any directory is
                         fixed, asked for its integration, git host and visibility with the
                         others, then committed and published
  🐘 Packagist           with --packagist only, for a package of your vendor's, once released:
                         `packagist publish`, then `packagist update`, which waits until
                         Packagist has what was pushed
  🔴 npm                 with --npm only, for a package of your scope's, once released: a
                         package not on npm is published with `npmjs publish`, which asks for
                         one-time passwords; then `npmjs wait` waits until npm has every
                         version tag, which the package's publish workflow publishes

Nothing is forced, except a branch rebased with pr-rebase integration, pushed with a lease. A
branch both behind and unpushed has diverged, and is left alone, but for the trunk with direct
integration; so are stashes. Any rebase or merge that stops at a conflict is undone, which
is what becomes of HEAD's catching up when it's expected to conflict. A repository whose commit
or push fails is left there, one whose fetch failed is neither pushed nor pulled, and a directory
a Claude Code session is busy in, or has work running in the background in, is left alone, as is
one whose .config/ianf-repo-tools.toml sets skip-fix = true.
Ends with repo-list's report of what's left.

Exit status: 0 all clean, 1 something still needs attention, 2 usage error.
"""

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import final

from cli_kit import cli, devbox, outcome
from cli_kit.colour import GREEN, GREY, RED, YELLOW, Style

from repo_list import (
    ask_git_host,
    ask_integration,
    ecosystems,
    integration,
    plugin,
    plugins,
    report,
    scan,
)
from repo_list.fix_order import edges, fix_first
from repo_list.plugin import Stage
from repo_list.scan import ConfigInvalid, Directory, Plugin
from repo_tools import dependencies
from repo_tools.dependencies import Ecosystem, Name


@final
class _Arguments(ecosystems.EcosystemFlags):
    path: str | None = None
    no_ci_wait: bool = False


def main(argv: list[str] | None = None) -> int:
    parser = cli.ArgumentParser("repo-fix", __doc__, add_help=True)
    _ = parser.add_argument("path", nargs="?", help="default: root in config.toml, or ~/projects")
    _ = parser.add_argument(
        "--no-ci-wait", action="store_true", help="don't wait for CI after publishing"
    )
    ecosystems.add_flags(
        parser,
        lambda e: (
            f"release and publish {ecosystems.packages_of(e)}, "
            "and report the projects here whose lock files hold it at less than its latest"
        ),
        "do so for every kind of dependency, as each flag above does",
    )
    args = parser.parse_args(argv, namespace=_Arguments())
    devbox.use_tools()
    chosen = ecosystems.chosen(args)
    settings = ecosystems.settings_for(parser, chosen)
    given = args.path or settings.root
    path = Path(given).expanduser().resolve()
    if not path.is_dir():
        parser.error(f"not a directory: {given}")

    root, directories = scan.named_by(path)
    if not directories:
        print(f"No repositories under {root}")
        return 0

    log = Log(Style.for_stream())
    pinned = {d.path: dependencies.pinned(d.path) for d in directories}
    every_pinned = set[Name]().union(*pinned.values())
    offering = dependencies.offering(d.path for d in directories)
    active = plugins.built_in(
        chosen,
        settings,
        every_pinned,
        offering,
        ecosystems.providers(
            (d.path for d in directories), chosen, settings, every_pinned, offering
        ),
        log.begin,
        upgrade_locks=True,
        own_go_modules=sorted(
            n.name
            for d in directories
            for n in dependencies.names(d.path)
            if n.ecosystem is Ecosystem.GO
        ),
        wait_for_ci=not args.no_ci_wait,
    )
    scan.survey(directories, active, fetch_first=True)
    fixed_any = initialise(directories, active, log, root)
    ask_integration.ask_unset(directories, root, active)
    ask_git_host.ask_unset(directories, root, active)
    ask_git_host.ask_published(directories, root, active)
    changed: set[Path] = set()
    fixed_names: set[dependencies.Name] = set()
    order, cycles = in_fix_order(directories, pinned)
    for cycle in cycles:
        names = ", ".join(str(d.path.relative_to(root)) for d in cycle)
        print(f"These depend on each other, so are fixed in name order: {names}")
    for directory in order:
        log.enter(directory.path.relative_to(root))
        common = directory.place.common_dir if directory.place else None
        if common in changed or pinned[directory.path] & fixed_names:
            # An earlier worktree's fix may have moved the trunk this one catches up with, and a
            # dependency's may have pushed what this one's lock file can upgrade to.
            scan.check_all(directory, active)
        if directory.config_error:
            log.failed(ConfigInvalid(directory.config_error).describe())
        elif directory.place and directory.place.skip_fix:
            if directory.problems:
                log.failed(f"Left alone: skip-fix is set in {scan.SETTINGS}")
        elif directory.place and directory.place.claude_working:
            if directory.problems:
                log.failed("Left alone: a Claude Code session is working here")
        else:
            fix(directory, AFTER_INIT, active, log)
        if common and log.started:
            changed.add(common)
        if log.started:
            fixed_names |= dependencies.names(directory.path)
        if directory.trunk_update_failed:
            for other in directories:
                if other.place and other.place.common_dir == common:
                    other.trunk_stale = True
        fixed_any = fixed_any or log.started
    if fixed_any:
        print()
    scan.survey(directories, active, fetch_first=True)
    ask_integration.ask_unset(directories, root, active)
    return report.show(root, directories, clean_too=False)


def in_fix_order(
    directories: list[Directory], pinned: dict[Path, set[dependencies.Name]]
) -> tuple[list[Directory], list[list[Directory]]]:
    """The directories in the order to fix them, given what each pins: each repository's worktrees
    together, the one that updates its trunk first, so the others catch up with the trunk as it now
    is, and each repository after those it pins. Then the first directory of each set of
    repositories that pin each other."""
    described = [
        (i, f.place.common_dir, f.place.head, f.place.is_main)
        if f.place
        else (i, None, None, False)
        for i, f in enumerate(directories)
    ]
    trunks = {f.place.common_dir: f.place.trunk for f in directories if f.place}
    repos: dict[Path, list[Directory]] = {}
    for i in integration.fix_order(described, trunks):
        directory = directories[i]
        repos.setdefault(_repo(directory), []).append(directory)
    called = {
        r: set[Name]().union(*(dependencies.names(d.path) for d in ds)) for r, ds in repos.items()
    }
    pins = {r: set[Name]().union(*(pinned[d.path] for d in ds)) for r, ds in repos.items()}
    order = fix_first(list(repos), edges(called, pins))
    return (
        [directory for repo in order.keys for directory in repos[repo]],
        [[repos[repo][0] for repo in cycle] for cycle in order.cycles],
    )


def _repo(directory: Directory) -> Path:
    """What the directory's worktrees share: its common git directory, or for a directory git
    can't read, its own path."""
    return directory.place.common_dir if directory.place else directory.path


@final
class Log:
    """Prints what was done to each directory in turn, under its path, which is printed only if
    something is.

    On a terminal it is coloured as repo-list colours its report: what failed in yellow, and the
    details quoted under it in grey. A step starting is grey too, marked as cli-kit marks one.
    One Log serves the whole run, so that what's wired once, such as the agent that commits, can
    announce itself under whichever directory it's working in.
    """

    def __init__(self, colour: Style) -> None:
        self.colour = colour
        self.path = Path()
        self.started = False

    def enter(self, path: Path) -> None:
        """Goes on to the directory at path, from the root."""
        self.path = path
        self.started = False

    def done(self, line: str, *details: str) -> None:
        self._show(line, details, ok=True)

    def failed(self, line: str, *details: str) -> None:
        self._show(line, details, ok=False)

    def _show(self, line: str, details: tuple[str, ...], *, ok: bool) -> None:
        colour = self.colour
        self._header()
        line += ":" if details else ""
        mark = colour(GREEN, "✔") if ok else colour(RED, "✘")
        print(f"  {mark} {line if ok else colour(YELLOW, line)}")
        for detail in details:
            print(f"    {colour(GREY, detail)}")
        _ = sys.stdout.flush()

    def begin(self, line: str) -> None:
        self._header()
        print(f"  {self.colour(GREY, f'{outcome.STARTING} {line}')}", flush=True)

    def _header(self) -> None:
        if not self.started:
            print(report.name(self.path, self.colour))
            self.started = True


AFTER_INIT = [stage for stage in Stage if stage is not Stage.INIT]
"""The stages each directory is fixed in, in turn, once every directory has been made a repository
and asked what it needs."""


def initialise(directories: list[Directory], active: list[Plugin], log: Log, root: Path) -> bool:
    """Makes a repository of each directory that needs one, before any directory is fixed, and
    checks it again. So it can be asked for its integration, git host and visibility with the
    others, before the slow fixes, and its settings still go in with its first commit. Says
    whether it made any."""
    made_any = False
    for directory in directories:
        log.enter(directory.path.relative_to(root))
        fix(directory, [Stage.INIT], active, log)
        if log.started:
            scan.locate(directory)
            scan.check_all(directory, active)
            made_any = True
    return made_any


def fix(
    directory: Directory, stages: list[Stage], active: Sequence[Plugin], log: plugin.Log
) -> None:
    """Runs the fix of each plugin of the stages that found something in the directory, stage by
    stage.

    Once a fix has run, each later plugin checks the directory again before its fix, as the fix may
    have changed what it finds: a commit leaves commits to push. A fix that fails stops the
    directory there, and a directory git couldn't read is left alone.
    """
    changed = False
    for stage in stages:
        for each in (p for p in active if p.stage is stage):
            if directory.git_failed or (changed and not scan.check(directory, each)):
                return
            problems = directory.found.get(each.name)
            if not problems:
                continue
            if not each.fix(directory, problems, log):
                return
            changed = True


if __name__ == "__main__":
    raise SystemExit(main())
