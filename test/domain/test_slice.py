import unittest

from braid.domain.slice import Slice, heading, parse
from braid.errors import BraidError

WELL_FORMED = """# Add the OAuth callback

```braid
complexity: high
setup: yes
blocked-by: 280, 281
```

## What to build

Build it.

## Blocked by

- #280 the session store
- #281 the token service
"""


def block(*lines: str) -> str:
    return "```braid\n" + "".join(line + "\n" for line in lines) + "```\n"


class Block(unittest.TestCase):
    def fails(self, text: str, message: str) -> None:
        with self.assertRaisesRegex(BraidError, message):
            parse("s", text)

    def test_a_well_formed_slice(self) -> None:
        self.assertEqual(parse("s", WELL_FORMED), Slice("s", "high", True, ("280", "281")))

    def test_crlf_parses_the_same_as_lf(self) -> None:
        self.assertEqual(parse("s", WELL_FORMED.replace("\n", "\r\n")), parse("s", WELL_FORMED))

    def test_prose_above_the_block_does_not_win(self) -> None:
        text = "This slice needs setup: yes for redis, and complexity: high.\n\n" + block("complexity: low", "setup: no")
        self.assertEqual(parse("s", text), Slice("s", "low", False, ()))

    def test_only_the_first_fence_is_read(self) -> None:
        text = block("complexity: low", "setup: no") + "\n## Notes\n\nOther slices write:\n\n" + block("setup: yes")
        self.assertFalse(parse("s", text).setup)

    def test_keys_ignore_case_and_spaces_and_comments(self) -> None:
        self.assertEqual(parse("s", block("# a note", "Complexity : low", "SETUP: No")), Slice("s", "low", False, ()))

    def test_multi_value_and_hash_ids(self) -> None:
        self.assertEqual(parse("s", block("complexity: low", "setup: no", "blocked-by: #12 #13, 14")).blocked_by, ("12", "13", "14"))

    def test_no_block_is_an_error(self) -> None:
        self.fails("# Just a title\n\nSome prose.\n", r"s: no ```braid block")

    def test_a_misspelt_key_is_an_error_not_an_absence(self) -> None:
        self.fails(block("complexity: low", "setups: no"), r"s: unknown key 'setups' in its braid block — did you mean 'setup'\?")

    def test_a_repeated_key_is_an_error(self) -> None:
        self.fails(block("complexity: low", "setup: no", "setup: yes"), "'setup' appears twice")

    def test_a_line_that_is_not_a_field_is_an_error(self) -> None:
        self.fails(block("complexity: low", "setup no"), "'setup no' is not 'key: value'")

    def test_setup_and_complexity_are_required(self) -> None:
        self.fails(block("complexity: low"), "setup is required")
        self.fails(block("setup: no"), "complexity is required")

    def test_values_outside_their_type_are_errors(self) -> None:
        self.fails(block("complexity: enormous", "setup: no"), "expected low, standard or high")
        self.fails(block("complexity: low", "setup: maybe"), "expected yes or no")


class BlockedBy(unittest.TestCase):
    def test_the_two_copies_agreeing_is_fine(self) -> None:
        text = block("complexity: low", "setup: no", "blocked-by: 12, 13") + "\n## Blocked by\n#13, #12\n"
        self.assertEqual(parse("s", text).blocked_by, ("12", "13"))

    def test_the_two_copies_disagreeing_is_an_error(self) -> None:
        text = block("complexity: low", "setup: no", "blocked-by: 12, 13") + "\n## Blocked by\n#12 only\n"
        with self.assertRaisesRegex(BraidError, "disagrees with its '## Blocked by'"):
            parse("s", text)

    def test_prose_alone_is_enough_and_only_hash_words_count(self) -> None:
        text = block("complexity: low", "setup: no") + "\n## Blocked by\n- #280 the session store\n- #281 the token service\n"
        self.assertEqual(parse("s", text).blocked_by, ("280", "281"))

    def test_a_later_section_ends_the_prose_list(self) -> None:
        text = block("complexity: low", "setup: no") + "\n## Blocked by\n#9\n\n## Acceptance\n- closes #77\n"
        self.assertEqual(parse("s", text).blocked_by, ("9",))


class Heading(unittest.TestCase):
    def test_the_first_top_level_heading_is_the_slices_title(self) -> None:
        self.assertEqual(heading(WELL_FORMED), "Add the OAuth callback")

    def test_a_slice_without_one_has_none(self) -> None:
        self.assertIsNone(heading(block("complexity: low", "setup: no") + "\n## What to build\n"))


if __name__ == "__main__":
    unittest.main()
