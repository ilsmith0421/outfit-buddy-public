"""Cut-outs made on the phone (task F25b). The pixel steps are plain C (app/OutfitBuddy/OBCutoutCore.c), so the
host's cc builds and runs app/tests/cutout_core_test.c on drawn photos: a person in a shirt, pants and shoes,
and a shirt laid flat on a floor. The Vision calls and the screens are Objective-C for iOS and are checked in
the source: the iOS 17 request reached through the objc runtime, the upload, Redo cut-out on its checkerboard
and the closet's Make cut-outs with its progress line. The C test is skipped when there is no cc."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


def source(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


@unittest.skipUnless(CC, "no C compiler")
class CutoutCoreTest(unittest.TestCase):
    def test_core_checks_pass(self):
        tmp = tempfile.mkdtemp(prefix="ob-cutout-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        exe = os.path.join(tmp, "cutout_core_test")
        subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                        os.path.join(APP, "OBCore.c"), os.path.join(APP, "OBCutoutCore.c"),
                        os.path.join(ROOT, "app", "tests", "cutout_core_test.c"), "-lm", "-o", exe],
                       check=True, capture_output=True, text=True)
        r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)


class CutoutVisionTest(unittest.TestCase):
    def setUp(self):
        self.m = source("OBCutout.m")

    def test_requests_through_the_runtime(self):
        # The 12.4 SDK has neither request: both are looked up by name, and their methods by selector.
        self.assertIn('NSClassFromString(@"VNGenerateForegroundInstanceMaskRequest")', self.m)
        self.assertIn('NSClassFromString(@"VNDetectHumanBodyPoseRequest")', self.m)
        self.assertIn('"generateScaledMaskForImageForInstances:fromRequestHandler:error:"', self.m)
        self.assertIn('"recognizedPointForJointName:error:"', self.m)
        self.assertIn('@"allInstances"', self.m)
        self.assertNotRegex(self.m, r"\[VNGenerateForegroundInstanceMaskRequest|\[VNDetectHumanBodyPoseRequest")

    def test_zone_then_foreground_then_core(self):
        body = self.m[self.m.index("NSData *OBMakeCutoutPNG"):]
        order = [body.index(s) for s in ("OBFindBody(", "ob_cutout_plan(", "ob_cutout_skin(",
                                          "CGImageCreateWithImageInRect(whole", "OBForeground(",
                                          "ob_cutout_finish(", "ob_cutout_fit(", "UIImagePNGRepresentation")]
        self.assertEqual(order, sorted(order))
        self.assertIn("OB_CUTOUT_MAX_SIDE", body)

    def test_one_at_a_time_and_failures_kept(self):
        self.assertIn("DISPATCH_QUEUE_SERIAL", self.m)
        self.assertIn("addCutout:png toItem:", self.m)
        self.assertIn('state:@"failed"', self.m)

    def test_built_with_vision(self):
        makefile = source("Makefile")
        self.assertRegex(makefile, r"FRAMEWORKS = .*\bVision\b")
        self.assertRegex(makefile, r"FRAMEWORKS = .*\bCoreVideo\b")
        self.assertIn("OBCutoutCore.c", makefile)
        self.assertIn("OBCutout.m", makefile)


class CutoutScreensTest(unittest.TestCase):
    def test_client_uploads_png(self):
        client = source("OBClient.m")
        self.assertIn('@"/items/%ld/cutout"', client)
        self.assertIn('@"image/png" forHTTPHeaderField:@"Content-Type"', client)
        self.assertIn('d[@"has_cutout"]', client)

    def test_item_screen(self):
        item = source("OBItemViewController.m")
        self.assertIn('@"Redo cut-out"', item)
        self.assertIn("OBCheckerboard()", item)
        self.assertIn("colorWithPatternImage", item)
        self.assertIn("The item is fine", item)

    def test_made_on_upload(self):
        add = source("OBAddItemViewController.m")
        use = add[add.index("- (void)usePhoto"):]
        self.assertIn("makeForItem:item photo:", use)
        self.assertLess(use.index("makeForItem:item"), use.index("self.onAdded(item)"))

    def test_closet_make_cutouts(self):
        closet = source("OBClosetViewController.m")
        self.assertIn('@"Make cut-outs"', closet)
        self.assertIn("@selector(makeCutouts)", closet)
        self.assertRegex(closet, r'@"Making cut-out %lu of %lu"')
        self.assertIn("it.hasCutout", closet)


if __name__ == "__main__":
    unittest.main()
