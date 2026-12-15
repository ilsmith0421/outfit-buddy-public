// Outfit Buddy photo sizes (see OBPhotoCore.h).
#include "OBPhotoCore.h"

void ob_photo_fit(int w, int h, int max, int *ow, int *oh) {
	*ow = w, *oh = h;
	if (w <= 0 || h <= 0 || max <= 0 || (w <= max && h <= max)) return;
	long long longest = w > h ? w : h;
	*ow = (int)((2LL * w * max + longest) / (2 * longest)); // w * max / longest, rounded
	*oh = (int)((2LL * h * max + longest) / (2 * longest));
	if (*ow < 1) *ow = 1;
	if (*oh < 1) *oh = 1;
}
