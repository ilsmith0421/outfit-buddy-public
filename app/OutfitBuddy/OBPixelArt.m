// The pixel art on the screens (see OBPixelArt.h).
#import "OBPixelArt.h"
#import "OBTheme.h"
#import "OBThemeCore.h"

const CGFloat OBArtFrameInset = 18;   // frame.json's cap insets: hook margin 6, outline 2, wood 8, outline 2
const CGFloat OBArtBannerHeight = 120; // banner.json's size_pt
const CGFloat OBArtRailHeight = 28;    // rail.json's size_pt
static const CGFloat OBFloorBoardHeight = 16; // the floor tile's top board: 8 art pixels of 2 points

NSString *OBArtPalette(void) {
	const ob_theme *t = ob_theme_at((int)OBThemeCurrent());
	return t && t->art_palette ? @(t->art_palette) : @"thrift";
}

// The piece's manifest, Resources/art/<piece>.json ("empty_hanger" reads empty.json).
static NSDictionary *OBArtManifest(NSString *name) {
	NSString *piece = [name componentsSeparatedByString:@"_"].firstObject;
	NSString *path = [NSBundle.mainBundle pathForResource:piece ofType:@"json" inDirectory:@"art"];
	NSData *data = path ? [NSData dataWithContentsOfFile:path] : nil;
	id json = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL] : nil;
	return [json isKindOfClass:NSDictionary.class] ? json : nil;
}

UIImage *OBArtImage(NSString *name) {
	// One theme's pictures at a time (the screens ask on the main thread): a new theme drops the old ones.
	static NSMutableDictionary<NSString *, UIImage *> *cache;
	static NSString *cachedPalette;
	NSString *palette = OBArtPalette();
	if (!cache || ![cachedPalette isEqualToString:palette]) {
		cache = [NSMutableDictionary new];
		cachedPalette = palette;
	}
	NSString *key = [NSString stringWithFormat:@"%@_%@", name, palette];
	if (cache[key]) return cache[key];
	// The file drawn for this screen's scale, so one art pixel is a whole number of device pixels.
	int scale = UIScreen.mainScreen.scale > 2 ? 3 : 2;
	NSString *file = [NSString stringWithFormat:@"%@@%dx", key, scale];
	NSString *path = [NSBundle.mainBundle pathForResource:file ofType:@"png" inDirectory:@"art"];
	NSData *data = path ? [NSData dataWithContentsOfFile:path] : nil;
	UIImage *image = data ? [UIImage imageWithData:data scale:scale] : nil;
	if (!image) return nil;
	NSDictionary *manifest = OBArtManifest(name);
	NSDictionary *caps = manifest[@"cap_insets_pt"];
	if ([manifest[@"resizing"] isEqual:@"tile"] && [caps isKindOfClass:NSDictionary.class]) {
		UIEdgeInsets insets = UIEdgeInsetsMake([caps[@"top"] doubleValue], [caps[@"left"] doubleValue],
				[caps[@"bottom"] doubleValue], [caps[@"right"] doubleValue]);
		image = [image resizableImageWithCapInsets:insets resizingMode:UIImageResizingModeTile];
	}
	cache[key] = image;
	return image;
}

void OBArtSharp(CALayer *layer) {
	layer.magnificationFilter = kCAFilterNearest;
	layer.minificationFilter = kCAFilterNearest;
}

static UIImageView *OBArtImageView(UIImage *image) {
	UIImageView *v = [[UIImageView alloc] initWithImage:image];
	v.userInteractionEnabled = NO;
	v.isAccessibilityElement = NO; // decoration: VoiceOver skips it
	OBArtSharp(v.layer);
	return v;
}

UIImageView *OBArtView(NSString *name) { return OBArtImageView(OBArtImage(name)); }

UIImageView *OBArtFrameAround(UIView *view, CGFloat outset) {
	UIImageView *frame = OBArtView(@"frame");
	frame.contentMode = UIViewContentModeScaleToFill; // the 9-slice grows, its middle tiling
	frame.frame = CGRectInset(view.bounds, -outset, -outset);
	frame.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	if (outset > 0) view.clipsToBounds = NO;
	[view addSubview:frame];
	return frame;
}

UIImageView *OBArtBanner(void) {
	UIImageView *banner = OBArtView(@"banner");
	banner.contentMode = UIViewContentModeCenter; // never scaled: whole pixels, overflowing a narrow box
	banner.clipsToBounds = NO;
	banner.accessibilityIdentifier = @"banner";
	return banner;
}

// The rail: as many whole middle tiles (a rod with one hanger) as fit between the brackets, centred, so no
// hanger is cut in half at the end.
@interface OBArtRailView : UIView
@property (nonatomic, strong) UIImageView *rail;
@end

@implementation OBArtRailView
- (instancetype)initWithFrame:(CGRect)frame {
	if ((self = [super initWithFrame:frame])) {
		self.userInteractionEnabled = NO;
		self.rail = OBArtView(@"rail");
		self.rail.contentMode = UIViewContentModeScaleToFill;
		[self addSubview:self.rail];
	}
	return self;
}

- (CGSize)intrinsicContentSize { return CGSizeMake(UIViewNoIntrinsicMetric, OBArtRailHeight); }

- (void)layoutSubviews {
	[super layoutSubviews];
	UIImage *image = self.rail.image;
	CGFloat ends = image.capInsets.left + image.capInsets.right;
	CGFloat tile = image.size.width - ends;
	if (!image || tile <= 0) return;
	CGFloat count = MAX(1, floor((self.bounds.size.width - ends) / tile));
	CGFloat w = ends + count * tile;
	self.rail.frame = CGRectMake(floor((self.bounds.size.width - w) / 2), 0, w, OBArtRailHeight);
}
@end

UIView *OBArtRail(void) { return [OBArtRailView new]; }

// The floor tile's top board (its first 16 points), as an image that tiles sideways.
static UIImage *OBFloorBoard(void) {
	UIImage *floor = OBArtImage(@"floor");
	CGImageRef cg = floor.CGImage;
	if (!cg) return nil;
	CGFloat s = floor.scale;
	CGImageRef top = CGImageCreateWithImageInRect(cg, CGRectMake(0, 0, CGImageGetWidth(cg), OBFloorBoardHeight * s));
	if (!top) return nil;
	UIImage *board = [UIImage imageWithCGImage:top scale:s orientation:UIImageOrientationUp];
	CGImageRelease(top);
	return [board resizableImageWithCapInsets:UIEdgeInsetsZero resizingMode:UIImageResizingModeTile];
}

void OBArtFloorOverTabBar(UITabBarController *tabs) {
	UIImage *board = OBFloorBoard();
	if (!board) return;
	UITabBar *bar = tabs.tabBar;
	UIImageView *strip = OBArtImageView(board);
	strip.contentMode = UIViewContentModeScaleToFill;
	strip.frame = CGRectMake(0, -OBFloorBoardHeight, bar.bounds.size.width, OBFloorBoardHeight);
	strip.autoresizingMask = UIViewAutoresizingFlexibleWidth;
	strip.accessibilityIdentifier = @"floor";
	bar.clipsToBounds = NO;
	[bar addSubview:strip];
	// The screens end on the floor: their safe area stops above it, so nothing scrolls under the boards.
	for (UIViewController *vc in tabs.viewControllers) {
		UIEdgeInsets more = vc.additionalSafeAreaInsets;
		more.bottom = OBFloorBoardHeight;
		vc.additionalSafeAreaInsets = more;
	}
}

UIImageView *OBEmptySpot(NSString *spot, CGFloat size) {
	UIImageView *v = OBArtView([@"empty_" stringByAppendingString:spot]);
	v.contentMode = UIViewContentModeScaleAspectFit;
	v.bounds = CGRectMake(0, 0, size, size);
	return v;
}

// An empty list's words with its spot above them, the two centred together.
@interface OBEmptySpotLabelView : UILabel
@property (nonatomic, strong) UIImageView *spot;
@end

static const CGFloat OBSpotSize = 128, OBSpotGap = 8, OBSpotSide = 32;

@implementation OBEmptySpotLabelView
- (CGRect)textArea {
	return CGRectInset(self.bounds, OBSpotSide, 0);
}

- (CGFloat)textHeight {
	CGRect area = self.textArea;
	return [self textRectForBounds:area limitedToNumberOfLines:self.numberOfLines].size.height;
}

- (void)layoutSubviews {
	[super layoutSubviews];
	CGFloat top = (self.bounds.size.height - OBSpotSize - OBSpotGap - self.textHeight) / 2;
	self.spot.frame = CGRectMake(floor((self.bounds.size.width - OBSpotSize) / 2), floor(top), OBSpotSize, OBSpotSize);
}

- (void)drawTextInRect:(CGRect)rect {
	// The words go under the spot: the pair is centred, so they move down by half the spot and its gap.
	CGRect area = self.textArea;
	[super drawTextInRect:CGRectOffset(area, 0, floor((OBSpotSize + OBSpotGap) / 2))];
}
@end

UILabel *OBEmptySpotLabel(NSString *text, NSString *spot) {
	OBEmptySpotLabelView *l = [OBEmptySpotLabelView new];
	l.text = text;
	l.font = OBSerifItalicFont(17);
	l.textColor = OBMutedColor();
	l.numberOfLines = 0;
	l.textAlignment = NSTextAlignmentCenter;
	l.spot = OBEmptySpot(spot, OBSpotSize);
	[l addSubview:l.spot];
	return l;
}
