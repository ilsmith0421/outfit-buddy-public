// Outfit Buddy core: the app's rules in plain C, so tests run on Linux with the host's cc
// (app/tests/core_test.c, run by tests/test_app_core.py). The Objective-C screens call these.
#ifndef OB_CORE_H
#define OB_CORE_H

#include <stddef.h>

// Kinds of item, in the order the closet grid shows them: the clothes top of the body down (as an outfit is
// stacked), then belts and watches, the small optional kinds.
enum { OB_JACKET, OB_SHIRT, OB_PANTS, OB_SHOES, OB_BELT, OB_WATCH, OB_KIND_COUNT };
// Statuses of an item (docs/API.md).
enum { OB_AVAILABLE, OB_LAUNDRY, OB_UNAVAILABLE, OB_RETIRED, OB_STATUS_COUNT };

const char *ob_kind_name(int kind);      // "shirt"; NULL when out of range
const char *ob_kind_title(int kind);     // "Shirt"
const char *ob_kind_section(int kind);   // "Shirts", the closet grid's section title
const char *ob_kind_hint(int kind);      // how to stand for the photo
int ob_kind_from_name(const char *name); // -1 when unknown
// An optional kind (docs/API.md): an outfit or a wear may leave it out. Jacket, belt and watch.
int ob_kind_optional(int kind);

// The belt and watch an outfit has, in the order the outfit screens show them under the clothes (belt, then
// watch). Fills out[] (2 kinds) and returns how many: 0 when the outfit has neither, and the screens lay out
// as they did before belts and watches.
size_t ob_belt_watch_order(int has_belt, int has_watch, int out[2]);

const char *ob_status_name(int status);  // "laundry"
const char *ob_status_title(int status); // "Laundry"
int ob_status_from_name(const char *name);

// What the item screen says about tagging, from the item's tag_status (NULL = never tagged).
const char *ob_tag_status_title(const char *tag_status);

// Days since 1970-01-01 for "YYYY-MM-DD" (the start of a longer string such as "YYYY-MM-DDTHH:MM:SS" is
// read too). -1 when it is not a real date.
long ob_day_number(const char *ymd);

// GET /items with optional filters (NULL = none): "/items", "/items?kind=shirt&status=laundry".
// Returns the length written, or -1 when it does not fit or a filter is unknown.
int ob_items_path(char *buf, size_t size, const char *kind, const char *status);

// A repeat window the server accepts: a whole number of days from 0 to 365.
int ob_repeat_days_ok(long days);

// The forgotten list: items not worn in 30+ days.
#define OB_FORGOTTEN_DAYS 30
typedef struct {
	long id;
	int status;       // OB_AVAILABLE...
	long created_day; // ob_day_number(created)
	long last_worn;   // the newest wear's day, or -1 when never worn
	long days;        // filled by ob_forgotten: days since last worn (or since added when never worn)
} OBForgotten;

// Sets each item's last_worn from the wears: wear_days[i] is a wear's day and wear_items[i*OB_WEAR_PIECES ..]
// its shirt, pants, shoes, jacket, belt and watch ids (0 = none).
#define OB_WEAR_PIECES 6
void ob_note_wears(OBForgotten *items, size_t n, const long *wear_days, const long *wear_items, size_t wears);

// Keeps, in place, the forgotten items and returns how many: not retired, and worn last `threshold` or more
// days before `today`; an item never worn counts only once it was added that long ago (a new item is not
// forgotten). Sorted longest first, then by id.
size_t ob_forgotten(OBForgotten *items, size_t n, long today, long threshold);

// Why a request failed. The app shows "Can't reach your computer. Are you on home Wi-Fi?" for UNREACHABLE.
enum { OB_NET_OK, OB_NET_UNREACHABLE, OB_NET_UNTRUSTED, OB_NET_OTHER };
// is_url_error: the error is in NSURLErrorDomain; code: its code (NSURLError... values, e.g. -1004).
int ob_net_problem(int is_url_error, long code);

// Retrying a failed request before the can't-reach cover shows. Seconds to wait before trying again after
// the request's `failures`-th failure (1 = it failed once), or -1 to give up and report the error.
// Only a can't-reach error (OB_NET_UNREACHABLE) is retried, up to OB_RETRY_MAX times, waiting 0.5 s, 1 s,
// then 2 s. A request that may have reached the server (timed out, connection lost) is retried only when
// sending it twice does no harm (GET, HEAD, PATCH; not DELETE, whose repeat answers 404), and a timeout only once (each try can
// take the full timeout). One that never left the phone (no host, refused, no network) is retried for any
// method, a POST too.
#define OB_RETRY_MAX 3
double ob_retry_delay(const char *method, int failures, int is_url_error, long code);

// While the can't-reach cover shows, the screen tries again by itself, as the network may come back:
// seconds to wait before automatic try number `tries` (1 = the first): 3, 6, 12, 24, then every 30.
double ob_cover_retry_delay(int tries);
// Whether the cover tries again by itself for this error: only when the request never left the phone (no
// host, refused, no network), as a screen's reload may send a POST (the outfit pick). Not for a timeout or a
// lost connection (it may have reached the server; Try again is a tap away), nor a refused certificate.
int ob_cover_retries(int is_url_error, long code);

// The ghost framing guide for a kind, in a portrait photo frame of width 1 and height 4/3 (the 4:3 photo).
// Each shape is an ellipse (pts[0] = centre, pts[1] = radii), a straight line through its points, or a smooth
// curve through its points (OB_SHAPE_CURVE). Draw lines and curves with ob_guide_segment.
enum { OB_SHAPE_LINE, OB_SHAPE_ELLIPSE, OB_SHAPE_CURVE };
#define OB_GUIDE_POINTS 12
typedef struct {
	int type;
	int closed; // a line: join the last point to the first
	int count;
	double pts[OB_GUIDE_POINTS][2];
} OBGuideShape;
#define OB_GUIDE_MAX 8
#define OB_GUIDE_HEIGHT (4.0 / 3.0)
// Fills out[] (OB_GUIDE_MAX shapes) and returns how many, 0 for an unknown kind.
size_t ob_guide(int kind, OBGuideShape *out);
// A line or curve is drawn from pts[0] as ob_guide_segments cubic Béziers; segment i ends at `end`, with
// control points c1 and c2 (on a straight line they are the two ends). A closed shape's last segment ends at
// pts[0].
int ob_guide_segments(const OBGuideShape *s);
void ob_guide_segment(const OBGuideShape *s, int i, double c1[2], double c2[2], double end[2]);
// The middle square the app crops each photo to (full width): from OB_GUIDE_CROP_TOP to OB_GUIDE_CROP_TOP + 1.
// Each guide puts the piece of clothing inside it.
#define OB_GUIDE_CROP_TOP ((OB_GUIDE_HEIGHT - 1.0) / 2.0)
// The short line drawn on the camera under the square, e.g. "Chest up, shirt centered". NULL when unknown.
const char *ob_guide_hint(int kind);

// The subkind picker's search field (the item screen's subkind tap). The query is split into words at
// spaces, hyphens and other marks; each word must appear, in any order, in the subkind with its hyphens left
// out, ignoring case: "zip" finds quarter-zip, "long sleeve" and "longsleeve" find long-sleeve-tee. An empty
// (or NULL) query matches every subkind; a NULL subkind matches nothing.
int ob_subkind_matches(const char *subkind, const char *query);
// Fills out[] (room for n) with the indexes of subkinds[0..n) that match, in their order; returns how many.
size_t ob_subkind_search(const char *const *subkinds, size_t n, const char *query, size_t *out);

#endif
