"""F36: the item screen shows the cut ("Slim cut") and the style words under the subkind. A tap picks the cut
from the item's kind list, or ticks a style word (pills, like damage); each is saved at once by PATCH as a
hand-set tag, so a Retag keeps it. The lists come from the server (GET /kinds also returns "cuts" per kind and
"styles"), fetched and cached by OBClient with the subkinds. The app needs Theos and an iPhone to run, so this
reads the source (bash app/build.sh compiles it) and checks the server side the app relies on."""
import unittest

from server.outfit_buddy import tagging
from tests import test_server
from tests.test_app_subkind import method, read


class CutStyleSourceTest(unittest.TestCase):
    def setUp(self):
        self.client = read("OBClient.m")
        self.header = read("OBClient.h")
        self.item = read("OBItemViewController.m")

    def test_client_fetches_and_caches_the_lists_with_the_subkinds(self):
        body = method(self.client, "- (void)subkinds:")
        self.assertIn('request:@"GET" path:@"/kinds"', body)
        self.assertIn('_cachedCuts = OBWordLists(json[@"cuts"])', body)
        self.assertIn('_cachedStyles = OBWords(json[@"styles"])', body)
        self.assertIn("cachedCuts", self.header)
        self.assertIn("cachedStyles", self.header)
        self.assertNotIn('@"oversized"', self.client, "the app keeps no copy of the lists")
        self.assertNotIn('@"streetwear"', self.client + self.item)

    def test_item_reads_its_cut_and_styles(self):
        self.assertIn('self.tags[@"cut"]', method(self.client, "- (NSString *)cut {"))
        styles = method(self.client, "- (NSArray<NSString *> *)styles {")
        self.assertIn('self.tags[@"style"]', styles)
        self.assertIn("isKindOfClass:NSArray.class", styles)

    def test_shown_under_the_subkind(self):
        load = method(self.item, "- (void)viewDidLoad {")
        self.assertIn("self.subkindButton, self.cutButton, self.styleBox, self.photo", load)
        self.assertIn("[self showCutAndStyle]", load, "again once GET /kinds answers")
        self.assertIn("[self showCutAndStyle]", method(self.item, "- (void)show {"))
        show = method(self.item, "- (void)showCutAndStyle {")
        self.assertIn("client.cachedCuts[it.kind", show)
        self.assertIn("it.cut", show)
        self.assertIn("client.cachedStyles", show)
        self.assertIn("it.styles", show)
        self.assertIn("makeStyleButtons:words", show)

    def test_cut_picked_from_the_kinds_list(self):
        tap = method(self.item, "- (void)cutTapped:(UIButton *)b {")
        self.assertIn("[[OBClient shared] subkinds:", tap)
        self.assertIn("cachedCuts[self.item.kind", tap)
        self.assertIn('[self saveHandTag:@"cut" value:word]', tap)
        self.assertIn('[self saveHandTag:@"cut" value:nil]', tap, "Not set clears it")

    def test_style_words_ticked(self):
        tap = method(self.item, "- (void)styleTapped:(UIButton *)b {")
        self.assertIn("[words removeObject:word]", tap)
        self.assertIn("[words addObject:word]", tap)
        self.assertIn('[self saveHandTag:@"style" value:words]', tap)
        make = method(self.item, "- (void)makeStyleButtons:(NSArray<NSString *> *)words {")
        self.assertIn("@selector(styleTapped:)", make)

    def test_saved_by_patch_as_a_hand_set_tag(self):
        save = method(self.item, "- (void)saveHandTag:(NSString *)key value:(id)value {")
        self.assertIn("tags[key] = value ?: NSNull.null", save)
        self.assertIn('@{@"tags": tags, @"hand_tags": @[key]}', save)
        self.assertIn("changeItem:self.item.itemID fields:fields", save)


class CutStyleServerTest(unittest.TestCase):
    """What the app's cut and style pickers rely on, against a real server process."""
    setUpClass = classmethod(test_server.ServerTest.setUpClass.__func__)
    tearDownClass = classmethod(test_server.ServerTest.tearDownClass.__func__)

    def test_kinds_gives_cuts_and_styles(self):
        status, reply = self.client.call("GET", "/kinds")
        self.assertEqual(status, 200, reply)
        self.assertEqual(set(reply["cuts"]), set(reply["kinds"]))
        self.assertEqual(reply["cuts"]["shirt"], list(tagging.CLOTHES_CUTS))
        self.assertEqual(reply["cuts"]["shoes"], list(tagging.CUTS["shoes"]))
        self.assertEqual(reply["cuts"]["belt"], [])
        self.assertEqual(reply["cuts"]["watch"], [])
        self.assertEqual(reply["styles"], list(tagging.STYLES))
        self.assertIn("v-neck", reply["subkinds"]["shirt"], "the subkinds are still there")

    def test_picked_cut_and_styles_are_saved_as_ians(self):
        c = self.client
        status, item = c.upload_raw("shirt")
        self.assertEqual(status, 201, item)
        path = "/items/%d" % item["id"]
        tags = dict(item.get("tags") or {}, cut="slim")
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["cut"]})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["tags"]["cut"], "slim")
        tags = dict(saved["tags"], style=["casual", "smart-casual"])
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["style"]})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["tags"]["style"], ["casual", "smart-casual"])
        self.assertIn("cut", saved["hand_tags"])
        self.assertIn("style", saved["hand_tags"])
        tags = dict(saved["tags"], cut=None, style=["casual"])
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["cut"]})
        self.assertEqual(status, 200, saved)
        self.assertIsNone(saved["tags"].get("cut"))
        self.assertEqual(saved["tags"]["style"], ["casual"])
        self.assertIn("cut", saved["hand_tags"], "cleared, still his")

    def test_a_cut_from_another_kind_is_refused(self):
        status, item = self.client.upload_raw("shoes")
        self.assertEqual(status, 201, item)
        status, reply = self.client.call("PATCH", "/items/%d" % item["id"],
                                         {"tags": {"cut": "oversized"}, "hand_tags": ["cut"]})
        self.assertEqual(status, 400, reply)


if __name__ == "__main__":
    unittest.main()
