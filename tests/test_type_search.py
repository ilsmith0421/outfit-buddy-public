"""The subkind picker's search (F59): builds and runs tests/test_type_search.c against app/OutfitBuddy/OBCore.c
with the host's cc ('zip' finds quarter-zip, 'long sleeve' finds long-sleeve-tee, '' lists all), and reads the
picker screen's source: it filters through ob_subkind_search, checks the current subkind, keeps Not set at the
bottom, and the item screen's subkind tap opens it. The app needs Theos and an iPhone to run (bash
app/build.sh compiles it). Skipped (the C part) when there is no cc."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


@unittest.skipUnless(CC, "no C compiler")
class TypeSearchCoreTest(unittest.TestCase):
    def test_c_checks_pass(self):
        tmp = tempfile.mkdtemp(prefix="ob-type-search-")
        try:
            exe = os.path.join(tmp, "test_type_search")
            subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                            os.path.join(APP, "OBCore.c"), os.path.join(ROOT, "tests", "test_type_search.c"),
                            "-lm", "-o", exe], check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(r.stdout.startswith("ok subkind search"), r.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TypePickerSourceTest(unittest.TestCase):
    def setUp(self):
        self.picker = read("OBTypePickerViewController.m")

    def test_built(self):
        self.assertIn("OBTypePickerViewController.m", read("Makefile"))

    def test_search_field_filters_as_he_types(self):
        self.assertIn("[self.view addSubview:self.search]", self.picker, "pinned at the top, not scrolled away")
        self.assertIn("self.search.frame = CGRectMake(0, top,", self.picker)
        typed = method(self.picker, "- (void)searchBar:(UISearchBar *)bar textDidChange:")
        self.assertIn("[self filter]", typed)
        self.assertIn("reloadData", typed)
        self.assertIn("ob_subkind_search(", method(self.picker, "- (void)filter {"))

    def test_current_checked_and_not_set_last(self):
        self.assertIn("enum { OBPickWords, OBPickNotSet, OBPickSections };", self.picker)
        cell = method(self.picker, "cellForRowAtIndexPath:")
        self.assertIn('@"Not set"', cell)
        self.assertIn("isEqualToString:self.current", cell)
        self.assertIn("UITableViewCellAccessoryCheckmark", cell)
        pick = method(self.picker, "didSelectRowAtIndexPath:")
        self.assertIn("OBPickNotSet ? nil", pick)
        self.assertIn("pick(word)", pick)

    def test_item_screen_opens_it(self):
        item = read("OBItemViewController.m")
        tap = method(item, "- (void)subkindTapped:(UIButton *)b {")
        self.assertIn("[[OBTypePickerViewController alloc] initWithKind:", tap)
        self.assertIn("pushViewController:picker", tap)
        self.assertNotIn("UIAlertControllerStyleActionSheet", tap, "no longer an action sheet")

    def test_only_theme_colours(self):
        self.assertIsNone(re.search(r"UIColor\.\w+Color\b|\[UIColor \w+Color\]|colorWith(Red|White|Hue):",
                                    self.picker))


if __name__ == "__main__":
    unittest.main()
