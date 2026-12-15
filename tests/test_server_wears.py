"""The closet server's wears (and belts and watches in them): POST /wears, GET /wears."""

import unittest
from datetime import date, timedelta

from tests.test_server import ServerCase


class WearsTest(ServerCase):
    def test_wears(self):
        shirt, pants, shoes, jacket = (self.item(k) for k in ("shirt", "pants", "shoes", "jacket"))
        today = date.today()
        old = (today - timedelta(days=20)).isoformat()
        status, wear = self.c.call("POST", "/wears", {
            "shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"], "date": old})
        self.assertEqual(status, 201, wear)
        self.assertEqual((wear["date"], wear["jacket"]), (old, None))
        status, wear2 = self.c.call("POST", "/wears", {
            "shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"], "jacket": jacket["id"]})
        self.assertEqual(status, 201, wear2)
        self.assertEqual((wear2["date"], wear2["jacket"]), (today.isoformat(), jacket["id"]))
        status, recent = self.c.call("GET", "/wears?days=7")
        self.assertEqual(status, 200)
        ids = [w["id"] for w in recent]
        self.assertIn(wear2["id"], ids)
        self.assertNotIn(wear["id"], ids)
        ids = [w["id"] for w in self.c.call("GET", "/wears?days=30")[1]]
        self.assertIn(wear["id"], ids)
        self.assertLess(ids.index(wear2["id"]), ids.index(wear["id"]))  # newest first
        self.assertEqual(self.c.call("GET", "/wears?days=0")[0], 400)
        for bad in ("x", "%C2%B2", "3651", "1000000000000"):  # %C2%B2 is a superscript two
            self.assertEqual(self.c.call("GET", "/wears?days=" + bad)[0], 400, bad)
        self.assertEqual(self.c.call("GET", "/wears?days=3650")[0], 200)

    def test_wears_refused(self):
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        good = {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]}
        bads = [
            {"pants": pants["id"], "shoes": shoes["id"]},  # no shirt
            dict(good, shirt=pants["id"]),  # pants as the shirt
            dict(good, shirt=999999),  # no such item
            dict(good, jacket=shirt["id"]),  # shirt as the jacket
            dict(good, date="12/12/2026"),
            dict(good, date=(date.today() + timedelta(days=1)).isoformat()),  # the future
            dict(good, shirt="1"),
            dict(good, hat=1),
        ]
        for bad in bads:
            self.assertEqual(self.c.call("POST", "/wears", bad)[0], 400, bad)

    def test_belt_and_watch(self):
        """Belt and watch: added as kinds, optional in a wear, each checked as its own kind."""
        shirt, pants, shoes, belt, watch = (self.item(k) for k in ("shirt", "pants", "shoes", "belt", "watch"))
        self.assertEqual((belt["kind"], watch["kind"]), ("belt", "watch"))
        self.assertEqual([i["id"] for i in self.c.call("GET", "/items?kind=watch")[1]], [watch["id"]])
        good = {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]}
        status, wear = self.c.call("POST", "/wears", dict(good, belt=belt["id"], watch=watch["id"]))
        self.assertEqual(status, 201, wear)
        self.assertEqual((wear["belt"], wear["watch"], wear["jacket"]), (belt["id"], watch["id"], None))
        status, plain = self.c.call("POST", "/wears", good)
        self.assertEqual(status, 201, plain)
        self.assertEqual((plain["belt"], plain["watch"]), (None, None))
        worn = {w["id"]: w for w in self.c.call("GET", "/wears?days=1")[1]}
        self.assertEqual(worn[wear["id"]]["watch"], watch["id"])
        for bad in (dict(good, belt=watch["id"]), dict(good, watch=belt["id"]), dict(good, belt=shirt["id"]),
                    dict(good, watch=999999), dict(good, belt="1")):
            self.assertEqual(self.c.call("POST", "/wears", bad)[0], 400, bad)
        status, out = self.c.call("PATCH", "/items/%d" % belt["id"], {"kind": "watch"})
        self.assertEqual((status, out.get("kind")), (200, "watch"), out)


if __name__ == "__main__":
    unittest.main()
