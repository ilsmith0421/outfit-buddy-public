"""Add item's Choose several (bulk add) and the closet's Needs a kind section, checked in the app's source (the
app itself needs Theos and an iPhone): PHPickerViewController reached through the objc runtime with the
single-photo picker as the fallback, uploads with kind=auto one after another with a progress line and a
retry, and items of kind unknown kept by the app and shown under Needs a kind, where the user sets the kind."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def source(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


class BulkAddTest(unittest.TestCase):
    def setUp(self):
        self.add = source("OBAddItemViewController.m")

    def test_choose_several_button(self):
        self.assertIn('@"Choose several"', self.add)
        self.assertIn("@selector(chooseSeveral)", self.add)

    def test_phpicker_through_the_runtime(self):
        # The 12.4 SDK has no PHPicker headers: the class is looked up by name, with no selection limit.
        self.assertIn('NSClassFromString(@"PHPickerViewController")', self.add)
        self.assertIn('NSClassFromString(@"PHPickerConfiguration")', self.add)
        self.assertRegex(self.add, r'setValue:@0 forKey:@"selectionLimit"')
        self.assertIn("picker:(UIViewController *)picker didFinishPicking:", self.add)
        self.assertNotIn("#import <PhotosUI/PHPicker", self.add)

    def test_single_picker_fallback(self):
        body = self.add[self.add.index("- (void)chooseSeveral"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("if (!picker)", body)
        self.assertIn("UIImagePickerController", body)
        self.assertIn("self.pickingSeveral = YES", body)

    def test_uploads_with_kind_auto(self):
        self.assertIn('addItemOfKind:@"auto"', self.add)

    def test_progress_line(self):
        self.assertRegex(self.add, r'@"Uploading %lu of %lu"')

    def test_retry_and_failed_list(self):
        self.assertRegex(self.add, r"OBBulkTries = 2")
        self.assertIn("attempt < OBBulkTries", self.add)
        self.assertIn("These did not upload", self.add)

    def test_same_jpeg_as_single_add(self):
        # Both the camera, the library and Choose several go through OBUploadJPEG.
        self.assertGreaterEqual(len(re.findall(r"OBUploadJPEG\(image\)", self.add)), 3)


class NeedsKindTest(unittest.TestCase):
    def test_client_keeps_unknown_items(self):
        client = source("OBClient.m")
        self.assertIn('[it.kind isEqualToString:@"unknown"]', client)

    def test_closet_section(self):
        closet = source("OBClosetViewController.m")
        self.assertIn('@"Needs a kind"', closet)
        self.assertIn('fields:@{@"kind": kind}', closet)
        self.assertIn("it.kindIndex < 0", closet)

    def test_closet_reloads_after_choose_several(self):
        closet = source("OBClosetViewController.m")
        self.assertRegex(closet, r"if \(!item\) \{[^}]*\[weakSelf reload\]")


if __name__ == "__main__":
    unittest.main()
