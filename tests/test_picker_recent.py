"""Rerolls: the picker lists the outfits it suggested recently for the same vibe in the next prompt
(picker.recent_outfits(), RECENT_NOTE), so a reroll asks Claude for a clearly different outfit."""

import os
import sys
import unittest
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, picker, rules  # noqa: E402,F401  (app first: it imports picker)
from tests.test_picker import TODAY, WEATHER, PickerBase, outfit  # noqa: E402

NOTE_START = "Already suggested for this vibe in the last few hours"


def recent_part(prompt):
    """The 'already suggested' paragraph of a prompt, or '' when there is none."""
    if NOTE_START not in prompt:
        return ""
    return prompt.split(NOTE_START, 1)[1].split("\n\n", 1)[0]


class RecentOutfitsTest(PickerBase):
    def line(self, o):
        return "(%s)" % picker._outfit_line(o)

    def test_second_pick_lists_the_first_picks_outfits(self):
        self.steps(self.full())
        first = self.pick()
        prompts = self.prompts()
        self.assertNotIn(NOTE_START, prompts[0])  # nothing suggested yet
        self.pick()
        second = recent_part(self.prompts()[1])
        self.assertTrue(second, "the second prompt has no 'already suggested' note")
        for shown in [first] + first["alternates"]:
            self.assertIn(self.line(shown["outfit"]), second)
        self.assertIn("change at least two of shirt, pants, shoes, jacket", self.prompts()[1])
        # newest first: the first pick's alternates were saved after its main outfit
        self.assertLess(second.index(self.line(first["alternates"][-1]["outfit"])),
                        second.index(self.line(first["outfit"])))

    def test_only_the_same_vibe(self):
        self.steps(self.full())
        self.pick(vibe="school")
        self.pick(vibe="casual")
        self.assertNotIn(NOTE_START, self.prompts()[1])
        self.pick(vibe="School")  # the same vibe, other case
        self.assertIn(NOTE_START, self.prompts()[2])

    def test_old_suggestions_are_forgotten(self):
        self.steps(self.full())
        self.pick()
        old = (datetime.now() - timedelta(hours=picker.RECENT_HOURS, minutes=5)).isoformat(timespec="seconds")
        with self.closet.lock, self.closet.conn:
            self.closet.conn.execute("UPDATE outfits SET created = ?", (old,))
        self.pick()
        self.assertNotIn(NOTE_START, self.prompts()[1])

    def test_at_most_recent_max_newest_first_no_repeats(self):
        shoes = [self.shoes_a, self.shoes_b, self.shoes_c]
        made = []
        for n in range(picker.RECENT_MAX + 3):
            o = outfit(self.shirt_new, self.pants_b, shoes[n % 3], self.jacket if n % 2 else None)
            o["belt"] = None
            o["watch"] = None
            made.append({k: o.get(k) for k in rules.KINDS})
            picker.save_outfit(self.closet, "casual", made[-1], "why")
        recent = picker.recent_outfits(self.closet, "casual")
        keys = [picker._key(o) for o in recent]
        self.assertEqual(len(keys), len(set(keys)))  # each outfit once
        self.assertEqual(len(set(picker._key(o) for o in made)), 6)
        self.assertEqual(len(recent), 6)  # only 6 different outfits were saved
        self.assertEqual(picker._key(recent[0]), picker._key(made[-1]))  # newest first
        for n in range(picker.RECENT_MAX + 3):
            picker.save_outfit(self.closet, "casual", {"shirt": 100 + n, "pants": 1, "shoes": 2}, "why")
        self.assertEqual(len(picker.recent_outfits(self.closet, "casual")), picker.RECENT_MAX)

    def test_chosen_pieces_and_hard_rules_still_win(self):
        self.steps(self.full())
        first = self.pick()
        # a reroll built around a chosen piece that was in every recent outfit; Claude repeats the outfits
        again = picker.pick(self.closet, "casual", WEATHER, today=TODAY, chosen=(self.shirt_new,))
        prompt = self.prompts()[1]
        note = recent_part(prompt)
        self.assertIn(self.line(first["outfit"]), note)
        self.assertIn("hard rules", note)
        self.assertIn("chosen pieces", note)
        self.assertIn("Build around the user's chosen pieces", prompt)
        # only a request to Claude: the repeat keeps every rule and the chosen piece, so it is shown
        # at once, not sent back
        self.assertEqual(len(self.prompts()), 2)
        self.assertEqual(again["outfit"], first["outfit"])
        self.assertEqual(again["with"], [self.shirt_new])


if __name__ == "__main__":
    unittest.main()
