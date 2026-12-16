"""F24b: the item screen shows the subkind ("V-neck") under the title and the user picks it from their kind's list,
which the app fetches from the server (GET /kinds, F24a); a pick is saved by PATCH as a hand-set tag. The
closet grid sorts each kind's section by subkind, with a small label under each photo. The app needs Theos
and an iPhone to run, so this reads the source (bash app/build.sh compiles it) and checks the server side
the app relies on."""
import os
import re
import unittest

from server.outfit_buddy import tagging
from tests import test_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    """The body of the Objective-C method or function that starts with signature."""
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


def subkind_title(word):
    """What OBSubkindTitle in OBClient.m shows for a word (kept in step with it by test_title_rule)."""
    parts = word.split("-")
    out = parts[0]
    for before, part in zip(parts, parts[1:]):
        out += ("-" if len(before) == 1 else " ") + part
    return out[:1].upper() + out[1:]


class SubkindSourceTest(unittest.TestCase):
    def setUp(self):
        self.client = read("OBClient.m")
        self.header = read("OBClient.h")
        self.item = read("OBItemViewController.m")
        self.closet = read("OBClosetViewController.m")

    def test_client_fetches_the_lists(self):
        body = method(self.client, "- (void)subkinds:")
        self.assertIn('request:@"GET" path:@"/kinds"', body)
        self.assertIn('json[@"subkinds"]', body)
        self.assertIn("_cachedSubkinds = out", body, "kept after the first answer")
        self.assertIn("cachedSubkinds", self.header)
        self.assertNotIn('@"v-neck"', self.client, "the app keeps no copy of the lists")

    def test_item_reads_its_subkind(self):
        body = method(self.client, "- (NSString *)subkind {")
        self.assertIn('self.tags[@"subkind"]', body)

    def test_title_rule(self):
        body = method(self.client, "NSString *OBSubkindTitle(NSString *subkind) {")
        self.assertIn('componentsSeparatedByString:@"-"', body)
        self.assertIn("length == 1 ? @\"-\" : @\" \"", body)
        self.assertEqual(subkind_title("v-neck"), "V-neck")
        self.assertEqual(subkind_title("t-shirt"), "T-shirt")
        self.assertEqual(subkind_title("long-sleeve-tee"), "Long sleeve tee")
        self.assertEqual(subkind_title("other"), "Other")

    def test_item_screen_shows_it_under_the_title(self):
        load = method(self.item, "- (void)viewDidLoad {")
        self.assertIn("@[\n\t\tself.kindButton, self.subkindButton, ", load, "under the title and its kind (F57)")
        self.assertIn("[[OBClient shared] subkinds:", load)
        self.assertIn("[self showSubkind]", method(self.item, "- (void)show {"))
        show = method(self.item, "- (void)showSubkind {")
        self.assertIn("it.subkindTitle", show)
        self.assertIn("cachedSubkinds", show)

    def test_picks_from_the_kinds_list(self):
        """F59: the tap opens the full-screen subkind picker (tests/test_type_search.py); a pick (nil for Not
        set) is saved as before."""
        tap = method(self.item, "- (void)subkindTapped:(UIButton *)b {")
        self.assertIn("[[OBClient shared] subkinds:", tap)
        self.assertIn("lists[self.item.kind", tap)
        self.assertIn("subkinds:words current:self.item.subkind", tap)
        self.assertIn("[weak saveSubkind:word]", tap)

    def test_saved_by_patch_as_a_hand_set_tag(self):
        save = method(self.item, "- (void)saveSubkind:(NSString *)word {")
        self.assertIn('tags[@"subkind"] = word ?: NSNull.null', save)
        self.assertIn('@{@"tags": tags, @"hand_tags": @[@"subkind"]}', save)
        self.assertIn("changeItem:self.item.itemID fields:fields", save)

    def test_closet_sorts_each_kind_by_subkind(self):
        regroup = method(self.closet, "- (void)regroup {")
        self.assertIn("OBSortBySubkind(section)", regroup)
        self.assertLess(regroup.index("OBSortBySubkind"), regroup.index("self.sections = sections"))
        sort = method(self.closet, "static void OBSortBySubkind(NSMutableArray<OBItem *> *section) {")
        self.assertIn("NSSortStable", sort)
        self.assertIn("OBSubkindRank(a)", sort)
        rank = method(self.closet, "static NSUInteger OBSubkindRank(OBItem *it) {")
        self.assertIn("cachedSubkinds", rank)
        self.assertIn("indexOfObject:it.subkind", rank)
        self.assertIn("it.subkind && words ?", rank, "no lists yet: NSNotFound, not nil's 0")
        self.assertIn("[[OBClient shared] subkinds:", method(self.closet, "- (void)reload {"))

    def test_closet_labels_each_photo(self):
        self.assertIn("@property (nonatomic, strong) UILabel *subkindLabel;", self.closet)
        cell = method(self.closet, "- (UICollectionViewCell *)collectionView:(UICollectionView *)cv cellForItemAtIndexPath:")
        self.assertIn("cell.subkindLabel.text = it.subkindTitle", cell)
        size = method(self.closet, "sizeForItemAtIndexPath:")
        self.assertIn("OBSubkindHeight", size)


class SubkindServerTest(unittest.TestCase):
    """What the app's subkind picker relies on, against a real server process (tests/test_server.py starts it)."""
    setUpClass = classmethod(test_server.ServerTest.setUpClass.__func__)
    tearDownClass = classmethod(test_server.ServerTest.tearDownClass.__func__)

    def test_kinds_gives_the_lists(self):
        status, reply = self.client.call("GET", "/kinds")
        self.assertEqual(status, 200, reply)
        self.assertIn("v-neck", reply["subkinds"]["shirt"])
        self.assertEqual(reply["subkinds"]["shirt"][-1], "other")
        self.assertEqual(reply["subkinds"]["belt"], [])
        for words in reply["subkinds"].values():
            for word in words:
                self.assertTrue(subkind_title(word)[:1].isupper(), word)

    def test_picked_subkind_is_saved_as_ians_and_cleared(self):
        c = self.client
        status, item = c.upload_raw("shirt")
        self.assertEqual(status, 201, item)
        path = "/items/%d" % item["id"]
        tags = dict(item.get("tags") or {}, subkind="v-neck")
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["subkind"]})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["tags"][tagging.SUBKIND], "v-neck")
        self.assertIn("subkind", saved["hand_tags"])
        tags["subkind"] = None
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["subkind"]})
        self.assertEqual(status, 200, saved)
        self.assertIsNone(saved["tags"].get("subkind"))

    def test_a_word_from_another_kind_is_refused(self):
        status, item = self.client.upload_raw("pants")
        self.assertEqual(status, 201, item)
        status, reply = self.client.call("PATCH", "/items/%d" % item["id"],
                                         {"tags": {"subkind": "v-neck"}, "hand_tags": ["subkind"]})
        self.assertEqual(status, 400, reply)


if __name__ == "__main__":
    unittest.main()
