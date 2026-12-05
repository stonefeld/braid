from pathlib import Path

from braid import BraidError
from braid.plugins import Source

api = 1
NAME = Path(__file__).parent.name


# Every member, required and optional, is documented in braid/plugins/__init__.py.
class Plugin(Source):
    def slices(self, feature: str) -> list[str]:
        raise BraidError(f"source {NAME} cannot list slices yet — write slices in {__file__}")

    def read(self, feature: str, slice_id: str) -> str:
        raise BraidError(f"source {NAME} cannot read slices yet — write read in {__file__}")
