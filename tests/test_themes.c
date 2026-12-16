// The app themes (app/OutfitBuddy/OBThemeCore.c): every theme has every token as a "#rrggbb" colour and an
// art palette, the three named themes are there with Thrift Shop first (the default), and words stay readable:
// text on paper and on cards at least 4.5:1, secondary text and words on the accent at least 4.5:1 too.
// Built and run by tests/test_themes.py; prints "ok" and exits 0, or names each failure and exits 1.
// "-v" prints every theme's contrasts.
#include <stdio.h>
#include <string.h>
#include "OBThemeCore.h"

static int failures;

static void check(int ok, const char *what, const char *theme) {
	if (ok) return;
	failures++;
	printf("FAIL %s: %s\n", theme, what);
}

static double pair(int theme, int fg, int bg) { return ob_contrast(ob_theme_color(theme, fg), ob_theme_color(theme, bg)); }

int main(int argc, char **argv) {
	int verbose = argc > 1 && strcmp(argv[1], "-v") == 0;
	check(ob_theme_count() == 3, "three themes", "all");
	const char *keys[] = {"thrift-shop", "back-room", "linen"};
	const char *titles[] = {"Thrift Shop", "Back Room", "Linen"};
	const char *art[] = {"thrift", "backroom", "linen"}; // tools/pixelart/palettes.py's keys
	for (int i = 0; i < 3; i++) {
		check(ob_theme_index(keys[i]) == i, "found by its key", keys[i]);
		const ob_theme *t = ob_theme_at(i);
		check(t && strcmp(t->title, titles[i]) == 0, "its title", keys[i]);
		check(t && strcmp(t->art_palette, art[i]) == 0, "its pixel art palette", keys[i]);
	}
	check(ob_theme_index("no-such-theme") == 0, "an unknown key gives the default", "all");
	check(ob_theme_index(NULL) == 0, "no key gives the default", "all");
	check(ob_theme_at(-1) == NULL && ob_theme_at(ob_theme_count()) == NULL, "no theme outside the list", "all");
	check(ob_theme_at(1)->dark == 1 && ob_theme_at(0)->dark == 0 && ob_theme_at(2)->dark == 0, "only Back Room is dark",
			"all");
	check(ob_token_name(OB_TOKEN_COUNT) == NULL && ob_token_name(-1) == NULL, "no name outside the tokens", "all");
	check(ob_theme_color(0, OB_TOKEN_COUNT) == -1, "no colour outside the tokens", "all");
	check(ob_contrast(0x000000, 0xffffff) > 20.9 && ob_contrast(0xffffff, 0x000000) < 21.1, "black on white is 21:1", "all");
	check(ob_contrast(0x777777, 0x777777) == 1.0, "a colour on itself is 1:1", "all");

	for (int i = 0; i < ob_theme_count(); i++) {
		const ob_theme *t = ob_theme_at(i);
		check(t->key && *t->key && t->title && *t->title, "a key and a title", t->key ? t->key : "?");
		check(t->art_palette && *t->art_palette, "an art palette", t->key);
		for (int k = 0; k < OB_TOKEN_COUNT; k++) {
			char what[64];
			snprintf(what, sizeof what, "token %s", ob_token_name(k) ? ob_token_name(k) : "(no name)");
			check(ob_token_name(k) != NULL, what, t->key);
			check(ob_theme_color(i, k) >= 0, what, t->key);
		}
		double ink_paper = pair(i, OB_TOKEN_INK, OB_TOKEN_PAPER), ink_card = pair(i, OB_TOKEN_INK, OB_TOKEN_CARD),
				muted_paper = pair(i, OB_TOKEN_MUTED, OB_TOKEN_PAPER), muted_card = pair(i, OB_TOKEN_MUTED, OB_TOKEN_CARD),
				on_accent = pair(i, OB_TOKEN_ON_ACCENT, OB_TOKEN_ACCENT), accent = pair(i, OB_TOKEN_ACCENT, OB_TOKEN_CARD),
				warning = pair(i, OB_TOKEN_WARNING, OB_TOKEN_CARD);
		if (verbose)
			printf("%s: ink/paper %.2f ink/card %.2f muted/paper %.2f muted/card %.2f on-accent %.2f accent/card %.2f "
					"warning/card %.2f\n", t->key, ink_paper, ink_card, muted_paper, muted_card, on_accent, accent, warning);
		check(ink_paper >= 4.5, "text on paper at least 4.5:1", t->key);
		check(ink_card >= 4.5, "text on a card at least 4.5:1", t->key);
		check(muted_paper >= 4.5, "secondary text on paper at least 4.5:1", t->key);
		check(muted_card >= 4.5, "secondary text on a card at least 4.5:1", t->key);
		check(on_accent >= 4.5, "words on the accent at least 4.5:1", t->key);
		check(accent >= 3.0, "the accent on a card at least 3:1", t->key);
		check(warning >= 4.5, "a warning on a card at least 4.5:1", t->key);
	}
	if (failures) return 1;
	printf("ok %d themes, %d tokens each\n", ob_theme_count(), OB_TOKEN_COUNT);
	return 0;
}
