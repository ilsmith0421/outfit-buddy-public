// Outfit Buddy outfit rules (see OBOutfitCore.h). Plain C, no Foundation, so the host's cc can test it.
#include "OBOutfitCore.h"
#include "OBCore.h"

#include <stdio.h>
#include <string.h>

static const char *const vibe_names[OB_VIBE_COUNT] = {
	"casual", "laid-back", "lounge", "outdoors", "gym", "athletic", "school", "night out",
	"smart casual", "work", "date night", "semi-formal", "church", "formal"};
static const char *const vibe_titles[OB_VIBE_COUNT] = {
	"Casual", "Laid-back", "Lounge", "Outdoors", "Gym", "Athletic", "School", "Night out",
	"Smart casual", "Work", "Date night", "Semi-formal", "Church", "Formal"};

const char *ob_vibe_name(int v) { return v >= 0 && v < OB_VIBE_COUNT ? vibe_names[v] : NULL; }
const char *ob_vibe_title(int v) { return v >= 0 && v < OB_VIBE_COUNT ? vibe_titles[v] : NULL; }

static int is_space(char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r'; }

int ob_vibe_tidy(char *buf, size_t size, const char *text) {
	if (!buf || size == 0) return -1;
	buf[0] = 0;
	if (!text) return 0;
	size_t n = 0;
	int gap = 0;
	for (const char *p = text; *p; p++) {
		if (is_space(*p)) {
			gap = n > 0;
			continue;
		}
		if (gap) {
			if (n + 1 >= size) return -1;
			buf[n++] = ' ';
			gap = 0;
		}
		if (n + 1 >= size) return -1;
		buf[n++] = *p;
	}
	buf[n] = 0;
	// The server counts characters; UTF-8 continuation bytes are not characters.
	size_t chars = 0;
	for (size_t i = 0; i < n; i++)
		if (((unsigned char)buf[i] & 0xC0) != 0x80) chars++;
	return chars > OB_VIBE_MAX ? -1 : (int)n;
}

size_t ob_stack_order(int has_jacket, int show_jacket, int out[4]) {
	size_t n = 0;
	if (has_jacket && show_jacket) out[n++] = OB_JACKET;
	out[n++] = OB_SHIRT;
	out[n++] = OB_PANTS;
	out[n++] = OB_SHOES;
	return n;
}

static int append(char *buf, size_t size, size_t *n, const char *fmt, double v) {
	int w = snprintf(buf + *n, size - *n, fmt, v);
	if (w < 0 || (size_t)w >= size - *n) return -1;
	*n += (size_t)w;
	return 0;
}

int ob_weather_line(char *buf, size_t size, double high, double low, double feels_like, double rain_chance) {
	if (!buf || size == 0) return -1;
	buf[0] = 0;
	size_t n = 0;
	int any = 0;
	if (high != OB_NO_VALUE) {
		if (append(buf, size, &n, "High %.0f\xC2\xB0", high)) return -1;
		any = 1;
	}
	if (low != OB_NO_VALUE) {
		if (append(buf, size, &n, any ? " / low %.0f\xC2\xB0" : "Low %.0f\xC2\xB0", low)) return -1;
		any = 1;
	}
	if (feels_like != OB_NO_VALUE) {
		if (append(buf, size, &n, any ? ", feels like %.0f\xC2\xB0" : "Feels like %.0f\xC2\xB0", feels_like)) return -1;
		any = 1;
	}
	if (rain_chance != OB_NO_VALUE) {
		if (append(buf, size, &n, any ? ", %.0f%% rain" : "%.0f%% rain", rain_chance)) return -1;
	}
	return (int)n;
}

static const char *const reason_names[OB_REASON_COUNT] = {
	"fit", "damaged", "stained", "lent", "colors-clash", "patterns-clash", "too-dressy", "too-casual", "too-warm",
	"too-cold", "other"};
static const char *const reason_titles[OB_REASON_COUNT] = {
	"Doesn't fit", "Damaged", "Stained", "Lent out", "Colors clash", "Patterns clash", "Too dressy", "Too casual",
	"Too warm", "Too cold", "Other"};
static const char *const reason_effects[OB_REASON_COUNT] = {
	"Retires the pieces now. You can undo it.",
	"Retires the pieces now. You can undo it.",
	"Marks the pieces unavailable now. You can undo it.",
	"Marks the pieces unavailable now. You can undo it.",
	"Saves a never-pair rule for the pieces now.",
	"Saves a never-pair rule for the pieces now.",
	"Proposes a formality change. You save or edit it first.",
	"Proposes a formality change. You save or edit it first.",
	"Proposes a warmth change. You save or edit it first.",
	"Proposes a warmth change. You save or edit it first.",
	"Claude reads your words and proposes a rule. You save or edit it first.",
};

const char *ob_reason_name(int r) { return r >= 0 && r < OB_REASON_COUNT ? reason_names[r] : NULL; }
const char *ob_reason_title(int r) { return r >= 0 && r < OB_REASON_COUNT ? reason_titles[r] : NULL; }
const char *ob_reason_effect(int r) { return r >= 0 && r < OB_REASON_COUNT ? reason_effects[r] : NULL; }

int ob_reason_from_name(const char *name) {
	for (int i = 0; name && i < OB_REASON_COUNT; i++)
		if (strcmp(name, reason_names[i]) == 0) return i;
	return -1;
}

int ob_doesnt_work_reason(int reason, size_t text_len) {
	if (reason >= 0 && reason < OB_REASON_COUNT) return reason;
	return text_len > 0 ? OB_REASON_OTHER : -1;
}

const char *ob_doesnt_work_problem(int pieces, int has_jacket, int reason, size_t text_len) {
	int kinds = (1 << OB_SHIRT) | (1 << OB_PANTS) | (1 << OB_SHOES) | (1 << OB_JACKET);
	if (!(pieces & (kinds | OB_PIECES_ALL))) return "Choose the pieces that don't work.";
	if ((pieces & (1 << OB_JACKET)) && !has_jacket) return "This outfit has no jacket.";
	int r = ob_doesnt_work_reason(reason, text_len);
	if (r < 0) return "Choose a reason or type one.";
	if (r == OB_REASON_OTHER && text_len == 0) return "Say what's wrong in a few words.";
	if (text_len > OB_TEXT_MAX) return "Keep it under 500 characters.";
	return NULL;
}

int ob_tag_change_line(char *buf, size_t size, const char *tag, int from, int to) {
	if (!buf || size == 0 || !tag) return -1;
	const char *why = "";
	int warmth = strcmp(tag, "warmth") == 0;
	if (!warmth && strcmp(tag, "formality") != 0) return -1;
	if (to > from) why = warmth ? "it is warmer than tagged" : "it is dressier than tagged";
	else if (to < from) why = warmth ? "it is cooler than tagged" : "it is more casual than tagged";
	int w = to == from ? snprintf(buf, size, "%s stays %d", warmth ? "Warmth" : "Formality", to)
			: snprintf(buf, size, "%s %d to %d (%s)", warmth ? "Warmth" : "Formality", from, to, why);
	return w < 0 || (size_t)w >= size ? -1 : w;
}
