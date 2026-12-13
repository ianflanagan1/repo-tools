# repo-tools

## Checks

Every linter, analyzer and unit test runs from the git pre-commit hook,
`.githooks/pre-commit`, which `task setup` turns on. It runs `task
pre-commit`, the fast local gate, which adds what the fixers changed to the
commit. That task refuses to run while the working tree has unstaged changes
or untracked files, so commit with `git add -A && git commit -m "…"`, and
stage everything before running it by hand. No Claude
Code hook checks this project: static-checks leaves alone a project with a
`pre-commit` task.

Run each as `devbox run -- task <name>`:

| Task | Runs |
|---|---|
| `fix` | Every fixer, fixes applied: `uv sync`, ruff's safe fixes and `ruff format`. Fails only when a tool errors, never on a finding it can't fix |
| `fix:check` | The same without fixing: `uv lock --check`, `ruff check --diff`, `ruff format --check`; fails if any would change a file |
| `lint` | The project's own rules: the pinned Python, no comment that turns a check off, no tool settings of the project's own, and `coupled` |
| `analyze` | ruff, basedpyright (`typeCheckingMode: "all"`, so every parameter is annotated and nothing is `Any`), vulture at 100% confidence and `uv audit` |
| `test:unit` | pytest, every test not marked `integration` |
| `test:all` (alias `test`) | pytest, every test |
| `pre-commit` | Refuses unless everything is staged, then `fix`, `lint`, `analyze`, `test:unit`, in that order, then `git add -A`; the hook and `task agent:land` run it |
| `check` | `fix:check`, `lint`, `analyze`, `test:all`; for CI, and changes nothing |

A test file whose tests drive a whole command or flow over real git
repositories, spawning git or the installed commands as subprocesses, is
marked `pytestmark = pytest.mark.integration`, so it runs in `check` and
`test:all` but not in the gate: `test_repo_fix`, `test_repo_list`,
`test_badges`, `test_proposal`, `test_origin_git_host`,
`test_ask_integration` and `test_entry_point` in `tests/repo_list`, and every
`test_*_flow` with `test_entry_points` in `tests/repo_tools`. Mark a new test
file of that kind the same way; tests of pure code, and of one adapter over a
real repository, stay in the gate.

## Tools and layout

The tools, tasks and their settings come from python-preset-ianf-strict-2
(`~/projects/python/presets/python-preset-ianf-strict-2`), pinned to a release
tag on GitHub: `devbox.json` includes its `plugin.json` at that tag,
`pyproject.toml` takes it as the `dev` dependency group, which pins every tool
in `uv.lock`, and each task in `Taskfile.yml` runs the preset's task of the
same name from the copy in `.venv`. Change a check, or the Python pin, in the
preset, not here; it reaches repo-tools once the preset is released and both tags
here are raised, followed by `uv lock` and `task setup`.

Read JSON and TOML with msgspec, into `@final` frozen dataclasses, or through
`repo_tools.loose` where nothing checks their shape, such as a project's
manifests and lock files: the type checker can't follow what `json` and
`tomllib` return, and ruff reports them. Send HTTP requests through
`repo_tools.web`, as `urlopen` returns `Any`.

The fakes the tests share live in the packages, so test modules can import
their types: `repo_list.sample_projects` (the sample projects directory and
the Packagist, npm, terminal and plugin stand-ins) and
`repo_tools.bitbucket.memory_workspace`. Only test code builds them; each
`conftest.py` puts them in place.

dora-tools imports repo-tools from GitHub `main`, so both packages ship
`py.typed`.

Parallel agent sessions each work in a slot of the agent worktree pool
(`task agent:start`; see `~/projects/agent-worktrees/README.md`), configured by
`.agent-worktrees.toml`. A slot is at `~/agent-worktrees/cli/repo-tools/slot-NN`, so a
path to anything outside the repository must not be relative. Each slot builds
its own `.venv` from `uv.lock`, and copies the main checkout's `config.toml`.

@~/projects/agent-worktrees/AGENT.md
