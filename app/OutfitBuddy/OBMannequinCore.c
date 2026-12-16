// Outfit Buddy mannequin view in plain C: see OBMannequinCore.h.
#include "OBMannequinCore.h"
#include "OBCore.h"

#define MID (OB_FIGURE_W / 2)

// Halves drawn from the top centre down to the bottom centre on the figure's left; the right side is the
// mirror, walked back up.
static const OBPathOp torso_left[] = {
	{'M', {100, 62}},
	{'L', {91, 63}},
	{'C', {86, 70, 72, 72, 60, 76}},     // the slope of the shoulder
	{'C', {50, 79, 46, 88, 47, 100}},    // the shoulder's round
	{'C', {49, 125, 58, 150, 68, 172}},  // the side, in to the waist
	{'C', {66, 186, 63, 200, 64, 214}},  // out to the hip
	{'C', {72, 226, 88, 232, 100, 234}}, // under, to the crotch
};

// Closed parts on the figure's left; the right one is the mirror.
static const OBPathOp arm_left[] = {
	{'M', {57, 82}},
	{'C', {45, 84, 38, 96, 37, 114}},   // the shoulder's outside
	{'C', {36, 136, 33, 158, 31, 178}}, // upper arm, out to the elbow
	{'C', {29, 198, 27, 216, 27, 232}}, // forearm to the wrist
	{'C', {25, 244, 27, 256, 33, 257}}, // the hand, a soft round end
	{'C', {40, 258, 42, 246, 40, 234}},
	{'C', {41, 216, 43, 198, 45, 180}}, // inside of the forearm
	{'C', {47, 160, 49, 140, 53, 122}}, // inside of the upper arm, up to the armpit
	{'L', {60, 100}},
	{'Z', {0}},
};

static const OBPathOp leg_left[] = {
	{'M', {64, 204}},
	{'C', {62, 250, 68, 290, 73, 312}},  // outside of the thigh, to the knee
	{'C', {76, 340, 79, 372, 82, 396}},  // calf, to the ankle
	{'C', {76, 404, 72, 420, 80, 427}},  // the foot, from the front
	{'L', {96, 427}},
	{'C', {98, 418, 97, 404, 95, 396}},
	{'C', {95, 370, 97, 340, 96, 316}},  // inside of the calf
	{'C', {98, 284, 100, 256, 100, 234}}, // inside of the thigh
	{'L', {100, 204}},
	{'Z', {0}},
};

static const OBPathOp head_neck[] = {
	{'E', {100, 32, 16, 21}},
	{'M', {92, 44}},
	{'L', {108, 44}},
	{'C', {108, 56, 109, 64, 112, 72}}, // the neck widens into the shoulders
	{'L', {88, 72}},
	{'C', {91, 64, 92, 56, 92, 44}},
	{'Z', {0}},
};

static const OBPathOp stand[] = {
	{'M', {98.6f, 236}},
	{'L', {101.4f, 236}},
	{'L', {101.4f, OB_FIGURE_FLOOR}},
	{'L', {98.6f, OB_FIGURE_FLOOR}},
	{'Z', {0}},
	{'E', {100, OB_FIGURE_FLOOR, 30, 4.5f}},
};

static const OBPathOp floor_shadow[] = {
	{'E', {100, OB_FIGURE_FLOOR + 1, 64, 8}},
};

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

typedef struct {
	OBPathOp *ops;
	size_t max, n;
} Out;

static void put(Out *o, OBPathOp op) {
	if (o->n < o->max) o->ops[o->n] = op;
	o->n++;
}

static void put_all(Out *o, const OBPathOp *ops, size_t n) {
	for (size_t i = 0; i < n; i++) put(o, ops[i]);
}

static OBPathOp mirrored(OBPathOp op) {
	if (op.op == 'M' || op.op == 'L' || op.op == 'E') op.p[0] = 2 * MID - op.p[0];
	if (op.op == 'C') {
		op.p[0] = 2 * MID - op.p[0];
		op.p[2] = 2 * MID - op.p[2];
		op.p[4] = 2 * MID - op.p[4];
	}
	return op;
}

// A closed part and its mirror (a closed path mirrored is still a closed path; it only turns the other way).
static void put_pair(Out *o, const OBPathOp *ops, size_t n) {
	put_all(o, ops, n);
	for (size_t i = 0; i < n; i++) put(o, mirrored(ops[i]));
}

// The end point of a step.
static void end_of(const OBPathOp *op, float *x, float *y) {
	int k = op->op == 'C' ? 4 : 0;
	*x = op->p[k];
	*y = op->p[k + 1];
}

// A half outline, then its mirror walked back from the bottom centre to the top centre, closed.
static void put_symmetric(Out *o, const OBPathOp *half, size_t n) {
	put_all(o, half, n);
	for (size_t i = n - 1; i >= 1; i--) {
		float px, py;
		end_of(&half[i - 1], &px, &py);
		OBPathOp back;
		if (half[i].op == 'C') {
			back = (OBPathOp){'C', {half[i].p[2], half[i].p[3], half[i].p[0], half[i].p[1], px, py}};
		} else {
			back = (OBPathOp){'L', {px, py}};
		}
		put(o, mirrored(back));
	}
	put(o, (OBPathOp){'Z', {0}});
}

size_t ob_mannequin_part(int part, OBPathOp *ops, size_t max) {
	Out o = {ops, ops ? max : 0, 0};
	switch (part) {
	case OB_PART_FLOOR_SHADOW:
		put_all(&o, floor_shadow, COUNT(floor_shadow));
		break;
	case OB_PART_STAND:
		put_all(&o, stand, COUNT(stand));
		break;
	case OB_PART_BODY:
		put_pair(&o, leg_left, COUNT(leg_left));
		put_symmetric(&o, torso_left, COUNT(torso_left));
		put_pair(&o, arm_left, COUNT(arm_left));
		put_all(&o, head_neck, COUNT(head_neck));
		break;
	default:
		return 0;
	}
	return o.n;
}

static const OBRect zones[OB_KIND_COUNT] = {
	[OB_JACKET] = {24, 55, 152, 177}, // over the shirt, a little wider and longer
	[OB_SHIRT] = {28, 58, 144, 164},  // collar to the hips, arm to arm
	[OB_PANTS] = {48, 176, 104, 228}, // waist to ankles
	[OB_SHOES] = {58, 372, 84, 58},   // the feet, standing on the floor
};

static const OBRect cards[OB_KIND_COUNT] = {
	[OB_JACKET] = {54, 70, 92, 136},
	[OB_SHIRT] = {58, 74, 84, 122},
	[OB_PANTS] = {66, 192, 68, 188},
	[OB_SHOES] = {66, 386, 68, 42},
};

// A belt and a watch are not drawn on the figure (too small to read there): they have no zone, and the outfit
// card shows them under it.
static int on_figure(int kind) { return kind >= 0 && kind < OB_KIND_COUNT && zones[kind].w > 0; }

int ob_mannequin_zone(int kind, OBRect *zone) {
	if (!on_figure(kind)) return 0;
	*zone = zones[kind];
	return 1;
}

int ob_mannequin_card(int kind, OBRect *out) {
	if (!on_figure(kind)) return 0;
	*out = cards[kind];
	return 1;
}

int ob_mannequin_place(int kind, float w, float h, OBRect *out) {
	OBRect z;
	if (!ob_mannequin_zone(kind, &z) || !(w > 0) || !(h > 0)) return 0;
	float s = z.w / w < z.h / h ? z.w / w : z.h / h;
	out->w = w * s;
	out->h = h * s;
	out->x = z.x + (z.w - out->w) / 2;
	out->y = kind == OB_SHOES ? z.y + z.h - out->h : z.y;
	return 1;
}

size_t ob_mannequin_layers(int show_jacket, int out[4]) {
	size_t n = 0;
	out[n++] = OB_PANTS;
	out[n++] = OB_SHIRT;
	if (show_jacket) out[n++] = OB_JACKET;
	out[n++] = OB_SHOES;
	return n;
}

int ob_mannequin_hit(int show_jacket, const OBRect rects[4], float x, float y,
		int (*hits)(int kind, float x, float y, void *ctx), void *ctx) {
	int order[4];
	size_t n = ob_mannequin_layers(show_jacket, order);
	for (size_t i = n; i-- > 0;) {
		const OBRect *r = &rects[order[i]];
		if (r->w <= 0 || r->h <= 0) continue;
		if (x < r->x || y < r->y || x >= r->x + r->w || y >= r->y + r->h) continue;
		if (!hits || hits(order[i], x, y, ctx)) return order[i];
	}
	return -1;
}

int ob_mannequin_opaque_bounds(const unsigned char *alpha, int w, int h, size_t row_bytes, size_t pixel_bytes,
		unsigned char threshold, OBRect *out) {
	int minx = w, miny = h, maxx = -1, maxy = -1;
	for (int y = 0; alpha && y < h; y++) {
		const unsigned char *row = alpha + (size_t)y * row_bytes;
		for (int x = 0; x < w; x++) {
			if (row[(size_t)x * pixel_bytes] <= threshold) continue;
			if (x < minx) minx = x;
			if (x > maxx) maxx = x;
			if (y < miny) miny = y;
			if (y > maxy) maxy = y;
		}
	}
	if (maxx < 0) {
		*out = (OBRect){0, 0, 0, 0};
		return 0;
	}
	*out = (OBRect){(float)minx, (float)miny, (float)(maxx - minx + 1), (float)(maxy - miny + 1)};
	return 1;
}

// The one body every piece is scaled to (OB_BODY_... in the header): the waist about 0.83 of the shoulders, as
// on a person.
#define BODY_SHOULDER OB_BODY_SHOULDER
#define BODY_WAIST OB_BODY_WAIST

float ob_mannequin_sane_measure(float measure, float expected) {
	if (!(expected > 0)) return measure > 0 ? measure : 0;
	if (!(measure > 0)) return expected;
	float r = measure / expected;
	if (r > OB_SIZE_FALLBACK || r < 1 / OB_SIZE_FALLBACK) return expected;
	if (r > 1 + OB_SIZE_TOLERANCE) return expected * (1 + OB_SIZE_TOLERANCE);
	if (r < 1 - OB_SIZE_TOLERANCE) return expected * (1 - OB_SIZE_TOLERANCE);
	return measure;
}

// The height of the empty gap left for missing pants: a pair of pants of the usual shape.
#define PANTS_GAP_H 250.0f

// The width from the leftmost to the rightmost opaque pixel of row y, between columns x0 and x1, and its centre
// (when centre is not NULL); 0 when none.
static float row_span(const unsigned char *alpha, int y, int x0, int x1, size_t row_bytes, size_t pixel_bytes,
		unsigned char threshold, float *centre) {
	const unsigned char *row = alpha + (size_t)y * row_bytes;
	int l = x0, r = x1 - 1;
	while (l <= r && row[(size_t)l * pixel_bytes] <= threshold) l++;
	while (r >= l && row[(size_t)r * pixel_bytes] <= threshold) r--;
	if (centre) *centre = (float)(l + r + 1) / 2;
	return r >= l ? (float)(r - l + 1) : 0;
}

// How many pixels of row y are opaque, between columns x0 and x1: the cuffs' widths without the gap between.
static float row_fill(const unsigned char *alpha, int y, int x0, int x1, size_t row_bytes, size_t pixel_bytes,
		unsigned char threshold) {
	const unsigned char *row = alpha + (size_t)y * row_bytes;
	int n = 0;
	for (int x = x0; x < x1; x++)
		if (row[(size_t)x * pixel_bytes] > threshold) n++;
	return (float)n;
}

// The run of opaque pixels in row y through column c (or, when c is see-through, through the nearest opaque
// pixel within reach columns of it), between x0 and x1, and its centre; 0 when none.
static float row_run(const unsigned char *alpha, int y, int x0, int x1, int c, int reach, size_t row_bytes,
		size_t pixel_bytes, unsigned char threshold, float *centre) {
	const unsigned char *row = alpha + (size_t)y * row_bytes;
#define OPAQUE(x) ((x) >= x0 && (x) < x1 && row[(size_t)(x) * pixel_bytes] > threshold)
	int at = -1;
	for (int d = 0; d <= reach && at < 0; d++) {
		if (OPAQUE(c - d)) at = c - d;
		else if (OPAQUE(c + d)) at = c + d;
	}
	if (at < 0) return 0;
	int l = at, r = at;
	while (OPAQUE(l - 1)) l--;
	while (OPAQUE(r + 1)) r++;
#undef OPAQUE
	if (centre) *centre = (float)(l + r + 1) / 2;
	return (float)(r - l + 1);
}

// The median of n values (n at most MEDIAN_ROWS), sorting them in place.
#define MEDIAN_ROWS 17
static float median(float *v, int n) {
	for (int i = 1; i < n; i++)
		for (int j = i; j > 0 && v[j] < v[j - 1]; j--) {
			float t = v[j];
			v[j] = v[j - 1];
			v[j - 1] = t;
		}
	return n > 0 ? v[n / 2] : 0;
}

// The first row from the top at least min wide (the shoulder line under a hood or hook), in the top 60%.
static int first_wide_row(const unsigned char *alpha, int y0, int y1, int x0, int x1, float min, size_t row_bytes,
		size_t pixel_bytes, unsigned char threshold) {
	for (int y = y0; y < y0 + (y1 - y0) * 6 / 10; y++)
		if (row_span(alpha, y, x0, x1, row_bytes, pixel_bytes, threshold, NULL) >= min) return y;
	return y0;
}

void ob_mannequin_body_measures(int kind, const unsigned char *alpha, int w, int h, size_t row_bytes,
		size_t pixel_bytes, unsigned char threshold, OBRect opaque, OBChainPiece *p) {
	p->body_w = p->body_x = p->body_y = p->hem_w = 0;
	int x0 = opaque.x < 0 ? 0 : (int)opaque.x, y0 = opaque.y < 0 ? 0 : (int)opaque.y;
	int x1 = (int)(opaque.x + opaque.w), y1 = (int)(opaque.y + opaque.h);
	if (x1 > w) x1 = w;
	if (y1 > h) y1 = h;
	if (!alpha || x1 <= x0 || y1 <= y0) return;
	int rows = y1 - y0;
	float full = (float)(x1 - x0);
	if (kind == OB_SHIRT || kind == OB_JACKET) {
		// The torso under the sleeves: the narrowest run through the middle from 55% to 85% of the way down.
		// Sleeves laid out are above it; arms hanging down apart from the body are left out of the run. The
		// middle is the centre of the row 70% down (the arms, if any, on both sides).
		float mid = (float)(x0 + x1) / 2;
		row_span(alpha, y0 + rows * 70 / 100, x0, x1, row_bytes, pixel_bytes, threshold, &mid);
		int reach = (x1 - x0) / 4;
		float chest = 0, chest_x = mid;
		for (int y = y0 + rows * 55 / 100; y < y0 + rows * 85 / 100; y++) {
			float centre;
			float run = row_run(alpha, y, x0, x1, (int)mid, reach, row_bytes, pixel_bytes, threshold, &centre);
			if (run > 0 && (chest == 0 || run < chest)) {
				chest = run;
				chest_x = centre;
			}
		}
		// Checked against the top's length from its shoulder line (found again once the width is settled, so
		// arms hanging against the body cannot push it down).
		float sane = chest;
		int neck = y0;
		for (int pass = 0; pass < 2; pass++) {
			neck = first_wide_row(alpha, y0, y1, x0, x1, 0.75f * sane, row_bytes, pixel_bytes, threshold);
			sane = ob_mannequin_sane_measure(chest, OB_TOP_SHOULDER_PER_LENGTH * (float)(y1 - neck));
		}
		p->body_w = sane;
		p->body_x = chest_x;
		p->body_y = (float)neck;
	} else if (kind == OB_PANTS) {
		// The waist: the median of rows 4% to 12% down, past a tag, a drawstring or a slanted waistband's edge.
		// The hems: the median opaque width of rows 4% to 12% up from the bottom, past a slanted or folded hem.
		float waist[MEDIAN_ROWS], centres[MEDIAN_ROWS], hems[MEDIAN_ROWS];
		for (int i = 0; i < MEDIAN_ROWS; i++) {
			int dy = rows * (4 + 8 * i / (MEDIAN_ROWS - 1)) / 100;
			waist[i] = row_span(alpha, y0 + dy, x0, x1, row_bytes, pixel_bytes, threshold, &centres[i]);
			hems[i] = row_fill(alpha, y1 - 1 - dy, x0, x1, row_bytes, pixel_bytes, threshold);
		}
		float measured = median(waist, MEDIAN_ROWS);
		p->body_x = median(centres, MEDIAN_ROWS);
		float hip = row_span(alpha, y0 + rows * 20 / 100, x0, x1, row_bytes, pixel_bytes, threshold, NULL);
		p->body_w = ob_mannequin_sane_measure(measured, OB_PANTS_WAIST_PER_HIP * hip);
		p->hem_w = median(hems, MEDIAN_ROWS);
	} else if (kind == OB_SHOES) {
		p->body_w = full;
	}
}

// The part of piece p that shows, in its image's pixels; 0 when nothing of it shows.
static int visible_part(const OBChainPiece *p, int kind, float *w, float *h, OBRect *part) {
	if (!p->present) return 0;
	if (!p->cutout) {
		*w = p->w > 0 && p->h > 0 ? p->w : cards[kind].w;
		*h = p->w > 0 && p->h > 0 ? p->h : cards[kind].h;
		*part = (OBRect){0, 0, *w, *h};
		return 1;
	}
	if (!(p->w > 0) || !(p->h > 0)) return 0;
	*w = p->w;
	*h = p->h;
	float x0 = p->opaque.x < 0 ? 0 : p->opaque.x, y0 = p->opaque.y < 0 ? 0 : p->opaque.y;
	float x1 = p->opaque.x + p->opaque.w, y1 = p->opaque.y + p->opaque.h;
	if (x1 > p->w) x1 = p->w;
	if (y1 > p->h) y1 = p->h;
	if (!(x1 > x0) || !(y1 > y0)) return 0;
	*part = (OBRect){x0, y0, x1 - x0, y1 - y0};
	return 1;
}

// How far a top's shoulder line is below the top of its visible part, in its pixels; 0 with no measure.
static float shoulder_line(const OBChainPiece *p, OBRect part) {
	if (!p->cutout || !(p->body_y > part.y) || !(p->body_y < part.y + part.h)) return 0;
	return p->body_y - part.y;
}

size_t ob_mannequin_chain(const OBChainPiece pieces[4], OBRect box, OBRect shown[4], OBRect image[4]) {
	OBRect part[4];
	float iw[4], ih[4];
	int on[4];
	float body[4], scale[4];
	for (int k = 0; k < 4; k++) {
		shown[k] = image[k] = (OBRect){0, 0, 0, 0};
		on[k] = visible_part(&pieces[k], k, &iw[k], &ih[k], &part[k]);
		// The measure the piece is scaled by, in its pixels: its body measure, or its whole visible width.
		float b = pieces[k].cutout ? pieces[k].body_w : 0;
		body[k] = on[k] && b > 0 && b <= part[k].w ? b : part[k].w;
		scale[k] = 0;
	}
	// Each piece scaled to the one body, keeping its shape.
	if (on[OB_SHIRT]) scale[OB_SHIRT] = BODY_SHOULDER / body[OB_SHIRT];
	if (on[OB_JACKET]) scale[OB_JACKET] = BODY_SHOULDER * OB_CHAIN_JACKET / body[OB_JACKET];
	if (on[OB_PANTS]) {
		scale[OB_PANTS] = BODY_WAIST / body[OB_PANTS];
		if (part[OB_PANTS].h * scale[OB_PANTS] > OB_BODY_PANTS_MAX * BODY_WAIST)
			scale[OB_PANTS] = OB_BODY_PANTS_MAX * BODY_WAIST / part[OB_PANTS].h;
	}
	if (on[OB_SHOES]) {
		// The body's pair width, moved toward the pants' hems (both hems' widths, as worn) by at most the
		// tolerance: pants laid flat may spread, fold or slant their legs any way.
		float body_pair = BODY_WAIST * OB_BODY_SHOES, pair = body_pair;
		if (on[OB_PANTS]) {
			float hem = pieces[OB_PANTS].cutout ? pieces[OB_PANTS].hem_w : 0;
			if (!(hem > 0) || hem > part[OB_PANTS].w) hem = part[OB_PANTS].w;
			pair = hem * scale[OB_PANTS];
			if (pair < body_pair * (1 - OB_SIZE_TOLERANCE)) pair = body_pair * (1 - OB_SIZE_TOLERANCE);
			if (pair > body_pair * (1 + OB_SIZE_TOLERANCE)) pair = body_pair * (1 + OB_SIZE_TOLERANCE);
		}
		scale[OB_SHOES] = pair / body[OB_SHOES];
	}
	for (int k = 0; k < 4; k++) {
		if (!on[k]) continue;
		shown[k].w = part[k].w * scale[k];
		shown[k].h = part[k].h * scale[k];
	}
	// The chain hangs from the pants (or an empty gap their size) with its top at y 0: the shirt's hem just over
	// the pants' top, the jacket's shoulder line on the shirt's (with no shirt, its hem where the shirt's would
	// be), the shoes under the pants' hems.
	float pants_h = on[OB_PANTS] ? shown[OB_PANTS].h : PANTS_GAP_H;
	float tuck = OB_CHAIN_TUCK * BODY_WAIST;
	shown[OB_PANTS].y = 0;
	shown[OB_SHIRT].y = tuck - shown[OB_SHIRT].h;
	shown[OB_JACKET].y = tuck - shown[OB_JACKET].h;
	if (on[OB_SHIRT] && on[OB_JACKET]) {
		float shirt_neck = shown[OB_SHIRT].y + shoulder_line(&pieces[OB_SHIRT], part[OB_SHIRT]) * scale[OB_SHIRT];
		shown[OB_JACKET].y = shirt_neck - shoulder_line(&pieces[OB_JACKET], part[OB_JACKET]) * scale[OB_JACKET];
	}
	shown[OB_SHOES].y = pants_h;
	// The drawn pieces' bounds, fitted and centred in the box.
	float minx = 0, miny = 0, maxx = 0, maxy = 0;
	size_t n = 0;
	for (int k = 0; k < 4; k++) {
		if (!on[k]) continue;
		// Centred on one line by the shoulders' (or waist's) centre when measured, else by the visible part.
		const OBChainPiece *pc = &pieces[k];
		int by_body = pc->cutout && pc->body_x > part[k].x && pc->body_x < part[k].x + part[k].w;
		shown[k].x = by_body ? -(pc->body_x - part[k].x) * scale[k] : -shown[k].w / 2;
		float x1 = shown[k].x + shown[k].w, y1 = shown[k].y + shown[k].h;
		if (n == 0 || shown[k].x < minx) minx = shown[k].x;
		if (n == 0 || shown[k].y < miny) miny = shown[k].y;
		if (n == 0 || x1 > maxx) maxx = x1;
		if (n == 0 || y1 > maxy) maxy = y1;
		n++;
	}
	if (n == 0 || !(box.w > 0) || !(box.h > 0)) {
		for (int k = 0; k < 4; k++) shown[k] = (OBRect){0, 0, 0, 0};
		return 0;
	}
	// A margin all round, so nothing (the shoes at the bottom most of all) touches the card's edge.
	float margin = OB_CHAIN_MARGIN * (box.w < box.h ? box.w : box.h);
	box = (OBRect){box.x + margin, box.y + margin, box.w - 2 * margin, box.h - 2 * margin};
	float sw = box.w / (maxx - minx), sh = box.h / (maxy - miny);
	float s = sw < sh ? sw : sh;
	float ox = box.x + (box.w - (maxx - minx) * s) / 2 - minx * s;
	float oy = box.y + (box.h - (maxy - miny) * s) / 2 - miny * s;
	for (int k = 0; k < 4; k++) {
		if (!on[k]) {
			shown[k] = (OBRect){0, 0, 0, 0};
			continue;
		}
		shown[k] = (OBRect){ox + shown[k].x * s, oy + shown[k].y * s, shown[k].w * s, shown[k].h * s};
		// The whole image around its visible part, at the same scale.
		float px = shown[k].w / part[k].w;
		image[k] = (OBRect){shown[k].x - part[k].x * px, shown[k].y - part[k].y * px, iw[k] * px, ih[k] * px};
	}
	return n;
}

void ob_mannequin_fit(float w, float h, float *scale, float *dx, float *dy) {
	float s = w / OB_FIGURE_W < h / OB_FIGURE_H ? w / OB_FIGURE_W : h / OB_FIGURE_H;
	if (s < 0) s = 0;
	*scale = s;
	*dx = (w - OB_FIGURE_W * s) / 2;
	*dy = (h - OB_FIGURE_H * s) / 2;
}
