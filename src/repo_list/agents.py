"""Whether a Claude Code session is working in a directory, from the files the worktree-hooks
plugin keeps in its git directory: one per session open there, saying whether it's busy with a
prompt, waiting on work it left running in the background, or idle. Claude Code resumes a session
by itself when its background work finishes, so one waiting on it counts as busy.

A file whose session's process has gone, as after a crash, is ignored, as is the session that
runs repo-list or repo-fix itself.
"""

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import final

from repo_tools.loose import as_table, json_value

# The session records worktree-hooks writes: their directory and JSON fields.
# COUPLED:claude-sessions: agents
SESSIONS = "claude-sessions"
BUSY = ("busy", "background")
OWN_SESSION = "CLAUDE_CODE_SESSION_ID"


@final
@dataclass(frozen=True)
class Session:
    id: str
    busy: bool
    """Whether it's busy with a prompt, or has work running in the background."""
    alive: bool
    """Whether its Claude Code process is still running."""


def working(sessions: Sequence[Session], own: str | None) -> bool:
    """Whether any session but own, the one running this, is busy and still running."""
    return any(s.busy and s.alive and s.id != own for s in sessions)


def sessions(git_dir: Path) -> list[Session]:
    """The sessions the worktree-hooks plugin records in git_dir. A file that can't be read as
    one is skipped."""
    found: list[Session] = []
    for file in sorted((git_dir / SESSIONS).glob("*.json")):
        try:
            text = file.read_text()
        except OSError:
            continue
        try:
            state = as_table(json_value(text))
        except ValueError:
            continue
        if state is None:
            continue
        pid = state.get("pid")
        alive = _running(pid) if isinstance(pid, int) else True
        found.append(Session(file.stem, state.get("state") in BUSY, alive))
    return found


def own_session() -> str | None:
    """The session running this command, when Claude Code runs it."""
    return os.environ.get(OWN_SESSION)


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
