"""Rerolls, part 2: the closet's pieces are listed in a shuffled order on each pick (picker.RANDOM), and a
reroll's prompt adds one random style direction line (picker.DIRECTIONS), so Claude does not land on the
same outfit again."""

import json
import os
import random
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, picker  # noqa: E402,F401  (app first: it imports picker)
from tests.test_picker import PickerBase  # noqa: E402

CLOSET_START = "The closet (available items only; tags only):\n"
DIRECTION_START = "Style direction for this reroll:"


def closet_ids(prompt):
    """The item ids of a prompt's closet JSON, in the order listed."""
    text = prompt.split(CLOSET_START, 1)[1].split("\n", 1)[0]
    return [entry["id"] for entry in json.loads(text)]


class ShuffleTest(PickerBase):
    def setUp(self):
        super().setUp()
        seeded = mock.patch.object(picker, "RANDOM", random.Random(6), create=True)
        seeded.start()
        self.addCleanup(seeded.stop)

    def test_closet_order_differs_between_picks(self):
        self.steps(*[self.full()] * 4)
        for _ in range(4):
            self.pick(vibe="school")  # a new vibe each time would not matter: the order is what is tested
        orders = [closet_ids(p) for p in self.prompts()]
        self.assertEqual(len(orders), 4)
        for order in orders:  # the same pieces each time, only the order moves
            self.assertEqual(sorted(order), sorted(orders[0]))
        self.assertGreater(len({tuple(o) for o in orders}), 1, "the closet is listed in one order: %s" % orders)

    def test_reroll_prompt_has_one_direction_line(self):
        self.steps(self.full(), self.full())
        self.pick()
        self.assertNotIn(DIRECTION_START, self.prompts()[0])  # the first pick is not a reroll
        self.pick()
        reroll = self.prompts()[1]
        lines = [line for line in reroll.split("\n") if line.startswith(DIRECTION_START)]
        self.assertEqual(len(lines), 1, "a reroll's prompt has no direction line")
        direction = lines[0][len(DIRECTION_START):].strip()
        self.assertTrue(any(d in direction for d in picker.DIRECTIONS), direction)

    def test_directions_vary(self):
        seen = set()
        for _ in range(4):
            self.steps(self.full())
            self.pick()
        for prompt in self.prompts()[1:]:
            seen.update(line for line in prompt.split("\n") if line.startswith(DIRECTION_START))
        self.assertGreater(len(seen), 1, "every reroll got the same direction")


if __name__ == "__main__":
    unittest.main()
