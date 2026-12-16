"""F22: the item screen's red Delete item button removes an item for good. The app needs Theos and an iPhone to
run, so this reads the source (bash app/build.sh compiles it) and checks the server side the app relies on:
DELETE /items/ID, GET /items without it, and outfit history (GET /wears) still loading after a worn item goes."""
import os
import re
import unittest

from tests import test_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


class DeleteItemSourceTest(unittest.TestCase):
    def setUp(self):
        self.item = read("OBItemViewController.m")
        self.client = read("OBClient.m")
        self.closet = read("OBClosetViewController.m")

    def test_button_asks_first(self):
        self.assertIn('@"Delete item"', self.item)
        self.assertIn("[b setTitleColor:OBWarningColor() forState:UIControlStateNormal];", self.item)  # F60
        self.assertIn('@"Its photo and tags are gone for good. To just hide it, retire it."', self.item)
        self.assertIn('actionWithTitle:@"Delete" style:UIAlertActionStyleDestructive', self.item)
        self.assertIn('actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil', self.item)

    def test_delete_goes_back_or_shows_the_error(self):
        body = re.search(r"- \(void\)deleteItem:\(UIButton \*\)button \{(.*?)\n\}", self.item, re.S).group(1)
        self.assertIn("[self showError:error]", body)
        self.assertIn("popViewControllerAnimated", body)
        self.assertLess(body.index("showError"), body.index("popViewControllerAnimated"),
                        "a failed delete keeps the screen")

    def test_client_sends_delete(self):
        body = re.search(r"- \(void\)deleteItem:\(long\)itemID done:.*?\n\}", self.client, re.S).group(0)
        self.assertIn('@"/items/%ld"', body)
        self.assertIn('@"DELETE"', body)
        self.assertIn("OBItemDeletedNotification", body)

    def test_closet_drops_the_item_without_a_reload(self):
        self.assertIn("name:OBItemDeletedNotification", self.closet)
        body = re.search(r"- \(void\)itemDeleted:.*?\n\}", self.closet, re.S).group(0)
        self.assertIn("[self regroup]", body)
        self.assertNotIn("reload]", body)

    def test_wrong_kind_hint_says_change_the_kind(self):
        # F57 replaced "delete it and add it again": the kind is changed on the item screen.
        self.assertIn("tap the kind at the top to change it", self.item)
        self.assertNotIn("retire it and add it again", self.item)


class DeleteItemServerTest(unittest.TestCase):
    """What the app's delete relies on, against a real server process (tests/test_server.py starts it)."""
    setUpClass = classmethod(test_server.ServerTest.setUpClass.__func__)
    tearDownClass = classmethod(test_server.ServerTest.tearDownClass.__func__)

    def item(self, kind):
        status, item = self.client.upload_raw(kind)
        self.assertEqual(status, 201, item)
        return item

    def test_deleted_worn_item_leaves_closet_and_history_still_loads(self):
        c = self.client
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        status, wear = c.call("POST", "/wears", {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]})
        self.assertEqual(status, 201, wear)
        self.assertEqual(c.call("DELETE", "/items/%d" % shirt["id"]), (200, {"deleted": shirt["id"]}))
        status, items = c.call("GET", "/items")
        self.assertEqual(status, 200)
        self.assertNotIn(shirt["id"], [i["id"] for i in items])
        self.assertIn(pants["id"], [i["id"] for i in items])
        status, wears = c.call("GET", "/wears?days=7")
        self.assertEqual(status, 200, wears)
        self.assertIn(wear["id"], [w["id"] for w in wears])
        self.assertEqual(c.call("GET", "/favorites")[0], 200)

    def test_missing_item_answers_an_error_the_app_shows(self):
        self.assertEqual(self.client.call("DELETE", "/items/999999")[0], 404)


if __name__ == "__main__":
    unittest.main()
