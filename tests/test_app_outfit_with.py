"""F38: make an outfit with a chosen piece. The item screen has a pill "Make an outfit with this" (only for an
available piece with a kind) that opens the Outfit tab's vibe picker with the piece chosen; the picker shows it as
a small chip ("With: Navy oxford", x to clear) above the presets, and the pick sends it as POST /outfits
"with": [id]. Reroll and Try again go through the same pick, so they keep it; Like and Dislike keep it on the
server (F37: the fresh pick reuses the saved outfit's "with"). The app needs Theos and an iPhone to run, so this
reads the source (bash app/build.sh compiles it) and checks the server side the app relies on."""
import inspect
import unittest

from server.outfit_buddy import feedback, picker
from tests.test_app_subkind import method, read


class OutfitWithSourceTest(unittest.TestCase):
    def setUp(self):
        self.item = read("OBItemViewController.m")
        self.outfit = read("OBOutfitViewController.m")
        self.pick = read("OBOutfit.m")
        self.client = read("OBClient.m")
        self.header = read("OBClient.h")

    def test_item_screen_has_the_button(self):
        load = method(self.item, "- (void)viewDidLoad {")
        self.assertIn('OBPillButton(@"Make an outfit with this", OBPillOutline)', load)
        self.assertIn("@selector(outfitWithTapped)", load)
        self.assertIn("self.photo, self.info, self.outfitWith,", load, "under the photo")
        tap = method(self.item, "- (void)outfitWithTapped {")
        self.assertIn("postNotificationName:OBOutfitWithPieceNotification object:self.item", tap)

    def test_button_only_for_a_piece_the_server_takes(self):
        shown = method(self.item, "- (void)showOutfitWith {")
        self.assertIn("self.item.kindIndex < 0", shown)
        self.assertIn("self.item.statusIndex != OB_AVAILABLE", shown)
        self.assertIn("[self showOutfitWith]", method(self.item, "- (void)show {"))
        self.assertIn("[self showOutfitWith]", method(self.item, "- (void)statusChanged {"))

    def test_notification_is_declared(self):
        self.assertIn("extern NSString *const OBOutfitWithPieceNotification;", self.header)
        self.assertIn('NSString *const OBOutfitWithPieceNotification = @"OBOutfitWithPiece";', self.client)

    def test_outfit_tab_takes_the_piece(self):
        init = method(self.outfit, "- (instancetype)initWithNibName:")
        self.assertIn("name:OBOutfitWithPieceNotification", init, "listens before its view loads")
        took = method(self.outfit, "- (void)outfitWithPiece:(NSNotification *)note {")
        self.assertIn("self.chosen = note.object", took)
        self.assertIn("[self showPicker]", took)
        self.assertIn("popToRootViewControllerAnimated:NO", took)
        self.assertIn("self.tabBarController.selectedViewController = self.navigationController", took)

    def test_chip_above_the_presets(self):
        build = method(self.outfit, "- (void)buildPicker {")
        title = build.index("What's the vibe today?")
        chip = build.index("[views addObject:[self buildChosenChip]]")
        rows = build.index("for (NSArray *r in rows) [views addObject:")
        self.assertLess(title, chip)
        self.assertLess(chip, rows)
        shown = method(self.outfit, "- (void)showChosen {")
        self.assertIn('[@"With: " stringByAppendingString:OBChosenName(self.chosen)]', shown)
        self.assertIn("self.chosenChip.hidden = self.chosen == nil", shown)
        chip_view = method(self.outfit, "- (UIView *)buildChosenChip {")
        self.assertIn("@selector(clearChosen)", chip_view)
        self.assertIn("self.chosen = nil", method(self.outfit, "- (void)clearChosen {"))

    def test_chip_name(self):
        name = method(self.outfit, "static NSString *OBChosenName(OBItem *item) {")
        self.assertIn("item.subkindTitle", name, "Navy oxford")
        self.assertIn("return item.name", name, "Navy shirt without a subkind")

    def test_pick_sends_with(self):
        pick = method(self.outfit, "- (void)pickFor:(NSString *)vibe {")
        self.assertIn("self.chosen ? @[@(self.chosen.itemID)] : nil", pick)
        self.assertIn("pickOutfitForVibe:vibe with:with done:", pick)
        self.assertIn("[self pickFor:self.vibe]", method(self.outfit, "- (void)reroll {"), "Reroll keeps it")
        self.assertNotIn("self.chosen = nil", method(self.outfit, "- (void)newVibe {"))
        self.assertNotIn("self.chosen = nil", method(self.outfit, "- (void)showPicker {"))

    def test_request_body(self):
        body = method(self.pick, "- (void)pickOutfitForVibe:(NSString *)vibe with:")
        self.assertIn('dictionaryWithObject:vibe forKey:@"vibe"', body)
        self.assertIn('if (with.count) body[@"with"] = with;', body)
        self.assertIn('request:@"POST" path:@"/outfits" json:body', body)
        plain = method(self.pick, "- (void)pickOutfitForVibe:(NSString *)vibe done:")
        self.assertIn("pickOutfitForVibe:vibe with:nil done:done", plain)

    def test_pick_still_running_is_dropped(self):
        self.assertIn("self.request++", method(self.outfit, "- (void)showPicker {"),
                      "a pick answering after the pill was tapped does not cover the picker")

    def test_failed_pick_offers_to_pick_without_the_piece(self):
        picked = method(self.outfit, "- (void)picked:(OBPick *)pick error:(NSError *)error")
        self.assertIn("error.code == 400 || error.code == 422", picked)
        self.assertIn('[@"Pick without " stringByAppendingString:OBChosenName(self.chosen)]', picked)
        self.assertIn("[weak clearChosen];", picked)
        self.assertIn("[weak pickFor:vibe];", picked)

    def test_deleted_piece_is_cleared(self):
        gone = method(self.outfit, "- (void)itemDeleted:(NSNotification *)note {")
        self.assertIn('note.userInfo[@"id"]', gone)
        self.assertIn("[self clearChosen]", gone)

    def test_server_reads_with_and_feedback_keeps_it(self):
        self.assertIn('body.get("with")', inspect.getsource(picker.read_chosen))
        self.assertIn('"with"', inspect.getsource(feedback))


if __name__ == "__main__":
    unittest.main()
