"""Ranking by the optional fashion rules (server/outfit_buddy/soft_rules.py, F55b): the server's own marks
for rules 13, 15 and 16 from tags, Claude's marks for the rest, and the outfit meeting the most rules
shown as the main pick (tests/fake_claude.py stands in for Claude)."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, picker, soft_rules  # noqa: E402,F401  (app first: picker alone is a circular import)
from tests.test_picker import ALL_MARKS, PickerBase, outfit, reply  # noqa: E402


def piece(item_id, **tags):
    return {"id": item_id, "kind": "shirt", "tags": tags}


def quiet(item_id, **tags):
    return piece(item_id, **dict({"neutral": True, "pattern": "solid"}, **tags))


def marked(mark, reason=None):
    return {"mark": mark, "reason": reason}


class StatementTest(unittest.TestCase):
    """Rule 13: one statement piece (a bold color or a loud pattern), the rest quiet."""

    def test_met_with_one_bold_piece(self):
        pieces = {"shirt": piece(1, neutral=False, pattern="solid"), "pants": quiet(2), "shoes": quiet(3)}
        self.assertEqual(soft_rules.one_statement(pieces)["mark"], "met")
        pieces = {"shirt": piece(1, neutral=True, pattern="plaid"), "pants": quiet(2), "shoes": quiet(3)}
        self.assertEqual(soft_rules.one_statement(pieces)["mark"], "met")

    def test_not_met_with_two_bold_pieces(self):
        pieces = {"shirt": piece(1, neutral=False, pattern="solid"), "pants": quiet(2),
                  "jacket": piece(4, neutral=True, pattern="floral")}
        mark = soft_rules.one_statement(pieces)
        self.assertEqual(mark["mark"], "not_met")
        self.assertIn("shirt 1", mark["reason"])
        self.assertIn("jacket 4", mark["reason"])
        mark = soft_rules.one_statement({"shirt": piece(1, neutral=False), "pants": piece(2, neutral=False)})
        self.assertEqual(mark["mark"], "not_met")

    def test_all_quiet_is_met(self):
        mark = soft_rules.one_statement({"shirt": quiet(1), "pants": quiet(2, pattern="heathered")})
        self.assertEqual(mark["mark"], "met")

    def test_cant_tell_without_color_tags(self):
        pieces = {"shirt": piece(1, neutral=False), "pants": piece(2)}
        self.assertEqual(soft_rules.one_statement(pieces)["mark"], "cant_tell")
        self.assertEqual(soft_rules.one_statement({"shirt": piece(1), "pants": piece(2)})["mark"], "cant_tell")


class TexturesTest(unittest.TestCase):
    """Rule 15: the clothes are not all one material."""

    def test_met_when_materials_differ(self):
        pieces = {"shirt": quiet(1, material="knit"), "pants": quiet(2, material="cotton"),
                  "shoes": quiet(3, material="cotton")}
        self.assertEqual(soft_rules.mixed_textures(pieces)["mark"], "met")

    def test_not_met_when_all_one_material(self):
        pieces = {"shirt": quiet(1, material="Cotton"), "pants": quiet(2, material="cotton"),
                  "shoes": quiet(3, material="leather")}  # shoes do not count
        mark = soft_rules.mixed_textures(pieces)
        self.assertEqual(mark, {"mark": "not_met", "reason": "every piece is cotton"})

    def test_cant_tell_without_material(self):
        pieces = {"shirt": quiet(1, material="cotton"), "pants": quiet(2)}
        self.assertEqual(soft_rules.mixed_textures(pieces)["mark"], "cant_tell")


class SeasonTest(unittest.TestCase):
    """Rule 16: each piece suits today's season, by its seasons tag and its material."""

    def test_met_when_every_piece_suits_the_season(self):
        pieces = {"shirt": quiet(1, seasons=["fall", "winter"], material="wool"),
                  "pants": quiet(2, seasons=["Winter"]), "shoes": quiet(3, seasons=["winter"])}
        self.assertEqual(soft_rules.season_fit(pieces, "winter")["mark"], "met")

    def test_not_met_by_seasons_tag(self):
        pieces = {"shirt": quiet(1, seasons=["summer"]), "pants": quiet(2, seasons=["winter"])}
        mark = soft_rules.season_fit(pieces, "winter")
        self.assertEqual(mark["mark"], "not_met")
        self.assertIn("shirt 1", mark["reason"])

    def test_not_met_by_material(self):
        pieces = {"shirt": quiet(1, seasons=["summer", "winter"], material="linen"),
                  "pants": quiet(2, seasons=["winter"])}
        self.assertEqual(soft_rules.season_fit(pieces, "winter")["mark"], "not_met")
        pieces = {"shirt": quiet(1, seasons=["summer"], material="wool"), "pants": quiet(2, seasons=["summer"])}
        self.assertEqual(soft_rules.season_fit(pieces, "summer")["mark"], "not_met")

    def test_cant_tell_without_seasons(self):
        pieces = {"shirt": quiet(1, seasons=["winter"]), "pants": quiet(2)}
        self.assertEqual(soft_rules.season_fit(pieces, "winter")["mark"], "cant_tell")


class ScoreTest(unittest.TestCase):
    """Met counts; can't tell is never a miss; the server's sure mark wins over Claude's."""

    def test_cant_tell_does_not_lower_a_score(self):
        met = {11: marked("met"), 12: marked("met")}
        with_cant_tell = dict(met)
        with_cant_tell.update({n: marked("cant_tell", "no tag") for n in (13, 14, 15, 16, 17)})
        self.assertEqual(soft_rules.score(with_cant_tell), soft_rules.score(met))
        with_miss = dict(with_cant_tell)
        with_miss[13] = marked("not_met", "two bold pieces")
        self.assertLess(soft_rules.score(with_miss), soft_rules.score(with_cant_tell))
        more_met = dict(with_cant_tell)
        more_met[17] = marked("met")
        self.assertGreater(soft_rules.score(more_met), soft_rules.score(with_cant_tell))

    def test_server_mark_wins_unless_it_cannot_tell(self):
        server = {13: marked("not_met", "two bold"), 15: marked("cant_tell", "no material"),
                  16: marked("met")}
        claude = {13: marked("met"), 15: marked("met"), 16: marked("not_met", "too light")}
        out = soft_rules.merged(server, claude)
        self.assertEqual(out[13]["mark"], "not_met")
        self.assertEqual(out[15]["mark"], "met")
        self.assertEqual(out[16]["mark"], "met")
        self.assertEqual(soft_rules.merged(server, {})[15]["mark"], "cant_tell")

    def test_ranked_keeps_order_on_a_tie(self):
        self.assertEqual(soft_rules.ranked(["a", "b", "c"], lambda e: {"a": 1, "b": 2, "c": 1}[e]),
                         ["b", "a", "c"])


class RankPickTest(PickerBase):
    """With the fake claude, the outfit meeting the most optional rules is the main pick."""

    def ids(self, result):
        return [result["outfit"]] + [a["outfit"] for a in result["alternates"]]

    def test_alternate_meeting_more_rules_becomes_main(self):
        main = dict(self.good(), soft_rules=dict(ALL_MARKS, **{
            "11": marked("not met", "clashing colors"), "12": marked("not met", "no base color")}))
        alt_b, alt_c = self.alts()
        alt_c = dict(alt_c, why="the best one")
        self.steps(reply(main, alt_b, alt_c))
        result = self.pick()
        self.assertEqual(len(self.prompts()), 1)
        self.assertEqual(result["outfit"]["shoes"], self.shoes_b)  # alt b: first of the two that meet more
        self.assertEqual([o["shoes"] for o in self.ids(result)], [self.shoes_b, self.shoes_c, self.shoes_a])
        self.assertEqual(result["why"], "alt b")
        self.assertEqual(result["alternates"][1]["why"], main["why"])

    def test_server_checked_rule_reorders_even_when_claude_marks_it_met(self):
        # Shoes c turn bold: with the green plaid shirt that is two statement pieces (rule 13 not met).
        self.closet.update_item(self.shoes_c, tags=dict(self.closet.get_item(self.shoes_c)["tags"],
                                                        neutral=False, main_color="red"))
        alt_b, alt_c = self.alts()
        self.steps(reply(outfit(self.shirt_new, self.pants_b, self.shoes_c, why="red shoes"),
                         alt_b, dict(self.good(), why="brown shoes")))
        result = self.pick()
        self.assertEqual(result["why"], "alt b")
        red = result["alternates"][-1]
        self.assertEqual(red["why"], "red shoes")
        # The mark shown is the one it was ranked by: the server's, not Claude's "met".
        mark = next(m for m in red["soft_rules"] if m["rule"] == 13)
        self.assertEqual(mark["mark"], "not_met")
        self.assertIn("shoes %d" % self.shoes_c, mark["reason"])
        self.assertEqual(len(red["soft_rules"]), 7)

    def test_shown_marks_keep_only_the_rules_claude_marked(self):
        server = {13: marked("not_met", "two bold"), 15: marked("cant_tell", "no material"), 16: marked("met")}
        claude = {13: marked("met"), 15: marked("met"), 11: marked("met")}
        self.assertEqual(soft_rules.shown_marks(server, claude),
                         {13: marked("not_met", "two bold"), 15: marked("met"), 11: marked("met")})

    def test_a_tie_keeps_claudes_main_pick(self):
        self.steps(self.full())
        result = self.pick()
        self.assertEqual(result["outfit"]["shoes"], self.shoes_a)


if __name__ == "__main__":
    unittest.main()
