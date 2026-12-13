"""A Bitbucket workspace held in memory, for the commands' tests to stand in for the API client
that api.connect returns: its repositories and their pipelines, as the commands see them. Only
test code builds one."""

from typing import final


@final
class FakeBitbucket:
    """Bitbucket's repos and pipelines, as the commands see them through the API client."""

    def __init__(self) -> None:
        self.repos: dict[str, dict[str, object]] = {}
        self.created: list[tuple[str, bool, str, str | None]] = []
        self.renamed: list[tuple[str, str]] = []
        self.deleted: list[str] = []
        self.pipelines_on: set[str] = set()
        self.pipeline_result = "SUCCESSFUL"
        self.pipeline_runs = True
        self.redirects: dict[str, str] = {}

    def repository(self, repo: str) -> dict[str, object] | None:
        repo = self.redirects.get(repo, repo)
        return self.repos.get(repo)

    def create(self, repo: str, *, private: bool, description: str, project: str | None) -> None:
        self.created.append((repo, private, description, project))
        self.repos[repo] = {"full_name": repo, "is_private": private}

    def rename(self, repo: str, new_name: str) -> str:
        new = f"{repo.split('/', maxsplit=1)[0]}/{new_name.lower()}"
        self.renamed.append((repo, new_name))
        self.repos[new] = {**self.repos.pop(repo), "full_name": new}
        self.redirects[repo] = new
        return new

    def delete(self, repo: str) -> None:
        self.deleted.append(repo)

    def pipelines_enabled(self, repo: str) -> bool:
        return repo in self.pipelines_on

    def enable_pipelines(self, repo: str) -> None:
        self.pipelines_on.add(repo)

    def pipeline_for(self, _repo: str, _commit: str) -> dict[str, object] | None:
        if not self.pipeline_runs:
            return None
        return {"uuid": "{p}", "build_number": 7, "state": {"name": "IN_PROGRESS"}}

    def pipeline(self, _repo: str, uuid: str) -> dict[str, object]:
        return {
            "uuid": uuid,
            "build_number": 7,
            "state": {"name": "COMPLETED", "result": {"name": self.pipeline_result}},
        }

    @staticmethod
    def failed_step_log(_repo: str, _pipeline: str) -> str:
        return "step 1\nboom\n"
