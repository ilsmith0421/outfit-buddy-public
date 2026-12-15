// Outfit Buddy cut-out core: plain C, so tests run on Linux with the host's cc (app/tests/cutout_core_test.c,
// run by tests/test_app_cutout.py). OBCutout.m finds the body points and the foreground with Vision on the
// phone, then calls these to turn the photo into the piece alone on a transparent background.
//
// The steps: ob_cutout_plan picks the body zone for the kind (a worn photo) or the whole photo (laid flat);
// ob_cutout_skin samples bare skin at the face and hands; ob_cutout_finish keeps only the piece in the zone
// (no skin, nothing of the next piece down or up, no stray bits), softens its edge inside the outline (no
// halo) and gives the bounds to trim to.
#ifndef OB_CUTOUT_CORE_H
#define OB_CUTOUT_CORE_H

// Body points, as Vision's body pose names them. x, y in pixels from the photo's top left; conf 0 = not seen.
enum {
	OB_J_NOSE, OB_J_NECK, OB_J_LEFT_SHOULDER, OB_J_RIGHT_SHOULDER, OB_J_LEFT_ELBOW, OB_J_RIGHT_ELBOW,
	OB_J_LEFT_WRIST, OB_J_RIGHT_WRIST, OB_J_LEFT_HIP, OB_J_RIGHT_HIP, OB_J_LEFT_KNEE, OB_J_RIGHT_KNEE,
	OB_J_LEFT_ANKLE, OB_J_RIGHT_ANKLE, OB_JOINT_COUNT
};
typedef struct {
	float x, y, conf;
} OBPoint;
#define OB_JOINT_SEEN 0.3f // a point at or above this confidence is used

typedef struct {
	int x, y, w, h;
} OBBox;

typedef struct {
	int worn;        // 1: a body was seen and the zone is the kind's part of it; 0: laid flat, the whole photo
	OBBox zone;      // the part of the photo to cut from (photo pixels)
	OBBox core;      // surely the piece when worn (the chest of a shirt, the thighs of pants): its colours
	int filter_above; // rows above this (photo pixels) keep only the piece's colours (-1: none)
	int filter_below; // rows below this keep only the piece's colours (-1: none)
	OBPoint seeds[3]; // where bare skin is: the face and the two hands (conf 0 = none)
	int seed_radius;  // pixels around a seed to sample
	int trim_hook;    // 1: a top (shirt, jacket): a thin hanger hook above the collar is trimmed off
} OBCutoutPlan;

// The skin colour, from the seeds: mean chroma (YCbCr). found 0 = no skin was seen, nothing is taken out.
typedef struct {
	int found;
	float cb, cr;
} OBSkin;

// kind: OB_JACKET... (OBCore.h). joints: OB_JOINT_COUNT points, or NULL when no body was seen.
// Fills plan for a w x h photo. Returns plan->worn.
int ob_cutout_plan(int kind, const OBPoint *joints, int w, int h, OBCutoutPlan *plan);

// Samples the skin colour at plan's seeds in the whole photo (rgba: w*h*4 bytes, opaque).
OBSkin ob_cutout_skin(const unsigned char *rgba, int w, int h, const OBCutoutPlan *plan);

// rgba: the zone's pixels (plan->zone.w * plan->zone.h * 4, opaque; changed in place). fg: the foreground,
// 0..1 per pixel of the zone (Vision's). Keeps only the piece, sets alpha with a soft edge inside the outline,
// premultiplies the colour, and writes the kept pixels' bounds (zone pixels) to *bounds.
// Returns the number of pixels kept (0: nothing was left, no cut-out; rgba is then not one).
long ob_cutout_finish(unsigned char *rgba, const float *fg, const OBCutoutPlan *plan, OBSkin skin, OBBox *bounds);

// The size to scale a w x h cut-out to so neither side is over max (never larger). Writes *ow, *oh.
void ob_cutout_fit(int w, int h, int max, int *ow, int *oh);
#define OB_CUTOUT_MAX_SIDE 1200 // the server's limit (docs/API.md, Cut-outs)

#endif
