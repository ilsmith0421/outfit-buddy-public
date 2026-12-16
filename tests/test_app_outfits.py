"""The iPhone app's outfit rules (app/OutfitBuddy/OBOutfitCore.c): the vibe picker's presets, the stacking order
with the jacket toggle, the weather line, the Doesn't work reasons and checks, and the tag change words.

The app is Objective-C built with Theos for iOS, which cannot run here; its rules are plain C so the host's
cc builds and runs app/tests/outfit_core_test.c. Skipped when there is no cc."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

from outfit_buddy import feedback, picker  # noqa: E402

APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


@unittest.skipUnless(CC, "no C compiler")
class AppOutfitCoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ob-outfit-core-")
        cls.exe = os.path.join(cls.tmp, "outfit_core_test")
        subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                        os.path.join(APP, "OBCore.c"), os.path.join(APP, "OBOutfitCore.c"),
                        os.path.join(ROOT, "app", "tests", "outfit_core_test.c"),
                        "-o", cls.exe], check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_outfit_core_checks_pass(self):
        r = subprocess.run([self.exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)

    def test_reasons_match_the_server(self):
        """The Doesn't work chips are the server's reasons (server/outfit_buddy/feedback.py), in its order."""
        r = subprocess.run([self.exe, "reasons"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tuple(r.stdout.split()), tuple(feedback.REASONS))

    def test_vibes_match_the_server(self):
        """The vibe picker's presets are the server's (server/outfit_buddy/picker.py VIBES)."""
        with open(os.path.join(APP, "OBOutfitCore.c")) as f:
            core = f.read()
        words = re.search(r'vibe_names\[[A-Z_]+\] = \{([^}]*)\}', core).group(1)
        self.assertEqual(tuple(re.findall(r'"([a-z -]+)"', words)), tuple(picker.VIBES))

    def test_new_files_are_built(self):
        """Every app source file is in the Makefile, so the .ipa holds the outfit screens."""
        with open(os.path.join(APP, "Makefile")) as f:
            makefile = f.read()
        for name in sorted(os.listdir(APP)):
            if name.endswith((".m", ".c")):
                self.assertIn(name, makefile)


def read_app(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def app_method(source, signature):
    """The body of the Objective-C method that starts with signature."""
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


def rule_body(signature):
    """F63: the JSON body an OBClient add-a-rule method sends to POST /rules/confirm, read from OBClient.m."""
    client = read_app("OBClient.m")
    send = app_method(client, "- (void)addRule:(NSDictionary *)body done:")
    assert '[self request:@"POST" path:@"/rules/confirm" json:body]' in send, send
    return re.search(r"addRule:(@\{.*?\}) done:done", app_method(client, signature)).group(1)


class AddRuleSourceTest(unittest.TestCase):
    """F63: the Rules screen's + adds a note or a never-pair with no outfit rated."""

    def test_client_requests(self):
        header = read_app("OBClient.h")
        self.assertIn("- (void)addNoteRule:(NSString *)text done:", header)
        self.assertIn("- (void)addNeverPair:(long)first with:(long)second done:", header)
        self.assertEqual(rule_body("- (void)addNoteRule:(NSString *)text done:"),
                         '@{@"type": @"note", @"text": text}')
        self.assertEqual(rule_body("- (void)addNeverPair:(long)first with:(long)second done:"),
                         '@{@"type": @"never_pair", @"items": @[@(first), @(second)]}')

    def test_rules_screen_plus(self):
        screen = read_app("OBRulesViewController.m")
        load = app_method(screen, "- (void)viewDidLoad {")
        self.assertIn("UIBarButtonSystemItemAdd target:self action:@selector(addTapped:)", load)
        plus = app_method(screen, "- (void)addTapped:(UIBarButtonItem *)button {")
        self.assertIn('@"New rule"', plus)
        self.assertIn('@"Never pair two pieces"', plus)
        note = app_method(screen, "- (void)newNote:(NSString *)draft {")
        self.assertIn("field.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark", note)
        self.assertIn("lengthOfBytesUsingEncoding:NSUTF32StringEncoding] / 4 > OB_NOTE_MAX", note,
                      "counted in characters, as the server's len() does")
        self.assertIn('componentsJoinedByString:@" "', note, "spaces tidied as the server does first")
        self.assertIn("addNoteRule:text done:", note)
        self.assertIn("[weak reload]", note, "the list reloads, the new rule last")
        pair = app_method(screen, "- (void)newPair {")
        self.assertIn("addNeverPair:first.itemID with:second.itemID", pair)
        self.assertIn("[weak reload]", pair)


class AddRuleServerTest(unittest.TestCase):
    """F63: the bodies the app sends, against a real server process: the rule shows last on GET /rules."""

    @classmethod
    def setUpClass(cls):
        from tests import test_server
        cls.test_server = test_server
        test_server.ServerTest.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        cls.test_server.ServerTest.tearDownClass.__func__(cls)

    def test_note_shows_last(self):
        self.assertIn('@"text": text', rule_body("- (void)addNoteRule:(NSString *)text done:"))
        status, answer = self.client.call("POST", "/rules/confirm", {"type": "note", "text": "No shorts to church"})
        self.assertEqual(status, 201, answer)
        status, rules = self.client.call("GET", "/rules")
        self.assertEqual(status, 200, rules)
        self.assertEqual((rules[-1]["type"], rules[-1]["text"]), ("note", "No shorts to church"))
        status, answer = self.client.call("POST", "/rules/confirm", {"type": "note", "text": "x" * 301})
        self.assertEqual(status, 400, "the server's limit is the app's OB_NOTE_MAX, 300")

    def test_never_pair_shows_last(self):
        self.assertIn('@"items": @[@(first), @(second)]',
                      rule_body("- (void)addNeverPair:(long)first with:(long)second done:"))
        ids = []
        for kind in ("shirt", "pants"):
            status, item = self.client.upload_raw(kind)
            self.assertEqual(status, 201, item)
            ids.append(item["id"])
        status, answer = self.client.call("POST", "/rules/confirm", {"type": "never_pair", "items": ids})
        self.assertEqual(status, 201, answer)
        status, rules = self.client.call("GET", "/rules")
        self.assertEqual((rules[-1]["type"], sorted(rules[-1]["items"])), ("never_pair", sorted(ids)))
        status, answer = self.client.call("POST", "/rules/confirm", {"type": "never_pair", "items": ids[::-1]})
        self.assertEqual(status, 200, answer)
        self.assertTrue(answer.get("already") or answer["rule"].get("already"),
                        "the screen tells the user it is already a rule")


if __name__ == "__main__":
    unittest.main()
