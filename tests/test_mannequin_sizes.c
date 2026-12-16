// B11: piece sizes in the Outfit view stay one body's from outfit to outfit, measured on real cut-outs.
//
// Every top, pants and shoes below is a real closet cut-out's silhouette (mannequin_sizes_fixtures.h): a tee on
// a hanger, a long-sleeve shirt with its sleeves spread wide, one with its arms hanging against it, a hoodie with
// its arms down; joggers with narrow slanted cuffs, jeans with a tag in the waistband, shorts with a slanted top;
// a pair of boots and one shoe on its own. Each piece is measured as the view measures it
// (ob_mannequin_opaque_bounds, ob_mannequin_body_measures), every combination is laid out by
// ob_mannequin_chain, and the sizes on screen are checked against the widths read by eye off the silhouettes:
//   the shirt's shoulders (its torso) 0.9-1.1x the body's shoulders,
//   the pants' waist 0.9-1.1x the body's waist,
//   the shoes' width 0.8-1.2x the pants' hems (both hems' widths, for long pants).
// The body's size on screen is read off a jacket shown as a photo card, which is always drawn at the body's
// shoulders times OB_CHAIN_JACKET.
//
// Built and run by tests/test_mannequin_sizes.py; prints "ok N checks", or each failure and exits 1.
#include <stdio.h>
#include <stdlib.h>

#include "OBCore.h"
#include "OBMannequinCore.h"
#include "mannequin_sizes_fixtures.h"

static int checks, failures;
static void check(int ok, const char *what, const char *a, const char *b, float got) {
	checks++;
	if (ok) return;
	failures++;
	printf("FAIL %s (%s with %s): %.3f\n", what, a, b, got);
}

// A silhouette as an alpha mask, one byte a pixel, and its piece as the view measures it.
typedef struct {
	const char *name;
	const short *runs;
	int kind;
	float truth;     // tops: the torso's width; pants: the waist's (in silhouette pixels, read by eye)
	float hem_truth; // pants: both hems' widths added up; 0 for shorts (their hems are at the knee)
	unsigned char *alpha;
	OBChainPiece piece;
} Fixture;

static void load(Fixture *f) {
	int w = f->runs[0], h = f->runs[1];
	f->alpha = calloc((size_t)w * (size_t)h, 1);
	const short *r = f->runs + 2;
	for (int y = 0; y < h; y++) {
		int n = *r++;
		for (int i = 0; i < n; i++, r += 2)
			for (int x = r[0]; x < r[1]; x++) f->alpha[(size_t)y * (size_t)w + (size_t)x] = 255;
	}
	f->piece = (OBChainPiece){1, 1, (float)w, (float)h, {0, 0, 0, 0}, 0, 0, 0, 0};
	ob_mannequin_opaque_bounds(f->alpha, w, h, (size_t)w, 1, 24, &f->piece.opaque);
	ob_mannequin_body_measures(f->kind, f->alpha, w, h, (size_t)w, 1, 24, f->piece.opaque, &f->piece);
}

// The torso and waist widths below were read off each silhouette drawn 4x over a 10-pixel grid.
static Fixture tops[] = {
	{"tee on a hanger", tee_on_hanger, OB_SHIRT, 105, 0, NULL, {0}},
	{"long sleeves spread out", long_sleeves_out, OB_SHIRT, 89, 0, NULL, {0}},
	{"long sleeves hanging against it", long_sleeves_down, OB_SHIRT, 100, 0, NULL, {0}},
	{"hoodie, arms down", hoodie_arms_down, OB_SHIRT, 80, 0, NULL, {0}},
};
static Fixture pants[] = {
	{"joggers, narrow slanted cuffs", joggers_narrow_hem, OB_PANTS, 62, 42, NULL, {0}},
	{"jeans, tag in the waistband", jeans_tag, OB_PANTS, 58, 62, NULL, {0}},
	{"shorts, slanted top", shorts_slanted_top, OB_PANTS, 122, 0, NULL, {0}},
};
static Fixture shoes[] = {
	{"boots, a pair", boots_pair, OB_SHOES, 0, 0, NULL, {0}},
	{"one shoe on its own", one_shoe, OB_SHOES, 0, 0, NULL, {0}},
};
#define N(a) ((int)(sizeof(a) / sizeof((a)[0])))

int main(void) {
	for (int i = 0; i < N(tops); i++) load(&tops[i]);
	for (int i = 0; i < N(pants); i++) load(&pants[i]);
	for (int i = 0; i < N(shoes); i++) load(&shoes[i]);
	OBRect box = {0, 0, 390, 560};
	for (int t = 0; t < N(tops); t++)
		for (int p = 0; p < N(pants); p++)
			for (int s = 0; s < N(shoes); s++) {
				OBChainPiece pieces[4];
				pieces[OB_JACKET] = (OBChainPiece){1, 0, 300, 400, {0, 0, 0, 0}, 0, 0, 0, 0}; // the ruler
				pieces[OB_SHIRT] = tops[t].piece;
				pieces[OB_PANTS] = pants[p].piece;
				pieces[OB_SHOES] = shoes[s].piece;
				OBRect shown[4], image[4];
				check(ob_mannequin_chain(pieces, box, shown, image) == 4, "all four drawn", tops[t].name,
						pants[p].name, 0);
				float unit = shown[OB_JACKET].w / (OB_BODY_SHOULDER * OB_CHAIN_JACKET); // screen points a body unit
				float shirt_px = shown[OB_SHIRT].w / tops[t].piece.opaque.w; // screen points a silhouette pixel
				float pants_px = shown[OB_PANTS].w / pants[p].piece.opaque.w;
				float shoulders = tops[t].truth * shirt_px / (OB_BODY_SHOULDER * unit);
				check(shoulders >= 0.9f && shoulders <= 1.1f, "shirt's shoulders / body's", tops[t].name,
						pants[p].name, shoulders);
				float waist = pants[p].truth * pants_px / (OB_BODY_WAIST * unit);
				check(waist >= 0.9f && waist <= 1.1f, "pants' waist / body's", pants[p].name, tops[t].name, waist);
				if (pants[p].hem_truth > 0) {
					float to_hems = shown[OB_SHOES].w / (pants[p].hem_truth * pants_px);
					check(to_hems >= 0.8f && to_hems <= 1.2f, "shoes' width / pants' hems", shoes[s].name,
							pants[p].name, to_hems);
				}
				// Every outfit's shoes stay within the tolerance of the body's pair width.
				float pair = shown[OB_SHOES].w / (OB_BODY_SHOES * OB_BODY_WAIST * unit);
				check(pair >= 1 - OB_SIZE_TOLERANCE - 0.001f && pair <= 1 + OB_SIZE_TOLERANCE + 0.001f,
						"shoes' width / body's pair", shoes[s].name, pants[p].name, pair);
			}
	// The body model's check on a measure: kept within the tolerance, held at its edge a little further off,
	// replaced past OB_SIZE_FALLBACK (or when missing).
	check(ob_mannequin_sane_measure(110, 100) == 110, "kept", "110", "100", ob_mannequin_sane_measure(110, 100));
	check(ob_mannequin_sane_measure(130, 100) == 115, "held", "130", "100", ob_mannequin_sane_measure(130, 100));
	check(ob_mannequin_sane_measure(75, 100) == 85, "held", "75", "100", ob_mannequin_sane_measure(75, 100));
	check(ob_mannequin_sane_measure(200, 100) == 100, "replaced", "200", "100", ob_mannequin_sane_measure(200, 100));
	check(ob_mannequin_sane_measure(20, 100) == 100, "replaced", "20", "100", ob_mannequin_sane_measure(20, 100));
	check(ob_mannequin_sane_measure(0, 100) == 100, "missing", "0", "100", ob_mannequin_sane_measure(0, 100));
	for (int i = 0; i < N(tops); i++) free(tops[i].alpha);
	for (int i = 0; i < N(pants); i++) free(pants[i].alpha);
	for (int i = 0; i < N(shoes); i++) free(shoes[i].alpha);
	if (failures) {
		printf("%d of %d checks failed\n", failures, checks);
		return 1;
	}
	printf("ok %d checks\n", checks);
	return 0;
}
