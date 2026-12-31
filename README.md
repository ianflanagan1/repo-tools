# repo-tools

Command line tools for repositories, in steps that are safe to re-run:

| Command | What for |
|---|---|
| [`github`](#github-and-packagist) | Publishing, releasing, renaming, archiving and deleting repos on GitHub |
| [`bitbucket`](#bitbucket) | Publishing, releasing, renaming and deleting repos on Bitbucket Cloud |
| [`packagist`](#github-and-packagist) | Publishing packages on Packagist and keeping them current |
| [`npmjs`](#npmjs) | Publishing packages on npm, then publishing each version tag from GitHub Actions |
| [`repo-list`](#repo-list) | Reporting the state of every git repository under a directory |
| [`repo-fix`](#repo-fix) | Fixing what repo-list reports |

`github` and `bitbucket` also read a repo's [delivery data](#delivery-data): its deployments, merged pull requests and the commits between two revisions, the raw material for DORA metrics. They're built on [cli-kit](../cli-kit), so every command has the same help and ends with one status line, ✅ ➖ ⚠️ ❌ or 🛑.

## `github` and `packagist`

`github help` (or `-h`, `--help`, or no command at all) lists the commands with their arguments; `github help <command>` or `github <command> --help` shows one in full. The same goes for `packagist`.

### `github publish [<dir>] [<repo-name>] [--private] [--no-ci-wait]`

1. Creates the repo under the account `gh` is logged in as, with the description from the project's manifest when it has one: `composer.json`, `package.json`, `Cargo.toml`, `pyproject.toml`, `pom.xml`, `*.csproj` or `*.gemspec`. Without one, the model of the configured `description.provider` writes it from the tracked files' names and the README, CLAUDE.md, AGENTS.md and manifests among them, and the command prints it. Nothing untracked is read. A reply that isn't one line of at most 350 characters, or no reply, leaves the repo with no description. An existing repo is never edited; if its visibility differs from the one asked for, it stops.
2. Adds it as the `origin` remote, or checks that `origin` already points at it.
3. Pushes the current branch and all tags.
4. Waits for the CI run on the pushed commit, when the repo has a workflow, and prints the failing log on failure. `--no-ci-wait` skips this, such as when publishing many repos at once.

`dir` defaults to the current directory and `repo-name` to the directory's name. The repo is public unless you pass `--private`. Each step is skipped when it's already done, so after a failure you fix the cause and run it again. It refuses a work tree with uncommitted changes or a detached HEAD.

### `github release <dir> <patch|minor|major>`

1. Tags `HEAD` as the next version: the highest `[v]MAJOR.MINOR.PATCH` tag, bumped at the level you give. A project with no version tags starts from `0.0.0`, so its first `minor` release is `v0.1.0`. The tag keeps the highest tag's style, with or without the `v`.
2. Pushes the tag. Packagist's webhook then picks it up; run `packagist update <dir>` to wait until it has. For an npm package, its publish workflow publishes it; run `npmjs wait <dir>` to wait until it has.
3. Creates the GitHub release, with notes GitHub generates from the commits since the last one.

It fetches origin's tags first, so a tag pushed from another machine counts. It refuses uncommitted changes, a detached `HEAD`, and a `HEAD` not yet on origin, so a release is always of what's on GitHub. Pre-release tags such as `v2.0.0-beta1` don't count. A `HEAD` that already has a version tag is released as that version, whatever level you give, so running it again after a failure finishes the same release rather than making another, and no tag is ever moved.

Choosing the level is yours: `patch` for fixes, `minor` for new features, `major` for breaking changes. Below 1.0.0, Composer's `^0.2` treats each minor as possibly breaking.

### `github rename <dir> <new-name>`

1. Renames the GitHub repo that `dir`'s `origin` names, keeping its owner.
2. Points `origin` at the new name, in the same SSH or HTTPS form.
3. When `dir` is a Composer package that Packagist has, points the package at the new URL. This needs the Packagist main token.

GitHub redirects the old name to the new one, for git, web links and the API, until you or someone else creates a repo with the old name. Packagist, though, matches the webhook's pushes to a package by its stored repository URL, which is why step 3 exists. Each step is skipped when it's already done. The local directory keeps its name; rename it yourself if you want.

### `github view <repo>`

Prints a repo's visibility, description and topics as one JSON object, then a status line, so `grep '^{'` keeps only the data. `repo` is `owner/name`, or a name owned by you. It changes nothing.

### `github edit <repo> [--description <text>] [--add-topic <topic>]...`

Sets a repo's description and adds topics, repeating `--add-topic` for each. `repo` is `owner/name`, or a name owned by you. Only what differs is sent, and nothing is done when the repo already matches. It deliberately can't change anything else, such as visibility or the name, so it can be allowed where `gh repo edit` is denied.

### `github visibility <repo> public|private`

Makes a repo public or private. `repo` is `owner/name`, or a name owned by you. Skipped when it already has that visibility. Making a repo private drops its stars and watchers, and leaves any public forks public. It's kept apart from `github edit` so that `edit` can be allowed where this isn't.

### `github archive <repo>`

Archives a repo, making it read-only. `repo` is `owner/name`, or a name owned by you. Skipped when it's already archived. It uses `gh`'s everyday login, since archiving needs no extra scope and you can undo it in the repo's settings.

### `github delete <repo>`

Deletes a repo after you type its full name, `owner/name`, at the terminal. `repo` is `owner/name`, or a name owned by you. The local clone is left alone.

It uses a separate token with the `delete_repo` scope, read from the credential store only after you've confirmed, so `gh`'s everyday login never has that scope. See [Guarding delete](#guarding-delete) for why.

### `packagist publish <dir>`

1. Submits the package to Packagist, reading the name from `composer.json` and the URL from `origin`, which must be a public GitHub repo. Publish it there first with `github publish <dir>`.
2. Adds the GitHub webhook that tells Packagist about new pushes and tags.

Each step is skipped when it's already done. Without a version tag Packagist only offers `dev-<branch>`, so it warns when there's none.

### `packagist update <dir>`

Asks Packagist to update a package it already has, then waits up to two minutes until it offers every version tag and the latest commit of every branch on `origin`. It asks nothing when Packagist already does. The webhook `packagist publish` adds normally keeps Packagist current on each push; this is for when it hasn't.

It compares against `git ls-remote origin`, so work not yet pushed isn't expected, and reads what Packagist offers from the Composer metadata at `repo.packagist.org`, which is what installs see. (The `packagist.org/packages/<name>.json` API is cached for up to twelve hours.) Tags that aren't versions, such as `latest`, are ignored.

There's no `packagist rename`: Packagist's API can't rename, abandon or delete a package, and Packagist has no rename at all. To rename one, change the name in `composer.json` and push, run `packagist publish` for the new name, then on the old package's page choose **Abandon** and name the new package as its replacement. The old page may also offer **Delete**, though Packagist can refuse it for a package others install. To rename only the GitHub repo, use `github rename`.

Every command ends with one status line, ✅ ➖ ⚠️ ❌ or 🛑, as [cli-kit's README](../cli-kit/README.md#how-every-command-behaves) describes.

## `npmjs`

Packagist reads a repo's tags, but npm only has what's uploaded to it. So once a package is on npm, its GitHub Actions workflow `.github/workflows/publish.yml` publishes it on each version tag, with provenance and no token, through npm's trusted publishing. `github release` is then the whole release: it pushes the tag, and the workflow sets `package.json`'s version from it and publishes.

npm runs from the package's own devbox (`devbox run -- npm`), which must have `nodejs` with npm 11.15 or later, logged in there as you. Nothing needs npm on the PATH, and `npmjs` never reads a token.

### `npmjs publish <dir>`

1. When npm doesn't have the package yet, publishes it from your clone as the version tag at `HEAD`, the highest if there are several, with `package.json` given that version for the publish and put back after. npm can't trust a workflow to publish a package that doesn't exist, so the first version goes from your machine. Run `github release <dir> minor` first; the tree must be clean.
2. Trusts the repo's `publish.yml` to publish the package (`npm trust github … --allow-publish`), unless npm already does.

Before changing anything it checks that `origin` is a public GitHub repo (provenance needs one), that `package.json` isn't private and names that repo as its `repository`, that the workflow and `devbox.json` exist, and that you're logged in to npm. npm asks for a one-time password for each step, in your terminal. If npm already trusts some other publisher for the package, it stops and gives the command that revokes it, rather than replacing it. Each step is skipped when it's already done.

npm is reported to drop a trusted publisher no publish has used within 48 hours (npm's own docs don't say so), so release again soon after the first `npmjs publish`.

### `npmjs wait <dir>`

Waits up to ten minutes until npm has every version tag on `origin`, which is how you know the workflow published what `github release` pushed. It compares against `git ls-remote origin` and the registry's own metadata; tags older than the package's first version on npm, and tags that aren't versions, don't count. On a timeout it gives the workflow's runs page.

There's no command for renaming or deprecating a package: run `npm deprecate` in the package's devbox.

## `bitbucket`

The same as `github`, for Bitbucket Cloud, through its REST API with your own API token (see [Bitbucket](#bitbucket-1)). A repo is `workspace/name`, or a bare name in the workspace set as `bitbucket.workspace` in the [config](#config). Git goes over SSH with your own key.

### `bitbucket publish [<dir>] [<repo-name>] [--private] [--project <key>] [--no-ci-wait]`

As `github publish`, creating the repo in the configured workspace, with the slug in lower case, in the workspace's default project unless `--project` names one. When the directory has a `bitbucket-pipelines.yml` it turns Pipelines on before pushing, since Pipelines runs only on pushes made while it's on, then waits for the pipeline on the pushed commit and prints the failed step's log on failure.

### `bitbucket release <dir> <patch|minor|major>`

As `github release`, but Bitbucket has no releases of its own: the pushed version tag is the release.

### `bitbucket rename <dir> <new-name>`

As `github rename`: renames the repo, which gives it the new name's slug, points `origin` at it, and points the package on Packagist at the new URL when Packagist has it from this repo. Unlike GitHub, Bitbucket doesn't redirect the old slug, for git or its API, so every other clone needs its `origin` pointed at the new one: `git remote set-url origin git@bitbucket.org:<workspace>/<new-name>.git`.

### `bitbucket delete <repo>`

As `github delete`: after you type `workspace/name` at the terminal, it deletes the repo with a separate token holding only the `delete:repository:bitbucket` scope, read from the credential store only after you've confirmed.

There's no `bitbucket archive`: Bitbucket Cloud can't archive a repo.

## Delivery data

`github` and `bitbucket` have the same four commands for reading what a repo delivered, and `url`, written once against the interface in `repo_tools/git_host_api.py`, so their output is alike whichever git host it is:

| Command | Prints |
|---|---|
| `url <repo>` | the repo's full name and the SSH URL git reaches it at, the one `publish` adds as `origin`, such as `git@github.com:me/app.git`. It's made from the name alone, so the repo needn't exist yet and the git host isn't asked; a bare name is in the default owner, which on GitHub is the account `gh` is logged in as |
| `environments <repo>` | the repo's deployment environments |
| `deployments <repo> <environment> [--since <date>]` | the deployments there, newest first, each with its commit, status (`succeeded`, `failed`, `stopped`, `in_progress`), and when it started and finished |
| `merged <repo> [--base <branch>] [--since <date>]` | the pull requests merged since then, newest first, each with when it opened and merged and its merge commit |
| `commits <repo> <base> <head>` | the commits in `head` and not in `base`, as `git log base..head`, newest first, each with when it was written |

Each prints one JSON object per line, then its status line, so `grep '^{'` keeps only the data. `--since` is a date or time, in UTC unless it gives its offset, and 30 days ago unless given. The environment is matched ignoring case. Nothing is stored: each run asks the git host, but for `url`.

They're the raw material for the DORA metrics. What a project needs for those, in Bitbucket and Jira, in its repository, in its team's habits and on the collecting machine, and which of those changes repo-tools can make with whose consent, is in dora-tools' [docs/requirements.md](../dora-tools/docs/requirements.md), and `dora check` checks a project against it.

The git hosts differ underneath:

- **GitHub** deployments are its deployments API, which Actions fills for each job that names an `environment:`. A deployment's status is its latest; GitHub marks a successful one inactive once a newer one succeeds, so inactive counts as succeeded. A workflow with several jobs in one environment makes a deployment for each.
- **Bitbucket** deployments are those Pipelines records for each step with a `deployment:` environment. Bitbucket stops listing a deployment once its pipeline's artifacts expire, so older history can't be read back. It doesn't say when a pull request merged, so that's its merge commit's date, at a request per pull request.

## `repo-list`

Reports the state of every git repository under a directory, so nothing is left uncommitted or unpushed; [repo-fix](#repo-fix) fixes what it can.

```
$ repo-list --fetch
🏠 🐙 🌐    blog          main  ✘ 📝 3 uncommitted files  📤 2 unpushed on main
🏠 🐙 🌐 🐘 lib-php       main  ✘ 📥 1 behind on main
            notes               ✘ 📁 not a git repository
🔀 🔌       work/website  main  ✘ 🔌 no remote

✘ 4 of 7 need attention
```

Each repository needing attention is listed by its path from the root, in name order, with ✘ and then what needs attention. Clean ones are left out unless you ask for them with `-a` (`--all`), when they're listed with ✔ in its place:

- 📝 **uncommitted files**: changed, staged or untracked
- 📧 ***n* commits on *branch* show a private email**, or **git commits here as a private email**: with `email.private` set in the [config](#config), a commit on no remote yet whose author or committer is one of those emails, or git's own identity here being one, so pushing would publish it; not checked in a repository kept on this computer only, until it's published, nor, with `email.check-bitbucket = false`, one on Bitbucket
- 📤 **unpushed on *branch***: commits on a local branch that are on no remote, whether or not the branch has an upstream: on the trunk with direct integration, on any other branch with PR integration (see [Worktrees and integration](#worktrees-and-integration))
- 📥 **behind on *branch***: commits on the branch's upstream that it lacks, as of the last fetch
- 🛬 **unmerged on *branch***: with direct integration, commits on a branch other than the trunk that aren't on it yet: work still to land
- ⛔ **commits on *trunk***: with PR integration, commits made on the trunk, which belong on a branch
- 🔄 **behind *base***: HEAD lacks commits its base has, which repo-fix brings in
- ⚡ **conflicts with *base***: HEAD is behind its base, and bringing the base's commits in would conflict
- 🔃 **no pull request for *branch***, or ***git host* couldn't say**: with PR integration, with `--fetch` only, for the branch checked out
- 👻 **commits on detached HEAD**: commits reachable from no branch or remote
- 📦 **stashes**
- 🔌 **no remote**: unless `.config/ianf-repo-tools.toml` keeps the repository on this computer only (see [Where origin is published](#where-origin-is-published))
- 🧭 **origin is on *another git host or server***, or **no origin remote**: the worktree's `.config/ianf-repo-tools.toml` puts origin on a git host it isn't on, or **has a remote**, though it keeps the repository local, or with `--fetch`, **origin is *public***, though it makes it private, or the other way round, or ***git host* couldn't say who can see origin**, so the settings went unchecked (see [Where origin is published](#where-origin-is-published)); only you can tell which is right, so repo-fix leaves it
- 📁 **not a git repository**: a directory with a `devbox.json` in no repository, such as a project not yet initialised
- 📂 **project holding repositories**: a directory with a `devbox.json` in no repository, with repositories below it, so making it one would nest them; move the repositories out, or the `devbox.json` into one of them
- 📡 **fetch failed**: with `--fetch` only
- 💥 **git failed**: git couldn't read the repository
- 🔧 **.config/ianf-repo-tools.toml doesn't set remotes.origin.git-host or remotes.origin.visibility**: origin is on GitHub or Bitbucket, whose repositories must say both; repo-fix asks (see [Where origin is published](#where-origin-is-published))
- 🔧 **Set `integration` in .config/ianf-repo-tools.toml**, or what's wrong with the integration set: shown alone, as nothing else can be judged without it, and repo-fix leaves the repository alone, unless you choose an integration when asked (see [Worktrees and integration](#worktrees-and-integration))
- 🐘 **not on Packagist**, **Packagist lacks *versions or branches***, or **Packagist check failed**: with `--packagist` only, for a package of your vendor's (see [Packagist](#packagist))
- 🔴 **not on npm**, **npm lacks *versions***, or **npm check failed**: with `--npm` only, for a package of your scope's (see [npm](#npm))
- 🔖 ***n* commits since *version***, or **never released**: with a package flag, commits on the trunk since a package's latest version tag that change more than lock files, or a package with no version tag yet (see [Your packages](#your-packages))
- 🔗 ***lock file* behind on *packages***: with a package flag, a lock file holding a package of yours at less than its latest (see [Your packages](#your-packages))

Before the path, four icons say what kind of repository it is, explained here rather than on every line: its integration, the git host of its remote, who can see the remote, and what kind of dependency it is for other repositories, if any.

| Integration | | RemoteRepo | | Visibility | | Dependency | |
|---|---|---|---|---|---|---|---|
| 🏠 | `direct` | 🐙 | GitHub | 🌐 | public | 🐘 | Composer |
| 📏 | `pr-rebase` | 🦊 | GitLab | 🔒 | private | 🔴 | npm |
| 🔀 | `pr-merge` | 🧺 | Bitbucket | | | 🐍 | Python |
| 🔧 | none set, or one that doesn't exist | 🗻 | Codeberg | | | 🐹 | Go module |
| | | 🔷 | Azure DevOps | | | 📋 | Copier template |
| | | ❔ | another git host or server, such as your own, or a path | | | ⛄ | Nix flake |
| | | 🔌 | no remote | | | | |
| | | 💻 | no remote, kept on this computer only | | | | |

The git host is told from the remote's URL. Who can see origin is what its `visibility` says, on every run. Without one, or for a remote other than origin, it's asked of GitHub or Bitbucket, so it's shown only with `--fetch`, and left blank for another git host or server, or one that can't say. Every worktree shows them, linked ones too. Every icon is from Unicode 11 or earlier, the widths VS Code's terminal knows, so the columns line up there.

The dependency icon is read from the manifests in the repository's working tree, by each ecosystem's own marker, so an app stays blank by saying so in its manifest, as it already does to stop an accidental publish:

| | Is a dependency when |
|---|---|
| 🐘 | `composer.json` has a `name`, and a `type` other than `project` |
| 🔴 | `package.json` has a `name`, and isn't `"private": true` |
| 🐍 | `pyproject.toml` has a `project.name` that another repository under the root pins from git |
| 🐹 | `go.mod` has a `module` path that another repository under the root requires |
| 📋 | `copier.yml` or `copier.yaml` is there |
| ⛄ | `flake.nix` has an output for other flakes, or another repository under the root pins it from git |

Python has no marker that tells a library from a command-line tool, as both have a build backend to be installed. So a Python project is a dependency once another repository depends on it from a git source, in `[tool.uv.sources]` or as a `git+` URL in the requirement, which its `uv.lock` pins to a commit. One that only path dependencies point at isn't, as its dependants read it as it is on disk.

Go has no marker that tells a library from a command either, so a Go module is a dependency once another repository's `go.mod` requires it, unless a `replace` directive there reads it from a path. A module copied once, as `gonew` copies a template, has no dependants and isn't one.

A flake is a dependency once it has an output that other flakes can use, such as `lib`, `packages` or `overlays`, and not only those for working on it: `devShells`, `checks`, `formatter` or `hydraJobs`. So an app whose flake gives only its dev shell stays blank. Nix lists the outputs without evaluating them, building anything or reaching the network, in about 50ms, from the files git tracks, so a `flake.nix` not yet added to git can't be listed. A flake Nix can't list, as when Nix isn't installed or the flake has an error, is a dependency only once another repository's `flake.lock` pins it. A flake has no name of its own, so its dependants name it by where they fetch it from, such as `github.com/me/kit`, and it's matched with them by its remote's URL: its `origin`, or with none, its only remote. The ⛄ stands in for Nix's snowflake, as ❄ is a narrow character that VS Code's terminal draws two columns wide, which would put the columns out of line.

A repository that is several kinds shows each, side by side, and the column widens to fit; it's left out altogether when no repository listed is a dependency. Whose dependency it is doesn't matter here: a package of another vendor's still shows its icon, though only yours are checked against [Packagist](#packagist) and [npm](#npm). Each worktree shows its own, as its branch may make it a different kind. repo-fix reads the same manifests, through `repo_tools.dependencies`, to decide what to publish.

After the path is what each repository has checked out: its branch, or `@` and the commit for a detached HEAD, such as `@3f2a1c9`. It's shown, never counted as needing attention; commits only a detached HEAD has are reported as 👻. The trunk is grey, so any other branch stands out. 🤖 **Claude working** follows it when a Claude Code session is busy there, or has work running in the background, as recorded by the [worktree-hooks](../../claude/worktree-hooks) plugin; repo-fix then leaves the directory alone. 💤 **repo-fix skips** follows it when the directory's `.config/ianf-repo-tools.toml` sets `skip-fix = true`, which repo-fix leaves alone too, while repo-list still reports what needs attention; see [Worktrees and integration](#worktrees-and-integration).

The last line totals them, listed or not, for when the list scrolls off the screen: `✘ 3 of 6 need attention`, or `✔ All 6 clean`, which is then the only line.

On a terminal the parent path is grey, the repository's name is bold, the trunk is grey and the problems are yellow. `NO_COLOR=1` turns colour off; `FORCE_COLOR=1` keeps it when piping.

### How it searches

It assumes repositories are not nested, so it stops descending at each one and never walks into `node_modules`, `vendor` and the like. A directory with a `devbox.json` is a project, and is reported if it is not a repository; any other directory, such as `work/`, is a group and is searched, whatever files it holds, such as a `go.work` shared by the repositories in it. So a directory is never taken for a project by mistake, and one meant to be a repository without a `devbox.json` needs `git init` by hand. Hidden directories and symlinks are skipped.

### Worktrees and integration

Each directory reports only on its own HEAD, and the main worktree also on every branch no worktree has checked out. So a repository's linked worktrees never repeat what its main worktree says about the branches they share, and each problem is listed where you'd fix it. The trunk is the repository's default branch, as [git-default-branch](../git-default-branch) tells it, never assumed to be `main`.

How a branch's work reaches the trunk is the integration, which each repository sets in its committed `.config/ianf-repo-tools.toml`, so its team shares it, as [repo-settings](../repo-settings) describes. Each worktree goes by its own copy, as it is on disk, so a branch can change its integration; the trunk's integration is the copy committed on the trunk:

```toml
#:schema https://raw.githubusercontent.com/ianflanagan1/repo-tools/main/schema/ianf-repo-tools.v2.json
version = 2                 # the version of this file's format: see schema/
integration = "direct"
skip-fix = false            # true: repo-fix leaves this worktree alone

[remotes.origin]
git-host = "github"            # where repo-fix publishes it, while it has no remote: github, bitbucket, or none to keep it here
visibility = "private"         # who can see it once published: public or private; not with none
```

There's no default, and no machine-wide setting, as a wrong guess would push or rewrite the wrong things. So repo-list and repo-fix ask, on the terminal, for the integration of each worktree whose copy sets none, one at a time once everything's been checked: the arrows pick an integration and Enter chooses it. The integration chosen is set in that worktree's copy, creating it if it's missing and keeping the rest of it as it was, and the worktree is then reported and fixed in that integration; commit the file to share it. Choosing skip, or running with no terminal to ask at, as an agent does, leaves it unset: it's reported as 🔧 and left alone by repo-fix, and asked about again next time. A copy whose integration is wrong isn't asked about, as the file needs fixing by hand.

| Integration | The trunk | Other branches and detached HEADs |
|---|---|---|
| `direct` | committed on, rebased onto its upstream, pushed | rebased onto the local trunk, never pushed; their work is reported as 🛬 until it's landed on the trunk |
| `pr-rebase` | only follows its upstream; commits on it are ⛔ | rebased onto the trunk on the remote, pushed with a lease, and given a draft pull request |
| `pr-merge` | the same | the trunk on the remote merged in, pushed, and given a draft pull request |

With PR integration a detached HEAD isn't caught up or pushed: it needs a branch first, and its commits are reported as 👻.

### Where origin is published

`[remotes.origin] git-host` says which git host a repository's origin is on: `github`, published with `github publish` under the account `gh` is logged in as, or `bitbucket`, with `bitbucket publish` in the `bitbucket.workspace` of your config. repo-fix publishes a repository with no remote there. `none` keeps the repository on this computer only: repo-fix never publishes it nor asks where to, and repo-list counts its having no remote as clean, showing 💻 in place of 🔌. As there are no pull requests without a remote, `none` needs `integration = "direct"`, and is reported as 🔧 with any other. Before it fixes anything, it asks on the terminal, as it asks for an integration, for the git host of each worktree with no remote whose copy names none, and sets the one chosen in that copy. With direct integration it also offers none, which keeps the repository local and stops the asking. Choosing skip, or running with no terminal to ask at, leaves it unpublished, and asks again next time. A directory with a devbox.json that repo-fix makes a repository is asked for its integration and then its git host before its first commit, so both go in with it.

`[remotes.origin] visibility` says who can see origin once it's published: `public`, anyone, or `private`, only those given access, which repo-fix publishes with `--private`. Once a worktree with no remote has a git host, chosen just now or set before, repo-fix asks who can see it, if its copy doesn't say, and sets the answer there. As with the git host, skip or no terminal leaves it unpublished and asks again next time, so nothing is published public without being asked. `none` can't have a visibility, and is reported as 🔧 with one.

Once origin is on GitHub or Bitbucket, the settings must still say both, as repo-list shows who can see it from them without asking the git host, and reports 🔧 when either is missing. repo-fix fills them in, in the worktree on the trunk: it asks who can see origin, offering first who the git host says can see it now, so a repository public by mistake isn't kept so without being asked, and sets that and the git host, from origin's URL. Skipping, or no terminal, leaves both unset, and asks again next time. The settings changed are committed and pushed as other work is. Origin on another git host or server needs neither.

repo-list checks origin against the settings, and reports 🧭 when origin is on another git host or server, there are remotes but no origin, a repository set to `none` has a remote, or, with `--fetch`, and so on every repo-fix, its git host says it's public where it's set private or the other way round, or can't say who can see it, such as when `gh` isn't logged in, so the check never lapses unseen.

Remotes are keyed by name so that a mirror could be named beside origin later without a new version of the file. Only `origin` can be set for now.

### Packagist

A repository whose `composer.json` names a package of your Packagist vendor's, `packagist.vendor` in the [config](#config), should be on Packagist, offering every version tag and the latest commit of every branch on `origin`. Which repositories those are is read from the repositories themselves, so there's nothing to configure as packages come and go. The check is [`packagist update`](#packagist-update-dir)'s. It needs the network, so it runs only with `--packagist`, and not for a repository whose fetch failed. A `composer.json` of `"type": "project"` is an app, not a package, so it isn't checked.

### npm

A repository whose `package.json` names a package in your npm scope, `npm.scope` in the [config](#config), and isn't `"private": true`, should be on npm with every version tag on `origin`, from the package's first version on npm. `private` is npm's own mark for what's never to be published, so a monorepo's root or an app stays out by saying so in its manifest, which it already does to stop an accidental `npm publish`. The check is [`npmjs wait`](#npmjs-wait-dir)'s. Like Packagist's it needs the network, so it runs only with `--npm`, and not for a repository whose fetch failed.

### Your packages

Each ecosystem has a flag: `--packagist` for Composer, `--npm` for npm, `--python` for Python, `--go` for Go and `--nix` for Nix flakes. `--dependencies` turns on every one, including any kind added later. For each kind chosen, on the trunk with direct integration:

- A package of yours with commits since its latest version tag, or with none yet, is 🔖. Only Composer, npm and Go packages count, as they reach their dependants by version tag; a Python package or a flake is pinned from git, so its commits reach them as they are. Commits that change nothing but lock files, counting Go's `go.mod` and `go.sum` as lock files, don't count: a package's lock file never reaches the projects that use it, and releasing for one would pass each upgrade on down the chain of dependants, and round any that pin each other forever.
- A project whose lock file (`composer.lock`, `package-lock.json`, `uv.lock`, Go's `go.mod` or `flake.lock`) holds a package of yours from another repository here at less than its latest is 🔗: below its highest version tag, or for a Python package or a flake pinned from a git branch, at a commit other than its trunk's upstream. One pinned to a tag or commit in `pyproject.toml` or `flake.nix` doesn't count, as no upgrade moves it. 🔗 only reports: repo-fix upgrades every lock file in full whatever the flags (see 📌 in [repo-fix](#repo-fix)), so after it a 🔗 is what that upgrade couldn't reach, such as a new major version the project's constraint excludes, which needs its manifest changed.

Yours means your Packagist vendor's, your npm scope's, for Python and Go any package another repository here pins, and any flake here.

### Usage

```
repo-list [-a|--all] [-f|--fetch] [--packagist] [--npm] [--python] [--go] [--nix] [--dependencies] [<path>]
```

`path` is a repository, or a directory to search; it defaults to the configured root, wherever you run it from. `-a` lists clean repositories too. `-f` runs `git fetch --all` in every repository first, eight at a time, so the behind counts are current. `--packagist` checks each package against Packagist, and `--npm` against npm; with `--python`, `--go` and `--nix` too, each also checks [your packages](#your-packages), and `--dependencies` does all five. Without `-f`, `--packagist`, `--npm` or `--dependencies`, nothing touches the network.

Exit status: 0 all clean, 1 something needs attention, 2 usage error.

## `repo-fix`

Fixes what repo-list reports, in one repository or in every one under a directory.

```
repo-fix [--no-ci-wait] [--packagist] [--npm] [--python] [--go] [--nix] [--dependencies] [<path>]
```

`path` is a repository, or a directory to search as repo-list does; it defaults to the configured root, wherever you run it from. Every repository is fetched first, once for all of its worktrees. Then each directory is fixed, a repository's worktrees one after another, the one that updates the trunk first: the one with it checked out, or else the main worktree. So the others catch up with the trunk as it now is, and if updating it fails, nothing is caught up with it.

Repositories go in name order, except that each one another pins as a dependency goes before it, and that one's own pinned dependencies before that, so each is pushed by the time its dependants' turn comes. A dependency is pinned when the dependant's lock file holds it at a version or commit: from a git source for Python; a `go.mod` requirement for Go, though not one a `replace` directive reads from a path; from Packagist or a VCS repository for Composer, though not one `composer.lock` reads from a path; from the registry or git for npm, though not `file:`, `link:`, `workspace:`, `portal:` or a path; an input of the root in `flake.lock` from git, GitHub, GitLab or SourceHut for Nix, though not one from a path, a tarball or the flake registry. One read from a path counts for neither the order nor the 🐍, 🐹 or ⛄, since its dependants see it as it is on disk. A flake's inputs' own inputs are locked from their `flake.lock`, so the order matters there too: a flake upgraded before the flake it pins has upgraded gets nothing new from further down. That way a dependant's lock file can upgrade to what its dependencies just pushed, released and published: a dependant is checked again once a repository it pins has been fixed. Repositories that depend on each other, directly or through others, are said to, and keep their name order among themselves. A dependant is fixed even when its dependency's fix failed, as its own work may have nothing to do with it.

In each:

| Problem | Fix |
|---|---|
| 📝 uncommitted files | Claude Code's `/ianf-commit` skill, run headless (`claude --print /ianf-commit`) |
| 🔌 no remote | `github publish` or `bitbucket publish`, for the git host `[remotes.origin]` names in `.config/ianf-repo-tools.toml`, asked for when it names none, and not at all for `none`; public, or private with `--private`, as its `visibility` says, which is asked for when it's left out (see [Where origin is published](#where-origin-is-published)); waiting for CI unless `--no-ci-wait` |
| 📧 private email | before publishing or pushing: the branch checked out has its commits on no remote that show a private email rewritten, by a rebase from the oldest of them, to show the author git commits as now, keeping their author dates; others' commits among them keep their authors. Where git itself commits as a private email, another branch shows one, or a merge is among the commits, it's left for you, and nothing in the directory is published or pushed |
| 📥 behind | fast-forwarded to the upstream, whether the branch is checked out or not; with direct integration, a trunk checked out here with commits of its own has them rebased onto the upstream |
| 🔄 behind its base | rebased onto it, or with `pr-merge` integration the base merged in; one that stops at a conflict is undone |
| 📤 unpushed | pushed to the upstream, with a lease after a rebase with `pr-rebase` integration; a branch with none is pushed to the only remote and tracks it |
| 🔃 no pull request | opened as a draft, through `gh` on GitHub or the API on Bitbucket, whose token then needs `write:pullrequest:bitbucket` |
| 📌 *n* upgrades for *lock file* | for `composer.lock`, `package-lock.json`, `uv.lock`, Go's `go.mod`, unless a `go.work` (or a symlink to one) beside it builds from local modules instead, and `flake.lock`, at the top of the repository, on the trunk with direct integration only, once it's level with its upstream: every package upgraded as far as the manifest's constraints allow, with `composer update --no-install --no-scripts`, `npm update --package-lock-only --ignore-scripts`, `uv lock --upgrade`, `go get -u -t ./...`, which asks the repository of each Go module here directly, through `GONOPROXY`, as the module proxy can lag a release, or `nix flake update`, which moves every input, `nixpkgs` too. Then what the lock files hold is installed, as below, and the project's `check` task run, if it has one. If either fails, the lock files go back as they were, and so does what's installed. Otherwise they're committed together, with Go's `go.sum`, as "Upgrade the locked dependencies", listing each upgrade, and pushed. Whether there's anything to upgrade comes from a dry run: Composer's and uv's own, npm's upgrade of copies of `package.json` and `package-lock.json`, Go's of copies of `go.mod` and `go.sum`, through `-modfile`, and Nix's writing the lock file it would to a scratch directory, through `--output-lock-file`. Each tool runs in the project's devbox, but for Nix, which devbox itself runs on, so is the machine's own, with flakes turned on whatever its config says: a lock file on the trunk with no `devbox.json`, other than a `flake.lock`, is reported as 📌 no devbox.json to run *tool* in, and one whose dry run fails as 📌 *lock file* check failed, followed by the last line the tool wrote, such as Go's saying the upgrade needs a newer Go than the devbox pins |
| 📌 *dependencies* behind *lock file* | in any worktree, dependencies that were installed but differ from what the lock file holds, as after a fast-forward brought in an upgrade made elsewhere: `composer install`, `npm ci` or `uv sync --frozen`, in the project's devbox, running the packages' own scripts. `vendor` and `node_modules` are compared with the lock file by what Composer and npm record there of what they installed, and `.venv` by `uv sync --check`. Dependencies never installed are left so. Go and Nix have nothing of their own to fall behind, as Go's module cache and the Nix store are shared, and fill as each project builds; after an upgrade, `go mod download` or `nix flake archive` fills them |
| 📁 not a git repository | `git init`, asked for its integration, git host and visibility, then committed and published. A 📂 project holding repositories is left alone |
| 🔖 *n* commits since *version* | with a package flag, on the trunk with direct integration, once pushed: `github release <dir> patch`, or `bitbucket release` for a repository on Bitbucket, which tags `HEAD` as the next patch version, v0.0.1 for a package never released, and pushes the tag. Releasing comes before Packagist and npm are told, so a package new to npm has the version tag `npmjs publish` needs. Minor and major versions are yours to release |
| 🐘 Packagist | with `--packagist` only, after releasing: `packagist publish`, which also adds a missing webhook, then `packagist update`, which waits until Packagist has what was pushed |
| 🔴 npm | with `--npm` only, after releasing: for a package not on npm, `npmjs publish`, which needs your terminal for npm's one-time passwords and a version tag at `HEAD`; then `npmjs wait`, which waits until the package's publish workflow has published every version tag |

Everything but writing the commits is deterministic. The commit step is checked before and after: it doesn't start during a merge, rebase, cherry-pick or revert, or on the trunk with PR integration, and it counts as done only if the work tree is then clean, on the same branch or detached HEAD, with the earlier commits untouched. It judges by git's state, not by what Claude says, because a skill that fails to load still ends in success with nothing done. If the commit step fails, nothing else happens in that repository.

Nothing is forced, except a branch rebased with `pr-rebase` integration, pushed `--force-with-lease --force-if-includes`, which git refuses if its upstream has commits never fetched here. A branch both behind and unpushed has diverged and is left alone, but for the trunk with direct integration; so are stashes. Any rebase or merge that stops at a conflict is undone and left for you, such as HEAD's catching up when repo-list reported ⚡. A repository whose fetch failed is neither pushed nor pulled. A directory where a Claude Code session is busy is left alone entirely, except by the session running repo-fix itself.

Each repository it changed is listed with what was done, then it ends with repo-list's report of what's left:

```
$ repo-fix
blog
  … Committing with Claude Code's /ianf-commit, which can take a few minutes
  ✔ Committed a1b2c3d Add the draft about devbox
  ✔ Pushed main to origin
work/website
  ✘ Not syncing main: it has diverged from origin/main

work/website  main  ✘ 📤 1 unpushed on main  📥 2 behind on main

✘ 1 of 3 need attention
```

A step that can take a while, such as committing with Claude, publishing and waiting for CI, or waiting for Packagist or npm, says so in grey, with `…`, before it starts, so a long wait isn't silent.

On a terminal what was done is coloured as repo-list colours its report, with what failed in yellow and the details under it, such as what Claude said, in grey.

Packagist is checked again after pushing, since whatever was pushed is new to it. The Packagist step is skipped when committing or publishing to GitHub failed, and `packagist update` when `packagist publish` failed. npm is the same: `npmjs wait` is skipped when `npmjs publish` failed.

It needs `claude` on the PATH, logged in, and the commit skill at `~/.claude/skills/ianf-commit`. The skill's files may be symlinks into another repository; repo-fix lets Claude read wherever they lead.

Exit status: 0 all clean afterwards, 1 something still needs attention, 2 usage error.

## Setup

Once per machine:

```sh
cd ~/projects/cli/repo-tools
devbox run -- task setup
```

That runs `uv sync`, which builds `.venv` with these tools and cli-kit and git-default-branch, from their clones beside this one (`../cli-kit`, `../git-default-branch`), installed, then links each command into `~/.local/bin`, or `$XDG_BIN_HOME`. It says so if that directory isn't on your PATH, or if another command of the same name comes first. Run it again after moving the worktree.

The commands in `.venv/bin` are console scripts pointing at the Python devbox pins, so they start without devbox, which is slower and prints its own error line whenever a command fails. cli-kit puts this directory's devbox packages, such as `gh`, first on the PATH for the programs a command runs. After pulling changes, here or in cli-kit, run `devbox run -- uv sync` to bring `.venv` up to date.

### Config

Setup also copies `config.example.toml` to `config.toml`, if you have none, for your own settings. Git ignores `config.toml`, as a PHP project's `.env`, so the repository holds no one's personal settings. Every setting is required, and the commands that read them stop when one is missing:

| Setting | To set none | What for |
|---|---|---|
| `root` | | where repo-list and repo-fix look when given no directory |
| `packagist.vendor` | `""` | whose packages `--packagist` checks; `--packagist` or `--dependencies` without it is a usage error |
| `npm.scope` | `""` | whose packages `--npm` checks, such as `@me`; `--npm` or `--dependencies` without it is a usage error |
| `bitbucket.workspace` | `""` | the workspace `bitbucket publish` creates repos in, and a bare repo name is in |
| `email.private` | `[]` | emails of yours, such as a personal address, that no pushed commit should show; repo-list reports, and repo-fix rewrites, commits on no remote that show one, and reports a repository where git commits as one |
| `email.check-bitbucket` | | whether a repository whose `.config/ianf-repo-tools.toml` puts origin on Bitbucket is checked for `email.private`; Bitbucket has no address that hides yours, as GitHub's noreply one does, so `false` suits committing there as one of them on purpose |
| `description.provider` | `"none"` | who writes a new GitHub or Bitbucket repo's description when its manifest has none: `claude`, through Claude Code signed in as you; `openai`, `gemini` or `mistral`, through their APIs with a key from your credential store, which the first use says how to store; or `none` |

### GitHub

```sh
devbox run -- gh config set git_protocol ssh   # push over your existing SSH key
```

`git_protocol` is saved in `gh`'s own config, which every `gh` on the machine shares; skip it if `devbox run -- gh config get git_protocol` already prints `ssh`.

### Log gh in with a limited token

Create a **classic** token at <https://github.com/settings/tokens>:

| Scope | Needed for |
|---|---|
| `public_repo` | creating public repos and pushing to them |
| `repo` | instead of `public_repo`, only if you'll publish private repos |
| `workflow` | pushing `.github/workflows/` files |
| `read:org` | nothing here; `gh auth login` refuses tokens without it. Read-only. |
| `admin:repo_hook` | adding the Packagist webhook |

Leave out `delete_repo`: that goes in its own token, below.

Log in, pasting the token at the hidden prompt so it never appears on screen:

```sh
read -rsp 'GitHub token: ' token && echo && printf '%s\n' "$token" | devbox run -- gh auth login --with-token; unset token
devbox run -- gh auth status
```

`gh` keeps the token in the system credential store, so you log in again only when it expires or you replace it.

### Store the delete token

Only if you'll use `github delete`. Create a second classic token with only the `delete_repo` scope, and store it under your GitHub username. Until it's stored, `github delete` stops and prints the command that stores it on your system.

On macOS that command trusts no app with the token (`-T ''`), so each time `github delete` reads it, macOS asks for your login password. Choose **Allow**, never **Always Allow**, which would remove that check. The Secret Service keyring on Linux doesn't ask on each read, so there the typed confirmation is the only check.

### Bitbucket

Only if you'll use `bitbucket`. It needs two things from your Atlassian account:

1. **Your SSH key** on Bitbucket, at *Personal settings → SSH keys*, so `git push` reaches `git@bitbucket.org`. `ssh -T git@bitbucket.org` says whether it does.
2. **An API token with scopes**, at <https://id.atlassian.com/manage-profile/security/api-tokens>: choose *Create API token with scopes*, then Bitbucket, then only these:

   | Scope | Needed for |
   |---|---|
   | `read:repository:bitbucket` | reading repos and commits |
   | `admin:repository:bitbucket` | creating and renaming repos, and turning Pipelines on |
   | `read:pullrequest:bitbucket` | `merged` |
   | `read:pipeline:bitbucket` | waiting for pipelines, `environments` and `deployments` |

   Store it under the email you sign in to Atlassian with. The first command that needs it stops and prints the command that stores it on your system. App passwords no longer work, and Jira's unscoped token isn't accepted.

For `bitbucket delete`, create a second token with only `delete:repository:bitbucket`; `bitbucket delete` likewise says how to store it, on macOS so the keychain asks for your password on each read.

### Store the Packagist API tokens

Only if you'll use `packagist`. Sign in at <https://packagist.org> with GitHub; your first submission claims your vendor name. Your profile page has two tokens:

| Token | Used for | Why that one |
|---|---|---|
| Main | submitting a new package, and `github rename` | Only the main token can create packages or change their repository URL. It stays in your credential store. |
| Safe | the webhook secret, and `packagist update` | The secret is stored on GitHub. The safe token can only trigger package updates, so it does little harm if it leaks. |

Store both under your Packagist **username**, which can differ from your vendor name. A command that needs one that isn't stored stops and prints the command that stores it on your system, which prompts for the token so it never lands in your shell history.

Tokens are only ever held in memory: never put on a command line or written to a file.

### Log in to npm

Only if you'll use `npmjs`. Turn on two-factor authentication for your npm account, which `npm trust` needs, then in a package's directory run `devbox run -- npm login`. npm keeps the login in `~/.npmrc`, so every package's devbox shares it.

## Guarding delete

When an agent such as Claude Code may run these commands, each check stops a different thing:

- **Typed confirmation** reads the terminal itself, not stdin, so piping `yes` in doesn't answer it, and an agent's shell has no terminal, so the command stops. It stops accidents, not a determined agent: tools like `script` and `expect` can supply a terminal.
- **A deny rule** in Claude Code's settings, such as `"Bash(github delete*)"` (and `"Bash(github archive*)"`, if agents shouldn't archive either), stops the agent running it by the usual name. It matches command prefixes, so it stops accidents too.
- **The keychain prompt** (macOS) is the check an agent can't pass: only you can type your login password. If it appears when you didn't run `github delete`, deny it.
- **The separate token** means nothing else on the machine holds the `delete_repo` scope, so getting around the command doesn't help.

## How it fits together

```
src/
├── repo_tools/
│   ├── git_host_api.py          the interface every git host's delivery data is read through
│   ├── git_host_commands.py the delivery commands, written once against it
│   ├── clone.py          a local clone's origin, and pushing from it, on any git host
│   ├── versions.py       version tags, and the next one at each level
│   ├── manifest.py       a project's description and Composer package name
│   ├── dependencies.py   which kinds of dependency a project is, and what it pins, read from
│   │                     its manifests and lock files
│   ├── github/
│   │   ├── api.py        GitHub operations, also called by packagist
│   │   ├── git_host_api.py      GitHub's GitHostApi
│   │   └── commands/     publish.py, release.py, rename.py, archive.py, delete.py
│   ├── bitbucket/
│   │   ├── api.py        Bitbucket Cloud's REST API
│   │   ├── git_host_api.py      Bitbucket's GitHostApi
│   │   └── commands/     publish.py, release.py, rename.py, delete.py
│   ├── packagist/
│   │   ├── api.py        Packagist operations, also called by repo-list
│   │   └── commands/     publish.py, update.py
│   └── npmjs/
│       ├── api.py        npm operations, through each package's devbox
│       └── commands/     publish.py, wait.py
└── repo_list/
    ├── scan.py           finding repositories, where each stands among its worktrees, and
    │                     running the plugins' checks of each
    ├── integration.py    the integrations: what each directory reports about its branches,
    │                     what repo-fix does about it, and in what order; pure
    ├── fix_order.py      the order repo-fix takes repositories in, dependencies first; pure
    ├── ecosystems.py     each ecosystem: its flag, which of its packages are yours, releasing
    │                     one, upgrading a lock file and installing what that holds
    ├── agents.py         whether a Claude Code session is busy in a directory
    ├── remote_repos.py          GitHub and Bitbucket: a repo's visibility, and its pull requests
    ├── git_hosts.py         the git hosts origin can be published on, and which a URL is on; pure
    ├── ask_integration.py, ask_git_host.py
    │                     asking on the terminal for an unset integration, or git host and visibility
    ├── plugin.py         what a plugin is, and the stages repo-fix runs fixes in
    ├── plugins/          init, publish, uncommitted, private_email, sync, proposal, detached,
    │                     stashes, lock, dependants, release, dependency, packagist, npm
    ├── git.py
    ├── report.py
    ├── config.py
    └── fix.py            repo-fix: running the plugins' fixes, stage by stage
```

Everything repo-list reports, other than a failed fetch or git failing to read a repository, is found by a plugin, and everything repo-fix does is a plugin's fix. To add one, add a module to `plugins/` with a class following `Plugin` in `plugin.py`, whose problems each `describe()` themselves, and list it in `plugins/__init__.py`, in the order its problems should be shown. Its `stage` sets when its fix runs.

An ecosystem is a member of `Ecosystem` in `repo_tools/dependencies.py`. Adding one fails the type check at each `match` in `ecosystems.py` and `plugins/__init__.py` until it says what the new kind's flag, lock file, upgrade, dry-run and install commands and registry are; it then has its own flag, and `--dependencies` includes it.

To read something new from every git host, add an abstract method to `GitHostApi` in `git_host_api.py`, implement it in each git host's `git_host_api.py`, and state it in `tests/repo_tools/test_git_host_api_contract.py`, which runs every test against every git host. A git host left without it fails as soon as it's made. Adding a git host is a subclass of `GitHostApi` and a fake for it in that test, and, for repo-fix to publish there, a member of `GitHost` in `repo_list/git_hosts.py`, which fails the type check at each `match` on it until it's given its name, domain and command, and the schema's `git-host` enum, which `tests/repo_list/test_schema.py` holds to it.

To add a command to `github`, `bitbucket`, `packagist` or `npmjs`, add a module to the service's `commands/` with a `register(subparsers)` function, and list it in that service's `__main__.py`. Put GitHub or Packagist calls another command might need in its `api.py`, and call them from there rather than running the other command. What's the same on every git host, such as git and version tags, goes in the modules beside the services, not in one service's.

## Development

The tools, tasks and their settings come from python-preset-ianf-strict-2, which `pyproject.toml` takes as a dev dependency and `devbox.json` includes, both pinned to its release tag on GitHub.

Before each commit the hook runs `task pre-commit`: it applies ruff's fixes and formatting, then runs ruff, basedpyright, vulture, `uv audit` and the unit tests, and adds the fixers' changes to the commit. Stage everything first (`git add -A`): the hook refuses a commit that leaves changes unstaged or files untracked. `devbox run -- task check` is CI's version: it changes nothing, fails where a fixer would change a file, and runs the integration tests too. `devbox run -- task --list` lists the rest.

`tests/repo_tools` and `tests/repo_list` are kept apart because repo-list's `conftest.py` has autouse fixtures, which point HOME at a temporary directory and fake Packagist and npm. Tests use `--import-mode=importlib`, so test files in the two directories can share names. Share test helpers through fixtures in `conftest.py`, not by importing it; the fakes those fixtures put in place live in the packages, in `repo_list.sample_projects` and `repo_tools.bitbucket.memory_workspace`, so that tests can import their types.

To run parallel Claude Code sessions, each in its own worktree, start each with `task pool:start` from the repository root. That needs the pool-worktrees repository cloned at `~/projects/go/pool-worktrees`; the other tasks work without it. A pool worktree copies the main worktree's `config.toml`. `task setup` links the commands only in the main worktree, never in a pool worktree.
