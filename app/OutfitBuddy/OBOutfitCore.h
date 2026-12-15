// Outfit Buddy outfit rules in plain C (like OBCore): the vibe picker's presets, the outfit's stacking
// order with the jacket toggle, the weather line, the Doesn't work reasons and the checks on a Doesn't work
// answer (docs/API.md, Outfits and Feedback). Tested on Linux by app/tests/outfit_core_test.c.
#ifndef OB_OUTFIT_CORE_H
#define OB_OUTFIT_CORE_H

#include <stddef.h>

// Vibe presets, in the vibe picker's order: casual ones first, dressy last, two to a row (an even count
// keeps the last row full). The name is what POST /outfits gets (server picker.VIBES, same order).
enum { OB_VIBE_CASUAL, OB_VIBE_LAID_BACK, OB_VIBE_LOUNGE, OB_VIBE_OUTDOORS, OB_VIBE_GYM, OB_VIBE_ATHLETIC,
       OB_VIBE_SCHOOL, OB_VIBE_NIGHT_OUT, OB_VIBE_SMART_CASUAL, OB_VIBE_WORK, OB_VIBE_DATE_NIGHT,
       OB_VIBE_SEMI_FORMAL, OB_VIBE_CHURCH, OB_VIBE_FORMAL, OB_VIBE_COUNT };
const char *ob_vibe_name(int vibe);  // "date night"; NULL when out of range
const char *ob_vibe_title(int vibe); // "Date night"
#define OB_VIBE_MAX 200
// the user's own vibe words, tidied like the server does: spaces at the ends cut and runs of spaces made one.
// Returns the length written, 0 for blank, -1 when longer than OB_VIBE_MAX or it does not fit in buf.
int ob_vibe_tidy(char *buf, size_t size, const char *text);

// The outfit's photos, top to bottom. With a jacket shown: jacket, shirt, pants, shoes. Fills out[] (4 kinds,
// OB_JACKET...) and returns how many.
size_t ob_stack_order(int has_jacket, int show_jacket, int out[4]);

// The weather line: "High 58° / low 36°, feels like 47°, 10% rain". A value of OB_NO_VALUE is left out.
#define OB_NO_VALUE (-10000)
int ob_weather_line(char *buf, size_t size, double high, double low, double feels_like, double rain_chance);

// Doesn't work reasons (POST /outfits/ID/doesnt-work), in the order the chips show them.
enum {
	OB_REASON_FIT, OB_REASON_DAMAGED, OB_REASON_STAINED, OB_REASON_LENT, OB_REASON_COLORS_CLASH,
	OB_REASON_PATTERNS_CLASH, OB_REASON_TOO_DRESSY, OB_REASON_TOO_CASUAL, OB_REASON_TOO_WARM, OB_REASON_TOO_COLD,
	OB_REASON_OTHER, OB_REASON_COUNT
};
const char *ob_reason_name(int reason);  // "colors-clash"
const char *ob_reason_title(int reason); // "Colors clash", the chip's words
// What the reason does, shown under the chips: "Retires the pieces", "Asks before changing tags", ...
const char *ob_reason_effect(int reason);
int ob_reason_from_name(const char *name);

// The pieces a Doesn't work names: a bit per kind (1 << OB_SHIRT ...), or OB_PIECES_ALL.
#define OB_PIECES_ALL (1 << 8)
#define OB_TEXT_MAX 500
// Why a Doesn't work cannot be sent yet, or NULL when it can. reason is -1 when no chip is chosen: then
// typed text makes it OB_REASON_OTHER (see ob_doesnt_work_reason).
const char *ob_doesnt_work_problem(int pieces, int has_jacket, int reason, size_t text_len);
// The reason sent: the chosen chip, or OB_REASON_OTHER for typed text with no chip; -1 for neither.
int ob_doesnt_work_reason(int reason, size_t text_len);

// A proposed tag change in words: "Formality 3 to 4 (it is dressier than tagged)".
int ob_tag_change_line(char *buf, size_t size, const char *tag, int from, int to);

#endif
