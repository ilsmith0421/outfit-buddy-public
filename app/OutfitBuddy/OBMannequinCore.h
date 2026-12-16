// Outfit Buddy mannequin view in plain C (like OBCore): the dress-form figure's outline and where each piece
// sits on it. OBMannequinView.m draws with these on the phone; app/tests/mannequin_core_test.c checks them on
// Linux (tests/test_app_mannequin.py) and can print the figure as an SVG to look at.
//
// Everything is in figure units: a canvas OB_FIGURE_W x OB_FIGURE_H, x to the right, y down, the figure
// centred at x 100 and standing on the floor line OB_FIGURE_FLOOR.
#ifndef OB_MANNEQUIN_CORE_H
#define OB_MANNEQUIN_CORE_H

#include <stddef.h>

#define OB_FIGURE_W 200.0f
#define OB_FIGURE_H 440.0f
#define OB_FIGURE_FLOOR 428.0f

typedef struct {
	float x, y, w, h;
} OBRect;

// One drawing step of an outline. 'M' move to (p0, p1); 'L' line to (p0, p1); 'C' curve to (p4, p5) with
// control points (p0, p1) and (p2, p3); 'Z' close; 'E' an ellipse centred at (p0, p1), radii p2, p3.
typedef struct {
	char op;
	float p[6];
} OBPathOp;

// The figure's parts, back to front. Each is filled in its tone.
enum {
	OB_PART_FLOOR_SHADOW, // a soft dark ellipse on the floor
	OB_PART_STAND,        // the slim rod and its round base, a little darker than the body
	OB_PART_BODY,         // head, neck, torso, arms and legs: the warm grey form
	OB_PART_COUNT
};
// Writes the part's outline into ops (room for max steps) and returns how many steps it has (also when max
// is too small, writing only what fits); 0 for a part out of range.
size_t ob_mannequin_part(int part, OBPathOp *ops, size_t max);

// Where a piece of kind (OB_JACKET... in OBCore.h) may sit on the figure: shirt from the collar to the hips
// with the arms, jacket a little bigger over it, pants from the waist to the ankles, shoes at the feet.
// Returns 0 for a kind out of range, and for a belt or a watch (not drawn on the figure).
int ob_mannequin_zone(int kind, OBRect *zone);

// Where a cut-out of w x h pixels is drawn: as big as fits in its zone, keeping its shape, centred; shirt,
// jacket and pants hang from the zone's top (collar, waistband), shoes stand on its bottom (the floor).
// Returns 0 for a kind out of range or an empty image.
int ob_mannequin_place(int kind, float w, float h, OBRect *out);

// Where a piece with no cut-out shows its photo: a rounded card on the middle of its zone (the chest, the legs,
// the feet), the photo filling it.
int ob_mannequin_card(int kind, OBRect *out);

// The pieces' drawing order, back to front: pants, shirt, jacket (when shown), shoes. Fills out[] and returns
// how many.
size_t ob_mannequin_layers(int show_jacket, int out[4]);

// The piece under a tap at (x, y) in figure units, front to back over the drawn rects (rects[kind]; a rect of
// w 0 is a piece not drawn), or -1. hits(kind, x, y, ctx) may say a point is see-through (return 0) so the tap
// goes to the piece behind; NULL takes every point in a rect.
int ob_mannequin_hit(int show_jacket, const OBRect rects[4], float x, float y,
		int (*hits)(int kind, float x, float y, void *ctx), void *ctx);

// Fits the figure into a view of w x h points: the scale and the offset of the canvas's top left.
void ob_mannequin_fit(float w, float h, float *scale, float *dx, float *dy);

// The worn-outfit chain: the pieces' cut-outs lined up the way they are worn, with no figure under them.
//
// One piece going in, by kind (pieces[OB_JACKET .. OB_SHOES]).
typedef struct {
	int present;   // 0: no piece of this kind (or hidden, like a hidden jacket); it is not drawn
	int cutout;    // 1: a cut-out, whose see-through margin is trimmed by opaque; 0: a photo card, all of it shown
	float w, h;    // the image's size in pixels; a card of size 0 takes its kind's usual card shape
	OBRect opaque; // a cut-out's opaque bounds in image pixels (ob_mannequin_opaque_bounds), clamped to the image
	// The cut-out's body measures in image pixels (ob_mannequin_body_measures); 0: taken from the opaque bounds.
	float body_w;  // shirt and jacket: the shoulder width; pants: the waist; shoes: the pair's width
	float body_x;  // shirt and jacket: the shoulders' centre; pants: the waist's centre (x in the image)
	float body_y;  // shirt and jacket: the shoulder line (the neckline), under a hood or a hanger hook
	float hem_w;   // pants: the two hems' widths added up, without the gap between the legs
} OBChainPiece;

// A cut-out's body measures, from its alpha (as ob_mannequin_opaque_bounds) inside its opaque bounds.
// For a shirt or jacket, the shoulder width is the torso's: the narrowest run of opaque pixels through the
// middle of the rows from 55% to 85% of the way down (under sleeves laid out or hanging apart), and its centre
// the shoulders' centre; the shoulder line is the first row at least 0.75 of that wide (under a hood or a
// hanger hook). For pants, the waist is the median width of the rows from 4% to 12% down (past a tag or a
// tilted waistband), and the hems the median opaque width of the rows 4% to 12% from the bottom (both hems
// without the gap between, past a folded or slanted hem). For shoes, the whole width.
// Each measure is checked against the body model (ob_mannequin_sane_measure): a top's shoulders against
// OB_TOP_SHOULDER_PER_LENGTH of its length from the shoulder line down, the pants' waist against
// OB_PANTS_WAIST_PER_HIP of their width 20% down. Fills p's body_w, body_x, body_y and hem_w.
void ob_mannequin_body_measures(int kind, const unsigned char *alpha, int w, int h, size_t row_bytes,
		size_t pixel_bytes, unsigned char threshold, OBRect opaque, OBChainPiece *p);

// The body model behind every piece's size. A measure within OB_SIZE_TOLERANCE of what the model expects from
// the piece's own shape is kept; one further off, up to OB_SIZE_FALLBACK times off, is held at the tolerance's
// edge; past that (a folded, angled or badly cut piece), or when missing, the model's size is taken.
#define OB_TOP_SHOULDER_PER_LENGTH 0.65f
#define OB_PANTS_WAIST_PER_HIP 0.9f
#define OB_SIZE_TOLERANCE 0.15f
#define OB_SIZE_FALLBACK 1.4f
float ob_mannequin_sane_measure(float measure, float expected);

// The one body, in chain units before the whole chain is fitted to its box: the shoulders, the waist, and the
// shoes' pair width (OB_BODY_SHOES of the waist, moved toward the pants' hems by at most OB_SIZE_TOLERANCE).
#define OB_BODY_SHOULDER 120.0f
#define OB_BODY_WAIST 100.0f
#define OB_BODY_SHOES 0.9f
// The longest pants, waist to hem, in body waists (real long pants are about 2.6): longer ones are drawn smaller.
#define OB_BODY_PANTS_MAX 3.0f

// The opaque bounds of a cut-out: the smallest rect, in pixels, holding every pixel whose alpha is over
// threshold. alpha points at the first pixel's alpha byte (data + 3 for RGBA), pixel_bytes apart in a row and
// row_bytes apart between rows. Returns 0 (and an empty rect) when no pixel is opaque.
int ob_mannequin_opaque_bounds(const unsigned char *alpha, int w, int h, size_t row_bytes, size_t pixel_bytes,
		unsigned char threshold, OBRect *out);

// Lays the pieces out as one chain and fits it, centred, in box with a margin of OB_CHAIN_MARGIN of its smaller
// side, shoes included. Every piece is scaled to one body: the shirt by its shoulder width, the jacket by its
// shoulders a little wider than the shirt's (OB_CHAIN_JACKET), the pants by the waist, the shoes' pair width
// OB_BODY_SHOES of the waist, moved toward the pants' hems by at most OB_SIZE_TOLERANCE (a card, with no
// measures, by its whole width). Pants are centred; the shirt is centred on them with its
// hem just over the pants' top (OB_CHAIN_TUCK of the waist); the jacket's shoulder line is at the shirt's (with no
// shirt, its hem over the pants' top the same way); the shoes are centred under the pants, their top at the
// pants' bottom. With no pants, an empty pants-sized gap keeps the others where they would be worn.
// shown[kind] is where the piece's visible part goes (the opaque bounds, or the whole card); image[kind] is where
// to draw the whole image so that part lands there (equal for a card). A piece not drawn gets an empty rect in
// both. Returns how many pieces are drawn.
#define OB_CHAIN_TUCK 0.12f
#define OB_CHAIN_JACKET 1.08f
#define OB_CHAIN_MARGIN 0.03f
size_t ob_mannequin_chain(const OBChainPiece pieces[4], OBRect box, OBRect shown[4], OBRect image[4]);

#endif
