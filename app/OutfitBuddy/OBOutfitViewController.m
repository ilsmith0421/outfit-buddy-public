// The Outfit tab. Three states:
//   picking a vibe: the five presets and a box for the user's own words;
//   thinking: a spinner and the seconds so far (a pick takes 5-15 s, longer when Claude has to try again);
//   the outfit: pages to swipe (the main pick, then its alternates), each the stacked photos with the weather
//   and why lines; a jacket toggle, Wearing this today, and Like, Dislike and Doesn't work.
// Reroll asks for a new pick for the same vibe. Dislike and Doesn't work show the fresh outfit the server
// answers with. Like saves the outfit to Favorites and keeps it on screen; the fresh outfit that comes back is
// added after the pages already shown.
#import "OBOutfitScreens.h"
#import "OBPixelArt.h"

// See it worn: the sheet with the image model's picture of a mannequin wearing the outfit (POST /worn-pictures),
// a spinner while it is made (up to about a minute), and a note that it is an AI picture and the mannequin
// view with the cut-outs is the true one. Opened only by the See it worn button.
@interface OBWornPictureViewController : UIViewController
@property (nonatomic, copy) NSDictionary *ids; // the POST body: shirt, pants, shoes, jacket when shown
@property (nonatomic, strong) UIImageView *picture;
@property (nonatomic, strong) UIActivityIndicatorView *spinner;
@property (nonatomic, strong) UILabel *status;
@property (nonatomic, strong) UIButton *again;
@end

@implementation OBWornPictureViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"See it worn";
	self.view.backgroundColor = OBPaperColor();
	self.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc] initWithTitle:@"Close"
			style:UIBarButtonItemStyleDone target:self action:@selector(close)];

	self.picture = [UIImageView new];
	self.picture.contentMode = UIViewContentModeScaleAspectFit;
	self.picture.clipsToBounds = YES;
	self.spinner = [[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleGray];
	self.spinner.hidesWhenStopped = YES;
	self.status = [UILabel new];
	self.status.font = OBSerifItalicFont(15);
	self.status.textColor = OBMutedColor();
	self.status.textAlignment = NSTextAlignmentCenter;
	self.status.numberOfLines = 0;
	self.again = OBPillButton(@"Try again", OBPillOutline);
	[self.again addTarget:self action:@selector(load) forControlEvents:UIControlEventTouchUpInside];
	UILabel *note = [UILabel new];
	note.text = @"An AI picture: the model can get colours, patterns and fit wrong. "
			"The mannequin with your cut-outs is the true view.";
	note.font = OBSerifItalicFont(13);
	note.textColor = OBMutedColor();
	note.textAlignment = NSTextAlignmentCenter;
	note.numberOfLines = 0;

	UIStackView *waiting = [[UIStackView alloc] initWithArrangedSubviews:@[self.spinner, self.status, self.again]];
	waiting.axis = UILayoutConstraintAxisVertical;
	waiting.alignment = UIStackViewAlignmentCenter;
	waiting.spacing = 12;
	for (UIView *v in @[self.picture, waiting, note]) {
		v.translatesAutoresizingMaskIntoConstraints = NO;
		[self.view addSubview:v];
	}
	UILayoutGuide *g = self.view.safeAreaLayoutGuide;
	[NSLayoutConstraint activateConstraints:@[
		[self.picture.topAnchor constraintEqualToAnchor:g.topAnchor constant:8],
		[self.picture.leadingAnchor constraintEqualToAnchor:g.leadingAnchor constant:16],
		[self.picture.trailingAnchor constraintEqualToAnchor:g.trailingAnchor constant:-16],
		[self.picture.bottomAnchor constraintEqualToAnchor:note.topAnchor constant:-10],
		[note.leadingAnchor constraintEqualToAnchor:g.leadingAnchor constant:24],
		[note.trailingAnchor constraintEqualToAnchor:g.trailingAnchor constant:-24],
		[note.bottomAnchor constraintEqualToAnchor:g.bottomAnchor constant:-12],
		[waiting.centerYAnchor constraintEqualToAnchor:self.picture.centerYAnchor],
		[waiting.leadingAnchor constraintEqualToAnchor:g.leadingAnchor constant:32],
		[waiting.trailingAnchor constraintEqualToAnchor:g.trailingAnchor constant:-32],
	]];
	[self load];
}

- (void)load {
	self.again.hidden = YES;
	self.picture.image = nil;
	[self.spinner startAnimating];
	self.status.text = @"Making the picture... this can take up to a minute.";
	__weak OBWornPictureViewController *weak = self;
	[[OBClient shared] wornPictureFor:self.ids done:^(UIImage *image, NSError *error) {
		[weak.spinner stopAnimating];
		if (image) {
			weak.status.text = nil;
			weak.picture.image = image;
			return;
		}
		weak.status.text = [NSString stringWithFormat:@"%@\n%@", [OBClient titleFor:error], [OBClient messageFor:error]];
		weak.again.hidden = NO;
	}];
}

- (void)close {
	[self dismissViewControllerAnimated:YES completion:nil];
}

@end

@interface OBOutfitViewController () <UIScrollViewDelegate, UITextFieldDelegate>
@property (nonatomic, strong) UIScrollView *pickerView;
@property (nonatomic, strong) UITextField *ownVibe;
@property (nonatomic, strong) UIView *thinkingView;
@property (nonatomic, strong) UILabel *thinkingTitle, *thinkingTime;
@property (nonatomic, strong) NSTimer *clock;
@property (nonatomic, strong) NSDate *started;
@property (nonatomic, strong) UIView *outfitView;
@property (nonatomic, strong) UILabel *pageLabel;
@property (nonatomic, strong) UIScrollView *pages;
@property (nonatomic, strong) UIStackView *pageStack;
@property (nonatomic, strong) UISegmentedControl *jacketToggle;
@property (nonatomic, strong) UIButton *wear, *like, *dislike, *doesntWork;
@property (nonatomic, strong) UIButton *seeWorn; // See it worn: the AI picture, only on tap

@property (nonatomic, strong) UIView *chosenChip;        // "With: Navy shirt" and x, above the presets
@property (nonatomic, strong) UILabel *chosenLabel;
@property (nonatomic, strong) OBItem *chosen;             // the chosen piece, sent as "with" until cleared

@property (nonatomic, copy) NSString *vibe;               // the vibe shown or being picked
@property (nonatomic, strong) NSMutableArray<OBOutfit *> *outfits; // the pages
@property (nonatomic) NSInteger page;
@property (nonatomic) BOOL showJacket;
@property (nonatomic, strong) NSMutableSet<NSNumber *> *worn; // outfit ids sent as worn today
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, NSNumber *> *wearIDs; // outfit id -> its wear's id
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, NSString *> *wearBusy; // outfit id -> "Saving..."
@property (nonatomic) NSUInteger request;                 // bumps on each pick, so a stale answer is dropped
@property (nonatomic, copy) void (^retry)(void);          // what Try again on the can't-reach cover redoes
@property (nonatomic, readonly) UIBarButtonItem *rulesButton; // a new Rules bar button each time
@end

@implementation OBOutfitViewController

// Listens from the start, so "Make an outfit with this" reaches the tab even before its view loads.
- (instancetype)initWithNibName:(NSString *)nib bundle:(NSBundle *)bundle {
	if ((self = [super initWithNibName:nib bundle:bundle])) {
		[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(outfitWithPiece:)
				name:OBOutfitWithPieceNotification object:nil];
		[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(itemDeleted:)
				name:OBItemDeletedNotification object:nil];
	}
	return self;
}

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Outfit";
	self.outfits = [NSMutableArray array];
	self.worn = [NSMutableSet set];
	self.wearIDs = [NSMutableDictionary dictionary];
	self.wearBusy = [NSMutableDictionary dictionary];
	self.showJacket = YES;
	[self buildPicker];
	[self buildThinking];
	[self buildOutfit];
	[self showPicker];
}

// Called on viewWillAppear and by Try again: redoes a pick that could not reach the server.
- (void)reload {
	void (^retry)(void) = self.retry;
	self.retry = nil;
	if (retry) retry();
}

#pragma mark Picking a vibe

static UILabel *OBOutfitLabel(NSString *text, CGFloat size, BOOL bold) {
	UILabel *l = [UILabel new];
	l.text = text;
	l.font = bold ? OBSerifFont(size) : OBSerifItalicFont(size); // headings in Georgia, notes in its italic
	l.textColor = bold ? OBInkColor() : OBMutedColor();
	l.numberOfLines = 0;
	return l;
}

static UIStackView *OBStack(NSArray *views, BOOL vertical, CGFloat spacing) {
	UIStackView *s = [[UIStackView alloc] initWithArrangedSubviews:views];
	s.axis = vertical ? UILayoutConstraintAxisVertical : UILayoutConstraintAxisHorizontal;
	s.spacing = spacing;
	if (!vertical) s.distribution = UIStackViewDistributionFillEqually;
	return s;
}

- (void)fill:(UIView *)v {
	v.translatesAutoresizingMaskIntoConstraints = NO;
	[self.view addSubview:v];
	UILayoutGuide *g = self.view.safeAreaLayoutGuide;
	[NSLayoutConstraint activateConstraints:@[
		[v.topAnchor constraintEqualToAnchor:g.topAnchor],
		[v.bottomAnchor constraintEqualToAnchor:g.bottomAnchor],
		[v.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
		[v.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
	]];
}

- (void)buildPicker {
	self.pickerView = [UIScrollView new];
	self.pickerView.alwaysBounceVertical = YES;
	self.pickerView.keyboardDismissMode = UIScrollViewKeyboardDismissModeOnDrag;
	[self fill:self.pickerView];
	NSMutableArray *rows = [NSMutableArray array];
	NSMutableArray *row = nil;
	for (int v = 0; v < OB_VIBE_COUNT; v++) {
		if (v % 2 == 0) {
			row = [NSMutableArray array];
			[rows addObject:row];
		}
		UIButton *b = OBPillButton(@(ob_vibe_title(v)), OBPillPlain);
		[b addTarget:self action:@selector(presetDown:)
				forControlEvents:UIControlEventTouchDown | UIControlEventTouchDragEnter];
		[b addTarget:self action:@selector(presetUp:) forControlEvents:UIControlEventTouchUpOutside |
				UIControlEventTouchCancel | UIControlEventTouchDragExit];
		b.tag = v;
		[b addTarget:self action:@selector(presetTapped:) forControlEvents:UIControlEventTouchUpInside];
		[row addObject:b];
	}
	if (row.count == 1) [row addObject:[UIView new]];
	// The theme's shop banner (pixel art) above the question, at its own size (it may overflow the margins).
	UIImageView *banner = OBArtBanner();
	[banner.heightAnchor constraintEqualToConstant:OBArtBannerHeight].active = YES;
	NSMutableArray *views = [NSMutableArray arrayWithObjects:banner,
			OBOutfitLabel(@"What's the vibe today?", 30, YES), nil];
	[views addObject:[self buildChosenChip]];
	for (NSArray *r in rows) [views addObject:OBStack(r, NO, 12)];
	self.ownVibe = [UITextField new];
	self.ownVibe.placeholder = @"or your own words: picnic, interview...";
	self.ownVibe.borderStyle = UITextBorderStyleNone; // a cream pill like the buttons
	self.ownVibe.backgroundColor = OBCardColor();
	self.ownVibe.textColor = OBInkColor();
	self.ownVibe.layer.cornerRadius = 22;
	self.ownVibe.layer.borderWidth = 1;
	self.ownVibe.layer.borderColor = OBLineColor().CGColor;
	self.ownVibe.leftView = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 16, 1)];
	self.ownVibe.leftViewMode = UITextFieldViewModeAlways;
	self.ownVibe.clearButtonMode = UITextFieldViewModeWhileEditing;
	[self.ownVibe.heightAnchor constraintEqualToConstant:44].active = YES;
	self.ownVibe.returnKeyType = UIReturnKeyGo;
	self.ownVibe.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	self.ownVibe.font = OBSansFont(16, UIFontWeightRegular);
	self.ownVibe.delegate = self;
	UIButton *go = OBWideButton(@"Pick", nil);
	[go addTarget:self action:@selector(ownVibeTapped) forControlEvents:UIControlEventTouchUpInside];
	[go setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
	UIStackView *own = OBStack(@[self.ownVibe, go], NO, 8);
	own.distribution = UIStackViewDistributionFill;
	[views addObject:own];
	[views addObject:OBOutfitLabel(@"Picked from your closet, the weather and your rules. It takes 5-15 seconds.",
			15, NO)];
	UIStackView *stack = OBStack(views, YES, 16);
	stack.translatesAutoresizingMaskIntoConstraints = NO;
	[self.pickerView addSubview:stack];
	[NSLayoutConstraint activateConstraints:@[
		[stack.topAnchor constraintEqualToAnchor:self.pickerView.contentLayoutGuide.topAnchor constant:24],
		[stack.bottomAnchor constraintEqualToAnchor:self.pickerView.contentLayoutGuide.bottomAnchor constant:-24],
		[stack.leadingAnchor constraintEqualToAnchor:self.pickerView.contentLayoutGuide.leadingAnchor constant:20],
		[stack.trailingAnchor constraintEqualToAnchor:self.pickerView.contentLayoutGuide.trailingAnchor constant:-20],
		[stack.widthAnchor constraintEqualToAnchor:self.pickerView.frameLayoutGuide.widthAnchor constant:-40],
	]];
}

#pragma mark The chosen piece

// The chip's name for the piece: its color and subkind ("Navy oxford") when it has a subkind, else its name
// ("Navy shirt").
static NSString *OBChosenName(OBItem *item) {
	NSString *color = [item.tags[@"main_color"] isKindOfClass:NSString.class] ? item.tags[@"main_color"] : @"";
	NSString *sub = item.subkindTitle;
	if (!color.length || !sub.length) return item.name;
	return [NSString stringWithFormat:@"%@%@ %@", [color substringToIndex:1].uppercaseString,
			[color substringFromIndex:1], sub.lowercaseString];
}

// A small cream chip, "With: Navy oxford" and an x that clears it, left-aligned; hidden with no chosen piece.
- (UIView *)buildChosenChip {
	self.chosenLabel = [UILabel new];
	self.chosenLabel.font = OBSansFont(15, UIFontWeightMedium);
	self.chosenLabel.textColor = OBInkColor();
	self.chosenLabel.lineBreakMode = NSLineBreakByTruncatingTail;
	UIButton *clear = [UIButton buttonWithType:UIButtonTypeSystem];
	[clear setTitle:@"✕" forState:UIControlStateNormal]; // x
	clear.titleLabel.font = OBSansFont(15, UIFontWeightSemibold);
	clear.accessibilityLabel = @"Clear the chosen piece";
	clear.accessibilityIdentifier = @"clear_chosen";
	[clear addTarget:self action:@selector(clearChosen) forControlEvents:UIControlEventTouchUpInside];
	[clear setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
	[clear.widthAnchor constraintEqualToConstant:28].active = YES;
	UIStackView *inside = OBStack(@[self.chosenLabel, clear], NO, 4);
	inside.distribution = UIStackViewDistributionFill;
	inside.alignment = UIStackViewAlignmentCenter;
	inside.translatesAutoresizingMaskIntoConstraints = NO;
	UIView *chip = [UIView new];
	chip.backgroundColor = OBCardColor();
	chip.layer.cornerRadius = 16;
	chip.layer.borderWidth = 1;
	chip.layer.borderColor = OBLineColor().CGColor;
	[chip addSubview:inside];
	[NSLayoutConstraint activateConstraints:@[
		[chip.heightAnchor constraintEqualToConstant:32],
		[inside.topAnchor constraintEqualToAnchor:chip.topAnchor],
		[inside.bottomAnchor constraintEqualToAnchor:chip.bottomAnchor],
		[inside.leadingAnchor constraintEqualToAnchor:chip.leadingAnchor constant:14],
		[inside.trailingAnchor constraintEqualToAnchor:chip.trailingAnchor constant:-4],
	]];
	UIView *rest = [UIView new];
	[rest setContentHuggingPriority:UILayoutPriorityDefaultLow - 1 forAxis:UILayoutConstraintAxisHorizontal];
	UIStackView *row = OBStack(@[chip, rest], NO, 0);
	row.distribution = UIStackViewDistributionFill;
	self.chosenChip = row;
	[self showChosen];
	return row;
}

- (void)showChosen {
	self.chosenLabel.text = self.chosen ? [@"With: " stringByAppendingString:OBChosenName(self.chosen)] : @"";
	self.chosenChip.hidden = self.chosen == nil;
}

- (void)clearChosen {
	self.chosen = nil;
	[self showChosen];
}

// "Make an outfit with this" on an item screen: keep the piece, and open this tab at What's the vibe?.
- (void)outfitWithPiece:(NSNotification *)note {
	if (![note.object isKindOfClass:OBItem.class]) return;
	self.chosen = note.object;
	if (self.isViewLoaded) { // else viewDidLoad shows the picker with the chip
		[self showChosen];
		[self.outfits removeAllObjects];
		[self showPicker];
	}
	[self.navigationController popToRootViewControllerAnimated:NO];
	self.tabBarController.selectedViewController = self.navigationController;
}

// A deleted piece can no longer be chosen.
- (void)itemDeleted:(NSNotification *)note {
	if (self.chosen && [note.userInfo[@"id"] longValue] == self.chosen.itemID) [self clearChosen];
}

- (void)presetTapped:(UIButton *)b {
	[self presetUp:b];
	[self pickFor:@(ob_vibe_name((int)b.tag))];
}

// A vibe pill fills with rust while held down, then goes back to cream.
- (void)presetDown:(UIButton *)b { OBStylePill(b, OBPillFilled); }
- (void)presetUp:(UIButton *)b { OBStylePill(b, OBPillPlain); }

- (void)ownVibeTapped {
	char buf[OB_VIBE_MAX * 4 + 1];
	int n = ob_vibe_tidy(buf, sizeof buf, self.ownVibe.text.UTF8String ?: "");
	if (n <= 0) {
		[self alert:n == 0 ? @"Say the vibe in a few words" : @"That's too long"
				message:n == 0 ? @"Or tap one of the vibes above." : @"Keep the vibe under 200 characters."];
		return;
	}
	[self.ownVibe resignFirstResponder];
	[self pickFor:@(buf)];
}

- (BOOL)textFieldShouldReturn:(UITextField *)field {
	[self ownVibeTapped];
	return NO;
}

- (void)showPicker {
	[self stopClock];
	self.request++;
	self.pickerView.hidden = NO;
	self.thinkingView.hidden = self.outfitView.hidden = YES;
	self.navigationItem.title = @"Outfit Buddy";
	[self setBarLeft:nil right:@[self.rulesButton]];
}

// The one place this screen sets its bar buttons, as whole lists: setting a single bar button item only
// replaces the first of a list set before, so the outfit's [Reroll, Rules] became two Rules buttons (B8).
- (void)setBarLeft:(NSArray *)left right:(NSArray *)right {
	self.navigationItem.leftBarButtonItems = left;
	self.navigationItem.rightBarButtonItems = right;
}

- (UIBarButtonItem *)rulesButton {
	return [[UIBarButtonItem alloc] initWithTitle:@"Rules" style:UIBarButtonItemStylePlain target:self
			action:@selector(openRules)];
}

- (void)openRules {
	[self.navigationController pushViewController:[OBRulesViewController new] animated:YES];
}

#pragma mark Thinking

- (void)buildThinking {
	self.thinkingView = [UIView new];
	self.thinkingView.backgroundColor = OBPaperColor();
	[self fill:self.thinkingView];
	UIActivityIndicatorView *spinner = [[UIActivityIndicatorView alloc]
			initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleWhiteLarge];
	spinner.color = OBAccentColor();
	[spinner startAnimating];
	self.thinkingTitle = OBOutfitLabel(@"", 22, YES);
	self.thinkingTitle.textAlignment = NSTextAlignmentCenter;
	self.thinkingTime = OBOutfitLabel(@"", 17, NO);
	self.thinkingTime.textAlignment = NSTextAlignmentCenter;
	self.thinkingTime.font = [UIFont monospacedDigitSystemFontOfSize:17 weight:UIFontWeightRegular];
	UILabel *note = OBOutfitLabel(@"Picks take 5-15 seconds, longer when Claude has to try again.", 15, NO);
	note.textAlignment = NSTextAlignmentCenter;
	UIButton *stop = [UIButton buttonWithType:UIButtonTypeSystem];
	[stop setTitle:@"Stop waiting" forState:UIControlStateNormal];
	[stop addTarget:self action:@selector(stopWaiting) forControlEvents:UIControlEventTouchUpInside];
	UIStackView *stack = OBStack(@[spinner, self.thinkingTitle, self.thinkingTime, note, stop], YES, 14);
	stack.translatesAutoresizingMaskIntoConstraints = NO;
	[self.thinkingView addSubview:stack];
	[NSLayoutConstraint activateConstraints:@[
		[stack.centerYAnchor constraintEqualToAnchor:self.thinkingView.centerYAnchor],
		[stack.leadingAnchor constraintEqualToAnchor:self.thinkingView.leadingAnchor constant:32],
		[stack.trailingAnchor constraintEqualToAnchor:self.thinkingView.trailingAnchor constant:-32],
	]];
}

- (void)showThinking:(NSString *)title {
	[self hideProblem];
	self.thinkingTitle.text = title;
	self.thinkingTime.text = @"0 s";
	self.thinkingView.hidden = NO;
	[self.view bringSubviewToFront:self.thinkingView];
	[self setBarLeft:nil right:nil];
	[self stopClock];
	self.started = [NSDate date];
	__weak OBOutfitViewController *weak = self;
	self.clock = [NSTimer scheduledTimerWithTimeInterval:1 repeats:YES block:^(NSTimer *t) {
		weak.thinkingTime.text = [NSString stringWithFormat:@"%.0f s", -[weak.started timeIntervalSinceNow]];
	}];
}

- (void)stopClock {
	[self.clock invalidate];
	self.clock = nil;
}

// Back to what was there before: the outfit, or the vibe picker. The answer still coming is dropped.
- (void)stopWaiting {
	if (self.outfits.count) [self showOutfits];
	else [self showPicker];
}

#pragma mark Asking for a pick

// Sends the chosen piece, if any, as "with"; Reroll and Try again come back here, so they keep it too. Like and
// Dislike keep it on the server: their fresh pick reuses the saved outfit's "with".
- (void)pickFor:(NSString *)vibe {
	self.vibe = vibe;
	NSUInteger request = ++self.request;
	NSArray<NSNumber *> *with = self.chosen ? @[@(self.chosen.itemID)] : nil;
	[self showThinking:[NSString stringWithFormat:@"Picking a %@ outfit...", vibe]];
	__weak OBOutfitViewController *weak = self;
	[[OBClient shared] pickOutfitForVibe:vibe with:with done:^(OBPick *pick, NSError *error) {
		if (weak.request != request) return;
		[weak picked:pick error:error retry:^{ [weak pickFor:vibe]; }];
	}];
}

- (void)reroll {
	if (self.vibe) [self pickFor:self.vibe];
}

// Shows a pick, or says why there is none: the can't-reach cover for the network, else an alert with the
// server's words (no available pieces, rules broken 3 times, Claude failed) and Try again.
- (void)picked:(OBPick *)pick error:(NSError *)error retry:(void (^)(void))retry {
	[self stopClock];
	if (pick) {
		[self.outfits setArray:pick.outfits];
		self.page = 0;
		[self showOutfits];
		return;
	}
	[self stopWaiting];
	if ([OBClient problemWith:error] == OB_NET_UNREACHABLE || [OBClient problemWith:error] == OB_NET_UNTRUSTED) {
		self.retry = retry;
		[self showProblem:error];
		return;
	}
	NSString *title = error.code == 409 ? @"Not enough clean clothes" : @"No outfit this time";
	if (![error.domain isEqualToString:OBServerErrorDomain]) title = [OBClient titleFor:error];
	UIAlertController *a = [UIAlertController alertControllerWithTitle:title message:[OBClient messageFor:error]
			preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"Try again" style:UIAlertActionStyleDefault
			handler:^(UIAlertAction *x) { retry(); }]];
	// The chosen piece may be why: gone to the laundry since it was chosen (400), or never kept by the pick (422).
	BOOL server = [error.domain isEqualToString:OBServerErrorDomain];
	if (self.chosen && self.vibe && server && (error.code == 400 || error.code == 422)) {
		__weak OBOutfitViewController *weak = self;
		NSString *vibe = self.vibe;
		[a addAction:[UIAlertAction actionWithTitle:[@"Pick without " stringByAppendingString:OBChosenName(self.chosen)]
				style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
			[weak clearChosen];
			[weak pickFor:vibe];
		}]];
	}
	[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

- (void)alert:(NSString *)title message:(NSString *)message {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:title message:message
			preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

#pragma mark The outfit

- (void)buildOutfit {
	self.outfitView = [UIView new];
	self.outfitView.backgroundColor = OBPaperColor();
	[self fill:self.outfitView];

	self.pageLabel = OBOutfitLabel(@"", 14, NO);
	self.pageLabel.textAlignment = NSTextAlignmentCenter;
	self.pages = [UIScrollView new];
	self.pages.pagingEnabled = YES;
	self.pages.showsHorizontalScrollIndicator = NO;
	self.pages.delegate = self;
	self.pageStack = [UIStackView new];
	self.pageStack.axis = UILayoutConstraintAxisHorizontal;
	self.pageStack.translatesAutoresizingMaskIntoConstraints = NO;
	[self.pages addSubview:self.pageStack];
	[NSLayoutConstraint activateConstraints:@[
		[self.pageStack.topAnchor constraintEqualToAnchor:self.pages.contentLayoutGuide.topAnchor],
		[self.pageStack.bottomAnchor constraintEqualToAnchor:self.pages.contentLayoutGuide.bottomAnchor],
		[self.pageStack.leadingAnchor constraintEqualToAnchor:self.pages.contentLayoutGuide.leadingAnchor],
		[self.pageStack.trailingAnchor constraintEqualToAnchor:self.pages.contentLayoutGuide.trailingAnchor],
		[self.pageStack.heightAnchor constraintEqualToAnchor:self.pages.frameLayoutGuide.heightAnchor],
	]];

	self.jacketToggle = [[UISegmentedControl alloc] initWithItems:@[@"With jacket", @"Without jacket"]];
	self.jacketToggle.selectedSegmentIndex = 0;
	[self.jacketToggle addTarget:self action:@selector(jacketToggled) forControlEvents:UIControlEventValueChanged];
	self.wear = OBWideButton(@"Wearing this today", OBAccentColor());
	[self.wear addTarget:self action:@selector(wearTapped) forControlEvents:UIControlEventTouchUpInside];
	self.like = OBPillButton(@"♡ Like", OBPillOutline);
	[self.like addTarget:self action:@selector(likeTapped) forControlEvents:UIControlEventTouchUpInside];
	self.dislike = OBPillButton(@"Dislike", OBPillPlain);
	[self.dislike addTarget:self action:@selector(dislikeTapped) forControlEvents:UIControlEventTouchUpInside];
	self.doesntWork = OBPillButton(@"Doesn't work", OBPillPlain);
	[self.doesntWork addTarget:self action:@selector(doesntWorkTapped) forControlEvents:UIControlEventTouchUpInside];
	UIStackView *feedback = OBStack(@[self.like, self.dislike, self.doesntWork], NO, 8);
	self.seeWorn = OBPillButton(@"See it worn", OBPillOutline);
	[self.seeWorn addTarget:self action:@selector(seeWornTapped) forControlEvents:UIControlEventTouchUpInside];
	UIStackView *bar = OBStack(@[self.seeWorn, self.jacketToggle, self.wear, feedback], YES, 8);

	// The theme's hanger rail (pixel art) across the top, over the pages.
	UIView *rail = OBArtRail();
	rail.translatesAutoresizingMaskIntoConstraints = NO;
	[self.outfitView addSubview:rail];
	UIStackView *all = OBStack(@[self.pageLabel, self.pages, bar], YES, 6);
	all.translatesAutoresizingMaskIntoConstraints = NO;
	[self.outfitView addSubview:all];
	[NSLayoutConstraint activateConstraints:@[
		[rail.topAnchor constraintEqualToAnchor:self.outfitView.topAnchor constant:4],
		[rail.leadingAnchor constraintEqualToAnchor:self.outfitView.leadingAnchor constant:8],
		[rail.trailingAnchor constraintEqualToAnchor:self.outfitView.trailingAnchor constant:-8],
		[rail.heightAnchor constraintEqualToConstant:OBArtRailHeight],
		[all.topAnchor constraintEqualToAnchor:rail.bottomAnchor constant:2],
		[all.bottomAnchor constraintEqualToAnchor:self.outfitView.bottomAnchor constant:-8],
		[all.leadingAnchor constraintEqualToAnchor:self.outfitView.leadingAnchor],
		[all.trailingAnchor constraintEqualToAnchor:self.outfitView.trailingAnchor],
		[bar.leadingAnchor constraintEqualToAnchor:all.leadingAnchor constant:16],
		[bar.trailingAnchor constraintEqualToAnchor:all.trailingAnchor constant:-16],
	]];
	all.alignment = UIStackViewAlignmentFill;
	bar.layoutMarginsRelativeArrangement = YES;
}

- (void)showOutfits {
	[self stopClock];
	self.pickerView.hidden = self.thinkingView.hidden = YES;
	self.outfitView.hidden = NO;
	[self.view bringSubviewToFront:self.outfitView];
	self.navigationItem.title = self.vibe.capitalizedString;
	[self setBarLeft:@[[[UIBarButtonItem alloc] initWithTitle:@"Vibe" style:UIBarButtonItemStylePlain target:self
			action:@selector(newVibe)]]
			right:@[[[UIBarButtonItem alloc] initWithTitle:@"Reroll" style:UIBarButtonItemStyleDone target:self
			action:@selector(reroll)], self.rulesButton]];
	[self buildPages];
}

- (void)newVibe {
	[self.outfits removeAllObjects];
	[self showPicker];
}

- (void)buildPages {
	for (UIView *v in self.pageStack.arrangedSubviews) {
		[self.pageStack removeArrangedSubview:v];
		[v removeFromSuperview];
	}
	__weak OBOutfitViewController *weak = self;
	for (OBOutfit *o in self.outfits) {
		OBOutfitView *page = [OBOutfitView new];
		page.outfit = o;
		page.showJacket = self.showJacket;
		page.onPiece = ^(OBItem *item) {
			[weak.navigationController pushViewController:[[OBItemViewController alloc] initWithItem:item] animated:YES];
		};
		page.onShowJacket = ^(BOOL show) {
			weak.jacketToggle.selectedSegmentIndex = show ? 0 : 1;
			[weak jacketToggled];
		};
		[self.pageStack addArrangedSubview:page];
		[page.widthAnchor constraintEqualToAnchor:self.pages.frameLayoutGuide.widthAnchor].active = YES;
	}
	[self.pages layoutIfNeeded];
	self.page = MIN(self.page, (NSInteger)self.outfits.count - 1);
	self.pages.contentOffset = CGPointMake(self.page * self.pages.bounds.size.width, 0);
	[self pageChanged];
}

- (void)scrollViewDidScroll:(UIScrollView *)scroll {
	CGFloat w = scroll.bounds.size.width;
	if (w <= 0) return;
	NSInteger page = MAX(0, MIN((NSInteger)lround(scroll.contentOffset.x / w), (NSInteger)self.outfits.count - 1));
	if (page != self.page) {
		self.page = page;
		[self pageChanged];
	}
}

- (OBOutfit *)current {
	return self.page >= 0 && self.page < (NSInteger)self.outfits.count ? self.outfits[self.page] : nil;
}

// Updates the page label, the jacket toggle and the buttons for the outfit on screen.
- (void)pageChanged {
	OBOutfit *o = self.current;
	NSUInteger n = self.outfits.count;
	self.pageLabel.text = n > 1 ? [NSString stringWithFormat:@"%ld / %lu · swipe for %@", (long)self.page + 1,
			(unsigned long)n, self.page == 0 ? @"alternates" : @"more"] : @"No alternates this time";
	self.jacketToggle.hidden = !o.hasJacket;
	// Once worn the button stays tappable: a tap asks to undo it (DELETE /wears/ID).
	BOOL worn = [self.worn containsObject:@(o.outfitID)];
	NSString *busy = o ? self.wearBusy[@(o.outfitID)] : nil;
	self.wear.enabled = o && !busy;
	[self.wear setTitle:busy ?: worn ? @"Wearing it today ✓" : @"Wearing this today" forState:UIControlStateNormal];
	BOOL liked = [OBFavorites has:o.outfitID];
	self.like.enabled = !liked;
	[self.like setTitle:liked ? @"Liked ♥" : @"♡ Like" forState:UIControlStateNormal];
}

- (void)jacketToggled {
	self.showJacket = self.jacketToggle.selectedSegmentIndex == 0;
	for (OBOutfitView *page in self.pageStack.arrangedSubviews) page.showJacket = self.showJacket;
}

- (void)wearTapped {
	OBOutfit *o = self.current;
	if (!o) return;
	NSNumber *key = @(o.outfitID);
	if (self.wearBusy[key]) return;
	if ([self.worn containsObject:key]) {
		[self askUndoWear:o];
		return;
	}
	// POST /wears here, not OBWearToday: the screen keeps the wear's id so it can be undone.
	[self.worn addObject:key];
	self.wearBusy[key] = @"Saving...";
	[self pageChanged];
	__weak OBOutfitViewController *weak = self;
	[[OBClient shared] addWear:[o wearBodyWithJacket:self.showJacket] done:^(NSDictionary *wear, NSError *error) {
		OBOutfitViewController *s = weak;
		if (!s) return;
		[s.wearBusy removeObjectForKey:key];
		id wearID = wear[@"id"];
		if (error) [s.worn removeObject:key];
		else if ([wearID isKindOfClass:NSNumber.class]) s.wearIDs[key] = wearID;
		[s pageChanged];
		if (error) [s showError:error];
	}];
}

- (void)askUndoWear:(OBOutfit *)o {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Undo wearing this today?" message:nil
			preferredStyle:UIAlertControllerStyleAlert];
	__weak OBOutfitViewController *weak = self;
	[a addAction:[UIAlertAction actionWithTitle:@"Undo" style:UIAlertActionStyleDestructive
			handler:^(UIAlertAction *x) { [weak undoWear:o]; }]];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

// DELETE /wears/ID: on success the button goes back to Wearing this today; an error shows the alert and the
// outfit stays marked.
- (void)undoWear:(OBOutfit *)o {
	NSNumber *key = @(o.outfitID);
	NSNumber *wearID = self.wearIDs[key];
	if (!wearID) {
		[self alert:@"Can't undo" message:@"The server did not say which wear this was."];
		return;
	}
	self.wearBusy[key] = @"Undoing...";
	[self pageChanged];
	__weak OBOutfitViewController *weak = self;
	[[OBClient shared] deleteWear:wearID.longValue done:^(NSError *error) {
		OBOutfitViewController *s = weak;
		if (!s) return;
		[s.wearBusy removeObjectForKey:key];
		if (!error) {
			[s.worn removeObject:key];
			[s.wearIDs removeObjectForKey:key];
		}
		[s pageChanged];
		if (error) [s showError:error];
	}];
}

// See it worn: the sheet asks the server for the AI picture of the outfit on screen, with the jacket as shown.
- (void)seeWornTapped {
	OBOutfit *o = self.current;
	if (!o) return;
	OBWornPictureViewController *sheet = [OBWornPictureViewController new];
	sheet.ids = [o wearBodyWithJacket:self.showJacket];
	[self presentViewController:[[UINavigationController alloc] initWithRootViewController:sheet] animated:YES
			completion:nil];
}

#pragma mark Feedback

- (void)likeTapped {
	OBOutfit *o = self.current;
	if (!o) return;
	[OBFavorites add:o];
	[self pageChanged];
	NSUInteger request = self.request;
	__weak OBOutfitViewController *weak = self;
	[[OBClient shared] sendFeedback:@"like" outfit:o.outfitID body:nil done:^(OBFeedback *f, NSError *error) {
		if (error) {
			[OBFavorites removeOutfit:o.outfitID];
			if (weak.request == request) [weak pageChanged];
			[weak showError:error];
			return;
		}
		if (weak.request != request || !f.pick) return;
		NSMutableSet *shown = [NSMutableSet set];
		for (OBOutfit *s in weak.outfits) [shown addObject:@(s.outfitID)];
		BOOL added = NO;
		for (OBOutfit *next in f.pick.outfits)
			if (![shown containsObject:@(next.outfitID)]) {
				[weak.outfits addObject:next];
				added = YES;
			}
		if (added) [weak buildPages];
	}];
}

- (void)dislikeTapped {
	OBOutfit *o = self.current;
	if (!o) return;
	NSUInteger request = ++self.request;
	[self showThinking:@"Noted. Picking another one..."];
	__weak OBOutfitViewController *weak = self;
	[[OBClient shared] sendFeedback:@"dislike" outfit:o.outfitID body:nil done:^(OBFeedback *f, NSError *error) {
		if (weak.request != request) return;
		// After a timeout the server may have saved the dislike already: try again picks anew instead of
		// sending the dislike twice.
		BOOL maybeSaved = [error.domain isEqualToString:NSURLErrorDomain] && error.code == NSURLErrorTimedOut;
		[weak afterFeedback:f error:error retry:^{
			if (maybeSaved) [weak reroll];
			else [weak dislikeTapped];
		}];
	}];
}

- (void)doesntWorkTapped {
	OBOutfit *o = self.current;
	if (!o) return;
	OBDoesntWorkViewController *dw = [[OBDoesntWorkViewController alloc] initWithOutfit:o showJacket:self.showJacket];
	__weak OBOutfitViewController *weak = self;
	dw.onDone = ^(OBFeedback *f) {
		weak.request++;
		[weak afterFeedback:f error:nil retry:^{ [weak reroll]; }];
	};
	[self presentViewController:[[UINavigationController alloc] initWithRootViewController:dw] animated:YES
			completion:nil];
}

// After Dislike or Doesn't work: the fresh outfit, or why none came (the feedback itself was saved).
- (void)afterFeedback:(OBFeedback *)f error:(NSError *)error retry:(void (^)(void))retry {
	if (error) {
		[self picked:nil error:error retry:retry];
		return;
	}
	if (f.pick) {
		[self picked:f.pick error:nil retry:retry];
		return;
	}
	__weak OBOutfitViewController *weak = self;
	[self picked:nil error:f.pickError retry:^{ [weak reroll]; }];
}

@end
