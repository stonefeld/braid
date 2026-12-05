from pathlib import Path
from typing import Optional

from braid import BraidError
from braid.run import git


def primary_checkout(cwd: Optional[Path] = None) -> Optional[Path]:
    here = cwd or Path.cwd()
    try:
        common = git("rev-parse", "--git-common-dir", cwd=here)
    except BraidError:
        return None
    return (here / common).resolve().parent
