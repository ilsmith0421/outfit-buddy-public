// Outfit Buddy photo sizes: plain C, so tests run on Linux with the host's cc (app/tests/photo_core_test.c,
// run by tests/test_app_photo_size.py).
//
// Add item uploads the photo at the camera's full resolution (a 12 MP iPhone photo is 4032 x 3024), so
// tagging's close-ups show fine weaves. The screens never need that much: the lists ask the closet server for
// the small copy and the item and outfit screens for the screen copy (GET /photos/NAME?size=...), and the
// app decodes at most these sizes, so the closet grid does not hold full photos in memory.
#ifndef OB_PHOTO_CORE_H
#define OB_PHOTO_CORE_H

#define OB_UPLOAD_MAX_SIDE 4032 // px on the long side of the upload: the camera's full resolution
#define OB_SCREEN_SIDE 1600     // px: the item and outfit screens' photo, and what a cut-out is made from
#define OB_SMALL_SIDE 960       // px: a list's photo (the closet grid, favorites, forgotten): 240 x 320 pt at 3x

// The size (*ow x *oh) of a w x h photo with its long side at most max: the same size when it already fits,
// else scaled down keeping its shape, rounded, never below 1 px. Never scales up.
void ob_photo_fit(int w, int h, int max, int *ow, int *oh);

#endif
