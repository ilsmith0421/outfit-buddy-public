// OBOutfitView (the outfit card), the outfit tab icons and shared buttons (see OBOutfitScreens.h).
// The card shows the outfit dressed on the mannequin (OBMannequinView): one figure, top to bottom, with small
// switches above it: Collage, Hide jacket and Save picture. Collage brings back the old look: each photo a
// square crop of the middle of its 3:4 photo, two to a row in the stacking order. Tapping a piece (or photo)
// opens the item screen with the whole photo. The look chosen is kept on the phone and shared by every card.
#import "OBOutfitScreens.h"
#import "OBMannequinView.h"
#import "OBPixelArt.h"

static NSString *const OBCollageKey = @"OBOutfitCollage";
static NSString *const OBLookChangedNotification = @"OBOutfitLookChanged";

@interface OBOutfitView ()
@property (nonatomic, strong) UIStackView *stack;
@property (nonatomic, strong) OBMannequinView *mannequin; // nil in the collage look
@property (nonatomic, strong) UIButton *jacketButton;
@end

@implementation OBOutfitView

- (instancetype)initWithFrame:(CGRect)frame {
	if ((self = [super initWithFrame:frame])) {
		_showJacket = YES;
		self.alwaysBounceVertical = YES;
		self.backgroundColor = OBPaperColor();
		self.stack = [UIStackView new];
		self.stack.axis = UILayoutConstraintAxisVertical;
		self.stack.spacing = 8;
		self.stack.translatesAutoresizingMaskIntoConstraints = NO;
		[self addSubview:self.stack];
		[NSLayoutConstraint activateConstraints:@[
			[self.stack.topAnchor constraintEqualToAnchor:self.contentLayoutGuide.topAnchor constant:12],
			[self.stack.bottomAnchor constraintEqualToAnchor:self.contentLayoutGuide.bottomAnchor constant:-16],
			[self.stack.leadingAnchor constraintEqualToAnchor:self.contentLayoutGuide.leadingAnchor constant:16],
			[self.stack.trailingAnchor constraintEqualToAnchor:self.contentLayoutGuide.trailingAnchor constant:-16],
			[self.stack.widthAnchor constraintEqualToAnchor:self.frameLayoutGuide.widthAnchor constant:-32],
		]];
		[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(rebuild)
				name:OBLookChangedNotification object:nil];
	}
	return self;
}

- (void)dealloc {
	[NSNotificationCenter.defaultCenter removeObserver:self];
}

- (void)setOutfit:(OBOutfit *)outfit {
	_outfit = outfit;
	[self rebuild];
}

- (void)setShowJacket:(BOOL)showJacket {
	if (_showJacket == showJacket) return;
	_showJacket = showJacket;
	if (self.mannequin) {
		// On the mannequin the jacket fades out or in; nothing else moves.
		self.mannequin.showJacket = showJacket;
		[self.jacketButton setTitle:showJacket ? @"Hide jacket" : @"Show jacket" forState:UIControlStateNormal];
	} else {
		[self rebuild];
	}
}

+ (BOOL)collage {
	return [NSUserDefaults.standardUserDefaults boolForKey:OBCollageKey];
}

- (void)lookTapped {
	[NSUserDefaults.standardUserDefaults setBool:!OBOutfitView.collage forKey:OBCollageKey];
	[NSNotificationCenter.defaultCenter postNotificationName:OBLookChangedNotification object:nil];
}

- (void)jacketTapped {
	self.showJacket = !self.showJacket;
	if (self.onShowJacket) self.onShowJacket(self.showJacket);
}

// Save picture: the dressed figure as one PNG, to save to Photos or send.
- (void)saveTapped:(UIButton *)button {
	UIImage *picture = self.mannequin.picture;
	NSData *png = UIImagePNGRepresentation(picture);
	if (!png) return;
	UIResponder *r = self;
	while (r && ![r isKindOfClass:UIViewController.class]) r = r.nextResponder;
	UIViewController *vc = (UIViewController *)r;
	if (!vc) return;
	// Shared as a .png file, so it stays a PNG (Save Image, AirDrop, Messages all take it).
	NSURL *file = [NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:
			[[NSString stringWithFormat:@"Outfit %@.png", self.outfit.vibe.capitalizedString ?: @""]
			stringByReplacingOccurrencesOfString:@"/" withString:@"-"]]];
	id item = [png writeToURL:file atomically:YES] ? file : picture;
	UIActivityViewController *share = [[UIActivityViewController alloc] initWithActivityItems:@[item]
			applicationActivities:nil];
	share.popoverPresentationController.sourceView = button;
	share.popoverPresentationController.sourceRect = button.bounds;
	[vc presentViewController:share animated:YES completion:nil];
}

static UILabel *OBTextLabel(NSString *text, CGFloat size, UIColor *color) {
	UILabel *l = [UILabel new];
	l.text = text;
	l.font = [UIFont systemFontOfSize:size];
	l.textColor = color;
	l.numberOfLines = 0;
	return l;
}

// The lookbook card: the photos as a collage, two to a row in the stacking order (jacket, shirt, then pants,
// shoes; without the jacket the shoes get a wide strip of their own), each with its name in small capitals
// under it, then a row of small photos for the belt and watch when the outfit has them, the why line as a quote
// and the weather.
- (void)rebuild {
	for (UIView *v in self.stack.arrangedSubviews) {
		[self.stack removeArrangedSubview:v];
		[v removeFromSuperview];
	}
	OBOutfit *o = self.outfit;
	if (!o) return;
	UIView *card = [UIView new];
	OBStyleCard(card);
	UIStackView *inside = [UIStackView new];
	inside.axis = UILayoutConstraintAxisVertical;
	inside.spacing = 10;
	inside.translatesAutoresizingMaskIntoConstraints = NO;
	[card addSubview:inside];
	[NSLayoutConstraint activateConstraints:@[
		[inside.topAnchor constraintEqualToAnchor:card.topAnchor constant:10],
		[inside.bottomAnchor constraintEqualToAnchor:card.bottomAnchor constant:-12],
		[inside.leadingAnchor constraintEqualToAnchor:card.leadingAnchor constant:10],
		[inside.trailingAnchor constraintEqualToAnchor:card.trailingAnchor constant:-10],
	]];
	BOOL collage = OBOutfitView.collage;
	[inside addArrangedSubview:[self switchesRow:collage]];
	self.mannequin = nil;
	int order[4];
	size_t n = ob_stack_order(o.hasJacket, self.showJacket, order);
	if (!collage) {
		self.mannequin = [OBMannequinView new];
		self.mannequin.showJacket = self.showJacket;
		self.mannequin.outfit = o;
		self.mannequin.onPiece = self.onPiece;
		[inside addArrangedSubview:self.mannequin];
		[inside addArrangedSubview:[self namesLine]];
		n = 0; // no collage rows
	}
	for (size_t i = 0; i < n; i += 2) {
		if (i + 1 < n) {
			UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:@[[self photoFor:order[i] wide:NO],
					[self photoFor:order[i + 1] wide:NO]]];
			row.axis = UILayoutConstraintAxisHorizontal;
			row.distribution = UIStackViewDistributionFillEqually;
			row.alignment = UIStackViewAlignmentTop;
			row.spacing = 8;
			[inside addArrangedSubview:row];
		} else {
			[inside addArrangedSubview:[self photoFor:order[i] wide:YES]];
		}
	}
	UIView *beltWatch = [self beltWatchRow];
	if (beltWatch) [inside addArrangedSubview:beltWatch];
	if (o.why.length) {
		UILabel *why = OBTextLabel([NSString stringWithFormat:@"“%@”", o.why], 17, OBInkColor());
		why.font = OBSerifItalicFont(17);
		[inside addArrangedSubview:why];
	}
	NSString *weather = o.weatherLine;
	if (weather) {
		UILabel *w = [UILabel new];
		w.attributedText = OBCaption(weather, OBMutedColor());
		w.numberOfLines = 0;
		[inside addArrangedSubview:w];
	}
	// The collage card hangs in the theme's wood frame (pixel art), outside its edge so it covers none of the
	// photos; in the mannequin look the mannequin wears the frame instead (OBMannequinView).
	if (collage) OBArtFrameAround(card, 12);
	[self.stack addArrangedSubview:card];
}

- (void)setOnPiece:(void (^)(OBItem *))onPiece {
	_onPiece = [onPiece copy];
	self.mannequin.onPiece = _onPiece;
}

// The small switches over the figure: Collage (or Mannequin) on the left; Hide jacket, when there is one, and
// Save picture on the right.
- (UIView *)switchesRow:(BOOL)collage {
	UIButton *look = OBSmallPillButton(collage ? @"Mannequin" : @"Collage");
	[look addTarget:self action:@selector(lookTapped) forControlEvents:UIControlEventTouchUpInside];
	NSMutableArray *views = [NSMutableArray arrayWithObjects:look, [UIView new], nil];
	self.jacketButton = nil;
	if (!collage) {
		if (self.outfit.hasJacket) {
			self.jacketButton = OBSmallPillButton(self.showJacket ? @"Hide jacket" : @"Show jacket");
			[self.jacketButton addTarget:self action:@selector(jacketTapped) forControlEvents:UIControlEventTouchUpInside];
			[views addObject:self.jacketButton];
		}
		UIButton *save = OBSmallPillButton(@"Save picture");
		[save addTarget:self action:@selector(saveTapped:) forControlEvents:UIControlEventTouchUpInside];
		[views addObject:save];
	}
	UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:views];
	row.axis = UILayoutConstraintAxisHorizontal;
	row.alignment = UIStackViewAlignmentCenter;
	row.spacing = 6;
	for (UIView *v in views)
		if ([v isKindOfClass:UIButton.class]) [v setContentHuggingPriority:UILayoutPriorityRequired
				forAxis:UILayoutConstraintAxisHorizontal];
	return row;
}

// The pieces' names under the figure, top to bottom ("Navy jacket · White tee · ..."); a missing piece in rust.
- (UILabel *)namesLine {
	NSMutableAttributedString *line = [NSMutableAttributedString new];
	int order[4];
	size_t n = ob_stack_order(self.outfit.hasJacket, YES, order);
	for (size_t i = 0; i < n; i++) {
		OBItem *item = [self.outfit pieceOfKind:order[i]];
		if (line.length) [line appendAttributedString:OBCaption(@"  ·  ", OBLineColor())];
		[line appendAttributedString:OBCaption(item ? OBPieceNameInSlot(item, order[i]) :
				[NSString stringWithFormat:@"%s missing", ob_kind_title(order[i])], item ? OBMutedColor() : OBRustColor())];
	}
	UILabel *l = [UILabel new];
	l.attributedText = line;
	l.numberOfLines = 0;
	l.textAlignment = NSTextAlignmentCenter;
	return l;
}

// The belt and watch, when the outfit has them, as small square photos in a row under the clothes (in both
// looks: the mannequin does not draw them), each a third of the card wide with its name under it. nil when the
// outfit has neither, so the card lays out as before.
- (UIView *)beltWatchRow {
	int order[2];
	size_t n = [self.outfit beltWatchOrder:order];
	if (!n) return nil;
	NSMutableArray *tiles = [NSMutableArray array];
	for (size_t i = 0; i < n; i++) [tiles addObject:[self photoFor:order[i] wide:NO]];
	while (tiles.count < 3) [tiles addObject:[UIView new]]; // empty thirds keep the tiles small
	UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:tiles];
	row.axis = UILayoutConstraintAxisHorizontal;
	row.distribution = UIStackViewDistributionFillEqually;
	row.alignment = UIStackViewAlignmentTop;
	row.spacing = 8;
	return row;
}

// One photo of the collage: a square crop (a 2:1 strip when wide), its name under it.
- (UIView *)photoFor:(int)kind wide:(BOOL)wide {
	OBItem *item = [self.outfit pieceOfKind:kind];
	UIImageView *photo = [UIImageView new];
	photo.contentMode = UIViewContentModeScaleAspectFill;
	photo.clipsToBounds = YES;
	photo.layer.cornerRadius = 2;
	photo.backgroundColor = OBLineColor();
	[photo.heightAnchor constraintEqualToAnchor:photo.widthAnchor multiplier:wide ? 0.5 : 1].active = YES;
	UILabel *name = [UILabel new];
	name.attributedText = OBCaption(item ? OBPieceNameInSlot(item, kind) : [NSString stringWithFormat:@"%s missing", ob_kind_title(kind)],
			item ? OBMutedColor() : OBRustColor());
	name.lineBreakMode = NSLineBreakByTruncatingTail;
	name.numberOfLines = 2; // room for "(as the layer)" after a name in a half-width tile
	UIStackView *tile = [[UIStackView alloc] initWithArrangedSubviews:@[photo, name]];
	tile.axis = UILayoutConstraintAxisVertical;
	tile.spacing = 4;
	if (!item) return tile;
	photo.userInteractionEnabled = YES;
	photo.tag = item.itemID;
	[photo addGestureRecognizer:[[UITapGestureRecognizer alloc] initWithTarget:self action:@selector(tapped:)]];
	__weak UIImageView *weak = photo;
	[[OBClient shared] photoForItem:item thumbnail:NO done:^(UIImage *image) { weak.image = image; }];
	return tile;
}

- (void)tapped:(UITapGestureRecognizer *)tap {
	for (OBItem *it in self.outfit.pieces.allValues)
		if (it.itemID == tap.view.tag && self.onPiece) self.onPiece(it);
}

@end

UIButton *OBWideButton(NSString *title, UIColor *color) {
	UIButton *b = OBPillButton(title, color ? OBPillFilled : OBPillOutline);
	if (color) {
		b.backgroundColor = color;
		b.layer.borderColor = color.CGColor;
	}
	return b;
}

void OBWearToday(OBScreen *screen, OBOutfit *outfit, BOOL withJacket, UIButton *button, void (^done)(BOOL ok)) {
	button.enabled = NO;
	[button setTitle:@"Saving..." forState:UIControlStateNormal];
	[[OBClient shared] addWear:[outfit wearBodyWithJacket:withJacket] done:^(NSDictionary *wear, NSError *error) {
		if (error) {
			button.enabled = YES;
			[button setTitle:@"Wearing this today" forState:UIControlStateNormal];
			[screen showError:error];
		} else {
			[button setTitle:@"Wearing it today ✓" forState:UIControlStateNormal];
		}
		if (done) done(error == nil);
	}];
}

UIImage *OBOutfitTabIcon(NSString *name) {
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(26, 26)];
	UIImage *image = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[UIColor.blackColor set];
		UIBezierPath *p = [UIBezierPath bezierPath];
		if ([name isEqualToString:@"favorites"]) {
			// a heart
			[p moveToPoint:CGPointMake(13, 22)];
			[p addCurveToPoint:CGPointMake(13, 8) controlPoint1:CGPointMake(-2, 12) controlPoint2:CGPointMake(8, 1)];
			[p addCurveToPoint:CGPointMake(13, 22) controlPoint1:CGPointMake(18, 1) controlPoint2:CGPointMake(28, 12)];
		} else {
			// a t-shirt
			[p moveToPoint:CGPointMake(9, 3)];
			[p addLineToPoint:CGPointMake(2, 7)];
			[p addLineToPoint:CGPointMake(5, 12)];
			[p addLineToPoint:CGPointMake(7, 11)];
			[p addLineToPoint:CGPointMake(7, 23)];
			[p addLineToPoint:CGPointMake(19, 23)];
			[p addLineToPoint:CGPointMake(19, 11)];
			[p addLineToPoint:CGPointMake(21, 12)];
			[p addLineToPoint:CGPointMake(24, 7)];
			[p addLineToPoint:CGPointMake(17, 3)];
			[p addQuadCurveToPoint:CGPointMake(9, 3) controlPoint:CGPointMake(13, 7)];
			[p closePath];
		}
		p.lineWidth = 2;
		p.lineJoinStyle = kCGLineJoinRound;
		[p stroke];
	}];
	return [image imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
}
