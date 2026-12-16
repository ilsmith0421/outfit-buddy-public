// The app themes as plain C, so the host's cc can check them (tests/test_themes.c): each theme is a full set
// of colour tokens plus the name of the art palette its pixel art uses. OBTheme.m turns the tokens into
// UIColors; screens only ever ask OBTheme for a token, never for a colour of their own.
#ifndef OB_THEME_CORE_H
#define OB_THEME_CORE_H

typedef enum {
	OB_TOKEN_PAPER,      // the screens' background
	OB_TOKEN_CARD,       // cards, pill buttons and fields
	OB_TOKEN_INK,        // text
	OB_TOKEN_MUTED,      // secondary text: notes, captions, counts
	OB_TOKEN_LINE,       // hairlines and borders
	OB_TOKEN_CARD_LINE,  // a card's border
	OB_TOKEN_ACCENT,     // the one accent: main buttons, links, a chosen choice
	OB_TOKEN_ON_ACCENT,  // words on the accent
	OB_TOKEN_HIGHLIGHT,  // a second, quieter accent: switches and the refresh spinner
	OB_TOKEN_WARNING,    // a problem worth seeing: a deleted piece, a damaged one
	OB_TOKEN_TAB_BAR,    // the tab bar's background
	OB_TOKEN_TAB_OFF,    // tab icons not chosen
	OB_TOKEN_FORM,       // the mannequin's dress form
	OB_TOKEN_FORM_LIGHT, // its lighter middle
	OB_TOKEN_FORM_SHADE, // its shaded sides
	OB_TOKEN_STAND,      // its stand
	OB_TOKEN_COUNT
} ob_token;

typedef struct {
	const char *key;         // saved on the phone: "thrift-shop", "back-room", "linen"
	const char *title;       // shown in Settings
	const char *art_palette; // the pixel art palette that goes with it (tools/pixelart/palettes.py's key)
	int dark;                // 1: light words on a dark paper (light status bar, dark bars and keyboard)
	const char *colors[OB_TOKEN_COUNT]; // "#rrggbb" each
} ob_theme;

int ob_theme_count(void);
const ob_theme *ob_theme_at(int i);  // NULL outside 0..count-1
int ob_theme_index(const char *key); // the theme with that key; the default (0, Thrift Shop) when unknown
const char *ob_token_name(int token); // "paper", "card", ...; NULL outside the tokens
long ob_theme_color(int theme, int token); // 0xRRGGBB, or -1 when missing or not "#rrggbb"
double ob_contrast(long a, long b);        // the WCAG contrast ratio of two 0xRRGGBB colours, 1 to 21

#endif
