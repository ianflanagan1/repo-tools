"""GitHub operations, through gh, for the github commands and other services' commands."""

import json
import re
from dataclasses import dataclass

from cli_kit.outcome import Failure, Precondition
from cli_kit.proc import output, run, succeeds

from repo_tools.loose import array, json_value, table

DESCRIPTION_MAX_LENGTH = 350  # characters; GitHub refuses a longer repo description


@dataclass(frozen=True)
class Details:
    """What `github view` shows of a repo. visibility is public, private or internal."""

    description: str
    visibility: str
    topics: tuple[str, ...]


def current_user() -> str:
    """The login of the account gh is logged in as."""
    return output("gh", "api", "user", "--jq", ".login")


def full_name(name: str) -> str:
    """owner/name for a repo given as owner/name, or as a name owned by the current user."""
    return name if "/" in name else f"{current_user()}/{name}"


def exists(repo: str) -> bool:
    return succeeds("gh", "repo", "view", repo)


def visibility(repo: str) -> str:
    """public, private or internal."""
    jq = ".visibility | ascii_downcase"
    return output("gh", "repo", "view", repo, "--json", "visibility", "--jq", jq)


def details(repo: str) -> Details:
    fields = "description,visibility,repositoryTopics"
    return parse_details(output("gh", "repo", "view", repo, "--json", fields))


def parse_details(text: str) -> Details:
    """Details from gh's JSON, which gives no topics as null and visibility in capitals."""
    fields = table(json_value(text))
    description = fields.get("description") or ""
    visibility = fields.get("visibility")
    if not isinstance(description, str) or not isinstance(visibility, str):
        msg = "gh's answer has no description or visibility."
        raise Failure(msg)
    return Details(
        description,
        visibility.lower(),
        tuple(str(table(topic)["name"]) for topic in array(fields.get("repositoryTopics"))),
    )


def edit(repo: str, description: str | None, add_topics: tuple[str, ...]) -> None:
    """Sets the description, unless it's None, and adds the topics. Nothing else is changed."""
    command = ["gh", "repo", "edit", repo]
    if description is not None:
        command += ["--description", description]
    for topic in add_topics:
        command += ["--add-topic", topic]
    _ = output(*command)


def set_visibility(repo: str, visibility: str) -> None:
    """Makes the repo public or private, accepting what GitHub warns that costs, such as stars."""
    _ = output(
        "gh",
        "repo",
        "edit",
        repo,
        "--visibility",
        visibility,
        "--accept-visibility-change-consequences",
    )


def create(repo: str, visibility: str, description: str) -> None:
    run("gh", "repo", "create", repo, f"--{visibility}", "--description", description)


def is_archived(repo: str) -> bool:
    return (
        output("gh", "repo", "view", repo, "--json", "isArchived", "--jq", ".isArchived") == "true"
    )


def archive(repo: str) -> None:
    _ = output("gh", "repo", "archive", repo, "--yes")


def delete(repo: str, token: str) -> None:
    """Deletes the repo, using token, which needs the delete_repo scope, instead of gh's login.

    The token reaches gh through its environment, so it never appears on a command line.
    """
    _ = output("gh", "repo", "delete", repo, "--yes", env={"GH_TOKEN": token})


def release_exists(repo: str, tag: str) -> bool:
    return succeeds("gh", "release", "view", tag, "--repo", repo)


def create_release(repo: str, tag: str) -> None:
    """Creates the GitHub release of an existing tag, with notes generated from its commits."""
    _ = output("gh", "release", "create", tag, "--repo", repo, "--verify-tag", "--generate-notes")


def current_name(repo: str) -> str | None:
    """The owner/name the repo goes by now, following GitHub's redirect from a name it was
    renamed from; None when gh can't see it."""
    command = ("gh", "api", f"repos/{repo}", "--jq", ".full_name")
    return output(*command) if succeeds(*command) else None


def rename(repo: str, new_name: str) -> None:
    """Renames the repo, keeping its owner. GitHub redirects the old name until a repo takes it."""
    _ = output("gh", "repo", "rename", new_name, "--repo", repo, "--yes")


def ssh_url(repo: str) -> str:
    return f"git@github.com:{repo}.git"


def renamed_url(url: str, repo: str) -> str:
    """The GitHub remote URL url, in the same SSH or HTTPS form, naming repo instead."""
    return re.sub(r"(github\.com[:/]).+?((?:\.git)?)$", rf"\g<1>{repo}\g<2>", url)


def repo_from_url(url: str) -> str:
    """The owner/name of a GitHub remote URL, in SSH or HTTPS form."""
    match = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    if not match:
        raise Precondition(f"{url} is not a GitHub repo.")
    return match.group(1)


def hook_urls(repo: str) -> list[str]:
    """The URLs the repo's webhooks call."""
    return output("gh", "api", f"repos/{repo}/hooks", "--jq", ".[].config.url").splitlines()


def add_hook(repo: str, url: str, secret: str) -> None:
    """Adds a webhook calling url with JSON on each push. The secret is sent on stdin."""
    hook = {
        "name": "web",
        "active": True,
        "events": ["push"],
        "config": {"url": url, "content_type": "json", "secret": secret},
    }
    try:
        _ = output(
            "gh",
            "api",
            f"repos/{repo}/hooks",
            "--method",
            "POST",
            "--input",
            "-",
            stdin=json.dumps(hook),
        )
    except Failure:
        raise Failure(
            "Couldn't add the webhook.", "The gh token needs the admin:repo_hook scope."
        ) from None


def open_pull_requests(repo: str, branch: str) -> int:
    """How many open pull requests the repo has from branch."""
    jq = "length"
    command = ("gh", "pr", "list", "--repo", repo, "--head", branch, "--state", "open")
    return int(output(*command, "--json", "number", "--jq", jq))


def create_draft_pull_request(repo: str, branch: str, base: str, title: str, body: str) -> str:
    """Opens a draft pull request from branch into base, and returns its URL."""
    command = ("gh", "pr", "create", "--repo", repo, "--draft", "--base", base, "--head", branch)
    return output(*command, "--title", title, "--body", body).splitlines()[-1]
