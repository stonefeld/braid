from pathlib import Path

from braid.errors import BraidError
from braid.plugins.base import Source

api = 1
NAME = Path(__file__).parent.name


# Every member, required and optional, is documented in braid/plugins/__init__.py.
class Plugin(Source):
    def slices(self, feature: str) -> list[str]:
        raise BraidError(f"source {NAME} cannot list slices yet — write slices in {__file__}")

    def read(self, feature: str, slice_id: str) -> str:
        raise BraidError(f"source {NAME} cannot read slices yet — write read in {__file__}")

    def plan(self, feature: str) -> str:
        raise BraidError(f"source {NAME} cannot read a plan yet — write plan in {__file__}")

    def write_plan(self, feature: str, text: str) -> str:
        raise BraidError(f"source {NAME} cannot write a plan yet — write write_plan in {__file__}")
