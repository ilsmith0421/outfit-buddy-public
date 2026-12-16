"""F46: the Past wears screen (Settings > Past wears). The app needs Theos and an iPhone to run, so this reads the
source (bash app/build.sh compiles it) and checks, against a real local server, the requests the screen sends:
GET /wears?days=60 newest first, then DELETE /wears/ID for a removed row."""
import datetime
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


class PastWearsSourceTest(unittest.TestCase):
    def setUp(self):
        self.header = read("OBPastWearsViewController.h")
        self.screen = read("OBPastWearsViewController.m")
        self.settings = read("OBSettingsViewController.m")

    def test_built(self):
        self.assertIn("OutfitBuddy_FILES += OBPastWearsViewController.m", read("Makefile"))

    def test_settings_opens_it(self):
        self.assertIn('#import "OBPastWearsViewController.h"', self.settings)
        row = method(self.settings, "- (UIView *)pastWearsRow {")
        self.assertIn('title.text = @"Past wears";', row)
        self.assertIn("@selector(openPastWears)", row)
        self.assertIn("[OBPastWearsViewController new]", method(self.settings, "- (void)openPastWears {"))

    def test_loads_60_days(self):
        self.assertIn("#define OB_PAST_WEARS_DAYS 60", self.header)
        self.assertIn("wearsInLastDays:OB_PAST_WEARS_DAYS", method(self.screen, "- (void)reload {"))

    def test_row_names_pieces_in_order(self):
        body = method(self.screen, "- (NSString *)piecesOf:(NSDictionary *)wear {")
        self.assertIn('@[@"shirt", @"pants", @"shoes", @"jacket", @"belt", @"watch"]', body)
        self.assertIn("{OB_SHIRT, OB_PANTS, OB_SHOES, OB_JACKET, OB_BELT, OB_WATCH}", body)
        cell = method(self.screen, "- (UITableViewCell *)tableView:(UITableView *)tv cellForRowAtIndexPath:")
        self.assertIn('OBPastWearDay(wear[@"date"])', cell)
        self.assertIn("[self piecesOf:wear]", cell)
        self.assertIn("photoForItem:shirt thumbnail:YES", cell)

    def test_empty_list(self):
        self.assertIn('OBEmptySpotLabel(@"No wears yet", @"basket")', self.screen)  # F61c: with its spot

    def test_swipe_asks_then_deletes(self):
        body = method(self.screen, "- (void)tableView:(UITableView *)tv commitEditingStyle:")
        self.assertIn("UITableViewCellEditingStyleDelete", body)
        self.assertIn('@"Remove this wear?"', body)
        self.assertIn('actionWithTitle:@"Cancel"', body)
        self.assertIn('actionWithTitle:@"Remove"', body)
        self.assertIn("[weak removeWear:wear]", body)
        self.assertNotIn("deleteWear:", body)  # nothing is sent before Remove

    def test_remove_deletes_the_row_only_on_success(self):
        body = method(self.screen, "- (void)removeWear:(NSDictionary *)wear {")
        self.assertIn('deleteWear:OBWearPiece(wear, @"id")', body)
        self.assertRegex(body, r"if \(error\) \{\s*\[weak showError:error\];")
        self.assertIn("deleteRowsAtIndexPaths:", body)


class PastWearsServerTest(ServerCase):
    """What the screen sends, against a real server process (tests/test_server.py starts it)."""

    def test_list_then_remove(self):
        shirt, pants, shoes = (self.item(k) for k in ("shirt", "pants", "shoes"))
        body = {"shirt": shirt["id"], "pants": pants["id"], "shoes": shoes["id"]}
        ids = []
        today = datetime.date.today()
        for back in (12, 8):  # inside the 60 days whenever the test runs
            date = (today - datetime.timedelta(days=back)).isoformat()
            status, wear = self.c.call("POST", "/wears", dict(body, date=date))
            self.assertEqual(status, 201, wear)
            ids.append(wear["id"])
        status, wears = self.c.call("GET", "/wears?days=60")
        self.assertEqual(status, 200, wears)
        listed = [w["id"] for w in wears if w["id"] in ids]
        dates = [w["date"] for w in wears]
        self.assertEqual(dates, sorted(dates, reverse=True))  # newest first
        self.assertEqual(listed, ids[::-1])
        for w in wears:
            for place in ("shirt", "pants", "shoes", "jacket", "belt", "watch"):
                self.assertIn(place, w)
        self.assertEqual(self.c.call("DELETE", "/wears/%d" % ids[0]), (204, None))
        left = [w["id"] for w in self.c.call("GET", "/wears?days=60")[1]]
        self.assertNotIn(ids[0], left)
        self.assertIn(ids[1], left)


if __name__ == "__main__":
    unittest.main()
