// The pixel art on the screens (F61): the pictures tools/pixelart draws into Resources/art/, one set per app
// theme (OBThemeCore's art_palette: thrift, backroom, linen). Every picture is loaded for the current theme and
// drawn nearest-neighbour (kCAFilterNearest), so its pixels stay square and sharp. A theme change builds every
// screen again (main.m), and the new screens ask here for the new theme's pictures. Built with the iOS 12.4 SDK.
#import <UIKit/UIKit.h>

// The current theme's palette key ("thrift", "backroom", "linen").
NSString *OBArtPalette(void);

// A piece of art in the current theme, at the screen's scale: "frame", "rail", "floor", "banner", or an
// empty-state spot "empty_hanger", "empty_shirts", "empty_shoebox", "empty_basket", "empty_magnifier".
// The frame, rail and floor come resizable with their manifest's cap insets (Resources/art/<piece>.json),
// tiling their middles. nil when the file is missing.
UIImage *OBArtImage(NSString *name);

// Makes a layer draw its picture nearest-neighbour, magnified or shrunk.
void OBArtSharp(CALayer *layer);

// An image view of the art, nearest-neighbour, not taking taps.
UIImageView *OBArtView(NSString *name);

// The wood frame (frame.json, 9-slice) laid over view, its edge outset points outside the view's bounds (0:
// inside them, for a view that clips). The wood band sits 8 to 18 points in from the frame's edge, the brass
// hooks in its top 6 points. Returns the frame's view.
UIImageView *OBArtFrameAround(UIView *view, CGFloat outset);
// How far in from the frame's edge its wood ends: keep drawing inside this.
extern const CGFloat OBArtFrameInset;

// The header banner: the shop scene (360 x 120 points), centred, overflowing a narrower box rather than shrunk.
UIImageView *OBArtBanner(void);
extern const CGFloat OBArtBannerHeight;

// The hanger rail: wall brackets at the ends and as many whole rods with a hanger as fit, centred, 28 points high.
UIView *OBArtRail(void);
extern const CGFloat OBArtRailHeight;

// The floorboard strip: the top board of the floor, tiled sideways along the top edge of the tab bar, standing
// on it; the screens above it end where the floor starts.
void OBArtFloorOverTabBar(UITabBarController *tabs);

// An empty-state spot ("hanger", "shirts", "shoebox", "basket", "magnifier"), size points square: 128 is the
// art's own size, 64 shows every art pixel as one point (both whole device pixels, so still sharp).
UIImageView *OBEmptySpot(NSString *spot, CGFloat size);
// A label for an empty list (like OBEmptyLabel) with the spot centred above its words. The spot hides with it.
UILabel *OBEmptySpotLabel(NSString *text, NSString *spot);
