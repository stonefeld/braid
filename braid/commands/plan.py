from pathlib import Path

from braid import ui
from braid.domain import config, plan
from braid.domain.feature import remember
from braid.domain.slice import parse
from braid.errors import BraidError
from braid.plugins.base import Source
from braid.plugins.loader import plugin
from braid.run import git

summary = "derive the feature's waves from its slices and write its plan; --check writes nothing"
USAGE = "usage: braid plan <feature> [--check]"


def run(args: list[str]) -> None:
    check = "--check" in args
    rest = [arg for arg in args if arg != "--check"]
    if len(rest) != 1 or rest[0].startswith("-"):
        raise BraidError(USAGE)
    feature = rest[0]

    # Every slice is read here, so a source that cannot be read fails the plan rather than a wave (ADR 0006).
    source = plugin(Source, config.load(Path.cwd()).get("source"))
    ids = source.slices(feature)
    if not ids:
        raise BraidError(f"no slices in feature '{feature}'")
    planned = plan.waves([parse(slice_id, source.read(feature, slice_id)) for slice_id in ids])
    for line in plan.lines(planned):
        ui.result(line)

    if not check:
        where = source.write_plan(feature, plan.document(source.plan(feature), feature, planned))
        remember(Path(git("rev-parse", "--show-toplevel")), feature)
        ui.result(f"wrote the plan to {where}")
