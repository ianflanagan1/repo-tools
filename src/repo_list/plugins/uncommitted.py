"""📝 Files changed, staged or untracked, committed by Claude Code's /ianf-commit skill.

The commit is judged by git's state, not by what Claude says: the work tree must then be clean,
on the same branch or detached HEAD, with the earlier commits untouched. Where work goes by pull
request nothing is committed on the trunk: it belongs on a branch.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import assert_never, final, override

from cli_kit.models.agent import Agent, Failed, Finished, TimedOut

from repo_list.git import git, in_progress, run
from repo_list.plugin import Log, Problem, Stage, count
from repo_list.scan import Directory, Plugin

COMMIT_SKILL = "ianf-commit"
SKILLS = "~/.claude/skills"
COMMIT_TIMEOUT_SECONDS = 30 * 60


@dataclass(frozen=True)
class UncommittedFiles:
    files: int

    def describe(self) -> str:
        return f"📝 {count(self.files, 'uncommitted file')}"


@final
class Uncommitted(Plugin):
    name = "uncommitted"
    stage = Stage.COMMIT

    def __init__(self, agent: Agent) -> None:
        """agent: what runs the commit skill, such as Claude Code."""
        self.agent = agent

    @override
    def check(self, directory: Directory) -> list[Problem]:
        files = len(git(directory.path, "status", "--porcelain").splitlines())
        return [UncommittedFiles(files)] if files else []

    @override
    def fix(self, directory: Directory, problems: list[Problem], log: Log) -> bool:
        """Commits all the work with the commit skill, and checks the result. Says whether it all
        went in."""
        repo = directory.path
        if operation := in_progress(repo):
            log.failed(f"Not committing: {operation} is in progress")
            return False
        branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
        start = git(repo, "rev-parse", "--quiet", "--verify", "HEAD", check=False)
        place = directory.place
        trunk = place.trunk if place else None
        by_pull_request = place and place.integration and place.integration.by_pull_request
        # A new repository's first commit goes on the trunk: there's nothing to open a pull
        # request against until it's there.
        if by_pull_request and start and branch and branch == trunk:
            log.failed(f"Not committing on {branch}: work goes on a branch, for a pull request")
            return False
        skill = Path(SKILLS).expanduser() / COMMIT_SKILL
        if not (skill / "SKILL.md").is_file():
            log.failed(f"Not committing: no commit skill in {skill}")
            return False

        ended = self.agent.run(
            f"/{COMMIT_SKILL}",
            repo,
            readable(skill),
            f"Committing with Claude Code's /{COMMIT_SKILL}, which can take a few minutes",
        )
        match ended:
            case Finished(said) | Failed(said):
                pass
            case TimedOut(after_seconds):
                log.failed(f"Commit failed: claude took over {after_seconds // 60:.0f} minutes")
                return False
            case _:
                assert_never(ended)

        # Judge the run by git's state, not by what claude says: a skill that fails to load
        # still ends as a success, with nothing done.
        now_on = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
        if now_on != branch:
            left, now = branch or "a detached HEAD", now_on or "a detached HEAD"
            log.failed(f"Commit failed: it left {left} for {now}")
            return False
        head = git(repo, "rev-parse", "--quiet", "--verify", "HEAD", check=False)
        if start and head != start and not is_ancestor(repo, start, head):
            short = git(repo, "rev-parse", "--short", start)
            log.failed(
                f"Commit failed: it rewrote commits made before it; HEAD was at {short}",
            )
            return False
        if head and head != start:
            revisions = f"{start}..{head}" if start else head
            for line in git(repo, "log", "--reverse", "--format=%h %s", revisions).splitlines():
                log.done(f"Committed {line}")
        if git(repo, "status", "--porcelain"):
            failed = "Commit left work uncommitted" if head != start else "Commit failed"
            log.failed(failed, *said.splitlines())
            return False
        return True


def readable(skill: Path) -> list[Path]:
    """The directories the commit skill must be able to read.

    The skill's files may be symlinks to elsewhere, and claude lets the skill read only files
    in its working directories, so every directory they lead to is added.
    """
    allowed = {skill.resolve()} | {
        p.resolve() if p.is_dir() else p.resolve().parent for p in skill.rglob("*")
    }
    return sorted(allowed)


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return run(repo, "merge-base", "--is-ancestor", older, newer).returncode == 0
