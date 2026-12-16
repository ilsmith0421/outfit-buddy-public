// Tests for app/OutfitBuddy/OBMannequinCore.c, built with the host's cc by tests/test_app_mannequin.py:
//   cc -std=c99 -Wall -Werror -I app/OutfitBuddy app/OutfitBuddy/OBCore.c app/OutfitBuddy/OBMannequinCore.c
//      app/tests/mannequin_core_test.c -o mannequin_core_test
//   ./mannequin_core_test          runs the tests; prints "ok N checks" or each failure, exits 1 on a failure
//   ./mannequin_core_test svg      prints an SVG of the figure with worn (left) and flat-lay (right) pieces
//                                  placed on it as boxes, to look at in a browser
#include "OBCore.h"
#include "OBMannequinCore.h"

#include <stdio.h>
#include <stdlib.h>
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

#define NEAR(a, b) ((a) - (b) < 0.01f && (b) - (a) < 0.01f)
#define WITHIN(a, b, d) ((a) - (b) < (d) && (b) - (a) < (d))

static int inside(OBRect in, OBRect out) {
	return in.x >= out.x - 0.01f && in.y >= out.y - 0.01f && in.x + in.w <= out.x + out.w + 0.01f &&
			in.y + in.h <= out.y + out.h + 0.01f;
}

// Every point of every part is on the canvas, the body is symmetric about the middle and closed.
static void test_parts(void) {
	OBPathOp ops[256];
	for (int part = 0; part < OB_PART_COUNT; part++) {
		size_t n = ob_mannequin_part(part, ops, 256);
		CHECK(n > 0 && n <= 256);
		CHECK(ob_mannequin_part(part, NULL, 0) == n);
		float minx = 1e9f, maxx = -1e9f;
		for (size_t i = 0; i < n; i++) {
			int pts = ops[i].op == 'C' ? 3 : ops[i].op == 'Z' ? 0 : 1;
			CHECK(strchr("MLCZE", ops[i].op) != NULL);
			for (int k = 0; k < pts; k++) {
				float x = ops[i].p[2 * k], y = ops[i].p[2 * k + 1];
				CHECK(x >= 0 && x <= OB_FIGURE_W && y >= 0 && y <= OB_FIGURE_H);
				if (x < minx) minx = x;
				if (x > maxx) maxx = x;
			}
		}
		CHECK(NEAR(minx + maxx, OB_FIGURE_W)); // as far out on the left as on the right
	}
	CHECK(ob_mannequin_part(-1, ops, 256) == 0 && ob_mannequin_part(OB_PART_COUNT, ops, 256) == 0);
	// A short buffer is filled as far as it goes and the full count still comes back.
	size_t n = ob_mannequin_part(OB_PART_BODY, ops, 256);
	OBPathOp few[3];
	CHECK(ob_mannequin_part(OB_PART_BODY, few, 3) == n && few[0].op == ops[0].op);
	// The body's subpaths each start with a move (or are an ellipse) and its outlines end closed.
	int open = 0;
	for (size_t i = 0; i < n; i++) {
		if (ops[i].op == 'M') {
			CHECK(!open);
			open = 1;
		} else if (ops[i].op == 'Z') {
			CHECK(open);
			open = 0;
		} else if (ops[i].op == 'E') {
			CHECK(!open);
		} else {
			CHECK(open);
		}
	}
	CHECK(!open);
	// The feet stand on the floor: the body's lowest point is at it.
	float lowest = 0;
	for (size_t i = 0; i < n; i++) {
		int pts = ops[i].op == 'C' ? 3 : ops[i].op == 'Z' || ops[i].op == 'E' ? 0 : 1;
		for (int k = 0; k < pts; k++)
			if (ops[i].p[2 * k + 1] > lowest) lowest = ops[i].p[2 * k + 1];
	}
	CHECK(lowest <= OB_FIGURE_FLOOR && lowest >= OB_FIGURE_FLOOR - 2);
}

// The zones go top to bottom: the shirt starts at the collar, pants at the waist under the shirt's top, shoes on
// the floor; the jacket's zone holds the shirt's.
static void test_zones(void) {
	OBRect j, s, p, f;
	CHECK(ob_mannequin_zone(OB_JACKET, &j) && ob_mannequin_zone(OB_SHIRT, &s));
	CHECK(ob_mannequin_zone(OB_PANTS, &p) && ob_mannequin_zone(OB_SHOES, &f));
	CHECK(!ob_mannequin_zone(-1, &j) && !ob_mannequin_zone(OB_KIND_COUNT, &j));
	CHECK(inside(s, j));
	CHECK(s.y < p.y && p.y < s.y + s.h);      // the shirt's hem hangs over the waistband
	CHECK(p.y + p.h > f.y && p.y + p.h <= f.y + f.h); // the hems reach the shoes
	CHECK(NEAR(f.y + f.h, OB_FIGURE_FLOOR + 2) || f.y + f.h >= OB_FIGURE_FLOOR);
	// A belt and a watch are not drawn on the figure.
	CHECK(!ob_mannequin_zone(OB_BELT, &j) && !ob_mannequin_card(OB_WATCH, &j));
	CHECK(!ob_mannequin_place(OB_BELT, 100, 100, &j));
	for (int k = 0; k <= OB_SHOES; k++) {
		OBRect z, c;
		CHECK(ob_mannequin_zone(k, &z));
		CHECK(ob_mannequin_card(k, &c) && inside(c, z));
		CHECK(NEAR(z.x + z.w / 2, OB_FIGURE_W / 2) && NEAR(c.x + c.w / 2, OB_FIGURE_W / 2));
		CHECK(z.x >= 0 && z.x + z.w <= OB_FIGURE_W && z.y >= 0 && z.y + z.h <= OB_FIGURE_H);
	}
	CHECK(!ob_mannequin_card(OB_KIND_COUNT, &j));
}

// A cut-out keeps its shape, fills its zone one way, and hangs from the top (shoes stand on the bottom).
static void test_place(void) {
	OBRect z, r;
	// A worn shirt (taller than wide) and a flat-lay one (sleeves out, wider than tall).
	ob_mannequin_zone(OB_SHIRT, &z);
	CHECK(ob_mannequin_place(OB_SHIRT, 800, 1000, &r));
	CHECK(inside(r, z) && NEAR(r.y, z.y) && NEAR(r.h, z.h) && NEAR(r.w / r.h, 0.8f));
	CHECK(ob_mannequin_place(OB_SHIRT, 1200, 1000, &r));
	CHECK(inside(r, z) && NEAR(r.y, z.y) && NEAR(r.w, z.w) && r.h < z.h && NEAR(r.w / r.h, 1.2f));
	CHECK(NEAR(r.x + r.w / 2, OB_FIGURE_W / 2));
	// Pants hang from the waist.
	ob_mannequin_zone(OB_PANTS, &z);
	CHECK(ob_mannequin_place(OB_PANTS, 500, 1200, &r) && inside(r, z) && NEAR(r.y, z.y));
	// Shoes stand on the floor.
	ob_mannequin_zone(OB_SHOES, &z);
	CHECK(ob_mannequin_place(OB_SHOES, 900, 1200, &r) && inside(r, z) && NEAR(r.y + r.h, z.y + z.h));
	CHECK(ob_mannequin_place(OB_SHOES, 1200, 300, &r) && NEAR(r.w, z.w) && NEAR(r.y + r.h, z.y + z.h));
	// An empty image, or a kind out of range, is not placed.
	CHECK(!ob_mannequin_place(OB_SHIRT, 0, 100, &r) && !ob_mannequin_place(OB_SHIRT, 100, -1, &r));
	CHECK(!ob_mannequin_place(9, 100, 100, &r));
}

static void test_layers(void) {
	int order[4];
	CHECK(ob_mannequin_layers(1, order) == 4);
	CHECK(order[0] == OB_PANTS && order[1] == OB_SHIRT && order[2] == OB_JACKET && order[3] == OB_SHOES);
	CHECK(ob_mannequin_layers(0, order) == 3);
	CHECK(order[0] == OB_PANTS && order[1] == OB_SHIRT && order[2] == OB_SHOES);
}

static int no_shirt_left_half(int kind, float x, float y, void *ctx) {
	(void)y;
	(void)ctx;
	return !(kind == OB_JACKET && x < 100); // the jacket is open: its left half here is see-through
}

static void test_hit(void) {
	OBRect rects[4] = {{0}};
	for (int k = 0; k <= OB_SHOES; k++) ob_mannequin_zone(k, &rects[k]);
	// The jacket is in front of the shirt; hidden, the shirt gets the tap.
	CHECK(ob_mannequin_hit(1, rects, 100, 100, NULL, NULL) == OB_JACKET);
	CHECK(ob_mannequin_hit(0, rects, 100, 100, NULL, NULL) == OB_SHIRT);
	// The shirt's hem is over the waistband; lower down it is the pants; shoes over the hems.
	CHECK(ob_mannequin_hit(0, rects, 100, 200, NULL, NULL) == OB_SHIRT);
	CHECK(ob_mannequin_hit(0, rects, 100, 300, NULL, NULL) == OB_PANTS);
	CHECK(ob_mannequin_hit(1, rects, 100, 400, NULL, NULL) == OB_SHOES);
	// A see-through point lets the tap through to the piece behind.
	CHECK(ob_mannequin_hit(1, rects, 90, 100, no_shirt_left_half, NULL) == OB_SHIRT);
	CHECK(ob_mannequin_hit(1, rects, 110, 100, no_shirt_left_half, NULL) == OB_JACKET);
	// A piece not drawn takes no tap; outside every piece is -1.
	rects[OB_JACKET].w = 0;
	CHECK(ob_mannequin_hit(1, rects, 100, 100, NULL, NULL) == OB_SHIRT);
	CHECK(ob_mannequin_hit(1, rects, 2, 2, NULL, NULL) == -1);
}

static void test_fit(void) {
	float s, dx, dy;
	ob_mannequin_fit(400, 440, &s, &dx, &dy);
	CHECK(NEAR(s, 1) && NEAR(dx, 100) && NEAR(dy, 0));
	ob_mannequin_fit(100, 880, &s, &dx, &dy);
	CHECK(NEAR(s, 0.5f) && NEAR(dx, 0) && NEAR(dy, 330));
}

// Opaque bounds trim a cut-out's see-through margin; faint fringe at or under the threshold does not count.
static void test_opaque_bounds(void) {
	unsigned char px[6 * 5 * 4];
	memset(px, 0, sizeof px);
	// RGBA, 6 x 5: opaque pixels at (2,1) and (4,3), a faint one at (0,0).
	px[(1 * 6 + 2) * 4 + 3] = 255;
	px[(3 * 6 + 4) * 4 + 3] = 200;
	px[3] = 10;
	OBRect r;
	CHECK(ob_mannequin_opaque_bounds(px + 3, 6, 5, 6 * 4, 4, 16, &r));
	CHECK(NEAR(r.x, 2) && NEAR(r.y, 1) && NEAR(r.w, 3) && NEAR(r.h, 3));
	// With no threshold the faint pixel counts.
	CHECK(ob_mannequin_opaque_bounds(px + 3, 6, 5, 6 * 4, 4, 0, &r) && NEAR(r.x, 0) && NEAR(r.y, 0));
	// A see-through image has none.
	memset(px, 0, sizeof px);
	CHECK(!ob_mannequin_opaque_bounds(px + 3, 6, 5, 6 * 4, 4, 16, &r) && r.w == 0);
}

static OBChainPiece cut(float w, float h, float ox, float oy, float ow, float oh) {
	OBChainPiece p = {1, 1, w, h, {ox, oy, ow, oh}, 0, 0, 0, 0};
	return p;
}

static void test_chain(void) {
	OBRect box = {10, 20, 300, 600}, shown[4], image[4];
	// The chain keeps a margin inside the box.
	OBRect inner = {box.x + 9, box.y + 9, box.w - 18, box.h - 18};
	OBChainPiece full[4];
	// Worn cut-outs with see-through margins all round, not measured: each scaled by its whole width.
	full[OB_JACKET] = cut(1000, 1200, 50, 100, 900, 1000);
	full[OB_SHIRT] = cut(1000, 1200, 100, 100, 800, 1000);
	full[OB_PANTS] = cut(800, 1400, 160, 100, 480, 1200);
	full[OB_SHOES] = cut(1000, 800, 50, 100, 900, 500);
	CHECK(ob_mannequin_chain(full, box, shown, image) == 4);
	const OBRect *j = &shown[OB_JACKET], *s = &shown[OB_SHIRT], *p = &shown[OB_PANTS], *f = &shown[OB_SHOES];
	// The image is drawn so its opaque part lands on the shown rect: margins trimmed, shape kept.
	for (int k = 0; k < 4; k++) {
		float scale = shown[k].w / full[k].opaque.w;
		CHECK(NEAR(shown[k].h / full[k].opaque.h, scale));
		CHECK(NEAR(image[k].x + full[k].opaque.x * scale, shown[k].x));
		CHECK(NEAR(image[k].y + full[k].opaque.y * scale, shown[k].y));
		CHECK(NEAR(image[k].w, full[k].w * scale) && NEAR(image[k].h, full[k].h * scale));
		CHECK(NEAR(shown[k].x + shown[k].w / 2, box.x + box.w / 2)); // all centred on one line
	}
	// Shoes: their top is the pants' bottom edge.
	CHECK(NEAR(f->y, p->y + p->h));
	// Shirt: its hem just over the pants' top (12% of the waist); the jacket's top (no shoulder line measured)
	// at the shirt's, and wider.
	CHECK(NEAR(s->y + s->h - p->y, 0.12f * p->w));
	CHECK(NEAR(j->y, s->y));
	CHECK(NEAR(j->w, s->w * 1.08f));
	// One body: shoulders wider than the waist, the shoes as wide as the pants' hems (here the whole pants'
	// width, the waist's) when that is within the tolerance of the body's pair width.
	CHECK(NEAR(s->w / p->w, 1.2f) && NEAR(f->w / p->w, 1.0f));
	// The stack fills the box, less its margin, one way and is centred in it.
	float top = j->y < s->y ? j->y : s->y, bottom = f->y + f->h;
	CHECK(NEAR(top - box.y, box.y + box.h - bottom));
	for (int k = 0; k < 4; k++) CHECK(inside(shown[k], inner));
	CHECK(NEAR((bottom - top) / inner.h, 1) || NEAR(j->w, inner.w));

	// A jacket photographed wider than the shirt still comes out wider by the same step, and narrow photos
	// keep their kind's proportions.
	OBChainPiece narrow[4];
	memcpy(narrow, full, sizeof narrow);
	narrow[OB_JACKET] = cut(400, 1200, 0, 0, 400, 1200);
	narrow[OB_SHIRT] = cut(300, 1500, 0, 0, 300, 1500);
	narrow[OB_PANTS] = cut(1200, 600, 0, 0, 1200, 600);
	ob_mannequin_chain(narrow, box, shown, image);
	CHECK(NEAR(j->w / s->w, 1.08f) && NEAR(s->w / p->w, 1.2f));
	CHECK(NEAR(f->y, p->y + p->h) && NEAR(s->y + s->h - p->y, 0.12f * p->w));
	// The shoes stay within the tolerance of the body's pair width, however wide the hems.
	CHECK(f->w <= OB_BODY_SHOES * (1 + OB_SIZE_TOLERANCE) * p->w + 0.01f);
	CHECK(f->w >= OB_BODY_SHOES * (1 - OB_SIZE_TOLERANCE) * p->w - 0.01f);

	// Measured pieces: scaled by their body measures, not their whole width.
	OBChainPiece measured[4];
	memcpy(measured, full, sizeof measured);
	measured[OB_SHIRT].body_w = 400;   // shoulders half the sleeve-to-sleeve width
	measured[OB_SHIRT].body_y = 150;   // the shoulder line under a hook
	measured[OB_JACKET].body_w = 600;
	measured[OB_JACKET].body_y = 300;  // under a hood
	measured[OB_PANTS].body_w = 400;   // the waist, narrower than the spread legs (pants 3 waists long)
	measured[OB_PANTS].hem_w = 480;
	CHECK(ob_mannequin_chain(measured, box, shown, image) == 4);
	float ss = s->w / 800, sj = j->w / 900, sp = p->w / 480;
	CHECK(NEAR(600 * sj, 1.08f * 400 * ss));            // jacket shoulders over the shirt's
	CHECK(NEAR(400 * sp * 1.2f, 400 * ss));               // waist to shoulders as on a body
	CHECK(NEAR(j->y + 200 * sj, s->y + 50 * ss));         // shoulder lines meet
	// Shoes capped at the body's pair width and its tolerance (hems 1.2 waists).
	CHECK(NEAR(f->w, OB_BODY_SHOES * (1 + OB_SIZE_TOLERANCE) * 400 * sp));
	// The shoes follow the hems inside the tolerance: narrower cuffs, narrower shoes.
	measured[OB_PANTS].hem_w = 340;
	ob_mannequin_chain(measured, box, shown, image);
	sp = p->w / 480;
	CHECK(NEAR(f->w, 340 * sp));
	// A waist measured far too narrow cannot make the pants longer than OB_BODY_PANTS_MAX waists.
	measured[OB_PANTS].body_w = 120;
	ob_mannequin_chain(measured, box, shown, image);
	CHECK(NEAR(p->h / (400 * s->w / 800 / 1.2f), OB_BODY_PANTS_MAX)); // the body's waist: the shirt's 400 / 1.2
	measured[OB_PANTS].body_w = 400;
	// Sleeves laid out unevenly: the shirt is centred by its shoulders, so the jacket still covers both.
	measured[OB_SHIRT].body_x = 400;   // the shoulders' centre, left of the visible part's (500)
	measured[OB_JACKET].body_x = 500;
	ob_mannequin_chain(measured, box, shown, image);
	ss = s->w / 800;
	sj = j->w / 900;
	float shirt_mid = s->x + (400 - 100) * ss, jacket_mid = j->x + (500 - 50) * sj;
	CHECK(NEAR(shirt_mid, jacket_mid));
	CHECK(jacket_mid - 300 * sj <= shirt_mid - 200 * ss && jacket_mid + 300 * sj >= shirt_mid + 200 * ss);

	// No jacket, no shoes: shirt and pants still chain, centred in the box.
	OBChainPiece some[4];
	memcpy(some, full, sizeof some);
	some[OB_JACKET].present = 0;
	some[OB_SHOES].present = 0;
	CHECK(ob_mannequin_chain(some, box, shown, image) == 2);
	CHECK(shown[OB_JACKET].w == 0 && image[OB_JACKET].w == 0 && shown[OB_SHOES].w == 0);
	CHECK(NEAR(s->y + s->h - p->y, 0.12f * p->w));
	CHECK(NEAR(s->y - box.y, box.y + box.h - (p->y + p->h)));
	CHECK(NEAR(s->y, inner.y) || NEAR(s->w, inner.w));

	// A jacket with no shirt: its hem where the shirt's would be.
	memcpy(some, full, sizeof some);
	some[OB_SHIRT].present = 0;
	CHECK(ob_mannequin_chain(some, box, shown, image) == 3);
	CHECK(NEAR(j->y + j->h - p->y, 0.12f * p->w));

	// A photo card instead of a cut-out: all of the photo shows, and it chains the same way.
	memcpy(some, full, sizeof some);
	some[OB_PANTS] = (OBChainPiece){1, 0, 600, 1500, {0, 0, 0, 0}, 0, 0, 0, 0};
	CHECK(ob_mannequin_chain(some, box, shown, image) == 4);
	CHECK(NEAR(p->w / p->h, 0.4f) && NEAR(image[OB_PANTS].x, p->x) && NEAR(image[OB_PANTS].h, p->h));
	CHECK(NEAR(f->y, p->y + p->h) && NEAR(s->y + s->h - p->y, 0.12f * p->w));
	// A card of unknown size takes its kind's card shape.
	some[OB_SHOES] = (OBChainPiece){1, 0, 0, 0, {0, 0, 0, 0}, 0, 0, 0, 0};
	CHECK(ob_mannequin_chain(some, box, shown, image) == 4 && f->w > 0 && NEAR(f->y, p->y + p->h));

	// No pants: a pants-sized gap keeps the shirt above and the shoes below where they would be worn.
	memcpy(some, full, sizeof some);
	some[OB_PANTS].present = 0;
	some[OB_JACKET].present = 0;
	CHECK(ob_mannequin_chain(some, box, shown, image) == 2 && p->w == 0);
	CHECK(f->y > s->y + s->h);
	// One piece alone fills the box, less its margin.
	some[OB_SHOES].present = 0;
	CHECK(ob_mannequin_chain(some, box, shown, image) == 1);
	CHECK(NEAR(s->w, inner.w) || NEAR(s->h, inner.h));
	// A cut-out with nothing opaque, or nothing at all, draws nothing.
	some[OB_SHIRT].opaque.w = 0;
	CHECK(ob_mannequin_chain(some, box, shown, image) == 0 && shown[OB_SHIRT].w == 0);
	// Opaque bounds past the image's edge are clamped to it.
	memcpy(some, full, sizeof some);
	some[OB_SHIRT] = cut(1000, 1000, -50, 500, 2000, 900);
	ob_mannequin_chain(some, box, shown, image);
	CHECK(NEAR(image[OB_SHIRT].x, s->x) && NEAR(s->w / s->h, 2.0f));
}

// Garment masks for the body-size tests: one alpha byte a pixel, drawn as rectangles in a garment's own units
// and scaled by u pixels a unit, so the same garment can be photographed small or large, with a margin.
typedef struct {
	unsigned char *a;
	int w, h;
} Mask;

static Mask mask_new(int w, int h) {
	Mask m = {calloc((size_t)w * (size_t)h, 1), w, h};
	return m;
}

static void mask_fill(Mask *m, float u, float ox, float oy, float x0, float y0, float x1, float y1) {
	for (int y = (int)(oy + y0 * u); y < (int)(oy + y1 * u) && y < m->h; y++)
		for (int x = (int)(ox + x0 * u); x < (int)(ox + x1 * u) && x < m->w; x++)
			if (x >= 0 && y >= 0) m->a[(size_t)y * (size_t)m->w + (size_t)x] = 255;
}

static void mask_clear(Mask *m, float u, float ox, float oy, float x0, float y0, float x1, float y1) {
	for (int y = (int)(oy + y0 * u); y < (int)(oy + y1 * u) && y < m->h; y++)
		for (int x = (int)(ox + x0 * u); x < (int)(ox + x1 * u) && x < m->w; x++)
			if (x >= 0 && y >= 0) m->a[(size_t)y * (size_t)m->w + (size_t)x] = 0;
}

// A tee laid flat on a hanger: shoulders 40 wide (x 30-70) from y 10, short sleeves straight out to 80 across,
// a neck gap, and a thin hanger hook above the collar.
static Mask tee_mask(float u, float margin) {
	Mask m = mask_new((int)(100 * u + 2 * margin), (int)(100 * u + 2 * margin));
	mask_fill(&m, u, margin, margin, 49, 2, 51, 10);  // the hook
	// The body, shoulder to hem: 40 wide and 60 long, as a real tee's torso (B11: 0.55-0.8 of its length).
	mask_fill(&m, u, margin, margin, 30, 10, 70, 70);
	mask_fill(&m, u, margin, margin, 10, 12, 30, 35); // sleeves out
	mask_fill(&m, u, margin, margin, 70, 12, 90, 35);
	mask_clear(&m, u, margin, margin, 44, 10, 56, 14); // the neck
	return m;
}

// A hoodie laid flat with its long sleeves straight out: a hood 20 wide on top, shoulders 50 wide (x 25-75)
// from y 25, sleeves out to 150 across, hem at y 100.
static Mask hoodie_mask(float u, float margin) {
	Mask m = mask_new((int)(150 * u + 2 * margin), (int)(102 * u + 2 * margin));
	mask_fill(&m, u, margin, margin, 65, 0, 85, 25);   // the hood
	mask_fill(&m, u, margin, margin, 50, 25, 100, 100); // the body
	mask_fill(&m, u, margin, margin, 0, 27, 50, 42);    // sleeves out
	mask_fill(&m, u, margin, margin, 100, 27, 150, 42);
	return m;
}

// The same hoodie on a hanger with its arms hanging down beside the body (x 12-25 and 75-88) to y 95.
static Mask hoodie_down_mask(float u, float margin) {
	Mask m = mask_new((int)(100 * u + 2 * margin), (int)(102 * u + 2 * margin));
	mask_fill(&m, u, margin, margin, 40, 0, 60, 25);  // the hood
	mask_fill(&m, u, margin, margin, 25, 25, 75, 100); // the body
	mask_fill(&m, u, margin, margin, 12, 28, 25, 95);  // arms down
	mask_fill(&m, u, margin, margin, 75, 28, 88, 95);
	return m;
}

// Pants laid flat with the legs spread: waist 36 wide at the top, the legs out to 70 across at the hem.
static Mask pants_mask(float u, float margin) {
	Mask m = mask_new((int)(70 * u + 2 * margin), (int)(100 * u + 2 * margin));
	mask_fill(&m, u, margin, margin, 17, 0, 53, 30);  // waist and seat
	mask_fill(&m, u, margin, margin, 10, 30, 34, 65); // legs, spreading
	mask_fill(&m, u, margin, margin, 36, 30, 60, 65);
	mask_fill(&m, u, margin, margin, 0, 65, 30, 100);
	mask_fill(&m, u, margin, margin, 40, 65, 70, 100);
	return m;
}

// A pair of sneakers side by side, 60 across and 30 high.
static Mask shoes_mask(float u, float margin) {
	Mask m = mask_new((int)(60 * u + 2 * margin), (int)(30 * u + 2 * margin));
	mask_fill(&m, u, margin, margin, 0, 0, 28, 30);
	mask_fill(&m, u, margin, margin, 32, 0, 60, 30);
	return m;
}

// A cut-out piece from a mask, measured as the view measures it.
static OBChainPiece piece_from(int kind, Mask m) {
	OBChainPiece p = {1, 1, (float)m.w, (float)m.h, {0, 0, 0, 0}, 0, 0, 0, 0};
	ob_mannequin_opaque_bounds(m.a, m.w, m.h, (size_t)m.w, 1, 24, &p.opaque);
	ob_mannequin_body_measures(kind, m.a, m.w, m.h, (size_t)m.w, 1, 24, p.opaque, &p);
	return p;
}

// the user's Casual 3/3: a tee (sleeves out, on a hanger), a hoodie (long sleeves out), pants with the legs spread,
// sneakers. Every piece must come out at one body size, the hoodie over the tee's shoulders.
static void test_body_sizes(void) {
	OBRect box = {12, 12, 319, 416}, shown[4], image[4];
	Mask m[4];
	m[OB_JACKET] = hoodie_mask(9, 40);
	m[OB_SHIRT] = tee_mask(10, 25);
	m[OB_PANTS] = pants_mask(12, 60);
	m[OB_SHOES] = shoes_mask(5, 10);
	OBChainPiece pieces[4];
	for (int k = 0; k < 4; k++) pieces[k] = piece_from(k, m[k]);
	CHECK(ob_mannequin_chain(pieces, box, shown, image) == 4);
	// Each piece's scale on screen, in points per garment unit.
	float sj = image[OB_JACKET].w / m[OB_JACKET].w * 9, ss = image[OB_SHIRT].w / m[OB_SHIRT].w * 10;
	float sp = image[OB_PANTS].w / m[OB_PANTS].w * 12;
	// The hoodie's shoulders (50 units) are at least as wide as the tee's (40 units), and cover them.
	float hoodie_shoulder = 50 * sj, tee_shoulder = 40 * ss;
	CHECK(hoodie_shoulder >= tee_shoulder);
	float jx = image[OB_JACKET].x + (40 + 50 * 9) * sj / 9, tx = image[OB_SHIRT].x + (25 + 30 * 10) * ss / 10;
	CHECK(jx <= tx + 0.5f && jx + hoodie_shoulder >= tx + tee_shoulder - 0.5f);
	// The hoodie's neckline (its shoulder line, y 25) is at the tee's (y 10), not lower on the chest.
	float jneck = image[OB_JACKET].y + (40 + 25 * 9) * sj / 9, tneck = image[OB_SHIRT].y + (25 + 10 * 10) * ss / 10;
	CHECK(jneck - tneck < 0.03f * tee_shoulder && tneck - jneck < 0.03f * tee_shoulder);
	// Matched scales: the pants' waist (36 units) is narrower than the tee's shoulders, as on a body, whatever
	// the legs' spread.
	float waist = 36 * sp;
	CHECK(waist < tee_shoulder && waist > 0.7f * tee_shoulder);
	// The tee's hem sits just over the pants' top, not far down them.
	float hem = shown[OB_SHIRT].y + shown[OB_SHIRT].h;
	CHECK(hem > shown[OB_PANTS].y && hem - shown[OB_PANTS].y < 0.25f * waist);
	// The whole stack, shoes included, is inside the card with a margin.
	for (int k = 0; k < 4; k++) {
		CHECK(shown[k].x >= box.x + 4 && shown[k].x + shown[k].w <= box.x + box.w - 4);
		CHECK(shown[k].y >= box.y + 4 && shown[k].y + shown[k].h <= box.y + box.h - 4);
	}
	// The same garments photographed at very different sizes come out the same size.
	OBRect again[4], again_image[4];
	Mask m2[4];
	m2[OB_JACKET] = hoodie_mask(3, 5);
	m2[OB_SHIRT] = tee_mask(30, 200);
	m2[OB_PANTS] = pants_mask(4, 0);
	m2[OB_SHOES] = shoes_mask(20, 100);
	for (int k = 0; k < 4; k++) pieces[k] = piece_from(k, m2[k]);
	CHECK(ob_mannequin_chain(pieces, box, again, again_image) == 4);
	for (int k = 0; k < 4; k++) {
		CHECK(WITHIN(again[k].w, shown[k].w, 1) && WITHIN(again[k].h, shown[k].h, 1));
		CHECK(WITHIN(again[k].x, shown[k].x, 1) && WITHIN(again[k].y, shown[k].y, 1));
	}
	// A hoodie hanging with its arms down beside it (its widest rows take the arms in) still has its shoulders
	// over the tee's, its shoulder line on the tee's.
	free(m2[OB_JACKET].a);
	m2[OB_JACKET] = hoodie_down_mask(6, 30);
	pieces[OB_JACKET] = piece_from(OB_JACKET, m2[OB_JACKET]);
	CHECK(ob_mannequin_chain(pieces, box, again, again_image) == 4);
	sj = again_image[OB_JACKET].w / m2[OB_JACKET].w * 6;
	ss = again_image[OB_SHIRT].w / m2[OB_SHIRT].w * 30;
	CHECK(50 * sj >= 40 * ss && 50 * sj < 1.2f * 40 * ss);
	jneck = again_image[OB_JACKET].y + (30 + 25 * 6) * sj / 6;
	tneck = again_image[OB_SHIRT].y + (200 + 10 * 30) * ss / 30;
	CHECK(WITHIN(jneck, tneck, 0.03f * 40 * ss));
	for (int k = 0; k < 4; k++) {
		free(m[k].a);
		free(m2[k].a);
	}
}

// The SVG preview: the figure drawn as OBMannequinView draws it, twice, with boxes where the pieces go for a
// worn photo's cut-outs (left) and a flat-lay's (right).
static void svg_path(const OBPathOp *ops, size_t n, float ox, const char *attrs) {
	for (size_t i = 0; i < n; i++) {
		const float *p = ops[i].p;
		if (ops[i].op == 'E') {
			printf("<ellipse cx='%.1f' cy='%.1f' rx='%.1f' ry='%.1f' %s/>\n", p[0] + ox, p[1], p[2], p[3], attrs);
		} else if (ops[i].op == 'M') {
			printf("<path %s d='M%.1f %.1f", attrs, p[0] + ox, p[1]);
		} else if (ops[i].op == 'L') {
			printf(" L%.1f %.1f", p[0] + ox, p[1]);
		} else if (ops[i].op == 'C') {
			printf(" C%.1f %.1f %.1f %.1f %.1f %.1f", p[0] + ox, p[1], p[2] + ox, p[3], p[4] + ox, p[5]);
		} else if (ops[i].op == 'Z') {
			printf(" Z'/>\n");
		}
	}
}

static void svg_figure(float ox, const float sizes[4][2]) {
	OBPathOp ops[256];
	size_t n = ob_mannequin_part(OB_PART_FLOOR_SHADOW, ops, 256);
	svg_path(ops, n, ox, "fill='#3a2f25' fill-opacity='0.16' filter='url(#blur)'");
	n = ob_mannequin_part(OB_PART_STAND, ops, 256);
	svg_path(ops, n, ox, "fill='#a39a90'");
	n = ob_mannequin_part(OB_PART_BODY, ops, 256);
	printf("<g fill='url(#form)'>\n");
	svg_path(ops, n, ox, "");
	printf("</g>\n");
	static const char *colours[4] = {"#5b6e8c", "#e8e2d4", "#3b4a5e", "#6b4a32"};
	static const char *names[4] = {"jacket", "shirt", "pants", "shoes"};
	int order[4];
	size_t layers = ob_mannequin_layers(1, order);
	for (size_t i = 0; i < layers; i++) {
		int k = order[i];
		OBRect r;
		ob_mannequin_place(k, sizes[k][0], sizes[k][1], &r);
		printf("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='6' fill='%s' fill-opacity='%s' "
				"stroke='#2a2420' stroke-opacity='0.3' filter='url(#drop)'/>\n", r.x + ox, r.y, r.w, r.h,
				colours[k], k == OB_JACKET ? "0.45" : "0.75");
		printf("<text x='%.1f' y='%.1f' font-size='9' font-family='Georgia' text-anchor='middle' fill='#2a2420'>"
				"%s</text>\n", r.x + r.w / 2 + ox, r.y + (k == OB_JACKET ? 10 : r.h / 2), names[k]);
	}
}

static void svg(void) {
	printf("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 %.0f %.0f' width='%.0f' height='%.0f'>\n",
			3 * OB_FIGURE_W, OB_FIGURE_H, 3 * OB_FIGURE_W * 2, OB_FIGURE_H * 2);
	printf("<defs><linearGradient id='form' x1='0' x2='1'><stop offset='0' stop-color='#b3aaa0'/>"
			"<stop offset='0.45' stop-color='#d4cdc4'/><stop offset='1' stop-color='#aea59a'/></linearGradient>"
			"<filter id='blur'><feGaussianBlur stdDeviation='4'/></filter>"
			"<filter id='drop'><feDropShadow dx='0' dy='2' stdDeviation='3' flood-opacity='0.2'/></filter></defs>\n");
	printf("<rect width='100%%' height='100%%' fill='#f5efe6'/>\n");
	// Worn photos: shirt and jacket cut from shoulders to past the hips with the arms, pants hips to ankles,
	// shoes from above.
	const float worn[4][2] = {{900, 1100}, {800, 1000}, {480, 1200}, {900, 1100}};
	// Flat-lays: sleeves out, pants laid straight, a pair of shoes side by side.
	const float flat[4][2] = {{1200, 1100}, {1200, 1000}, {560, 1200}, {1200, 600}};
	OBPathOp ops[256];
	{
		// The bare figure in the middle.
		size_t n = ob_mannequin_part(OB_PART_FLOOR_SHADOW, ops, 256);
		svg_path(ops, n, OB_FIGURE_W, "fill='#3a2f25' fill-opacity='0.16' filter='url(#blur)'");
		n = ob_mannequin_part(OB_PART_STAND, ops, 256);
		svg_path(ops, n, OB_FIGURE_W, "fill='#a39a90'");
		n = ob_mannequin_part(OB_PART_BODY, ops, 256);
		printf("<g fill='url(#form)'>\n");
		svg_path(ops, n, OB_FIGURE_W, "");
		printf("</g>\n");
	}
	svg_figure(0, worn);
	svg_figure(2 * OB_FIGURE_W, flat);
	printf("</svg>\n");
}

int main(int argc, char **argv) {
	if (argc > 1 && strcmp(argv[1], "svg") == 0) {
		svg();
		return 0;
	}
	test_parts();
	test_zones();
	test_place();
	test_layers();
	test_hit();
	test_fit();
	test_opaque_bounds();
	test_chain();
	test_body_sizes();
	if (failures) {
		fprintf(stderr, "%d of %d checks failed\n", failures, checks);
		return 1;
	}
	printf("ok %d checks\n", checks);
	return 0;
}
