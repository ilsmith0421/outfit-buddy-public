// Tests for app/OutfitBuddy/OBCore.c, built with the host's cc by tests/test_app_core.py:
//   cc -std=c99 -Wall -Werror -I app/OutfitBuddy app/OutfitBuddy/OBCore.c app/tests/core_test.c -o core_test
//   ./core_test            runs the tests; prints "ok N checks" or each failure, exits 1 on a failure
//   ./core_test svg KIND   prints the framing guide for KIND (shirt, jacket, pants, shoes, belt, watch) as an SVG
#include "OBCore.h"

#include <stdio.h>
#include <string.h>

static int checks, failures;

#define CHECK(cond)                                                              \
	do {                                                                         \
		checks++;                                                                \
		if (!(cond)) {                                                           \
			failures++;                                                          \
			fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);      \
		}                                                                        \
	} while (0)

static void test_kinds_and_statuses(void) {
	CHECK(OB_KIND_COUNT == 6);
	CHECK(strcmp(ob_kind_name(OB_SHIRT), "shirt") == 0);
	CHECK(strcmp(ob_kind_name(OB_BELT), "belt") == 0 && strcmp(ob_kind_name(OB_WATCH), "watch") == 0);
	CHECK(strcmp(ob_kind_title(OB_BELT), "Belt") == 0 && strcmp(ob_kind_title(OB_WATCH), "Watch") == 0);
	// The closet grid gets a Belts and a Watches section, after the clothes.
	CHECK(strcmp(ob_kind_section(OB_BELT), "Belts") == 0 && strcmp(ob_kind_section(OB_WATCH), "Watches") == 0);
	CHECK(OB_BELT > OB_SHOES && OB_WATCH > OB_BELT);
	CHECK(strstr(ob_kind_hint(OB_BELT), "waist") != NULL && strstr(ob_kind_hint(OB_WATCH), "wrist") != NULL);
	CHECK(ob_kind_optional(OB_JACKET) && ob_kind_optional(OB_BELT) && ob_kind_optional(OB_WATCH));
	CHECK(!ob_kind_optional(OB_SHIRT) && !ob_kind_optional(OB_PANTS) && !ob_kind_optional(OB_SHOES));
	CHECK(!ob_kind_optional(-1) && !ob_kind_optional(OB_KIND_COUNT));
	CHECK(strcmp(ob_kind_name(OB_JACKET), "jacket") == 0);
	CHECK(strcmp(ob_kind_section(OB_JACKET), "Jackets") == 0);
	CHECK(strcmp(ob_kind_section(OB_PANTS), "Pants") == 0);
	CHECK(ob_kind_name(OB_KIND_COUNT) == NULL && ob_kind_name(-1) == NULL);
	for (int k = 0; k < OB_KIND_COUNT; k++) {
		CHECK(ob_kind_from_name(ob_kind_name(k)) == k);
		CHECK(ob_kind_hint(k) && strlen(ob_kind_hint(k)) > 10);
	}
	CHECK(strstr(ob_kind_hint(OB_SHIRT), "chest up") != NULL);
	CHECK(strstr(ob_kind_hint(OB_JACKET), "open over a plain shirt") != NULL);
	CHECK(strstr(ob_kind_hint(OB_PANTS), "waist to ankles") != NULL);
	CHECK(strstr(ob_kind_hint(OB_SHOES), "feet") != NULL);
	CHECK(ob_kind_from_name("hat") == -1 && ob_kind_from_name(NULL) == -1);
	for (int s = 0; s < OB_STATUS_COUNT; s++) CHECK(ob_status_from_name(ob_status_name(s)) == s);
	CHECK(strcmp(ob_status_title(OB_LAUNDRY), "Laundry") == 0);
	CHECK(ob_status_from_name("lost") == -1);
	CHECK(strcmp(ob_tag_status_title(NULL), "Not tagged") == 0);
	CHECK(strcmp(ob_tag_status_title("tagging"), "Tagging...") == 0);
	CHECK(strcmp(ob_tag_status_title("failed"), "Tagging failed") == 0);
	CHECK(strcmp(ob_tag_status_title("tagged"), "Tagged") == 0);
}

static void test_dates(void) {
	CHECK(ob_day_number("1970-01-01") == 0);
	CHECK(ob_day_number("1970-01-02") == 1);
	CHECK(ob_day_number("2000-03-01") - ob_day_number("2000-02-28") == 2); // 2000 is a leap year
	CHECK(ob_day_number("2026-12-12") - ob_day_number("2026-11-12") == 30);
	CHECK(ob_day_number("2026-12-12T09:30:00") == ob_day_number("2026-12-12"));
	CHECK(ob_day_number("2027-01-01") - ob_day_number("2026-12-31") == 1);
	CHECK(ob_day_number("2026-02-29") == -1);
	CHECK(ob_day_number("2026-13-01") == -1);
	CHECK(ob_day_number("2026-1-01") == -1);
	CHECK(ob_day_number("") == -1 && ob_day_number(NULL) == -1);
	CHECK(ob_day_number("2026-12-12x") == -1);
}

static void test_items_path(void) {
	char buf[64];
	CHECK(ob_items_path(buf, sizeof buf, NULL, NULL) == 6 && strcmp(buf, "/items") == 0);
	CHECK(ob_items_path(buf, sizeof buf, "shirt", NULL) > 0 && strcmp(buf, "/items?kind=shirt") == 0);
	CHECK(ob_items_path(buf, sizeof buf, NULL, "laundry") > 0 && strcmp(buf, "/items?status=laundry") == 0);
	CHECK(ob_items_path(buf, sizeof buf, "jacket", "retired") > 0 &&
	      strcmp(buf, "/items?kind=jacket&status=retired") == 0);
	CHECK(ob_items_path(buf, sizeof buf, "hat", NULL) == -1);
	CHECK(ob_items_path(buf, sizeof buf, NULL, "lost") == -1);
	CHECK(ob_items_path(buf, 8, "shirt", NULL) == -1);
	CHECK(ob_repeat_days_ok(0) && ob_repeat_days_ok(365) && ob_repeat_days_ok(10));
	CHECK(!ob_repeat_days_ok(-1) && !ob_repeat_days_ok(366));
}

static void test_forgotten(void) {
	long today = ob_day_number("2026-12-12");
	OBForgotten items[] = {
		{1, OB_AVAILABLE, ob_day_number("2026-01-01"), 0, 0},  // worn 5 days ago: not forgotten
		{2, OB_AVAILABLE, ob_day_number("2026-01-01"), 0, 0},  // worn 40 days ago
		{3, OB_LAUNDRY, ob_day_number("2026-01-01"), 0, 0},    // worn exactly 30 days ago
		{4, OB_RETIRED, ob_day_number("2026-01-01"), 0, 0},    // retired: never listed
		{5, OB_AVAILABLE, ob_day_number("2026-12-01"), 0, 0},  // never worn, added 11 days ago: new
		{6, OB_UNAVAILABLE, ob_day_number("2026-10-01"), 0, 0},// never worn, added 72 days ago
		{7, OB_AVAILABLE, -1, 0, 0},                           // no date at all: left out
	};
	size_t n = sizeof items / sizeof items[0];
	// Wears: day, then shirt, pants, shoes, jacket, belt, watch (0 = none). Item 2 is worn twice; the newest
	// counts, even when an older wear names it in another place (the watch place here).
	long days[] = {today - 5, today - 40, today - 30, today - 60};
	long worn[] = {
		1, 0, 0, 0, 0, 0,
		2, 0, 0, 0, 0, 0,
		0, 0, 0, 4, 3, 0,
		0, 0, 0, 0, 0, 2,
	};
	CHECK(OB_WEAR_PIECES == 6);
	ob_note_wears(items, n, days, worn, 4);
	CHECK(items[0].last_worn == today - 5);
	CHECK(items[1].last_worn == today - 40);
	CHECK(items[2].last_worn == today - 30);
	CHECK(items[4].last_worn == -1);
	CHECK(items[5].last_worn == -1);
	// A watch worn only in the watch place, a belt only in the belt place.
	OBForgotten small[] = {{8, OB_AVAILABLE, 0, 0, 0}, {9, OB_AVAILABLE, 0, 0, 0}};
	long small_days[] = {today - 3, today - 7};
	long small_worn[] = {1, 2, 3, 0, 0, 9, 1, 2, 3, 0, 8, 0};
	ob_note_wears(small, 2, small_days, small_worn, 2);
	CHECK(small[0].last_worn == today - 7 && small[1].last_worn == today - 3);
	size_t kept = ob_forgotten(items, n, today, OB_FORGOTTEN_DAYS);
	CHECK(kept == 3);
	CHECK(items[0].id == 6 && items[0].days == 72);
	CHECK(items[1].id == 2 && items[1].days == 40);
	CHECK(items[2].id == 3 && items[2].days == 30);
	CHECK(ob_forgotten(items, 0, today, OB_FORGOTTEN_DAYS) == 0);
}

static void test_net_problem(void) {
	CHECK(ob_net_problem(1, -1004) == OB_NET_UNREACHABLE); // cannot connect to host
	CHECK(ob_net_problem(1, -1003) == OB_NET_UNREACHABLE); // cannot find host (mDNS off home Wi-Fi)
	CHECK(ob_net_problem(1, -1001) == OB_NET_UNREACHABLE); // timed out
	CHECK(ob_net_problem(1, -1009) == OB_NET_UNREACHABLE); // no network
	CHECK(ob_net_problem(1, -999) == OB_NET_UNTRUSTED);    // the app refused a server off the Home CA
	CHECK(ob_net_problem(1, -1202) == OB_NET_UNTRUSTED);
	CHECK(ob_net_problem(1, -1011) == OB_NET_OTHER);       // bad server response
	CHECK(ob_net_problem(0, -1004) == OB_NET_OTHER);       // another domain
}

static void test_retry(void) {
	// Can't reach the host: tried again after 0.5 s, 1 s and 2 s, then the cover shows.
	CHECK(ob_retry_delay("GET", 1, 1, -1004) == 0.5);
	CHECK(ob_retry_delay("GET", 2, 1, -1004) == 1.0);
	CHECK(ob_retry_delay("GET", 3, 1, -1004) == 2.0);
	CHECK(ob_retry_delay("GET", 4, 1, -1004) < 0);
	CHECK(ob_retry_delay("GET", 0, 1, -1004) < 0);
	CHECK(ob_retry_delay(NULL, 1, 1, -1003) == 0.5);   // no method = GET; no host (mDNS)
	CHECK(ob_retry_delay("GET", 2, 1, -1009) == 1.0);  // no network yet
	// A request that never left the phone is safe to send again, a POST too.
	CHECK(ob_retry_delay("POST", 1, 1, -1004) == 0.5);
	CHECK(ob_retry_delay("POST", 3, 1, -1006) == 2.0);
	// One that may have reached the server: only when sending it twice does no harm.
	CHECK(ob_retry_delay("GET", 2, 1, -1005) == 1.0);
	CHECK(ob_retry_delay("PATCH", 1, 1, -1005) == 0.5);
	CHECK(ob_retry_delay("DELETE", 1, 1, -1005) < 0); // a repeat would answer 404
	CHECK(ob_retry_delay("DELETE", 1, 1, -1004) == 0.5);
	CHECK(ob_retry_delay("POST", 1, 1, -1005) < 0);
	CHECK(ob_retry_delay("POST", 1, 1, -1001) < 0);
	// A timeout already took the full timeout: once more, no more.
	CHECK(ob_retry_delay("GET", 1, 1, -1001) == 0.5);
	CHECK(ob_retry_delay("GET", 2, 1, -1001) < 0);
	// Not a can't-reach problem: no retry.
	CHECK(ob_retry_delay("GET", 1, 1, -999) < 0);   // refused server (not the Home CA)
	CHECK(ob_retry_delay("GET", 1, 1, -1202) < 0);
	CHECK(ob_retry_delay("GET", 1, 1, -1011) < 0);
	CHECK(ob_retry_delay("GET", 1, 0, -1004) < 0);  // another domain (a server answer)
	// The cover tries again by itself: 3, 6, 12, 24 s, then every 30 s.
	CHECK(ob_cover_retry_delay(1) == 3);
	CHECK(ob_cover_retry_delay(2) == 6);
	CHECK(ob_cover_retry_delay(3) == 12);
	CHECK(ob_cover_retry_delay(4) == 24);
	CHECK(ob_cover_retry_delay(5) == 30);
	CHECK(ob_cover_retry_delay(1000) == 30);
	CHECK(ob_cover_retry_delay(0) == 3);
	// The cover tries by itself only when the request never left the phone.
	CHECK(ob_cover_retries(1, -1004) && ob_cover_retries(1, -1003) && ob_cover_retries(1, -1009));
	CHECK(!ob_cover_retries(1, -1001) && !ob_cover_retries(1, -1005)); // may have reached the server
	CHECK(!ob_cover_retries(1, -999) && !ob_cover_retries(1, -1202));  // "That isn't your your computer"
	CHECK(!ob_cover_retries(0, 500));
}

#define NEAR_MIDDLE(x) ((x) > 0.5 - 1e-9 && (x) < 0.5 + 1e-9)

static int in_frame(const double *p) {
	return p[0] >= 0 && p[0] <= 1 && p[1] >= 0 && p[1] <= OB_GUIDE_HEIGHT + 1e-9;
}

static int in_square(const double *p) {
	return p[0] >= 0 && p[0] <= 1 && p[1] >= OB_GUIDE_CROP_TOP && p[1] <= OB_GUIDE_CROP_TOP + 1;
}

// Every point of a line or curve, and every control point of its Béziers, is in the crop square.
static int shape_in_square(const OBGuideShape *s) {
	double c1[2], c2[2], end[2];
	if (!in_square(s->pts[0])) return 0;
	for (int g = 0; g < ob_guide_segments(s); g++) {
		ob_guide_segment(s, g, c1, c2, end);
		if (!in_square(c1) || !in_square(c2) || !in_square(end)) return 0;
	}
	return 1;
}

static void test_guides(void) {
	OBGuideShape shapes[OB_GUIDE_MAX];
	CHECK(ob_guide(OB_KIND_COUNT, shapes) == 0);
	for (int k = 0; k < OB_KIND_COUNT; k++) {
		size_t n = ob_guide(k, shapes);
		CHECK(n >= 2 && n <= OB_GUIDE_MAX);
		for (size_t i = 0; i < n; i++) {
			CHECK(shapes[i].count >= 2 && shapes[i].count <= OB_GUIDE_POINTS);
			if (shapes[i].type == OB_SHAPE_ELLIPSE) {
				double cx = shapes[i].pts[0][0], cy = shapes[i].pts[0][1];
				double rx = shapes[i].pts[1][0], ry = shapes[i].pts[1][1];
				CHECK(rx > 0 && ry > 0 && cx - rx >= 0 && cx + rx <= 1 && cy - ry >= 0 &&
				      cy + ry <= OB_GUIDE_HEIGHT + 1e-9);
			} else {
				for (int p = 0; p < shapes[i].count; p++)
					CHECK(shapes[i].pts[p][0] >= 0 && shapes[i].pts[p][0] <= 1 && shapes[i].pts[p][1] >= 0 &&
					      shapes[i].pts[p][1] <= OB_GUIDE_HEIGHT + 1e-9);
			}
		}
	}
	CHECK(ob_guide_hint(OB_KIND_COUNT) == NULL && ob_guide_hint(-1) == NULL);
	CHECK(OB_GUIDE_CROP_TOP > 1.0 / 6.0 - 1e-9 && OB_GUIDE_CROP_TOP < 1.0 / 6.0 + 1e-9); // the 3:4 photo's middle
	double c1[2], c2[2], end[2];
	for (int k = 0; k < OB_KIND_COUNT; k++) {
		size_t n = ob_guide(k, shapes);
		// The short hint fits on one line under the square.
		CHECK(ob_guide_hint(k) && strlen(ob_guide_hint(k)) >= 10 && strlen(ob_guide_hint(k)) <= 30);
		int curves = 0;
		for (size_t i = 0; i < n; i++) {
			OBGuideShape *s = &shapes[i];
			if (s->type == OB_SHAPE_ELLIPSE) continue;
			curves += s->type == OB_SHAPE_CURVE;
			int segs = ob_guide_segments(s);
			CHECK(segs == (s->closed ? s->count : s->count - 1));
			// Every Bézier stays in the frame (a Bézier lies inside its control points).
			for (int g = 0; g < segs; g++) {
				ob_guide_segment(s, g, c1, c2, end);
				CHECK(in_frame(c1) && in_frame(c2) && in_frame(end));
			}
		}
		CHECK(curves >= 2); // smooth, body-like outlines, not just straight lines
	}
	// Segments: a straight line's control points are its ends; a closed shape ends back at its first point;
	// a curve passes through its points.
	ob_guide(OB_PANTS, shapes);
	CHECK(shapes[0].type == OB_SHAPE_LINE && shapes[0].closed);
	ob_guide_segment(&shapes[0], 0, c1, c2, end);
	CHECK(c1[0] == shapes[0].pts[0][0] && c2[0] == shapes[0].pts[1][0] && end[0] == shapes[0].pts[1][0]);
	ob_guide_segment(&shapes[0], 3, c1, c2, end);
	CHECK(end[0] == shapes[0].pts[0][0] && end[1] == shapes[0].pts[0][1]);
	CHECK(shapes[1].type == OB_SHAPE_CURVE);
	ob_guide_segment(&shapes[1], 1, c1, c2, end);
	CHECK(end[0] == shapes[1].pts[2][0] && end[1] == shapes[1].pts[2][1]);
	CHECK(c1[0] != shapes[1].pts[1][0] || c1[1] != shapes[1].pts[1][1]);
	OBGuideShape ellipse = {OB_SHAPE_ELLIPSE, 1, 2, {{0.5, 0.5}, {0.1, 0.1}}};
	CHECK(ob_guide_segments(&ellipse) == 0);

	// Chest up: a small head mostly above the square, the neckline in it, the body down past its bottom.
	size_t shirt = ob_guide(OB_SHIRT, shapes);
	CHECK(shapes[0].type == OB_SHAPE_ELLIPSE && shapes[0].pts[0][1] < OB_GUIDE_CROP_TOP);
	CHECK(shapes[1].pts[0][1] > 1.3 && shapes[2].pts[0][1] > 1.3);
	CHECK(shape_in_square(&shapes[shirt - 1]));
	CHECK(strcmp(ob_guide_hint(OB_SHIRT), "Chest up, shirt centered") == 0);
	// A jacket has more lines than a shirt: its open front, starting in the square.
	size_t jacket = ob_guide(OB_JACKET, shapes);
	CHECK(jacket > shirt);
	CHECK(in_square(shapes[jacket - 1].pts[0]) && in_square(shapes[jacket - 2].pts[0]));
	CHECK(shapes[jacket - 1].pts[0][0] > 0.5 && shapes[jacket - 2].pts[0][0] < 0.5);
	// Pants, waist to ankles: all of it in the square, the waistband near its top, the hems near its bottom.
	size_t pants = ob_guide(OB_PANTS, shapes);
	for (size_t i = 0; i < pants; i++) CHECK(shape_in_square(&shapes[i]));
	CHECK(shapes[0].pts[0][1] < OB_GUIDE_CROP_TOP + 0.1);
	CHECK(shapes[pants - 1].pts[0][1] > OB_GUIDE_CROP_TOP + 0.85);
	// Shoes: two closed feet in the square, in the lower half of the frame, one each side.
	ob_guide(OB_SHOES, shapes);
	for (int f = 0; f < 2; f++) {
		CHECK(shapes[f].type == OB_SHAPE_CURVE && shapes[f].closed && shape_in_square(&shapes[f]));
		double y = 0;
		for (int p = 0; p < shapes[f].count; p++) y += shapes[f].pts[p][1] / shapes[f].count;
		CHECK(y > OB_GUIDE_HEIGHT / 2);
	}
	CHECK(shapes[0].pts[0][0] < 0.5 && shapes[1].pts[0][0] > 0.5);
	// Belt and watch are small: a close-up, the piece itself (band and buckle, strap and face) in the middle
	// of the square, filling most of its width.
	size_t belt = ob_guide(OB_BELT, shapes);
	CHECK(shapes[2].type == OB_SHAPE_LINE && shapes[2].closed && shape_in_square(&shapes[2])); // the band
	CHECK(shapes[3].type == OB_SHAPE_LINE && shapes[3].closed && shape_in_square(&shapes[3])); // the buckle
	CHECK(shapes[2].pts[1][0] - shapes[2].pts[0][0] > 0.6);
	CHECK(shapes[3].pts[0][0] < 0.5 && shapes[3].pts[1][0] > 0.5);
	CHECK(shapes[2].pts[0][1] > OB_GUIDE_CROP_TOP + 0.3 && shapes[2].pts[2][1] < OB_GUIDE_CROP_TOP + 0.7);
	CHECK(belt >= 4);
	CHECK(strcmp(ob_guide_hint(OB_BELT), "Buckle in the middle box") == 0);
	size_t watch = ob_guide(OB_WATCH, shapes);
	CHECK(watch == 4 && shapes[3].type == OB_SHAPE_ELLIPSE); // the face
	CHECK(NEAR_MIDDLE(shapes[3].pts[0][0]) && shapes[3].pts[0][1] > OB_GUIDE_CROP_TOP + 0.3 &&
	      shapes[3].pts[0][1] < OB_GUIDE_CROP_TOP + 0.7);
	CHECK(shapes[2].type == OB_SHAPE_LINE && shapes[2].closed && shape_in_square(&shapes[2])); // the strap
	CHECK(shapes[0].pts[0][0] < 0.5 && shapes[1].pts[0][0] > 0.5);                         // the arm's sides
	CHECK(strcmp(ob_guide_hint(OB_WATCH), "Watch face in the circle") == 0);
}

// The outfit screens show a belt and a watch under the clothes when the outfit has them, and nothing more
// when it has neither (the layout as before).
static void test_belt_watch(void) {
	int out[2] = {-1, -1};
	CHECK(ob_belt_watch_order(0, 0, out) == 0 && out[0] == -1);
	CHECK(ob_belt_watch_order(1, 0, out) == 1 && out[0] == OB_BELT);
	CHECK(ob_belt_watch_order(0, 1, out) == 1 && out[0] == OB_WATCH);
	CHECK(ob_belt_watch_order(1, 1, out) == 2 && out[0] == OB_BELT && out[1] == OB_WATCH);
}

static int svg(const char *name) {
	int kind = ob_kind_from_name(name);
	OBGuideShape shapes[OB_GUIDE_MAX];
	size_t n = ob_guide(kind, shapes);
	if (!n) {
		fprintf(stderr, "unknown kind %s\n", name);
		return 2;
	}
	// Drawn as OBGuideView draws it: the outside of the crop square dimmed, the square's faint edge, the
	// outlines (a dark line under a white dashed one) and the short hint under the square.
	const double w = 300, h = w * OB_GUIDE_HEIGHT, top = OB_GUIDE_CROP_TOP * w;
	printf("<svg xmlns='http://www.w3.org/2000/svg' width='%g' height='%g' viewBox='0 0 %g %g'>\n", w, h, w, h);
	printf("<title>%s Framing guide</title>\n<rect width='%g' height='%g' fill='#777'/>\n", name, w, h);
	printf("<path fill-rule='evenodd' fill='black' fill-opacity='0.25' d='M0 0H%gV%gH0Z M0 %gH%gV%gH0Z'/>\n", w, h,
	       top, w, top + w);
	printf("<rect x='0.5' y='%g' width='%g' height='%g' fill='none' stroke='white' stroke-opacity='0.35'/>\n",
	       top + 0.5, w - 1, w - 1);
	printf("<defs><path id='guide' d='");
	for (size_t i = 0; i < n; i++) {
		OBGuideShape *s = &shapes[i];
		if (s->type == OB_SHAPE_ELLIPSE) {
			double cx = s->pts[0][0] * w, cy = s->pts[0][1] * w, rx = s->pts[1][0] * w, ry = s->pts[1][1] * w;
			printf("M%g %gA%g %g 0 1 0 %g %gA%g %g 0 1 0 %g %gZ ", cx - rx, cy, rx, ry, cx + rx, cy, rx, ry, cx - rx,
			       cy);
			continue;
		}
		double c1[2], c2[2], end[2];
		printf("M%g %g", s->pts[0][0] * w, s->pts[0][1] * w);
		for (int g = 0; g < ob_guide_segments(s); g++) {
			ob_guide_segment(s, g, c1, c2, end);
			printf("C%g %g %g %g %g %g", c1[0] * w, c1[1] * w, c2[0] * w, c2[1] * w, end[0] * w, end[1] * w);
		}
		printf("%s ", s->closed ? "Z" : "");
	}
	const char *style = "fill='none' stroke-linecap='round' stroke-linejoin='round'";
	printf("'/></defs>\n<use href='#guide' %s stroke='black' stroke-opacity='0.3' stroke-width='4'/>\n", style);
	printf("<use href='#guide' %s stroke='white' stroke-opacity='0.85' stroke-width='2.5' stroke-dasharray='9 6'/>\n",
	       style);
	const char *hint = ob_guide_hint(kind);
	double ty = (OB_GUIDE_CROP_TOP + 1 + OB_GUIDE_HEIGHT) / 2 * w, tw = (double)strlen(hint) * 6.6 + 20;
	printf("<rect x='%g' y='%g' width='%g' height='22' rx='11' fill='black' fill-opacity='0.45'/>\n", (w - tw) / 2,
	       ty - 11, tw);
	printf("<text x='%g' y='%g' fill='white' font-family='sans-serif' font-size='12' text-anchor='middle'>%s</text>\n",
	       w / 2, ty + 4, hint);
	printf("</svg>\n");
	return 0;
}

// The kinds an outfit's screens show under the clothes, one per line, for an outfit with the optional kinds
// named (belt, watch, jacket; others are refused): nothing for an outfit with neither belt nor watch.
static int belt_watch(int argc, char **argv) {
	int has_belt = 0, has_watch = 0;
	for (int i = 0; i < argc; i++) {
		int kind = ob_kind_from_name(argv[i]);
		if (!ob_kind_optional(kind)) {
			fprintf(stderr, "not an optional kind: %s\n", argv[i]);
			return 2;
		}
		has_belt |= kind == OB_BELT;
		has_watch |= kind == OB_WATCH;
	}
	int out[2];
	size_t n = ob_belt_watch_order(has_belt, has_watch, out);
	for (size_t i = 0; i < n; i++) printf("%s\n", ob_kind_name(out[i]));
	return 0;
}

int main(int argc, char **argv) {
	if (argc == 3 && strcmp(argv[1], "svg") == 0) return svg(argv[2]);
	if (argc >= 2 && strcmp(argv[1], "belt-watch") == 0) return belt_watch(argc - 2, argv + 2);
	test_kinds_and_statuses();
	test_dates();
	test_items_path();
	test_forgotten();
	test_net_problem();
	test_retry();
	test_guides();
	test_belt_watch();
	if (failures) {
		fprintf(stderr, "%d of %d checks failed\n", failures, checks);
		return 1;
	}
	printf("ok %d checks\n", checks);
	return 0;
}
