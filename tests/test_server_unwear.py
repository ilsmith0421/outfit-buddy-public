"""Undo a wear: DELETE /wears/ID, and the ids POST /wears and GET /wears give for it."""

import http.client
import unittest
from datetime import date

from tests.test_server import ServerCase
from outfit_buddy import db, picker  # noqa: E402  (test_server put server/ on the path)


class UnwearTest(ServerCase):
    def can_wear_today(self, item_id):
        """What the picker sees for this piece: does its repeat window let it be worn today?"""
        closet = db.Closet(self.data)  # the server's own closet.db, read beside the running server
        try:
            today = date.today()
            entries = picker.closet_json(closet.list_items(), closet.list_wears(days=db.MAX_WEAR_DAYS, today=today),
                                         closet.get_settings(), today)
        finally:
            closet.close()
        return {e["id"]: e["can_wear_today"] for e in entries}[item_id]

    def test_unwear(self):
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        self.assertTrue(self.can_wear_today(shirt["id"]))
        status, wear = self.c.call("POST", "/wears", {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]})
        self.assertEqual(status, 201, wear)
        self.assertIsInstance(wear["id"], int)
        listed = self.c.call("GET", "/wears?days=1")[1]
        self.assertIn(wear["id"], [w["id"] for w in listed])  # each wear carries its id
        self.assertFalse(self.can_wear_today(shirt["id"]))  # a shirt's window is 10 days

        status, body = self.c.call("DELETE", "/wears/%d" % wear["id"])
        self.assertEqual((status, body), (204, None))
        self.assertNotIn(wear["id"], [w["id"] for w in self.c.call("GET", "/wears?days=3650")[1]])
        self.assertTrue(self.can_wear_today(shirt["id"]))  # allowed again by the repeat window
        self.assertEqual(self.c.call("GET", "/items/%d" % shirt["id"])[0], 200)  # the items stay

        status, body = self.c.call("DELETE", "/wears/%d" % wear["id"])  # twice: gone already
        self.assertEqual(status, 404, body)
        self.assertIn("error", body)

    def test_only_that_wear(self):
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        good = {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]}
        first = self.c.call("POST", "/wears", good)[1]
        second = self.c.call("POST", "/wears", good)[1]
        self.assertEqual(self.c.call("DELETE", "/wears/%d" % first["id"])[0], 204)
        ids = [w["id"] for w in self.c.call("GET", "/wears?days=1")[1]]
        self.assertIn(second["id"], ids)
        self.assertNotIn(first["id"], ids)
        self.assertFalse(self.can_wear_today(shirt["id"]))  # the other wear still counts

    def test_bad_ids(self):
        self.assertEqual(self.c.call("DELETE", "/wears/999999999")[0], 404)
        self.assertEqual(self.c.call("DELETE", "/wears/abc")[0], 404)  # no such route
        self.assertEqual(self.c.call("DELETE", "/wears")[0], 405)

    def test_204_keeps_the_connection(self):
        """A 204 sends no body and no Content-Length, and the next request on the same connection works."""
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        wear = self.c.call("POST", "/wears", {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]})[1]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("DELETE", "/wears/%d" % wear["id"])
            resp = conn.getresponse()
            self.assertEqual((resp.status, resp.read()), (204, b""))
            self.assertIsNone(resp.getheader("Content-Length"))
            conn.request("GET", "/health")
            self.assertEqual(conn.getresponse().status, 200)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
