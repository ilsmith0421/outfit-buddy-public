// The app themes (see OBThemeCore.h).
#include "OBThemeCore.h"
#include <math.h>
#include <string.h>

static const ob_theme themes[] = {
	// The default: warm cream paper, walnut ink and wood, rust and mustard.
	// art_palette: the key of the theme's palette in tools/pixelart/palettes.py (F61's pixel art).
	{"thrift-shop", "Thrift Shop", "thrift", 0, {
		[OB_TOKEN_PAPER] = "#f5efe6",
		[OB_TOKEN_CARD] = "#fffaf3",
		[OB_TOKEN_INK] = "#3a2819",
		[OB_TOKEN_MUTED] = "#7d6852",
		[OB_TOKEN_LINE] = "#e2d6c5",
		[OB_TOKEN_CARD_LINE] = "#e9dfd1",
		[OB_TOKEN_ACCENT] = "#b4532a",
		[OB_TOKEN_ON_ACCENT] = "#ffffff",
		[OB_TOKEN_HIGHLIGHT] = "#c8962e",
		[OB_TOKEN_WARNING] = "#b03c0c",
		[OB_TOKEN_TAB_BAR] = "#efe7db",
		[OB_TOKEN_TAB_OFF] = "#a3907c",
		[OB_TOKEN_FORM] = "#c6beb4",
		[OB_TOKEN_FORM_LIGHT] = "#d6cfc6",
		[OB_TOKEN_FORM_SHADE] = "#aba297",
		[OB_TOKEN_STAND] = "#7a5a3e",
	}},
	// Dark: the shop's back room after hours, deep brown-black under a lamp's amber.
	{"back-room", "Back Room", "backroom", 1, {
		[OB_TOKEN_PAPER] = "#1e1814",
		[OB_TOKEN_CARD] = "#2a221c",
		[OB_TOKEN_INK] = "#f2e6d4",
		[OB_TOKEN_MUTED] = "#b4a28c",
		[OB_TOKEN_LINE] = "#3d3229",
		[OB_TOKEN_CARD_LINE] = "#463a30",
		[OB_TOKEN_ACCENT] = "#e8a33d",
		[OB_TOKEN_ON_ACCENT] = "#1e1814",
		[OB_TOKEN_HIGHLIGHT] = "#c9843a",
		[OB_TOKEN_WARNING] = "#f07a52",
		[OB_TOKEN_TAB_BAR] = "#17120f",
		[OB_TOKEN_TAB_OFF] = "#85745f",
		[OB_TOKEN_FORM] = "#7a7067",
		[OB_TOKEN_FORM_LIGHT] = "#8c8279",
		[OB_TOKEN_FORM_SHADE] = "#635a52",
		[OB_TOKEN_STAND] = "#4e4038",
	}},
	// Light sage and oat, like a linen shirt by a window.
	{"linen", "Linen", "linen", 0, {
		[OB_TOKEN_PAPER] = "#eef0e5",
		[OB_TOKEN_CARD] = "#f9f7ef",
		[OB_TOKEN_INK] = "#2b3327",
		[OB_TOKEN_MUTED] = "#636d5c",
		[OB_TOKEN_LINE] = "#d5dac9",
		[OB_TOKEN_CARD_LINE] = "#dfe1d3",
		[OB_TOKEN_ACCENT] = "#56704b",
		[OB_TOKEN_ON_ACCENT] = "#ffffff",
		[OB_TOKEN_HIGHLIGHT] = "#b89a5e",
		[OB_TOKEN_WARNING] = "#a8402a",
		[OB_TOKEN_TAB_BAR] = "#e6e9dc",
		[OB_TOKEN_TAB_OFF] = "#949d8a",
		[OB_TOKEN_FORM] = "#cfcabc",
		[OB_TOKEN_FORM_LIGHT] = "#dedacf",
		[OB_TOKEN_FORM_SHADE] = "#b3ad9e",
		[OB_TOKEN_STAND] = "#9c8f76",
	}},
};

static const char *token_names[OB_TOKEN_COUNT] = {
	[OB_TOKEN_PAPER] = "paper",
	[OB_TOKEN_CARD] = "card",
	[OB_TOKEN_INK] = "ink",
	[OB_TOKEN_MUTED] = "muted",
	[OB_TOKEN_LINE] = "line",
	[OB_TOKEN_CARD_LINE] = "card_line",
	[OB_TOKEN_ACCENT] = "accent",
	[OB_TOKEN_ON_ACCENT] = "on_accent",
	[OB_TOKEN_HIGHLIGHT] = "highlight",
	[OB_TOKEN_WARNING] = "warning",
	[OB_TOKEN_TAB_BAR] = "tab_bar",
	[OB_TOKEN_TAB_OFF] = "tab_off",
	[OB_TOKEN_FORM] = "form",
	[OB_TOKEN_FORM_LIGHT] = "form_light",
	[OB_TOKEN_FORM_SHADE] = "form_shade",
	[OB_TOKEN_STAND] = "stand",
};

int ob_theme_count(void) { return (int)(sizeof themes / sizeof themes[0]); }

const ob_theme *ob_theme_at(int i) { return i >= 0 && i < ob_theme_count() ? &themes[i] : NULL; }

int ob_theme_index(const char *key) {
	for (int i = 0; key && i < ob_theme_count(); i++)
		if (strcmp(themes[i].key, key) == 0) return i;
	return 0;
}

const char *ob_token_name(int token) { return token >= 0 && token < OB_TOKEN_COUNT ? token_names[token] : NULL; }

static int hex_digit(char c) {
	if (c >= '0' && c <= '9') return c - '0';
	if (c >= 'a' && c <= 'f') return c - 'a' + 10;
	if (c >= 'A' && c <= 'F') return c - 'A' + 10;
	return -1;
}

long ob_theme_color(int theme, int token) {
	const ob_theme *t = ob_theme_at(theme);
	if (!t || token < 0 || token >= OB_TOKEN_COUNT) return -1;
	const char *s = t->colors[token];
	if (!s || strlen(s) != 7 || s[0] != '#') return -1;
	long rgb = 0;
	for (int i = 1; i < 7; i++) {
		int d = hex_digit(s[i]);
		if (d < 0) return -1;
		rgb = rgb * 16 + d;
	}
	return rgb;
}

static double channel(long v) {
	double c = v / 255.0;
	return c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4);
}

static double luminance(long rgb) {
	return 0.2126 * channel((rgb >> 16) & 0xff) + 0.7152 * channel((rgb >> 8) & 0xff) + 0.0722 * channel(rgb & 0xff);
}

double ob_contrast(long a, long b) {
	double la = luminance(a), lb = luminance(b);
	return la > lb ? (la + 0.05) / (lb + 0.05) : (lb + 0.05) / (la + 0.05);
}
