import json
import shutil
import tempfile
from pathlib import Path

from braid import ui
from braid.domain import config
from braid.errors import BraidError
from braid.plugins.base import Source
from braid.run import run

api = 1
UNREACHABLE = "gh could not reach GitHub or is not logged in here — gh auth status says which, gh auth login if it is the login"
THE_ISSUE = "gh is working, so this is about the issue itself: it does not exist, belongs to another repository, or this account cannot see it"


class GitHub(Source):
    """A feature is its parent issue, named by number; its slices are the open sub-issues and its plan is in the parent's body."""

    def slices(self, feature: str) -> list[str]:
        parent = _parent(feature)
        nodes = json.loads(_gh(f"read the sub-issues of #{parent}", "issue", "view", parent, "--json", "subIssues"))["subIssues"]["nodes"]
        opened = [str(node["number"]) for node in nodes if node["state"] == "OPEN"]

        label = config.load(Path.cwd()).entries.get("source.launchable_label")
        if not label:
            return opened
        launchable: list[str] = []
        withdrawn: list[str] = []
        for number in opened:
            labels = json.loads(_gh(f"read the labels of #{number}", "issue", "view", number, "--json", "labels"))["labels"]
            if label.winner.value in [each["name"] for each in labels]:
                launchable.append(number)
            else:
                withdrawn.append(f"#{number}")

        if withdrawn:
            ui.result(f"open sub-issues of #{parent} that are not slices, without the label '{label.winner.value}': {', '.join(withdrawn)}")
        return launchable

    def read(self, feature: str, slice_id: str) -> str:
        issue = json.loads(_gh(f"read issue #{slice_id}", "issue", "view", slice_id, "--json", "number,title,body,url"))
        # The title as its heading, as a person opening the issue sees it; the braid block is still the first fence.
        return f"# {issue['title']}\n\n{issue['url']}\n\n---\n\n{issue['body'] or ''}"

    def plan(self, feature: str) -> str:
        parent = _parent(feature)
        return json.loads(_gh(f"read the plan in #{parent}", "issue", "view", parent, "--json", "body"))["body"] or ""

    def write_plan(self, feature: str, text: str) -> str:
        parent = _parent(feature)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md") as body:
            body.write(text)
            body.flush()
            _gh(f"write the plan into #{parent}", "issue", "edit", parent, "--body-file", body.name)
        return f"#{parent}"


def _parent(feature: str) -> str:
    number = feature.lstrip("#")
    if not number.isdigit():
        raise BraidError(f"with source = github a feature is its parent issue's number, not '{feature}'")
    return number


def _gh(doing: str, *args: str) -> str:
    if shutil.which("gh") is None:
        raise BraidError(f"could not {doing}: the gh CLI is not installed, and source = github needs it")
    try:
        return run("gh", *args)
    except BraidError as e:
        failure = e

    # Asked only after a failure: "could not read" alone is the same sentence for four remedies.
    try:
        run("gh", "auth", "status")
    except BraidError:
        raise BraidError(f"could not {doing}: {UNREACHABLE}", failure.stderr) from None
    raise BraidError(f"could not {doing}: {THE_ISSUE}", failure.stderr)
