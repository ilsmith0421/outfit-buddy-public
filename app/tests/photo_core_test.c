// Tests for app/OutfitBuddy/OBPhotoCore.c, built with the host's cc by tests/test_app_photo_size.py:
//   cc -std=c99 -Wall -Werror -I app/OutfitBuddy app/OutfitBuddy/OBPhotoCore.c app/tests/photo_core_test.c
//   ./photo_core_test   prints "ok N checks" or each failure, exits 1 on a failure
#include "OBPhotoCore.h"

#include <stdio.h>

static int checks, failures;

#define CHECK(cond)                                                              \
	do {                                                                         \
		checks++;                                                                \
		if (!(cond)) {                                                           \
			failures++;                                                          \
			fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);      \
		}                                                                        \
	} while (0)

static void fit(int w, int h, int max, int ew, int eh) {
	int ow = -1, oh = -1;
	ob_photo_fit(w, h, max, &ow, &oh);
	CHECK(ow == ew);
	CHECK(oh == eh);
	if (ow != ew || oh != eh) fprintf(stderr, "  %dx%d at most %d: got %dx%d, want %dx%d\n", w, h, max, ow, oh, ew, eh);
}

int main(void) {
	// The upload keeps the camera's full resolution: a 12 MP photo, upright or sideways, is not scaled.
	CHECK(OB_UPLOAD_MAX_SIDE >= 4032);
	fit(3024, 4032, OB_UPLOAD_MAX_SIDE, 3024, 4032);
	fit(4032, 3024, OB_UPLOAD_MAX_SIDE, 4032, 3024);
	// The old 1600 px cap is gone: a full photo is about 2.5 times as many pixels across.
	int ow, oh;
	ob_photo_fit(3024, 4032, OB_UPLOAD_MAX_SIDE, &ow, &oh);
	CHECK(oh > 1600 * 2);
	// Only larger photos (a 48 MP one) are scaled down to the cap, keeping their shape.
	fit(6048, 8064, OB_UPLOAD_MAX_SIDE, 3024, 4032);
	fit(8064, 6048, OB_UPLOAD_MAX_SIDE, 4032, 3024);
	fit(4284, 5712, OB_UPLOAD_MAX_SIDE, 3024, 4032);
	// Small photos (a screenshot, an old library photo) are never scaled up.
	fit(750, 1000, OB_UPLOAD_MAX_SIDE, 750, 1000);
	fit(1, 1, OB_UPLOAD_MAX_SIDE, 1, 1);
	// The screens' sizes: a full photo as the screen copy and the small copy.
	fit(3024, 4032, OB_SCREEN_SIDE, 1200, 1600);
	fit(3024, 4032, OB_SMALL_SIDE, 720, 960);
	CHECK(OB_SMALL_SIDE < OB_SCREEN_SIDE && OB_SCREEN_SIDE < OB_UPLOAD_MAX_SIDE);
	// Rounding, and a very long thin photo never goes below 1 px.
	fit(1001, 3, 100, 100, 1);
	fit(3, 10000, 100, 1, 100);
	fit(1000, 667, 100, 100, 67);
	// Nothing to scale: the size comes back as it is.
	fit(0, 0, OB_UPLOAD_MAX_SIDE, 0, 0);
	fit(4032, 3024, 0, 4032, 3024);

	if (failures) {
		fprintf(stderr, "%d of %d checks failed\n", failures, checks);
		return 1;
	}
	printf("ok %d checks\n", checks);
	return 0;
}
