// Outfit Buddy core (see OBCore.h). Plain C, no Foundation, so the host's cc can test it.
#include "OBCore.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *const kind_names[OB_KIND_COUNT] = {"jacket", "shirt", "pants", "shoes", "belt", "watch"};
static const char *const kind_titles[OB_KIND_COUNT] = {"Jacket", "Shirt", "Pants", "Shoes", "Belt", "Watch"};
static const char *const kind_sections[OB_KIND_COUNT] = {"Jackets", "Shirts", "Pants", "Shoes", "Belts", "Watches"};
static const char *const kind_hints[OB_KIND_COUNT] = {
	"Jacket: chest up, worn open over a plain shirt. Fit your head and shoulders in the outline.",
	"Shirt: chest up. Fit your head and shoulders in the outline.",
	"Pants: waist to ankles. Waistband on the top line, ankles at the bottom.",
	"Shoes: a close-up of your feet. Stand with your feet in the two outlines.",
	"Belt: a close-up of your waist with the belt on. Belt across the band, buckle in the middle box.",
	"Watch: a close-up of your wrist, back of the hand up. Arm between the lines, watch face in the circle.",
};
static const char *const status_names[OB_STATUS_COUNT] = {"available", "laundry", "unavailable", "retired"};
static const char *const status_titles[OB_STATUS_COUNT] = {"Available", "Laundry", "Unavailable", "Retired"};

const char *ob_kind_name(int kind) { return kind >= 0 && kind < OB_KIND_COUNT ? kind_names[kind] : NULL; }
const char *ob_kind_title(int kind) { return kind >= 0 && kind < OB_KIND_COUNT ? kind_titles[kind] : NULL; }
const char *ob_kind_section(int kind) { return kind >= 0 && kind < OB_KIND_COUNT ? kind_sections[kind] : NULL; }
const char *ob_kind_hint(int kind) { return kind >= 0 && kind < OB_KIND_COUNT ? kind_hints[kind] : NULL; }

int ob_kind_from_name(const char *name) {
	for (int i = 0; name && i < OB_KIND_COUNT; i++)
		if (strcmp(name, kind_names[i]) == 0) return i;
	return -1;
}

int ob_kind_optional(int kind) { return kind == OB_JACKET || kind == OB_BELT || kind == OB_WATCH; }

size_t ob_belt_watch_order(int has_belt, int has_watch, int out[2]) {
	size_t n = 0;
	if (has_belt) out[n++] = OB_BELT;
	if (has_watch) out[n++] = OB_WATCH;
	return n;
}

const char *ob_status_name(int s) { return s >= 0 && s < OB_STATUS_COUNT ? status_names[s] : NULL; }
const char *ob_status_title(int s) { return s >= 0 && s < OB_STATUS_COUNT ? status_titles[s] : NULL; }

int ob_status_from_name(const char *name) {
	for (int i = 0; name && i < OB_STATUS_COUNT; i++)
		if (strcmp(name, status_names[i]) == 0) return i;
	return -1;
}

const char *ob_tag_status_title(const char *tag_status) {
	if (!tag_status) return "Not tagged";
	if (strcmp(tag_status, "tagging") == 0) return "Tagging...";
	if (strcmp(tag_status, "tagged") == 0) return "Tagged";
	if (strcmp(tag_status, "failed") == 0) return "Tagging failed";
	return "Not tagged";
}

// Days from 1970-01-01 to a proleptic Gregorian date (Howard Hinnant's days_from_civil).
static long days_from_civil(long y, long m, long d) {
	y -= m <= 2;
	long era = (y >= 0 ? y : y - 399) / 400;
	long yoe = y - era * 400;
	long doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
	long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
	return era * 146097 + doe - 719468;
}

long ob_day_number(const char *s) {
	if (!s) return -1;
	for (int i = 0; i < 10; i++) {
		if (i == 4 || i == 7) {
			if (s[i] != '-') return -1;
		} else if (s[i] < '0' || s[i] > '9') {
			return -1;
		}
	}
	if (s[10] != '\0' && s[10] != 'T' && s[10] != ' ') return -1;
	long y = strtol(s, NULL, 10), m = (s[5] - '0') * 10 + (s[6] - '0'), d = (s[8] - '0') * 10 + (s[9] - '0');
	static const int month_days[12] = {31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
	if (m < 1 || m > 12 || d < 1 || d > month_days[m - 1]) return -1;
	int leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
	if (m == 2 && d == 29 && !leap) return -1;
	return days_from_civil(y, m, d);
}

int ob_items_path(char *buf, size_t size, const char *kind, const char *status) {
	if ((kind && ob_kind_from_name(kind) < 0) || (status && ob_status_from_name(status) < 0)) return -1;
	int n;
	if (kind && status) n = snprintf(buf, size, "/items?kind=%s&status=%s", kind, status);
	else if (kind) n = snprintf(buf, size, "/items?kind=%s", kind);
	else if (status) n = snprintf(buf, size, "/items?status=%s", status);
	else n = snprintf(buf, size, "/items");
	return n < 0 || (size_t)n >= size ? -1 : n;
}

int ob_repeat_days_ok(long days) { return days >= 0 && days <= 365; }

void ob_note_wears(OBForgotten *items, size_t n, const long *wear_days, const long *wear_items, size_t wears) {
	for (size_t i = 0; i < n; i++) items[i].last_worn = -1;
	for (size_t w = 0; w < wears; w++) {
		for (int k = 0; k < OB_WEAR_PIECES; k++) {
			long id = wear_items[w * OB_WEAR_PIECES + k];
			if (id <= 0) continue;
			for (size_t i = 0; i < n; i++)
				if (items[i].id == id && wear_days[w] > items[i].last_worn) items[i].last_worn = wear_days[w];
		}
	}
}

static int forgotten_order(const void *a, const void *b) {
	const OBForgotten *x = a, *y = b;
	if (x->days != y->days) return x->days > y->days ? -1 : 1;
	return (x->id > y->id) - (x->id < y->id);
}

size_t ob_forgotten(OBForgotten *items, size_t n, long today, long threshold) {
	size_t kept = 0;
	for (size_t i = 0; i < n; i++) {
		OBForgotten it = items[i];
		if (it.status == OB_RETIRED) continue;
		long since = it.last_worn >= 0 ? it.last_worn : it.created_day;
		if (since < 0) continue; // no date to count from
		it.days = today - since;
		if (it.days >= threshold) items[kept++] = it;
	}
	qsort(items, kept, sizeof *items, forgotten_order);
	return kept;
}

// NSURLError codes (Foundation's NSURLError.h), so this file needs no Foundation.
int ob_net_problem(int is_url_error, long code) {
	if (!is_url_error) return OB_NET_OTHER;
	switch (code) {
	case -1001: // TimedOut
	case -1003: // CannotFindHost
	case -1004: // CannotConnectToHost
	case -1005: // NetworkConnectionLost
	case -1006: // DNSLookupFailed
	case -1009: // NotConnectedToInternet
	case -1018: // InternationalRoamingOff
	case -1020: // DataNotAllowed
		return OB_NET_UNREACHABLE;
	case -999:  // Cancelled: the app cancels the TLS challenge when the server does not chain to the Home CA
	case -1200: // SecureConnectionFailed
	case -1201: // ServerCertificateHasBadDate
	case -1202: // ServerCertificateUntrusted
	case -1203: // ServerCertificateHasUnknownRoot
	case -1204: // ServerCertificateNotYetValid
	case -1206: // ClientCertificateRequired
		return OB_NET_UNTRUSTED;
	default:
		return OB_NET_OTHER;
	}
}

// Sending it twice does no harm: the server ends in the same state (docs/API.md; PATCH sets fields).
static int ob_method_repeatable(const char *method) {
	// Not DELETE: a second one after the first went through answers 404, an error for something that worked.
	static const char *const ok[] = {"GET", "HEAD", "PATCH"};
	if (!method) return 1; // NSURLRequest's default method is GET
	for (size_t i = 0; i < sizeof ok / sizeof ok[0]; i++)
		if (strcmp(method, ok[i]) == 0) return 1;
	return 0;
}

double ob_retry_delay(const char *method, int failures, int is_url_error, long code) {
	if (failures < 1 || failures > OB_RETRY_MAX) return -1;
	if (ob_net_problem(is_url_error, code) != OB_NET_UNREACHABLE) return -1;
	int may_have_arrived = code == -1001 || code == -1005; // TimedOut, NetworkConnectionLost
	if (may_have_arrived && !ob_method_repeatable(method)) return -1;
	if (code == -1001 && failures > 1) return -1;
	return 0.5 * (double)(1 << (failures - 1));
}

int ob_cover_retries(int is_url_error, long code) {
	return ob_retry_delay("POST", 1, is_url_error, code) >= 0;
}

double ob_cover_retry_delay(int tries) {
	if (tries < 1) tries = 1;
	if (tries > 4) return 30;
	return 3.0 * (double)(1 << (tries - 1));
}

static OBGuideShape ellipse(double cx, double cy, double rx, double ry) {
	OBGuideShape s = {OB_SHAPE_ELLIPSE, 1, 2, {{cx, cy}, {rx, ry}}};
	return s;
}

static OBGuideShape line(int closed, int count, const double (*pts)[2]) {
	OBGuideShape s = {OB_SHAPE_LINE, closed, count, {{0}}};
	memcpy(s.pts, pts, sizeof(double) * 2 * (size_t)count);
	return s;
}

static OBGuideShape curve(int closed, int count, const double (*pts)[2]) {
	OBGuideShape s = line(closed, count, pts);
	s.type = OB_SHAPE_CURVE;
	return s;
}

// The same shape on the other side of the body (x mirrored about the middle).
static OBGuideShape mirrored(OBGuideShape s) {
	if (s.type == OB_SHAPE_ELLIPSE) s.pts[0][0] = 1 - s.pts[0][0];
	else
		for (int i = 0; i < s.count; i++) s.pts[i][0] = 1 - s.pts[i][0];
	return s;
}

// The crop square runs from y 1/6 to 7/6 of the 1 x 4/3 frame; each piece of clothing is drawn inside it.
static size_t upper_body(OBGuideShape *out) {
	// A small head at the top (mostly above the square), the neck, then the shoulders sloping out and the
	// sides of the body down past the bottom of the frame; the inner line of each arm.
	static const double side[7][2] = {
		{0.10, 1.333}, {0.095, 1.0}, {0.11, 0.66}, {0.17, 0.47}, {0.30, 0.385}, {0.415, 0.345}, {0.435, 0.26},
	};
	static const double arm[4][2] = {{0.25, 1.333}, {0.235, 1.0}, {0.235, 0.72}, {0.215, 0.56}};
	out[0] = ellipse(0.5, 0.15, 0.095, 0.12);
	out[1] = curve(0, 7, side);
	out[2] = mirrored(out[1]);
	out[3] = curve(0, 4, arm);
	out[4] = mirrored(out[3]);
	return 5;
}

size_t ob_guide(int kind, OBGuideShape *out) {
	// A round shirt neckline under the neck.
	static const double neckline[3][2] = {{0.415, 0.345}, {0.5, 0.42}, {0.585, 0.345}};
	switch (kind) {
	case OB_SHIRT: {
		size_t n = upper_body(out);
		out[n++] = curve(0, 3, neckline);
		return n;
	}
	case OB_JACKET: {
		// The jacket hangs open over a plain shirt: each front edge folds out as a lapel at the collar, then
		// runs down past the bottom of the frame.
		static const double front[5][2] = {{0.41, 0.35}, {0.35, 0.47}, {0.40, 0.62}, {0.38, 0.95}, {0.39, 1.333}};
		size_t n = upper_body(out);
		out[n++] = curve(0, 3, neckline);
		out[n] = curve(0, 5, front);
		out[n + 1] = mirrored(out[n]);
		return n + 2;
	}
	case OB_PANTS: {
		// The waistband across the top of the square, the outer and inner side of each leg (the inner sides
		// meet at the crotch) and the hems just above the bottom of the square.
		static const double band[4][2] = {{0.26, 0.20}, {0.74, 0.20}, {0.74, 0.26}, {0.26, 0.26}};
		static const double outer[4][2] = {{0.26, 0.26}, {0.245, 0.45}, {0.27, 0.80}, {0.30, 1.13}};
		static const double inner[7][2] = {
			{0.445, 1.13}, {0.46, 0.80}, {0.475, 0.58}, {0.50, 0.52}, {0.525, 0.58}, {0.54, 0.80}, {0.555, 1.13},
		};
		static const double hem[2][2] = {{0.30, 1.13}, {0.445, 1.13}};
		out[0] = line(1, 4, band);
		out[1] = curve(0, 4, outer);
		out[2] = mirrored(out[1]);
		out[3] = curve(0, 7, inner);
		out[4] = line(0, 2, hem);
		out[5] = mirrored(out[4]);
		return 6;
	}
	case OB_SHOES: {
		// Two shoes seen from above and in front: a narrow heel at the top, widening to round toes at the
		// bottom; the bottom of each leg comes down to the heel.
		static const double foot[12][2] = {
			{0.31, 0.52}, {0.355, 0.54}, {0.385, 0.64}, {0.405, 0.82}, {0.41, 0.98}, {0.385, 1.09},
			{0.31, 1.12}, {0.24, 1.08}, {0.215, 0.96}, {0.225, 0.80}, {0.24, 0.64}, {0.265, 0.54},
		};
		static const double leg_out[3][2] = {{0.25, 0.0}, {0.26, 0.30}, {0.275, 0.55}};
		static const double leg_in[3][2] = {{0.39, 0.0}, {0.38, 0.30}, {0.365, 0.55}};
		out[0] = curve(1, 12, foot);
		out[1] = mirrored(out[0]);
		out[2] = curve(0, 3, leg_out);
		out[3] = curve(0, 3, leg_in);
		out[4] = mirrored(out[2]);
		out[5] = mirrored(out[3]);
		return 6;
	}
	case OB_BELT: {
		// A small item, so a close-up of the waist: the sides of the body down the frame, the belt as a band
		// across the middle of the square from side to side, and the buckle as a box in the middle of it.
		static const double side[4][2] = {{0.17, 0.0}, {0.15, 0.45}, {0.14, 0.85}, {0.16, 1.333}};
		static const double band[4][2] = {{0.15, 0.59}, {0.85, 0.59}, {0.85, 0.75}, {0.15, 0.75}};
		static const double buckle[4][2] = {{0.42, 0.55}, {0.58, 0.55}, {0.58, 0.79}, {0.42, 0.79}};
		static const double fly[3][2] = {{0.5, 0.79}, {0.505, 0.95}, {0.49, 1.12}};
		out[0] = curve(0, 4, side);
		out[1] = mirrored(out[0]);
		out[2] = line(1, 4, band);
		out[3] = line(1, 4, buckle);
		out[4] = curve(0, 3, fly);
		return 5;
	}
	case OB_WATCH: {
		// A small item, so a close-up of the wrist, back of the hand up: the forearm comes up from the bottom of
		// the frame and widens into the hand at the top; the strap goes round the wrist in the middle of the
		// square, the watch face a circle on it.
		static const double arm[5][2] = {{0.17, 1.333}, {0.20, 1.0}, {0.25, 0.66}, {0.23, 0.36}, {0.12, 0.0}};
		static const double strap[4][2] = {{0.25, 0.57}, {0.75, 0.57}, {0.75, 0.75}, {0.25, 0.75}};
		out[0] = curve(0, 5, arm);
		out[1] = mirrored(out[0]);
		out[2] = line(1, 4, strap);
		out[3] = ellipse(0.5, 0.66, 0.16, 0.16);
		return 4;
	}
	default:
		return 0;
	}
}

int ob_guide_segments(const OBGuideShape *s) {
	if (s->type == OB_SHAPE_ELLIPSE || s->count < 2) return 0;
	return s->closed ? s->count : s->count - 1;
}

// A curve is a Catmull-Rom spline through its points: segment i runs from point i to point i+1, its control
// points set by the points either side (an open curve's ends repeat their own point).
void ob_guide_segment(const OBGuideShape *s, int i, double c1[2], double c2[2], double end[2]) {
	int n = s->count;
	int i1 = i, i2 = (i + 1) % n;
	int i0 = s->closed ? (i - 1 + n) % n : (i > 0 ? i - 1 : i);
	int i3 = s->closed ? (i + 2) % n : (i + 2 < n ? i + 2 : i2);
	for (int k = 0; k < 2; k++) {
		end[k] = s->pts[i2][k];
		if (s->type == OB_SHAPE_CURVE) {
			c1[k] = s->pts[i1][k] + (s->pts[i2][k] - s->pts[i0][k]) / 6;
			c2[k] = s->pts[i2][k] - (s->pts[i3][k] - s->pts[i1][k]) / 6;
		} else {
			c1[k] = s->pts[i1][k];
			c2[k] = s->pts[i2][k];
		}
	}
}

static const char *const guide_hints[OB_KIND_COUNT] = {
	"Chest up, jacket open",
	"Chest up, shirt centered",
	"Waistband on the top line",
	"Both feet in the outlines",
	"Buckle in the middle box",
	"Watch face in the circle",
};

const char *ob_guide_hint(int kind) { return kind >= 0 && kind < OB_KIND_COUNT ? guide_hints[kind] : NULL; }

// The subkind search: a query word matches when its letters and digits, lowercased, appear in a row in the
// subkind's letters and digits (hyphens, spaces and other marks left out of both).
static int search_char(char c) {
	return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z');
}

static char search_lower(char c) { return c >= 'A' && c <= 'Z' ? (char)(c - 'A' + 'a') : c; }

// Whether the query word q[0..qlen) (no marks in it) appears in a row in subkind's letters and digits.
static int search_word_in(const char *subkind, const char *q, size_t qlen) {
	for (const char *start = subkind; *start; start++) {
		if (!search_char(*start)) continue;
		const char *s = start;
		size_t i = 0;
		while (i < qlen && *s) {
			if (!search_char(*s)) {
				s++;
				continue;
			}
			if (search_lower(*s) != search_lower(q[i])) break;
			s++;
			i++;
		}
		if (i == qlen) return 1;
	}
	return 0;
}

int ob_subkind_matches(const char *subkind, const char *query) {
	if (!subkind) return 0;
	if (!query) return 1;
	const char *p = query;
	while (*p) {
		while (*p && !search_char(*p)) p++;
		const char *word = p;
		while (search_char(*p)) p++;
		if (p > word && !search_word_in(subkind, word, (size_t)(p - word))) return 0;
	}
	return 1;
}

size_t ob_subkind_search(const char *const *subkinds, size_t n, const char *query, size_t *out) {
	size_t found = 0;
	for (size_t i = 0; i < n; i++)
		if (ob_subkind_matches(subkinds[i], query)) out[found++] = i;
	return found;
}
