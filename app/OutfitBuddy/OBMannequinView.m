// The mannequin view (see OBMannequinView.h). The pieces are drawn into one picture on the cream page, lined up
// the way they are worn (the worn chain, ob_mannequin_chain), with no figure under them, so the outfit reads as
// one and Save picture gets exactly what is on screen. A piece that loads, and the jacket hiding or showing,
// cross-fade the picture, so each piece fades in or out on its own.
#import "OBMannequinView.h"
#import "OBScreens.h"
#import "OBCutout.h"
#import "OBPixelArt.h"
#include "OBMannequinCore.h"

@interface OBMannequinView ()
@property (nonatomic, strong) UIImageView *canvas;
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, UIImage *> *images; // by kind (OB_JACKET...)
@property (nonatomic, strong) NSMutableSet<NSNumber *> *cutouts; // kinds whose image is a cut-out, not a photo
@property (nonatomic) NSUInteger generation; // bumps with each outfit, so a late load of the last one is dropped
@property (nonatomic) CGSize drawnSize;
@end

NSString *OBPieceNameInSlot(OBItem *item, int kind) {
	NSString *name = item.name ?: @"";
	const char *slot = ob_kind_name(kind);
	if (!slot || [item.kind isEqualToString:@(slot)]) return name;
	if (kind == OB_JACKET) return [name stringByAppendingString:@" (as the layer)"];
	if (kind == OB_SHIRT) return [name stringByAppendingString:@" (as the shirt)"];
	return name;
}

// The drawing order, back to front: shoes (under the pants hem), pants, shirt (over the pants top), jacket.
static const int OBWornOrder[4] = {OB_SHOES, OB_PANTS, OB_SHIRT, OB_JACKET};

// Where the pieces went in one drawing, by kind (OB_JACKET .. OB_SHOES), in points; w 0: not drawn.
typedef struct {
	OBRect shown[4]; // the visible part: a cut-out's opaque bounds, or the whole card
	OBRect image[4]; // the whole image, drawn so its visible part lands on shown
} OBWornLayout;

// The opaque bounds of a cut-out, in its pixels (ob_mannequin_opaque_bounds over its alpha), and its body
// measures for its kind (ob_mannequin_body_measures: shoulders, waist, hems) into body. 0 when none.
static int OBOpaqueBounds(UIImage *image, int kind, OBRect *out, OBChainPiece *body) {
	*out = (OBRect){0, 0, 0, 0};
	body->body_w = body->body_x = body->body_y = body->hem_w = 0;
	CGImageRef cg = image.CGImage;
	if (!cg) return 0;
	size_t w = CGImageGetWidth(cg), h = CGImageGetHeight(cg);
	if (w == 0 || h == 0) return 0;
	unsigned char *pixels = calloc(w * h, 4);
	if (!pixels) return 0;
	CGColorSpaceRef rgb = CGColorSpaceCreateDeviceRGB();
	CGContextRef bitmap = CGBitmapContextCreate(pixels, w, h, 8, w * 4, rgb, kCGImageAlphaPremultipliedLast);
	CGColorSpaceRelease(rgb);
	int found;
	if (bitmap) {
		// The bitmap's memory holds the image's top row first, as its pixels count them.
		CGContextDrawImage(bitmap, CGRectMake(0, 0, w, h), cg);
		CGContextRelease(bitmap);
		found = ob_mannequin_opaque_bounds(pixels + 3, (int)w, (int)h, w * 4, 4, 24, out);
		if (found) ob_mannequin_body_measures(kind, pixels + 3, (int)w, (int)h, w * 4, 4, 24, *out, body);
	} else {
		*out = (OBRect){0, 0, (float)w, (float)h}; // cannot look inside: show it whole
		found = 1;
	}
	free(pixels);
	return found;
}

@implementation OBMannequinView {
	OBWornLayout _drawn; // where each piece went on screen, for taps
	OBRect _opaque[4];   // each cut-out's opaque bounds in pixels, found once when it loads
	OBChainPiece _body[4]; // each cut-out's body measures in pixels (body_w, body_y, hem_w), found with them
}

- (instancetype)initWithFrame:(CGRect)frame {
	if ((self = [super initWithFrame:frame])) {
		_showJacket = YES;
		_images = [NSMutableDictionary new];
		_cutouts = [NSMutableSet new];
		self.backgroundColor = OBPaperColor();
		self.layer.cornerRadius = 4;
		self.clipsToBounds = YES;
		self.canvas = [[UIImageView alloc] initWithFrame:self.bounds];
		self.canvas.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
		self.canvas.contentMode = UIViewContentModeScaleToFill;
		[self addSubview:self.canvas];
		// The wood frame of the theme's pixel art over the picture, inside the view (it clips its corners);
		// the pieces are drawn inside the wood (redrawFading). Not in Save picture.
		OBArtFrameAround(self, 0);
		[self addGestureRecognizer:[[UITapGestureRecognizer alloc] initWithTarget:self action:@selector(tapped:)]];
		self.isAccessibilityElement = YES;
		[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(cutoutChanged:)
				name:OBCutoutChangedNotification object:nil];
	}
	return self;
}

- (void)dealloc {
	[NSNotificationCenter.defaultCenter removeObserver:self];
}

- (CGSize)intrinsicContentSize {
	return CGSizeMake(UIViewNoIntrinsicMetric, OB_MANNEQUIN_HEIGHT);
}

- (void)setOutfit:(OBOutfit *)outfit {
	_outfit = outfit;
	self.generation++;
	[self.images removeAllObjects];
	[self.cutouts removeAllObjects];
	memset(_opaque, 0, sizeof _opaque);
	memset(_body, 0, sizeof _body);
	NSMutableArray *names = [NSMutableArray new];
	for (int kind = 0; kind < OB_KIND_COUNT; kind++) {
		OBItem *item = [outfit pieceOfKind:kind];
		if (!item) continue;
		[names addObject:OBPieceNameInSlot(item, kind)];
		[self loadKind:kind item:item];
	}
	self.accessibilityLabel = [@"Mannequin wearing " stringByAppendingString:[names componentsJoinedByString:@", "]];
	[self redrawFading:NO];
}

- (void)setShowJacket:(BOOL)showJacket {
	if (_showJacket == showJacket) return;
	_showJacket = showJacket;
	[self redrawFading:YES];
}

// The piece's cut-out, or its photo when it has none (or the cut-out cannot be loaded).
- (void)loadKind:(int)kind item:(OBItem *)item {
	NSUInteger generation = self.generation;
	__weak OBMannequinView *weak = self;
	void (^photo)(void) = ^{
		[[OBClient shared] photoForItem:item thumbnail:NO done:^(UIImage *image) {
			[weak show:image kind:kind cutout:NO generation:generation];
		}];
	};
	if (!item.hasCutout) {
		photo();
		return;
	}
	[[OBClient shared] cutoutForItem:item done:^(UIImage *image) {
		if (image) [weak show:image kind:kind cutout:YES generation:generation];
		else photo();
	}];
}

- (void)show:(UIImage *)image kind:(int)kind cutout:(BOOL)cutout generation:(NSUInteger)generation {
	if (!image || generation != self.generation) return;
	if (cutout && kind < 4 && !OBOpaqueBounds(image, kind, &_opaque[kind], &_body[kind])) {
		// All see-through: nothing to show, and what showed for this piece before goes.
		[self.images removeObjectForKey:@(kind)];
		[self.cutouts removeObject:@(kind)];
		[self redrawFading:YES];
		return;
	}
	self.images[@(kind)] = image;
	if (cutout) [self.cutouts addObject:@(kind)];
	else [self.cutouts removeObject:@(kind)];
	[self redrawFading:YES];
}

// A cut-out made (or remade) on the phone for a piece on the figure replaces what it shows.
- (void)cutoutChanged:(NSNotification *)note {
	if (![note.userInfo[@"state"] isEqual:@"made"]) return;
	OBItem *made = note.userInfo[@"item"];
	long itemID = [note.userInfo[@"id"] longValue];
	for (int kind = 0; kind < OB_KIND_COUNT; kind++) {
		OBItem *item = [self.outfit pieceOfKind:kind];
		if (item && item.itemID == itemID) [self loadKind:kind item:made ?: item];
	}
}

- (void)layoutSubviews {
	[super layoutSubviews];
	if (!CGSizeEqualToSize(self.bounds.size, self.drawnSize)) [self redrawFading:NO];
}

- (void)redrawFading:(BOOL)fade {
	CGSize size = self.bounds.size;
	self.drawnSize = size;
	if (size.width <= 0 || size.height <= 0) return;
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:size];
	__block OBWornLayout drawn;
	UIImage *image = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		// Inside the wood frame (OBArtFrameAround in init), with a little of the page round the pieces.
		CGFloat inset = OBArtFrameInset + 6;
		drawn = [self drawIn:CGRectInset(CGRectMake(0, 0, size.width, size.height), inset, inset)
				context:ctx.CGContext];
	}];
	_drawn = drawn; // taps go by what is on screen
	if (!fade || !self.window) {
		self.canvas.image = image;
		return;
	}
	[UIView transitionWithView:self.canvas duration:0.35
			options:UIViewAnimationOptionTransitionCrossDissolve | UIViewAnimationOptionAllowUserInteraction
			animations:^{ self.canvas.image = image; } completion:nil];
}

- (UIImage *)picture {
	// Portrait, the outfit large on the cream page with a margin; 2x so it stays sharp when shared. Laid out
	// again for this page with the same chain, so it matches the screen without touching what taps use.
	CGSize size = CGSizeMake(560, 1080);
	UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
	format.scale = 2;
	format.opaque = YES;
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:size format:format];
	return [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[OBPaperColor() setFill];
		UIRectFill(CGRectMake(0, 0, size.width, size.height));
		(void)[self drawIn:CGRectMake(32, 32, size.width - 64, size.height - 64) context:ctx.CGContext];
	}];
}

#pragma mark Drawing

// The pieces as one worn outfit, fitted into box (points) on the page already there: no figure, just the
// cut-outs (or photo cards) lined up by ob_mannequin_chain and drawn back to front (OBWornOrder), each with a
// soft shadow under it. Returns where each piece went.
- (OBWornLayout)drawIn:(CGRect)box context:(CGContextRef)c {
	OBChainPiece pieces[4];
	memset(pieces, 0, sizeof pieces);
	BOOL showJacket = self.showJacket && self.outfit.hasJacket;
	for (int kind = 0; kind < 4; kind++) {
		UIImage *image = self.images[@(kind)];
		if (!image || (kind == OB_JACKET && !showJacket)) continue;
		OBChainPiece *p = &pieces[kind];
		p->present = 1;
		p->cutout = [self.cutouts containsObject:@(kind)];
		CGImageRef cg = image.CGImage;
		// A cut-out in the same pixels as its opaque bounds; a card only needs the photo's shape.
		p->w = cg && p->cutout ? CGImageGetWidth(cg) : image.size.width * image.scale;
		p->h = cg && p->cutout ? CGImageGetHeight(cg) : image.size.height * image.scale;
		if (p->cutout) {
			p->opaque = _opaque[kind];
			p->body_w = _body[kind].body_w;
			p->body_x = _body[kind].body_x;
			p->body_y = _body[kind].body_y;
			p->hem_w = _body[kind].hem_w;
		}
	}
	OBWornLayout layout;
	ob_mannequin_chain(pieces, (OBRect){box.origin.x, box.origin.y, box.size.width, box.size.height},
			layout.shown, layout.image);

	UIColor *dark = [UIColor colorWithRed:0.23 green:0.18 blue:0.14 alpha:1];
	for (int i = 0; i < 4; i++) {
		int kind = OBWornOrder[i];
		UIImage *image = self.images[@(kind)];
		OBRect r = layout.image[kind];
		if (!image || r.w <= 0 || r.h <= 0) continue;
		CGRect rect = CGRectMake(r.x, r.y, r.w, r.h);
		CGContextSaveGState(c);
		CGContextSetShadowWithColor(c, CGSizeMake(0, 2), 6, [dark colorWithAlphaComponent:0.28].CGColor);
		if (pieces[kind].cutout) {
			[image drawInRect:rect];
		} else {
			UIBezierPath *card = [UIBezierPath bezierPathWithRoundedRect:rect cornerRadius:8];
			[OBCardColor() setFill];
			[card fill];
			CGContextSetShadowWithColor(c, CGSizeZero, 0, NULL);
			[card addClip];
			// The photo fills the card, cut to its shape from the middle.
			CGFloat f = MAX(rect.size.width / image.size.width, rect.size.height / image.size.height);
			CGSize sz = CGSizeMake(image.size.width * f, image.size.height * f);
			[image drawInRect:CGRectMake(CGRectGetMidX(rect) - sz.width / 2, CGRectGetMidY(rect) - sz.height / 2,
					sz.width, sz.height)];
			[OBLineColor() setStroke];
			card.lineWidth = 1;
			[card stroke];
		}
		CGContextRestoreGState(c);
	}
	return layout;
}

#pragma mark Taps

// Whether the cut-out of kind is solid (not see-through) at (x, y) in points. Photos are solid cards.
- (BOOL)solidKind:(int)kind x:(float)x y:(float)y {
	if (![self.cutouts containsObject:@(kind)]) return YES;
	CGImageRef cg = self.images[@(kind)].CGImage;
	OBRect r = _drawn.image[kind];
	if (!cg || r.w <= 0 || r.h <= 0) return YES;
	size_t w = CGImageGetWidth(cg), h = CGImageGetHeight(cg);
	CGFloat px = floor((x - r.x) / r.w * w), py = floor((y - r.y) / r.h * h);
	unsigned char pixel[4] = {0};
	CGColorSpaceRef rgb = CGColorSpaceCreateDeviceRGB();
	CGContextRef one = CGBitmapContextCreate(pixel, 1, 1, 8, 4, rgb, kCGImageAlphaPremultipliedLast);
	CGColorSpaceRelease(rgb);
	if (!one) return YES;
	// Bitmap contexts count rows from the bottom: shift the image so its pixel (px, py) lands on (0, 0).
	CGContextDrawImage(one, CGRectMake(-px, py - (CGFloat)h + 1, w, h), cg);
	CGContextRelease(one);
	return pixel[3] > 24;
}

// The piece under (x, y) in points, front to back (the reverse of OBWornOrder) over where each piece's visible
// part went on screen, or -1. With solid, a see-through point of a cut-out lets the tap go to the piece behind.
- (int)pieceAtX:(float)x y:(float)y solid:(BOOL)solid {
	for (int i = 4; i-- > 0;) {
		int kind = OBWornOrder[i];
		OBRect r = _drawn.shown[kind];
		if (r.w <= 0 || r.h <= 0) continue;
		if (x < r.x || y < r.y || x >= r.x + r.w || y >= r.y + r.h) continue;
		if (!solid || [self solidKind:kind x:x y:y]) return kind;
	}
	return -1;
}

- (void)tapped:(UITapGestureRecognizer *)tap {
	if (!self.onPiece || !self.outfit) return;
	CGPoint p = [tap locationInView:self];
	int kind = [self pieceAtX:p.x y:p.y solid:YES];
	// A tap just off a piece's edge still counts: the front piece whose box it is in.
	if (kind < 0) kind = [self pieceAtX:p.x y:p.y solid:NO];
	OBItem *item = kind >= 0 ? [self.outfit pieceOfKind:kind] : nil;
	if (item) self.onPiece(item);
}

@end
