// The cut-out core (see OBCutoutCore.h).
#include "OBCutoutCore.h"
#include "OBCore.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

static int seen(const OBPoint *j, int i) { return j && j[i].conf >= OB_JOINT_SEEN; }

// The mean of a left/right pair's coordinate (y when use_y) over the ones seen; returns 0 when neither is.
static int pair(const OBPoint *j, int a, int b, int use_y, float *out) {
	float sum = 0;
	int n = 0;
	if (seen(j, a)) sum += use_y ? j[a].y : j[a].x, n++;
	if (seen(j, b)) sum += use_y ? j[b].y : j[b].x, n++;
	if (n) *out = sum / n;
	return n;
}

// The x span of the seen points among idx (count n).
static int span_x(const OBPoint *j, const int *idx, int n, float *lo, float *hi) {
	int any = 0;
	for (int i = 0; i < n; i++) {
		if (!seen(j, idx[i])) continue;
		if (!any || j[idx[i]].x < *lo) *lo = j[idx[i]].x;
		if (!any || j[idx[i]].x > *hi) *hi = j[idx[i]].x;
		any = 1;
	}
	return any;
}

static int clampi(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }

// The box from x0..x1, y0..y1 inside the photo.
static OBBox box(float x0, float y0, float x1, float y1, int w, int h) {
	OBBox b;
	b.x = clampi((int)floorf(x0), 0, w);
	b.y = clampi((int)floorf(y0), 0, h);
	b.w = clampi((int)ceilf(x1), 0, w) - b.x;
	b.h = clampi((int)ceilf(y1), 0, h) - b.y;
	if (b.w < 0) b.w = 0;
	if (b.h < 0) b.h = 0;
	return b;
}

static void flat(OBCutoutPlan *p, int w, int h) {
	p->worn = 0;
	p->zone = box(0, 0, w, h, w, h);
	p->core = box(w * 0.25f, h * 0.25f, w * 0.75f, h * 0.75f, w, h);
	p->filter_above = p->filter_below = -1;
}

// A hand's seed: past the wrist, along the forearm, where the hand is.
static OBPoint hand(const OBPoint *j, int wrist, int elbow) {
	OBPoint s = {0, 0, 0};
	if (!seen(j, wrist)) return s;
	s = j[wrist];
	if (seen(j, elbow)) {
		s.x += 0.35f * (j[wrist].x - j[elbow].x);
		s.y += 0.35f * (j[wrist].y - j[elbow].y);
	}
	return s;
}

int ob_cutout_plan(int kind, const OBPoint *j, int w, int h, OBCutoutPlan *p) {
	memset(p, 0, sizeof *p);
	flat(p, w, h);
	p->seed_radius = 2;
	p->trim_hook = kind == OB_SHIRT || kind == OB_JACKET; // flat or worn: flat() and the zones keep it
	if (!j || w <= 0 || h <= 0) return 0;

	float sh_y = 0, hip_y = 0, knee_y = 0, ank_y = 0, sh_x = 0, hip_x = 0;
	int shoulders = pair(j, OB_J_LEFT_SHOULDER, OB_J_RIGHT_SHOULDER, 1, &sh_y);
	int hips = pair(j, OB_J_LEFT_HIP, OB_J_RIGHT_HIP, 1, &hip_y);
	int knees = pair(j, OB_J_LEFT_KNEE, OB_J_RIGHT_KNEE, 1, &knee_y);
	int ankles = pair(j, OB_J_LEFT_ANKLE, OB_J_RIGHT_ANKLE, 1, &ank_y);
	pair(j, OB_J_LEFT_SHOULDER, OB_J_RIGHT_SHOULDER, 0, &sh_x);
	pair(j, OB_J_LEFT_HIP, OB_J_RIGHT_HIP, 0, &hip_x);
	float sw = shoulders == 2 ? fabsf(j[OB_J_LEFT_SHOULDER].x - j[OB_J_RIGHT_SHOULDER].x) :
			hips == 2 ? 1.25f * fabsf(j[OB_J_LEFT_HIP].x - j[OB_J_RIGHT_HIP].x) : 0.25f * w;
	if (sw < 0.05f * w) sw = 0.05f * w; // seen side-on
	float hw = hips == 2 ? fabsf(j[OB_J_LEFT_HIP].x - j[OB_J_RIGHT_HIP].x) : 0.8f * sw;
	if (hw < 0.6f * sw) hw = 0.6f * sw;

	if (kind == OB_SHIRT || kind == OB_JACKET) {
		if (!shoulders) return 0;
		float torso = hips ? hip_y - sh_y : 1.4f * sw;
		if (torso < 0.3f * sw) return 0; // not standing up: cut the whole photo
		if (!hips) hip_y = sh_y + torso;
		int jacket = kind == OB_JACKET;
		static const int arms[] = {OB_J_LEFT_SHOULDER, OB_J_RIGHT_SHOULDER, OB_J_LEFT_ELBOW, OB_J_RIGHT_ELBOW,
				OB_J_LEFT_WRIST, OB_J_RIGHT_WRIST, OB_J_LEFT_HIP, OB_J_RIGHT_HIP};
		float lo = 0, hi = 0;
		span_x(j, arms, 8, &lo, &hi);
		float m = (jacket ? 0.35f : 0.25f) * sw;
		p->zone = box(lo - m, sh_y - 0.25f * torso, hi + m, hip_y + (jacket ? 0.7f : 0.3f) * torso, w, h);
		p->core = box(sh_x - 0.3f * sw, sh_y + 0.15f * torso, sh_x + 0.3f * sw, hip_y - 0.15f * torso, w, h);
		p->filter_above = -1;
		p->filter_below = (int)(hip_y + (jacket ? 0.2f : -0.05f) * torso);
	} else if (kind == OB_PANTS) {
		if (!hips || (!knees && !ankles)) return 0;
		if (!ankles) ank_y = knee_y + (knee_y - hip_y);
		float leg = ank_y - hip_y;
		if (leg < 0.3f * hw) return 0;
		static const int legs[] = {OB_J_LEFT_HIP, OB_J_RIGHT_HIP, OB_J_LEFT_KNEE, OB_J_RIGHT_KNEE,
				OB_J_LEFT_ANKLE, OB_J_RIGHT_ANKLE};
		float lo = 0, hi = 0;
		span_x(j, legs, 6, &lo, &hi);
		p->zone = box(lo - 0.6f * hw, hip_y - 0.18f * leg, hi + 0.6f * hw, ank_y + 0.08f * leg, w, h);
		float hl = 0, hh = 0;
		static const int hipj[] = {OB_J_LEFT_HIP, OB_J_RIGHT_HIP};
		span_x(j, hipj, 2, &hl, &hh);
		p->core = box(hl - 0.3f * hw, hip_y + 0.1f * leg, hh + 0.3f * hw, hip_y + 0.45f * leg, w, h);
		p->filter_above = (int)(hip_y + 0.08f * leg); // a shirt's hem hangs a little past the hip points
		p->filter_below = (int)(ank_y - 0.04f * leg);
	} else if (kind == OB_SHOES) {
		if (!ankles) return 0;
		float top = 0, bottom = 0;
		static const int feet[] = {OB_J_LEFT_ANKLE, OB_J_RIGHT_ANKLE};
		float lo = 0, hi = 0;
		span_x(j, feet, 2, &lo, &hi);
		top = seen(j, OB_J_LEFT_ANKLE) ? j[OB_J_LEFT_ANKLE].y : j[OB_J_RIGHT_ANKLE].y;
		bottom = top;
		if (seen(j, OB_J_RIGHT_ANKLE)) {
			if (j[OB_J_RIGHT_ANKLE].y < top) top = j[OB_J_RIGHT_ANKLE].y;
			if (j[OB_J_RIGHT_ANKLE].y > bottom) bottom = j[OB_J_RIGHT_ANKLE].y;
		}
		float leg = hips ? ank_y - hip_y : knees ? 2 * (ank_y - knee_y) : 0.25f * h;
		if (leg < 0.05f * h) leg = 0.05f * h;
		p->zone = box(lo - 0.3f * leg, top - 0.1f * leg, hi + 0.3f * leg, bottom + 0.3f * leg, w, h);
		p->core = box(lo - 0.1f * leg, bottom + 0.04f * leg, hi + 0.1f * leg, bottom + 0.3f * leg, w, h);
		p->filter_above = (int)(bottom + 0.06f * leg); // pants' cuffs come down over the ankles
		p->filter_below = -1;
	} else {
		return 0;
	}
	if (p->zone.w < 16 || p->zone.h < 16 || p->core.w < 2 || p->core.h < 2) {
		flat(p, w, h);
		return 0;
	}
	p->worn = 1;
	p->seeds[0] = seen(j, OB_J_NOSE) ? j[OB_J_NOSE] : (OBPoint){0, 0, 0};
	p->seeds[1] = hand(j, OB_J_LEFT_WRIST, OB_J_LEFT_ELBOW);
	p->seeds[2] = hand(j, OB_J_RIGHT_WRIST, OB_J_RIGHT_ELBOW);
	p->seed_radius = (int)(0.04f * sw);
	if (p->seed_radius < 2) p->seed_radius = 2;
	return 1;
}

static void chroma(const unsigned char *px, float *cb, float *cr) {
	float r = px[0], g = px[1], b = px[2];
	*cb = 128 - 0.168736f * r - 0.331264f * g + 0.5f * b;
	*cr = 128 + 0.5f * r - 0.418688f * g - 0.081312f * b;
}

// Any human skin tone falls in this chroma range; most clothes, floors and rooms do not.
static int skin_range(float cb, float cr) { return cr >= 133 && cr <= 180 && cb >= 75 && cb <= 130; }

OBSkin ob_cutout_skin(const unsigned char *rgba, int w, int h, const OBCutoutPlan *p) {
	OBSkin s = {0, 0, 0};
	double sum_cb = 0, sum_cr = 0;
	long n = 0;
	int r = p->seed_radius;
	for (int k = 0; k < 3; k++) {
		if (p->seeds[k].conf < OB_JOINT_SEEN) continue;
		int cx = (int)p->seeds[k].x, cy = (int)p->seeds[k].y;
		for (int y = cy - r; y <= cy + r; y++)
			for (int x = cx - r; x <= cx + r; x++) {
				if (x < 0 || y < 0 || x >= w || y >= h) continue;
				float cb, cr;
				chroma(rgba + ((long)y * w + x) * 4, &cb, &cr);
				if (!skin_range(cb, cr)) continue; // a sleeve or the room, not the hand
				sum_cb += cb, sum_cr += cr, n++;
			}
	}
	if (n >= 12) {
		s.found = 1;
		s.cb = (float)(sum_cb / n);
		s.cr = (float)(sum_cr / n);
	}
	return s;
}

#define OB_SKIN_NEAR 11.0f // chroma distance from the sampled skin that still counts as skin

static int is_skin(const unsigned char *px, OBSkin skin) {
	float cb, cr;
	chroma(px, &cb, &cr);
	return skin_range(cb, cr) && hypotf(cb - skin.cb, cr - skin.cr) <= OB_SKIN_NEAR;
}

// Labels the 4-connected groups of pixels where on[i] == want. labels[i] = group + 1 (0 = not in one); sizes
// is malloc'd, one per group. Returns the number of groups, or -1 when out of memory.
static int groups(const unsigned char *on, unsigned char want, int w, int h, int *labels, long **sizes) {
	long n = (long)w * h;
	int *stack = malloc(sizeof(int) * (size_t)n);
	long cap = 64;
	*sizes = malloc(sizeof(long) * (size_t)cap);
	if (!stack || !*sizes) {
		free(stack);
		free(*sizes);
		*sizes = NULL;
		return -1;
	}
	memset(labels, 0, sizeof(int) * (size_t)n);
	int count = 0;
	for (long i = 0; i < n; i++) {
		if (on[i] != want || labels[i]) continue;
		if (count == cap) {
			cap *= 2;
			long *more = realloc(*sizes, sizeof(long) * (size_t)cap);
			if (!more) {
				free(stack);
				return -1;
			}
			*sizes = more;
		}
		int label = ++count;
		long size = 0, top = 0;
		labels[i] = label;
		stack[top++] = (int)i;
		while (top) {
			int at = stack[--top];
			size++;
			int x = at % w, y = at / w;
			int next[4] = {x > 0 ? at - 1 : -1, x < w - 1 ? at + 1 : -1, y > 0 ? at - w : -1, y < h - 1 ? at + w : -1};
			for (int k = 0; k < 4; k++) {
				int q = next[k];
				if (q < 0 || on[q] != want || labels[q]) continue;
				labels[q] = label;
				stack[top++] = q;
			}
		}
		(*sizes)[label - 1] = size;
	}
	free(stack);
	return count;
}

// 8x8x8 colour bins and the count in a bin and its neighbours.
static int bin_of(const unsigned char *px) { return (px[0] >> 5) * 64 + (px[1] >> 5) * 8 + (px[2] >> 5); }

static long near_count(const long *hist, int bin) {
	int r = bin / 64, g = bin / 8 % 8, b = bin % 8;
	long sum = 0;
	for (int dr = -1; dr <= 1; dr++)
		for (int dg = -1; dg <= 1; dg++)
			for (int db = -1; db <= 1; db++) {
				int rr = r + dr, gg = g + dg, bb = b + db;
				if (rr < 0 || gg < 0 || bb < 0 || rr > 7 || gg > 7 || bb > 7) continue;
				sum += hist[rr * 64 + gg * 8 + bb];
			}
	return sum;
}

// One pass of a box filter of radius r along rows (dx 1) or columns, from src to dst. take_min: a min
// filter (erosion) instead of the mean.
static void pass(const float *src, float *dst, int w, int h, int r, int along_rows, int take_min) {
	int lines = along_rows ? h : w, len = along_rows ? w : h;
	long step = along_rows ? 1 : w;
	for (int l = 0; l < lines; l++) {
		const float *s = src + (along_rows ? (long)l * w : l);
		float *d = dst + (along_rows ? (long)l * w : l);
		for (int i = 0; i < len; i++) {
			float acc = take_min ? 1 : 0;
			int n = 0;
			for (int k = i - r; k <= i + r; k++) {
				float v = (k < 0 || k >= len) ? 0 : s[k * step]; // outside the zone is not the piece
				if (take_min) acc = v < acc ? v : acc;
				else acc += v;
				n++;
			}
			d[i * step] = take_min ? acc : acc / n;
		}
	}
}

#define OB_HOOK_NARROW 0.18f // a row of the piece narrower than this share of its widest row is a hook's
                             // (a hook and its bend: under 12%; a collar's back: 20% and more)
#define OB_HOOK_TALL 0.3f    // a hook is at most this share of the piece's height

// A top on a hanger: the hook (and the hanger's neck) above the collar is thin and narrow, while the collar
// and the shoulders are wide. The kept rows above the first row at least OB_HOOK_NARROW of the widest one
// are dropped. A row's width is its span, first kept pixel to last, so a tank top's two straps (far apart)
// count as wide and stay. Returns the number of pixels dropped.
static long trim_hook(unsigned char *keep, int w, int h) {
	int top = -1, bottom = -1, widest = 0;
	int *span = malloc(sizeof(int) * (size_t)h);
	if (!span) return 0;
	for (int y = 0; y < h; y++) {
		int x0 = -1, x1 = -1;
		for (int x = 0; x < w; x++)
			if (keep[(long)y * w + x]) {
				if (x0 < 0) x0 = x;
				x1 = x;
			}
		span[y] = x0 < 0 ? 0 : x1 - x0 + 1;
		if (span[y] > widest) widest = span[y];
		if (span[y] && top < 0) top = y;
		if (span[y]) bottom = y;
	}
	long dropped = 0;
	int start = top;
	while (start >= 0 && start <= bottom && span[start] < OB_HOOK_NARROW * widest) start++;
	if (top >= 0 && start > top && start - top <= OB_HOOK_TALL * (bottom - top + 1))
		for (long i = (long)top * w; i < (long)start * w; i++) dropped += keep[i], keep[i] = 0;
	free(span);
	return dropped;
}

long ob_cutout_finish(unsigned char *rgba, const float *fg, const OBCutoutPlan *p, OBSkin skin, OBBox *bounds) {
	int w = p->zone.w, h = p->zone.h;
	long n = (long)w * h, kept = 0;
	memset(bounds, 0, sizeof *bounds);
	if (w <= 0 || h <= 0) return 0;
	unsigned char *keep = malloc((size_t)n), *flag = malloc((size_t)n);
	int *labels = malloc(sizeof(int) * (size_t)n);
	float *a = malloc(sizeof(float) * (size_t)n), *b = malloc(sizeof(float) * (size_t)n);
	long *sizes = NULL;
	if (!keep || !flag || !labels || !a || !b) goto done;

	for (long i = 0; i < n; i++) keep[i] = fg[i] >= 0.5f;
	memset(flag, 0, (size_t)n);
	// The core, in zone pixels.
	int cx0 = p->core.x - p->zone.x, cy0 = p->core.y - p->zone.y;
	int cx1 = cx0 + p->core.w, cy1 = cy0 + p->core.h;
	cx0 = clampi(cx0, 0, w), cx1 = clampi(cx1, 0, w), cy0 = clampi(cy0, 0, h), cy1 = clampi(cy1, 0, h);

	// Skin: bare arms, hands, neck, face, legs. Left in when the piece itself is mostly skin-coloured (a tan
	// shirt): better an arm too much than no shirt.
	if (p->worn && skin.found) {
		long core = 0, core_skin = 0;
		for (int y = cy0; y < cy1; y++)
			for (int x = cx0; x < cx1; x++) {
				long i = (long)y * w + x;
				if (!keep[i]) continue;
				core++;
				core_skin += is_skin(rgba + i * 4, skin);
			}
		if (core && core_skin * 100 < core * 35) {
			for (long i = 0; i < n; i++) flag[i] = keep[i] && is_skin(rgba + i * 4, skin);
			int count = groups(flag, 1, w, h, labels, &sizes);
			if (count < 0) goto done;
			long small = n / 1000 > 30 ? n / 1000 : 30; // a few skin-coloured specks in a print stay
			for (long i = 0; i < n; i++)
				if (labels[i] && sizes[labels[i] - 1] >= small) keep[i] = 0, flag[i] = 2; // 2: taken out as skin
			free(sizes);
			sizes = NULL;
		}
	}

	// Past the piece's ends (a shirt's hem, pants' waist and cuffs), only the piece's own colours stay, so
	// the next piece up or down goes.
	if (p->worn && (p->filter_above >= 0 || p->filter_below >= 0)) {
		long hist[512] = {0}, total = 0;
		for (int y = cy0; y < cy1; y++)
			for (int x = cx0; x < cx1; x++) {
				long i = (long)y * w + x;
				if (keep[i]) hist[bin_of(rgba + i * 4)]++, total++;
			}
		long least = total / 250 > 3 ? total / 250 : 3;
		if (total > 0)
			for (int y = 0; y < h; y++) {
				int py = y + p->zone.y;
				int band = (p->filter_above >= 0 && py < p->filter_above) || (p->filter_below >= 0 && py > p->filter_below);
				if (!band) continue;
				for (int x = 0; x < w; x++) {
					long i = (long)y * w + x;
					if (keep[i] && near_count(hist, bin_of(rgba + i * 4)) < least) keep[i] = 0;
				}
			}
	}

	// The piece's parts: worn, the ones touching the core (or nearly as big as the biggest); flat, every
	// part at least 15% of the biggest (two shoes). Specks, the floor's bits and a chair go.
	int count = groups(keep, 1, w, h, labels, &sizes);
	if (count <= 0) goto done;
	long biggest = 0;
	for (int g = 0; g < count; g++)
		if (sizes[g] > biggest) biggest = sizes[g];
	unsigned char *touch = calloc((size_t)count, 1);
	if (!touch) goto done;
	if (p->worn)
		for (int y = cy0; y < cy1; y++)
			for (int x = cx0; x < cx1; x++)
				if (labels[(long)y * w + x]) touch[labels[(long)y * w + x] - 1] = 1;
	for (long i = 0; i < n; i++) {
		if (!labels[i]) continue;
		long size = sizes[labels[i] - 1];
		int stays = p->worn ? (touch[labels[i] - 1] || size * 2 >= biggest) : size * 100 >= biggest * 15;
		keep[i] = (unsigned char)stays;
		kept += stays;
	}
	free(touch);
	free(sizes);
	sizes = NULL;
	if (p->trim_hook) kept -= trim_hook(keep, w, h); // a hanger's hook above the collar goes
	if (!kept) goto done;

	// Pinholes (from the skin and colour steps) inside the piece are filled.
	count = groups(keep, 0, w, h, labels, &sizes);
	if (count < 0) goto done;
	unsigned char *edge = calloc((size_t)count + 1, 1);
	if (!edge) goto done;
	for (int x = 0; x < w; x++) edge[labels[x]] = edge[labels[(long)(h - 1) * w + x]] = 1;
	for (int y = 0; y < h; y++) edge[labels[(long)y * w]] = edge[labels[(long)y * w + w - 1]] = 1;
	for (long i = 0; i < n; i++)
		if (labels[i] && !edge[labels[i]] && sizes[labels[i] - 1] * 200 < kept && flag[i] != 2) keep[i] = 1; // never skin
	free(edge);

	// The soft edge: shrink by r, blur twice by r, and never past the outline, so no background shows.
	int r = (w > h ? w : h) / 700;
	if (r < 1) r = 1;
	for (long i = 0; i < n; i++) a[i] = keep[i];
	pass(a, b, w, h, r, 1, 1);
	pass(b, a, w, h, r, 0, 1);
	for (int k = 0; k < 2; k++) {
		pass(a, b, w, h, r, 1, 0);
		pass(b, a, w, h, r, 0, 0);
	}
	kept = 0;
	int x0 = w, y0 = h, x1 = -1, y1 = -1;
	for (int y = 0; y < h; y++)
		for (int x = 0; x < w; x++) {
			long i = (long)y * w + x;
			float v = keep[i] ? a[i] : 0;
			int alpha = (int)lroundf(v * 255);
			unsigned char *px = rgba + i * 4;
			if (alpha <= 0) {
				px[0] = px[1] = px[2] = px[3] = 0;
				continue;
			}
			px[0] = (unsigned char)(px[0] * alpha / 255);
			px[1] = (unsigned char)(px[1] * alpha / 255);
			px[2] = (unsigned char)(px[2] * alpha / 255);
			px[3] = (unsigned char)alpha;
			kept++;
			if (x < x0) x0 = x;
			if (y < y0) y0 = y;
			if (x > x1) x1 = x;
			if (y > y1) y1 = y;
		}
	if (kept) {
		bounds->x = x0, bounds->y = y0, bounds->w = x1 - x0 + 1, bounds->h = y1 - y0 + 1;
	}

done:
	free(keep);
	free(flag);
	free(labels);
	free(a);
	free(b);
	free(sizes);
	return kept;
}

void ob_cutout_fit(int w, int h, int max, int *ow, int *oh) {
	*ow = w, *oh = h;
	if (w <= max && h <= max) return;
	double f = (double)max / (w > h ? w : h);
	*ow = (int)(w * f);
	*oh = (int)(h * f);
	if (*ow < 1) *ow = 1;
	if (*oh < 1) *oh = 1;
	if (*ow > max) *ow = max;
	if (*oh > max) *oh = max;
}
