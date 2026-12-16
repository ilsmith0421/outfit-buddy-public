"""F58: more subkinds per kind (shirts, pants, jackets, shoes). GET /kinds lists the new words, a PATCH with a new
word is accepted, every word used before still is, and the tagging prompt tells close ones apart."""

import unittest

from tests.test_server import ServerCase  # first: it puts server/ on sys.path
from outfit_buddy import db, tagging  # noqa: E402

NEW = {
    "shirt": ("crewneck", "quarter-zip", "mock-neck", "turtleneck", "rugby", "camp-collar", "linen-shirt",
              "chambray", "graphic-tee", "pocket-tee", "muscle-tee", "jersey"),
    "pants": ("trousers", "pleated-trousers", "khakis", "linen-pants", "track-pants", "carpenter", "cargo-shorts",
              "chino-shorts", "athletic-shorts", "swim-trunks"),
    "jacket": ("windbreaker", "varsity", "field-jacket", "chore-coat", "harrington", "trucker", "quilted", "vest",
               "puffer-vest", "peacoat", "trench", "topcoat", "anorak", "softshell", "shacket", "track-jacket"),
    "shoes": ("trainers", "high-tops", "derby", "oxford-shoes", "brogues", "boat-shoes", "hiking-boots",
              "work-boots", "desert-boots", "slides"),
}
OLD = {  # the words before F58: saved items use them, so they stay
    "shirt": ("t-shirt", "v-neck", "long-sleeve-tee", "henley", "polo", "button-down", "oxford", "flannel",
              "dress-shirt", "tank-top", "sweater"),
    "pants": ("jeans", "chinos", "dress-pants", "joggers", "sweatpants", "shorts", "cargo", "corduroys"),
    "shoes": ("sneakers", "running-shoes", "boots", "chelsea-boots", "dress-shoes", "loafers", "sandals",
              "slip-ons"),
    "jacket": ("denim-jacket", "bomber", "blazer", "rain-jacket", "puffer", "fleece", "parka", "leather-jacket",
               "overshirt", "cardigan", "coat", "sweatshirt", "hoodie"),
}


class SubkindsMoreTest(ServerCase):
    def test_kinds_lists_the_new_words_and_keeps_the_old(self):
        status, out = self.c.call("GET", "/kinds")
        self.assertEqual(status, 200, out)
        for kind in NEW:
            words = out["subkinds"][kind]
            self.assertEqual(words[:len(OLD[kind])], list(OLD[kind]), "old words first, in their order: " + kind)
            for word in NEW[kind]:
                self.assertIn(word, words, kind)
            self.assertEqual(words[-1], "other", kind)
            self.assertEqual(len(words), len(set(words)), "no word twice: " + kind)

    def test_no_word_in_two_kinds(self):
        seen = {}
        for kind, words in tagging.SUBKINDS.items():
            for word in words:
                self.assertNotIn(word, seen, "%s is in %s and %s" % (word, seen.get(word), kind))
                seen[word] = kind

    def test_patch_takes_new_and_old_words(self):
        for kind in NEW:
            item = self.item(kind)
            for word in (NEW[kind][0], NEW[kind][-1], OLD[kind][0]):
                status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"subkind": word}})
                self.assertEqual((status, out["tags"]["subkind"]), (200, word), out)
            spaced = NEW[kind][1].replace("-", " ").title()  # "Quarter Zip" reads as quarter-zip
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"subkind": spaced}})
            self.assertEqual((status, out["tags"]["subkind"]), (200, NEW[kind][1]), out)
        shirt = self.item("shirt")
        status, out = self.c.call("PATCH", "/items/%d" % shirt["id"], {"tags": {"subkind": "peacoat"}})
        self.assertEqual(status, 400, "a jacket word is no shirt word")

    def test_sweatshirt_is_still_the_only_outer_layer(self):
        self.assertEqual(db.OUTER_LAYER_SUBKINDS, ("sweatshirt", "hoodie"))
        self.assertFalse(tagging.outer_layer("crewneck"), "a crewneck knit stays a shirt")


class PromptTest(unittest.TestCase):
    def test_prompt_lists_the_words_and_tells_close_ones_apart(self):
        note = tagging.subkinds_note()
        for kind in NEW:
            for word in NEW[kind]:
                self.assertIn('"%s"' % word, note, word)
        prompt = tagging.PROMPT
        self.assertIn("a sweatshirt is fleece-backed knit fabric", prompt)
        self.assertIn("ribbed cuffs and hem", prompt)
        self.assertIn('"jersey" is a sports team shirt (only that', prompt)
        self.assertIn('"crewneck"', prompt)
        self.assertIn('"long-sleeve-tee"', prompt)


if __name__ == "__main__":
    unittest.main()
