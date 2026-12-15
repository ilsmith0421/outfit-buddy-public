// Tests for app/OutfitBuddy/OBCutoutCore.c, built with the host's cc by tests/test_app_cutout.py:
//   cc -std=c99 -Wall -Werror -I app/OutfitBuddy app/OutfitBuddy/OBCore.c app/OutfitBuddy/OBCutoutCore.c
//      app/tests/cutout_core_test.c -lm -o cutout_core_test
//   ./cutout_core_test   runs the tests; prints "ok N checks" or each failure, exits 1 on a failure
// The photos are drawn here: a person standing against a wall in a blue shirt with bare forearms, grey
// pants and red shoes, and a green shirt laid flat on a wooden floor. The foreground stands in for Vision's.
#include "OBCore.h"
#include "OBCutoutCore.h"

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

enum { WALL, SKIN, SHIRT, PANTS, SHOES, FLOOR, TAN, HANGER, PART_COUNT };
static const unsigned char colors[PART_COUNT][3] = {
	{200, 200, 195}, {224, 172, 140}, {40, 70, 160}, {60, 60, 65}, {170, 30, 30}, {150, 110, 70}, {205, 160, 120},
	{185, 190, 200},
};

typedef struct {
	int w, h;
	unsigned char *rgba;
	unsigned char *part; // which part each pixel is
	float *fg;           // the foreground (1 for the person or the piece)
} Photo;

static Photo photo(int w, int h, int ground) {
	Photo p = {w, h, malloc((size_t)w * h * 4), malloc((size_t)w * h), calloc((size_t)w * h, sizeof(float))};
	memset(p.part, ground, (size_t)w * h);
	return p;
}

static void rect(Photo *p, int x0, int y0, int x1, int y1, int part, float fg) {
	for (int y = y0; y < y1; y++)
		for (int x = x0; x < x1; x++) {
			p->part[y * p->w + x] = (unsigned char)part;
			p->fg[y * p->w + x] = fg;
		}
}

static void disc(Photo *p, int cx, int cy, int r, int part) {
	for (int y = cy - r; y <= cy + r; y++)
		for (int x = cx - r; x <= cx + r; x++)
			if ((x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r) rect(p, x, y, x + 1, y + 1, part, 1);
}

static void paint(Photo *p) {
	for (long i = 0; i < (long)p->w * p->h; i++) {
		memcpy(p->rgba + i * 4, colors[p->part[i]], 3);
		p->rgba[i * 4 + 3] = 255;
	}
}

static void drop(Photo *p) {
	free(p->rgba);
	free(p->part);
	free(p->fg);
}

// A person 400 x 600: head, neck, shirt with short sleeves, bare forearms and hands, pants, shoes.
static Photo person(int shirt) {
	Photo p = photo(400, 600, WALL);
	disc(&p, 200, 80, 35, SKIN);
	rect(&p, 190, 110, 210, 135, SKIN, 1);
	rect(&p, 140, 130, 260, 300, shirt, 1);
	rect(&p, 110, 135, 140, 200, shirt, 1);
	rect(&p, 260, 135, 290, 200, shirt, 1);
	rect(&p, 115, 200, 135, 290, SKIN, 1);
	rect(&p, 265, 200, 285, 290, SKIN, 1);
	rect(&p, 113, 290, 137, 320, SKIN, 1);
	rect(&p, 263, 290, 287, 320, SKIN, 1);
	rect(&p, 150, 300, 250, 380, PANTS, 1);
	rect(&p, 150, 380, 195, 520, PANTS, 1);
	rect(&p, 205, 380, 250, 520, PANTS, 1);
	rect(&p, 145, 520, 198, 550, SHOES, 1);
	rect(&p, 202, 520, 255, 550, SHOES, 1);
	paint(&p);
	return p;
}

static void joints(OBPoint *j) {
	static const float at[OB_JOINT_COUNT][2] = {
		{200, 85}, {200, 140}, {150, 140}, {250, 140}, {125, 200}, {275, 200}, {125, 285}, {275, 285},
		{170, 300}, {230, 300}, {172, 420}, {228, 420}, {172, 515}, {228, 515},
	};
	for (int i = 0; i < OB_JOINT_COUNT; i++) j[i] = (OBPoint){at[i][0], at[i][1], 0.9f};
}

typedef struct {
	long kept;          // pixels with any alpha
	long kept_of[PART_COUNT];
	long zone_of[PART_COUNT];
	long soft;          // pixels with 0 < alpha < 255
	long outside_fg;    // pixels with alpha where there was no foreground: a halo
	OBBox bounds;
} Result;

// Cuts kind out of the photo as OBCutout.m does: plan, skin, the zone's pixels and foreground, finish.
static Result cut(Photo *p, int kind, const OBPoint *j, OBCutoutPlan *plan) {
	Result r;
	memset(&r, 0, sizeof r);
	ob_cutout_plan(kind, j, p->w, p->h, plan);
	OBSkin skin = ob_cutout_skin(p->rgba, p->w, p->h, plan);
	OBBox z = plan->zone;
	unsigned char *rgba = malloc((size_t)z.w * z.h * 4);
	float *fg = malloc(sizeof(float) * (size_t)z.w * z.h);
	for (int y = 0; y < z.h; y++) {
		memcpy(rgba + (long)y * z.w * 4, p->rgba + ((long)(y + z.y) * p->w + z.x) * 4, (size_t)z.w * 4);
		memcpy(fg + (long)y * z.w, p->fg + (long)(y + z.y) * p->w + z.x, sizeof(float) * (size_t)z.w);
	}
	long kept = ob_cutout_finish(rgba, fg, plan, skin, &r.bounds);
	for (int y = 0; kept && y < z.h; y++) // with nothing kept, the pixels are not a cut-out
		for (int x = 0; x < z.w; x++) {
			long i = (long)y * z.w + x, src = (long)(y + z.y) * p->w + x + z.x;
			int part = p->part[src];
			r.zone_of[part]++;
			int a = rgba[i * 4 + 3];
			if (!a) continue;
			r.kept++;
			r.kept_of[part]++;
			if (a < 255) r.soft++;
			if (p->fg[src] < 0.5f) r.outside_fg++;
			// inside the bounds
			if (x < r.bounds.x || y < r.bounds.y || x >= r.bounds.x + r.bounds.w || y >= r.bounds.y + r.bounds.h)
				r.outside_fg += 1000000;
		}
	CHECK(kept == r.kept);
	free(rgba);
	free(fg);
	return r;
}

static void test_plans(void) {
	OBPoint j[OB_JOINT_COUNT];
	joints(j);
	OBCutoutPlan plan;
	CHECK(ob_cutout_plan(OB_SHIRT, NULL, 400, 600, &plan) == 0);
	CHECK(plan.zone.x == 0 && plan.zone.y == 0 && plan.zone.w == 400 && plan.zone.h == 600);
	CHECK(plan.filter_above == -1 && plan.filter_below == -1);

	CHECK(ob_cutout_plan(OB_SHIRT, j, 400, 600, &plan) == 1);
	CHECK(plan.zone.y < 130 && plan.zone.y > 80);             // the collar in, most of the head out
	CHECK(plan.zone.y + plan.zone.h > 300 && plan.zone.y + plan.zone.h < 400); // the hem in, the legs out
	CHECK(plan.zone.x <= 110 && plan.zone.x + plan.zone.w >= 290);             // both sleeves
	CHECK(plan.filter_below > 250 && plan.filter_below <= 300);
	CHECK(plan.seeds[0].conf > 0 && plan.seeds[1].conf > 0 && plan.seeds[2].conf > 0);
	CHECK(plan.seeds[1].y > 290 && plan.seeds[1].y < 320);    // the hand, past the wrist

	OBCutoutPlan jacket;
	ob_cutout_plan(OB_JACKET, j, 400, 600, &jacket);
	CHECK(jacket.zone.y + jacket.zone.h > plan.zone.y + plan.zone.h); // a jacket can be longer

	CHECK(ob_cutout_plan(OB_PANTS, j, 400, 600, &plan) == 1);
	CHECK(plan.zone.y > 200 && plan.zone.y < 300);
	CHECK(plan.zone.y + plan.zone.h >= 520 && plan.zone.y + plan.zone.h < 600);
	CHECK(plan.filter_above > 300 && plan.filter_above < 330 && plan.filter_below > 450);

	CHECK(ob_cutout_plan(OB_SHOES, j, 400, 600, &plan) == 1);
	CHECK(plan.zone.y > 450 && plan.zone.y < 515 && plan.zone.y + plan.zone.h >= 550);
	CHECK(plan.filter_above > 515 && plan.filter_above < 535 && plan.filter_below == -1);

	// No shoulders seen: a shirt laid flat (or a bad pose) is cut from the whole photo.
	OBPoint none[OB_JOINT_COUNT];
	memcpy(none, j, sizeof none);
	none[OB_J_LEFT_SHOULDER].conf = none[OB_J_RIGHT_SHOULDER].conf = 0.1f;
	CHECK(ob_cutout_plan(OB_SHIRT, none, 400, 600, &plan) == 0 && plan.zone.w == 400);
	none[OB_J_LEFT_ANKLE].conf = none[OB_J_RIGHT_ANKLE].conf = 0;
	CHECK(ob_cutout_plan(OB_SHOES, none, 400, 600, &plan) == 0);
	CHECK(ob_cutout_plan(-1, j, 400, 600, &plan) == 0);
}

static void test_worn_shirt(void) {
	Photo p = person(SHIRT);
	rect(&p, 196, 200, 204, 208, SKIN, 1); // a fingertip in front of the shirt: a hole, not filled back in
	paint(&p);
	OBPoint j[OB_JOINT_COUNT];
	joints(j);
	OBCutoutPlan plan;
	Result r = cut(&p, OB_SHIRT, j, &plan);
	CHECK(r.kept_of[SKIN] == 0);  // no neck, face, forearms or hands
	CHECK(r.kept_of[PANTS] == 0); // nothing of the pants under the hem
	CHECK(r.kept_of[WALL] == 0 && r.outside_fg == 0); // no room, no halo
	CHECK(r.kept_of[SHIRT] * 100 >= r.zone_of[SHIRT] * 93); // the whole shirt, but for its soft edge
	CHECK(r.soft > 0);            // the edge is feathered
	CHECK(r.bounds.w <= 182 && r.bounds.w >= 175 && r.bounds.h <= 171 && r.bounds.h >= 165); // trimmed to it
	drop(&p);
}

static void test_worn_pants_and_shoes(void) {
	Photo p = person(SHIRT);
	OBPoint j[OB_JOINT_COUNT];
	joints(j);
	OBCutoutPlan plan;
	Result r = cut(&p, OB_PANTS, j, &plan);
	CHECK(r.kept_of[SKIN] == 0 && r.kept_of[SHIRT] == 0 && r.kept_of[SHOES] == 0 && r.outside_fg == 0);
	CHECK(r.kept_of[PANTS] * 100 >= r.zone_of[PANTS] * 90);

	r = cut(&p, OB_SHOES, j, &plan);
	CHECK(r.kept_of[PANTS] == 0 && r.outside_fg == 0);
	CHECK(r.kept_of[SHOES] * 100 >= r.zone_of[SHOES] * 85); // both shoes
	CHECK(r.bounds.w > 100);
	drop(&p);
}

// A shirt the colour of skin: taking skin out would take the shirt, so the arms stay instead.
static void test_skin_coloured_shirt(void) {
	Photo p = person(TAN);
	OBPoint j[OB_JOINT_COUNT];
	joints(j);
	OBCutoutPlan plan;
	Result r = cut(&p, OB_SHIRT, j, &plan);
	CHECK(r.kept_of[TAN] * 100 >= r.zone_of[TAN] * 93);
	CHECK(r.kept_of[PANTS] == 0 && r.outside_fg == 0);
	drop(&p);
}

static void test_flat_lay(void) {
	Photo p = photo(300, 300, FLOOR);
	rect(&p, 80, 60, 220, 240, SHIRT, 1);
	rect(&p, 10, 10, 14, 14, FLOOR, 0.9f);   // a bit of the floor Vision took for the piece
	rect(&p, 280, 270, 290, 285, FLOOR, 0.7f);
	rect(&p, 76, 60, 80, 240, FLOOR, 0.3f);  // a faint edge that is not the piece
	paint(&p);
	OBCutoutPlan plan;
	Result r = cut(&p, OB_SHIRT, NULL, &plan);
	CHECK(plan.worn == 0);
	CHECK(r.kept_of[FLOOR] == 0 && r.outside_fg == 0); // no floor left
	CHECK(r.kept_of[SHIRT] * 100 >= r.zone_of[SHIRT] * 95);
	CHECK(r.bounds.w == 140 && r.bounds.h == 180);
	drop(&p);

	// Two shoes laid side by side both stay.
	p = photo(300, 200, FLOOR);
	rect(&p, 30, 60, 130, 140, SHOES, 1);
	rect(&p, 170, 60, 270, 140, SHOES, 1);
	paint(&p);
	r = cut(&p, OB_SHOES, NULL, &plan);
	CHECK(r.kept_of[FLOOR] == 0 && r.kept_of[SHOES] * 100 >= r.zone_of[SHOES] * 93);
	CHECK(r.bounds.w == 240);
	drop(&p);

	// Nothing in the foreground: no cut-out.
	p = photo(50, 50, FLOOR);
	paint(&p);
	r = cut(&p, OB_SHIRT, NULL, &plan);
	CHECK(r.kept == 0);
	drop(&p);
}

// A navy tee on a clear hanger against a wall (no body seen): Vision takes the hook above the collar for
// the piece too. The hook goes; the collar, and a tank top's straps, stay.
static void test_hanger_hook(void) {
	Photo p = photo(300, 340, WALL);
	rect(&p, 80, 100, 220, 300, SHIRT, 1);  // the body
	rect(&p, 40, 100, 80, 160, SHIRT, 1);   // the sleeves
	rect(&p, 220, 100, 260, 160, SHIRT, 1);
	rect(&p, 120, 90, 180, 100, SHIRT, 1);  // the collar's back
	rect(&p, 147, 40, 153, 90, HANGER, 1);  // the hook's stem
	rect(&p, 147, 34, 172, 40, HANGER, 1);  // and its bend
	rect(&p, 166, 40, 172, 52, HANGER, 1);
	paint(&p);
	OBCutoutPlan plan;
	Result r = cut(&p, OB_SHIRT, NULL, &plan);
	CHECK(plan.worn == 0);
	CHECK(r.kept_of[HANGER] == 0);                          // no hook
	CHECK(r.kept_of[SHIRT] * 100 >= r.zone_of[SHIRT] * 95); // the collar and the whole shirt
	CHECK(r.bounds.y == 90 && r.bounds.h == 210);           // trimmed to the collar
	r = cut(&p, OB_JACKET, NULL, &plan);
	CHECK(r.kept_of[HANGER] == 0 && r.bounds.y == 90);
	r = cut(&p, OB_PANTS, NULL, &plan); // only tops hang from a hook
	CHECK(r.kept_of[HANGER] > 0);
	drop(&p);

	// A tank top: its two thin straps are far apart, so they stay.
	p = photo(300, 340, WALL);
	rect(&p, 80, 120, 220, 300, SHIRT, 1);
	rect(&p, 95, 60, 110, 120, SHIRT, 1);
	rect(&p, 190, 60, 205, 120, SHIRT, 1);
	paint(&p);
	r = cut(&p, OB_SHIRT, NULL, &plan);
	CHECK(r.kept_of[SHIRT] * 100 >= r.zone_of[SHIRT] * 95);
	CHECK(r.bounds.y == 60 && r.bounds.h == 240);
	drop(&p);
}

static void test_fit(void) {
	int w, h;
	ob_cutout_fit(1600, 1200, OB_CUTOUT_MAX_SIDE, &w, &h);
	CHECK(w == 1200 && h == 900);
	ob_cutout_fit(800, 600, OB_CUTOUT_MAX_SIDE, &w, &h);
	CHECK(w == 800 && h == 600);
	ob_cutout_fit(900, 2400, OB_CUTOUT_MAX_SIDE, &w, &h);
	CHECK(w == 450 && h == 1200);
	ob_cutout_fit(5000, 3, OB_CUTOUT_MAX_SIDE, &w, &h);
	CHECK(w == 1200 && h == 1);
}

int main(void) {
	test_plans();
	test_worn_shirt();
	test_worn_pants_and_shoes();
	test_skin_coloured_shirt();
	test_flat_lay();
	test_hanger_hook();
	test_fit();
	if (failures) {
		fprintf(stderr, "%d of %d checks failed\n", failures, checks);
		return 1;
	}
	printf("ok %d checks\n", checks);
	return 0;
}
