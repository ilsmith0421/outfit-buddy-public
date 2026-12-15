"""B8: going back from an outfit to the Vibe picker showed two Rules buttons in the nav bar.

The app needs Theos and an iPhone to run, so this reads OBOutfitViewController.m (bash app/build.sh compiles it)
and plays the screen's nav bar through UIKit's rules for UINavigationItem:
- setting `rightBarButtonItems` (the list) replaces the whole list;
- setting `rightBarButtonItem` (one item) replaces only the first item of the list, and nil removes only the
  first item, so the rest of a list set before stays.
The outfit set [Reroll, Rules]; the Vibe picker then set one Rules item, which replaced Reroll: [Rules, Rules].
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "app", "OutfitBuddy", "OBOutfitViewController.m")

PICKER = "showPicker {"
THINKING = "showThinking:(NSString *)title {"
OUTFIT = "showOutfits {"


def screen_source():
    with open(SOURCE) as f:
        text = f.read()
    start = text.index("@implementation OBOutfitViewController")
    return text[start:text.index("\n@end", start)]


def method(source, signature):
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


class NavBar:
    """UINavigationItem's left and right bar button lists, changed with UIKit's setter rules."""

    def __init__(self, source):
        self.source = source
        self.left, self.right = [], []

    def titles(self, expr):
        """The button titles an expression makes, in order: inline buttons and button properties."""
        out = []
        for title, prop in re.findall(r'initWithTitle:@"([^"]+)"|self\.(\w+Button)\b', expr):
            if not title:
                getter = method(self.source, "- (UIBarButtonItem *)%s {" % prop)
                title = re.search(r'initWithTitle:@"([^"]+)"', getter).group(1)
            out.append(title)
        return out

    def set(self, side, plural, expr):
        items = getattr(self, side)
        if plural:
            items[:] = [] if expr.strip() == "nil" else self.titles(expr)
        elif expr.strip() == "nil":
            del items[:1]
        else:
            (title,) = self.titles(expr)
            items[:1] = [title]

    def run(self, signature):
        """Applies, in order, each bar button change the method makes: direct assignments and setBarLeft:right:."""
        for statement in method(self.source, "- (void)" + signature).split(";"):
            call = re.search(r"\[self setBarLeft:(.*)\s+right:(.*)\]\s*$", statement, re.S)
            if call:
                helper = method(self.source, "- (void)setBarLeft:(NSArray *)left right:(NSArray *)right {")
                assert "self.navigationItem.leftBarButtonItems = left;" in helper
                assert "self.navigationItem.rightBarButtonItems = right;" in helper
                self.set("left", True, call.group(1))
                self.set("right", True, call.group(2))
                continue
            targets = re.findall(r"self\.navigationItem\.(left|right)BarButtonItem(s?)\s*=", statement)
            value = re.split(r"BarButtonItems?\s*=", statement)[-1]
            for side, plural in targets:
                self.set(side, plural == "s", value)


class NavBarTest(unittest.TestCase):
    def setUp(self):
        self.source = screen_source()
        self.bar = NavBar(self.source)

    def test_back_to_vibe_shows_one_rules(self):
        # open an outfit, then tap Vibe (newVibe shows the picker)
        self.assertIn("[self showPicker];", method(self.source, "- (void)newVibe {"))
        self.bar.run(OUTFIT)
        self.assertEqual((self.bar.left, self.bar.right), (["Vibe"], ["Reroll", "Rules"]))
        self.bar.run(PICKER)
        self.assertEqual((self.bar.left, self.bar.right), ([], ["Rules"]))

    def test_every_round_trip_keeps_one_rules(self):
        # picker, pick (thinking), outfit, Reroll (thinking), outfit, Vibe, picker; Stop waiting; twice over
        for state in [PICKER, THINKING, OUTFIT, THINKING, OUTFIT, PICKER, THINKING, PICKER, THINKING, OUTFIT] * 2:
            self.bar.run(state)
            if state == THINKING:
                self.assertEqual((self.bar.left, self.bar.right), ([], []), state)
            else:
                self.assertEqual(self.bar.right.count("Rules"), 1, (state, self.bar.right))

    def test_screen_sets_whole_lists_only(self):
        # a single-item setter over a list another state set leaves the rest of that list behind
        found = re.findall(r"self\.navigationItem\.(?:left|right)BarButtonItem\s*=", self.source)
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
