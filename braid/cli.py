from __future__ import annotations

import difflib

from braid import BraidError, commands, ui


def main(argv: list[str]) -> int:
    name = argv[0] if argv else "help"
    name = "help" if name in ("-h", "--help") else name
    try:
        known = commands.registry()
        if name not in known:
            close = difflib.get_close_matches(name, known, n=1)
            hint = f"did you mean '{close[0]}'?" if close else "see braid help"
            raise BraidError(f"unknown command '{name}' — {hint}")
        return known[name].run(argv[1:]) or 0
    except BraidError as e:
        ui.error(str(e))
        return 1
