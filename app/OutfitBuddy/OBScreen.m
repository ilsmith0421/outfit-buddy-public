// OBScreen (the problem cover), OBGuideView and the tab bar pictures (see OBScreens.h).
#import "OBScreens.h"

UIColor *OBAccentColor(void) { return OBRustColor(); }

@interface OBScreen ()
@property (nonatomic, strong) UIView *problemView;
@property (nonatomic, strong) UILabel *problemTitle;
@property (nonatomic, strong) UILabel *problemText;
@property (nonatomic) int coverTries;      // automatic tries since the cover showed
@property (nonatomic) NSUInteger coverRun; // bumped to cancel a waiting automatic try
@end

@implementation OBScreen

- (void)viewDidLoad {
	[super viewDidLoad];
	self.view.backgroundColor = OBPaperColor();
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(cameBack)
			name:UIApplicationWillEnterForegroundNotification object:nil];
}

- (void)dealloc { [NSNotificationCenter.defaultCenter removeObserver:self]; }

- (BOOL)onScreen { return self.viewIfLoaded.window != nil; }

// Back from the background: the screen the user sees loads again (the app delegate has reset the session).
- (void)cameBack {
	if (!self.onScreen) return;
	self.coverTries = 0;
	[self reload];
}

- (void)viewWillAppear:(BOOL)animated {
	[super viewWillAppear:animated];
	self.coverTries = 0;
	[self reload];
}

- (void)reload {}

- (void)buildProblemView {
	UIView *cover = [UIView new];
	cover.backgroundColor = OBPaperColor();
	cover.translatesAutoresizingMaskIntoConstraints = NO;
	self.problemTitle = OBHeading(@"", 26);
	self.problemTitle.textAlignment = NSTextAlignmentCenter;
	self.problemText = OBEmptyLabel(@"");
	UIButton *again = OBPillButton(@"Try again", OBPillFilled);
	[again addTarget:self action:@selector(tryAgain) forControlEvents:UIControlEventTouchUpInside];
	UIButton *address = OBPillButton(@"Server address", OBPillOutline);
	[address addTarget:self action:@selector(askAddress) forControlEvents:UIControlEventTouchUpInside];
	UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:@[self.problemTitle, self.problemText, again, address]];
	stack.axis = UILayoutConstraintAxisVertical;
	stack.spacing = 16;
	stack.translatesAutoresizingMaskIntoConstraints = NO;
	[cover addSubview:stack];
	[self.view addSubview:cover];
	UILayoutGuide *g = self.view.safeAreaLayoutGuide;
	[NSLayoutConstraint activateConstraints:@[
		[cover.topAnchor constraintEqualToAnchor:g.topAnchor],
		[cover.bottomAnchor constraintEqualToAnchor:g.bottomAnchor],
		[cover.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
		[cover.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
		[stack.leadingAnchor constraintEqualToAnchor:cover.leadingAnchor constant:32],
		[stack.trailingAnchor constraintEqualToAnchor:cover.trailingAnchor constant:-32],
		[stack.centerYAnchor constraintEqualToAnchor:cover.centerYAnchor],
	]];
	self.problemView = cover;
}

- (void)askAddress {
	__weak typeof(self) me = self;
	OBAskServerAddress(self, ^{ [me tryAgain]; });
}

- (void)showProblem:(NSError *)error {
	if (!self.problemView) [self buildProblemView];
	self.problemTitle.text = [OBClient titleFor:error];
	self.problemText.text = [OBClient messageFor:error];
	self.problemView.hidden = NO;
	[self.view bringSubviewToFront:self.problemView];
	self.coverRun++; // a waiting try belongs to the last error
	if (ob_cover_retries([error.domain isEqualToString:NSURLErrorDomain], (long)error.code)) [self scheduleCoverTry];
}

// While the cover shows on screen, try again by itself (ob_cover_retry_delay), so the screen loads once the
// Wi-Fi is back without a tap.
- (void)scheduleCoverTry {
	if (self.problemView.hidden) return;
	NSUInteger run = ++self.coverRun;
	double wait = ob_cover_retry_delay(self.coverTries + 1);
	__weak OBScreen *weak = self;
	dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(wait * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
		OBScreen *me = weak;
		if (!me || me.coverRun != run || me.problemView.hidden) return;
		// Off screen or in the background: stop; viewWillAppear or coming back to the foreground reloads.
		if (!me.onScreen || UIApplication.sharedApplication.applicationState != UIApplicationStateActive) return;
		me.coverTries++;
		[me reload];
	});
}

- (void)hideProblem {
	self.problemView.hidden = YES;
	self.coverTries = 0;
	self.coverRun++;
}

- (void)tryAgain {
	self.problemTitle.text = @"Trying again...";
	self.coverTries = 0;
	self.coverRun++;
	[[OBClient shared] resetSession]; // a fresh session, not one that may be stuck
	[self reload];
}

- (void)showError:(NSError *)error {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:[OBClient titleFor:error]
			message:[OBClient messageFor:error] preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

@end

@implementation OBGuideView

- (instancetype)initWithFrame:(CGRect)frame {
	if ((self = [super initWithFrame:frame])) {
		self.backgroundColor = UIColor.clearColor;
		self.userInteractionEnabled = NO;
		self.contentMode = UIViewContentModeRedraw;
	}
	return self;
}

- (void)setKind:(int)kind {
	_kind = kind;
	[self setNeedsDisplay];
}

// The guide is drawn in the largest 3:4 frame that fits, centred: the same box the camera preview shows the
// photo in (the preview fits the whole 4:3 photo).
- (void)drawRect:(CGRect)rect {
	CGSize b = self.bounds.size;
	CGFloat w = MIN(b.width, b.height / OB_GUIDE_HEIGHT);
	CGFloat x0 = (b.width - w) / 2, y0 = (b.height - w * OB_GUIDE_HEIGHT) / 2;
	OBGuideShape shapes[OB_GUIDE_MAX];
	size_t n = ob_guide(self.kind, shapes);
	if (!n) return;

	// The middle square the app crops the photo to, shown faintly: the rest of the frame a little darker,
	// and a thin edge round the square.
	CGRect square = CGRectMake(x0, y0 + OB_GUIDE_CROP_TOP * w, w, w);
	UIBezierPath *outside = [UIBezierPath bezierPathWithRect:CGRectMake(x0, y0, w, w * OB_GUIDE_HEIGHT)];
	[outside appendPath:[UIBezierPath bezierPathWithRect:square]];
	outside.usesEvenOddFillRule = YES;
	[[UIColor colorWithWhite:0 alpha:0.25] setFill];
	[outside fill];
	UIBezierPath *edge = [UIBezierPath bezierPathWithRect:CGRectInset(square, 0.5, 0.5)];
	edge.lineWidth = 1;
	[[UIColor colorWithWhite:1 alpha:0.35] setStroke];
	[edge stroke];

	UIBezierPath *path = [UIBezierPath bezierPath];
	double c1[2], c2[2], end[2];
	for (size_t i = 0; i < n; i++) {
		OBGuideShape *s = &shapes[i];
		if (s->type == OB_SHAPE_ELLIPSE) {
			CGFloat cx = x0 + s->pts[0][0] * w, cy = y0 + s->pts[0][1] * w;
			CGFloat rx = s->pts[1][0] * w, ry = s->pts[1][1] * w;
			[path appendPath:[UIBezierPath bezierPathWithOvalInRect:CGRectMake(cx - rx, cy - ry, rx * 2, ry * 2)]];
			continue;
		}
		[path moveToPoint:CGPointMake(x0 + s->pts[0][0] * w, y0 + s->pts[0][1] * w)];
		for (int g = 0; g < ob_guide_segments(s); g++) {
			ob_guide_segment(s, g, c1, c2, end);
			[path addCurveToPoint:CGPointMake(x0 + end[0] * w, y0 + end[1] * w)
					controlPoint1:CGPointMake(x0 + c1[0] * w, y0 + c1[1] * w)
					controlPoint2:CGPointMake(x0 + c2[0] * w, y0 + c2[1] * w)];
		}
		if (s->closed) [path closePath];
	}
	path.lineJoinStyle = kCGLineJoinRound;
	path.lineCapStyle = kCGLineCapRound;
	[[UIColor colorWithWhite:0 alpha:0.3] setStroke];
	path.lineWidth = 4;
	[path stroke];
	CGFloat dash[] = {9, 6};
	[path setLineDash:dash count:2 phase:0];
	[[UIColor colorWithWhite:1 alpha:0.85] setStroke];
	path.lineWidth = 2.5;
	[path stroke];

	// The short hint, on a dark pill in the strip under the square.
	NSString *hint = @(ob_guide_hint(self.kind));
	NSDictionary *attrs = @{
		NSFontAttributeName: [UIFont systemFontOfSize:15 weight:UIFontWeightMedium],
		NSForegroundColorAttributeName: UIColor.whiteColor,
	};
	CGSize size = [hint sizeWithAttributes:attrs];
	CGFloat cy = y0 + (OB_GUIDE_CROP_TOP + 1 + OB_GUIDE_HEIGHT) / 2 * w;
	CGRect pill = CGRectMake(x0 + (w - size.width) / 2 - 12, cy - size.height / 2 - 4, size.width + 24,
			size.height + 8);
	[[UIColor colorWithWhite:0 alpha:0.45] setFill];
	[[UIBezierPath bezierPathWithRoundedRect:pill cornerRadius:pill.size.height / 2] fill];
	[hint drawAtPoint:CGPointMake(pill.origin.x + 12, pill.origin.y + 4) withAttributes:attrs];
}

@end

UIImage *OBTabIcon(NSString *name) {
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(26, 26)];
	UIImage *image = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[UIColor.blackColor set];
		if ([name isEqualToString:@"closet"]) {
			// a hanger
			UIBezierPath *p = [UIBezierPath bezierPath];
			[p moveToPoint:CGPointMake(10, 7)];
			[p addArcWithCenter:CGPointMake(13, 7) radius:3 startAngle:M_PI endAngle:M_PI * 2.5 clockwise:YES];
			[p addLineToPoint:CGPointMake(13, 12)];
			[p addLineToPoint:CGPointMake(2, 20)];
			[p addLineToPoint:CGPointMake(24, 20)];
			[p addLineToPoint:CGPointMake(13, 12)];
			p.lineWidth = 2;
			p.lineJoinStyle = kCGLineJoinRound;
			[p stroke];
		} else if ([name isEqualToString:@"forgotten"]) {
			// a clock
			UIBezierPath *p = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(3, 3, 20, 20)];
			[p moveToPoint:CGPointMake(13, 7)];
			[p addLineToPoint:CGPointMake(13, 13)];
			[p addLineToPoint:CGPointMake(17, 16)];
			p.lineWidth = 2;
			[p stroke];
		} else {
			// sliders
			for (int i = 0; i < 3; i++) {
				CGFloat y = 6 + i * 7, knob = (CGFloat[]){8, 17, 11}[i];
				UIBezierPath *p = [UIBezierPath bezierPath];
				[p moveToPoint:CGPointMake(3, y)];
				[p addLineToPoint:CGPointMake(23, y)];
				p.lineWidth = 2;
				[p stroke];
				[[UIBezierPath bezierPathWithOvalInRect:CGRectMake(knob - 3, y - 3, 6, 6)] fill];
			}
		}
	}];
	return [image imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
}

void OBAskServerAddress(UIViewController *vc, void (^done)(void)) {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Closet server"
			message:@"The address setup.sh printed on your computer, like my-pc.local:8446" preferredStyle:UIAlertControllerStyleAlert];
	[a addTextFieldWithConfigurationHandler:^(UITextField *f) {
		OBClient *c = [OBClient shared];
		f.text = c.hasServer ? c.baseURL.absoluteString : @"";
		f.placeholder = @"my-pc.local:8446";
		f.keyboardType = UIKeyboardTypeURL;
		f.autocapitalizationType = UITextAutocapitalizationTypeNone;
		f.autocorrectionType = UITextAutocorrectionTypeNo;
		f.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	}];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	__weak UIAlertController *weak = a;
	[a addAction:[UIAlertAction actionWithTitle:@"Save" style:UIAlertActionStyleDefault handler:^(UIAlertAction *act) {
		if ([[OBClient shared] setServerAddress:weak.textFields.firstObject.text]) {
			if (done) done();
		} else {
			UIAlertController *bad = [UIAlertController alertControllerWithTitle:@"That isn't an address"
					message:@"Type it like my-pc.local:8446 or https://10.0.0.20:8446." preferredStyle:UIAlertControllerStyleAlert];
			[bad addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleDefault handler:nil]];
			[vc presentViewController:bad animated:YES completion:nil];
		}
	}]];
	[vc presentViewController:a animated:YES completion:nil];
}
