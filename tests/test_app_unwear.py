"""F45: undo today's wear from the outfit screen. The app needs Theos and an iPhone to run, so this reads the
source (bash app/build.sh compiles it) and checks, against a real local server, the requests the app sends:
POST /wears gives the id the screen keeps, DELETE /wears/ID (OBClient deleteWear:done:) undoes it."""
import os
import re
import unittest

from tests.test_server import ServerCase

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


class UnwearSourceTest(unittest.TestCase):
    def setUp(self):
        self.client_h = read("OBClient.h")
        self.client = read("OBClient.m")
        self.screen = read("OBOutfitViewController.m")

    def test_client_sends_delete_wears_id(self):
        self.assertIn("- (void)deleteWear:(long)wearID done:(void (^)(NSError *error))done;", self.client_h)
        body = method(self.client, "- (void)deleteWear:(long)wearID done:")
        self.assertIn('@"/wears/%ld", wearID', body)
        self.assertIn('@"DELETE"', body)

    def test_send_takes_204_as_success(self):
        # DELETE /wears/ID answers 204 with no body; send:done: must not call that "not JSON"
        body = method(self.client, "- (void)send:(NSMutableURLRequest *)req done:")
        self.assertIn("} else if (!json && code != 204) {", body)

    def test_screen_keeps_the_wear_id(self):
        body = method(self.screen, "- (void)wearTapped {")
        self.assertIn("addWear:", body)
        self.assertIn('wear[@"id"]', body)
        self.assertIn("s.wearIDs[key] = wearID", body)
        self.assertIn("[self askUndoWear:o]", body)  # tapping a worn outfit asks to undo

    def test_worn_button_stays_tappable(self):
        body = method(self.screen, "- (void)pageChanged {")
        self.assertIn("self.wear.enabled = o && !busy;", body)
        self.assertIn('@"Wearing it today ✓" : @"Wearing this today"', body)

    def test_undo_asks_first(self):
        body = method(self.screen, "- (void)askUndoWear:(OBOutfit *)o {")
        self.assertIn('@"Undo wearing this today?"', body)
        self.assertIn('actionWithTitle:@"Undo"', body)
        self.assertIn('actionWithTitle:@"Cancel"', body)
        self.assertIn("undoWear:o", body)

    def test_undo_deletes_and_an_error_leaves_it_marked(self):
        body = method(self.screen, "- (void)undoWear:(OBOutfit *)o {")
        self.assertIn("deleteWear:wearID.longValue", body)
        # only a success unmarks it; an error shows the usual alert
        self.assertRegex(body, r"if \(!error\) \{\s*\[s\.worn removeObject:key\];")
        self.assertIn("if (error) [s showError:error];", body)


class UnwearServerTest(ServerCase):
    """What deleteWear: sends, against a real server process (tests/test_server.py starts it)."""

    def test_wear_then_undo(self):
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        status, wear = self.c.call("POST", "/wears", {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]})
        self.assertEqual(status, 201, wear)
        self.assertIsInstance(wear["id"], int)  # the id the outfit screen keeps
        self.assertEqual(self.c.call("DELETE", "/wears/%d" % wear["id"]), (204, None))
        self.assertNotIn(wear["id"], [w["id"] for w in self.c.call("GET", "/wears?days=1")[1]])
        self.assertEqual(self.c.call("DELETE", "/wears/%d" % wear["id"])[0], 404)


if __name__ == "__main__":
    unittest.main()
