// The item screen: the photo, its status (available, laundry, unavailable, retired), the tagging state and
// a form to edit the tags. While Claude is tagging it asks the server every 3 s; the tags appear when it ends.
// Save sends the whole tags object (PATCH replaces it): the keys the user did not touch are sent as they were,
// and the touched ones go as hand_tags, so a Retag keeps them. "Not set" sends null (cleared, still his).
#import "OBScreens.h"
#import "OBCutout.h"
#import "OBTypePickerViewController.h"

#define OB_FORMALITY_MAX 10  // the formality tag goes 1 (gym wear) to 10 (black tie); warmth stays 1-5

static NSString *const OBSeasons[] = {@"spring", @"summer", @"fall", @"winter"};

// The damage words the user can tick (the server's tagging.DAMAGES, in its order); the tag is a list of them.
static NSArray<NSString *> *OBDamages(void) {
	return @[@"stain", @"hole", @"tear", @"frayed", @"pilling", @"missing-button", @"broken-zipper",
			@"scuffed", @"worn-sole", @"other"];
}

// "Damage: stain, missing button", or "Damage: none".
static NSString *OBDamageText(NSArray *words) {
	if (!words.count) return @"Damage: none";
	return [@"Damage: " stringByAppendingString:
			[[words componentsJoinedByString:@", "] stringByReplacingOccurrencesOfString:@"-" withString:@" "]];
}

// A two-way piece (the also_as tag, the server's db.ALSO_AS_SLOTS): the other slot an item of this kind may
// fill, "jacket" for a shirt and "shirt" for a jacket; nil for the other kinds, which get no switch.
static NSString *OBAlsoAsSlot(NSString *kind) {
	return [kind isEqualToString:@"shirt"] ? @"jacket" : [kind isEqualToString:@"jacket"] ? @"shirt" : nil;
}

// The switch's words: "Also works as a layer" on a shirt, "Also works as a shirt" on a jacket.
static NSString *OBAlsoAsText(NSString *kind) {
	NSString *slot = OBAlsoAsSlot(kind);
	if (!slot) return @"";
	return [slot isEqualToString:@"jacket"] ? @"Also works as a layer" : @"Also works as a shirt";
}

// The tags picked from a list (docs/API.md, Tagging): key, label, choices.
static NSArray *OBChoiceTags(void) {
	return @[
		@[@"fit", @"Fit", @[@"good", @"loose", @"tight", @"short", @"long", @"unknown"]],
		@[@"print", @"Print", @[@"none", @"words", @"logo", @"team", @"graphic"]],
		@[@"sleeves", @"Sleeves", @[@"short", @"long", @"none"]],
		@[@"collar", @"Collar", @[@"crew", @"v-neck", @"polo", @"button-down", @"dress", @"hood", @"none"]],
		@[@"wrinkles_easily", @"Wrinkles easily", @[@YES, @NO]],
		@[@"needs_undershirt", @"Needs undershirt", @[@YES, @NO]],
	];
}

// A choice's title: Yes or No for a flag, the word capitalized, or Not set (null).
static NSString *OBChoiceTitle(id value) {
	if ([value isKindOfClass:NSNumber.class]) return [value boolValue] ? @"Yes" : @"No";
	return [value isKindOfClass:NSString.class] ? [value capitalizedString] : @"Not set";
}

static BOOL OBBadFit(id fit) {
	return [fit isKindOfClass:NSString.class] && [@[@"loose", @"tight", @"short", @"long"] containsObject:fit];
}

@interface OBItemViewController () <UITextFieldDelegate>
@property (nonatomic, strong) OBItem *item;
@property (nonatomic, strong) UIScrollView *scroll;
@property (nonatomic, strong) UIImageView *photo;
@property (nonatomic, strong) UILabel *info;
@property (nonatomic, strong) UIButton *outfitWith; // "Make an outfit with this": available pieces of a known kind
@property (nonatomic, strong) UIButton *kindButton;    // under the title: "Jacket"; a tap picks another kind
@property (nonatomic, strong) UIButton *subkindButton; // under the title: "V-neck"; a tap picks from the kind's list
@property (nonatomic, strong) UIButton *cutButton;     // under the subkind: "Slim cut"; a tap picks from the kind's cuts
@property (nonatomic, strong) UIStackView *styleBox;   // under the cut: "Style: casual" and a pill per style word
@property (nonatomic, strong) UILabel *styleLabel;
@property (nonatomic, strong) NSArray<UIButton *> *styleButtons; // one toggle per word in styleWords
@property (nonatomic, strong) NSArray<NSString *> *styleWords;   // the server's words, then the item's others
@property (nonatomic, strong) UIImageView *cutout;     // the cut-out on a checkerboard
@property (nonatomic, strong) UILabel *cutoutState;
@property (nonatomic, strong) UIButton *redoCutout;
@property (nonatomic, strong) UISegmentedControl *status;
@property (nonatomic, strong) UILabel *tagState;
@property (nonatomic, strong) UIActivityIndicatorView *spinner;
@property (nonatomic, strong) UIButton *retag;
@property (nonatomic, strong) UILabel *warning;
@property (nonatomic, strong) UIStackView *form;
@property (nonatomic, strong) UITextField *mainColor, *accents, *pattern, *vibes;
@property (nonatomic, strong) UISwitch *neutral, *rain;
@property (nonatomic, strong) UIStepper *formality, *warmth;
@property (nonatomic, strong) UILabel *formalityLabel, *warmthLabel;
@property (nonatomic, strong) NSArray<UIButton *> *seasonButtons;
@property (nonatomic, strong) UITextField *material, *printText, *printOkFor, *flags;
@property (nonatomic, strong) NSMutableDictionary<NSString *, UIButton *> *choiceButtons; // fit, print, ...
@property (nonatomic, strong) NSMutableDictionary<NSString *, id> *choices; // picked values; NSNull for not set
@property (nonatomic, strong) UILabel *damageLabel;              // "Damage: stain, hole"
@property (nonatomic, strong) NSArray<UIButton *> *damageButtons; // one toggle per OBDamages() word
@property (nonatomic, strong) UIStackView *alsoAsRow;           // shirts and jackets only
@property (nonatomic, strong) UILabel *alsoAsLabel;              // "Also works as a layer" / "... as a shirt"
@property (nonatomic, strong) UISwitch *alsoAs;                  // the also_as tag, set by hand
@property (nonatomic, strong) UILabel *handNote;
@property (nonatomic, strong) UIButton *save;
@property (nonatomic, strong) NSMutableSet<NSString *> *touched; // tag keys the user changed since the last load
@property (nonatomic, strong) NSTimer *poll;
@property (nonatomic) int pollFailures;
@end

@implementation OBItemViewController

- (instancetype)initWithItem:(OBItem *)item {
	if ((self = [super init])) {
		_item = item;
		_touched = [NSMutableSet set];
	}
	return self;
}

// The grey and white checkerboard a cut-out sits on, so its transparent parts show.
static UIColor *OBCheckerboard(void) {
	CGFloat s = 10;
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(2 * s, 2 * s)];
	UIImage *tile = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[UIColor.whiteColor setFill];
		UIRectFill(CGRectMake(0, 0, 2 * s, 2 * s));
		[[UIColor colorWithWhite:0.86 alpha:1] setFill];
		UIRectFill(CGRectMake(0, 0, s, s));
		UIRectFill(CGRectMake(s, s, s, s));
	}];
	return [UIColor colorWithPatternImage:tile];
}

static UILabel *OBLabel(NSString *text, CGFloat size, BOOL bold) {
	UILabel *l = [UILabel new];
	l.text = text;
	l.font = bold ? OBSerifFont(size) : [UIFont systemFontOfSize:size];
	l.textColor = OBInkColor();
	l.numberOfLines = 0;
	return l;
}

static UIStackView *OBRow(NSArray<UIView *> *views) {
	UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:views];
	row.axis = UILayoutConstraintAxisHorizontal;
	row.spacing = 12;
	row.alignment = UIStackViewAlignmentCenter;
	return row;
}

- (UITextField *)field:(NSString *)placeholder {
	UITextField *f = [UITextField new];
	f.placeholder = placeholder;
	f.borderStyle = UITextBorderStyleRoundedRect;
	f.backgroundColor = OBCardColor();
	f.textColor = OBInkColor();
	f.autocapitalizationType = UITextAutocapitalizationTypeNone;
	f.autocorrectionType = UITextAutocorrectionTypeNo;
	f.returnKeyType = UIReturnKeyDone;
	f.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	f.delegate = self;
	[f addTarget:self action:@selector(edited:) forControlEvents:UIControlEventEditingChanged];
	return f;
}

- (void)addLabeled:(NSString *)label view:(UIView *)view {
	UILabel *l = OBLabel(label, 15, YES);
	[l setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
	[l.widthAnchor constraintEqualToConstant:110].active = YES;
	[self.form addArrangedSubview:OBRow(@[l, view])];
}

// Under the tags: "Damage: ..." and a small pill per damage word, three to a row; a tap ticks or clears it.
- (void)addDamage {
	self.damageLabel = OBLabel(OBDamageText(@[]), 15, YES);
	self.damageLabel.accessibilityIdentifier = @"damage_text";
	[self.form addArrangedSubview:self.damageLabel];
	NSMutableArray *buttons = [NSMutableArray array];
	NSMutableArray *row = [NSMutableArray array];
	NSArray<NSString *> *words = OBDamages();
	for (NSString *word in words) {
		UIButton *b = [UIButton buttonWithType:UIButtonTypeCustom];
		[b setTitle:[[word stringByReplacingOccurrencesOfString:@"-" withString:@" "] capitalizedString]
				forState:UIControlStateNormal];
		b.titleLabel.font = [UIFont systemFontOfSize:14];
		b.titleLabel.adjustsFontSizeToFitWidth = YES;
		b.titleLabel.minimumScaleFactor = 0.75;
		b.contentEdgeInsets = UIEdgeInsetsMake(6, 6, 6, 6);
		b.layer.cornerRadius = 15; // a small pill, like the seasons
		b.layer.borderWidth = 1;
		b.layer.borderColor = OBAccentColor().CGColor;
		b.accessibilityLabel = [@"Damage " stringByAppendingString:word];
		[b addTarget:self action:@selector(damageTapped:) forControlEvents:UIControlEventTouchUpInside];
		[buttons addObject:b];
		[row addObject:b];
		if (row.count == 3 || buttons.count == words.count) {
			while (row.count < 3) [row addObject:[UIView new]]; // the last row keeps the same pill width
			UIStackView *line = OBRow(row);
			line.distribution = UIStackViewDistributionFillEqually;
			line.spacing = 6;
			[self.form addArrangedSubview:line];
			row = [NSMutableArray array];
		}
	}
	self.damageButtons = buttons;
}

- (void)setDamage:(NSUInteger)i on:(BOOL)on {
	UIButton *b = self.damageButtons[i];
	b.selected = on;
	b.backgroundColor = on ? OBAccentColor() : OBCardColor();
	[b setTitleColor:on ? OBOnAccentColor() : OBAccentColor() forState:UIControlStateNormal];
}

// The ticked damage words, in the list's order.
- (NSArray<NSString *> *)tickedDamage {
	NSMutableArray *on = [NSMutableArray array];
	for (NSUInteger i = 0; i < self.damageButtons.count; i++)
		if (self.damageButtons[i].selected) [on addObject:OBDamages()[i]];
	return on;
}

- (void)damageTapped:(UIButton *)b {
	[self setDamage:[self.damageButtons indexOfObject:b] on:!b.selected];
	self.damageLabel.text = OBDamageText([self tickedDamage]);
	[self.touched addObject:@"damage"]; // saved with the tags, as one the user set by hand
	[self updateSave];
}

// Under the damage, on a shirt or a jacket: "Also works as a layer" (a shirt worn open over another shirt) or
// "Also works as a shirt" (a jacket worn on its own), with a switch. Saved with the tags as also_as, the user's.
- (void)addAlsoAs {
	self.alsoAsLabel = OBLabel(@"", 15, YES);
	self.alsoAs = [UISwitch new];
	self.alsoAs.accessibilityIdentifier = @"also_as"; // edited: marks this key touched
	[self.alsoAs addTarget:self action:@selector(edited:) forControlEvents:UIControlEventValueChanged];
	[self.alsoAs setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
	self.alsoAsRow = OBRow(@[self.alsoAsLabel, self.alsoAs]);
	[self.form addArrangedSubview:self.alsoAsRow];
}

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = self.item.name;
	self.scroll = [[UIScrollView alloc] initWithFrame:self.view.bounds];
	self.scroll.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.scroll.keyboardDismissMode = UIScrollViewKeyboardDismissModeInteractive;
	self.scroll.alwaysBounceVertical = YES;
	[self.view addSubview:self.scroll];

	self.photo = [UIImageView new];
	self.photo.contentMode = UIViewContentModeScaleAspectFit;
	self.photo.backgroundColor = OBLineColor();
	[self.photo.heightAnchor constraintEqualToAnchor:self.photo.widthAnchor multiplier:4.0 / 3.0].active = YES;
	self.info = OBLabel(@"", 15, NO);
	self.info.textColor = OBMutedColor();
	self.outfitWith = OBPillButton(@"Make an outfit with this", OBPillOutline);
	self.outfitWith.accessibilityIdentifier = @"outfit_with";
	[self.outfitWith addTarget:self action:@selector(outfitWithTapped) forControlEvents:UIControlEventTouchUpInside];

	self.cutout = [UIImageView new];
	self.cutout.contentMode = UIViewContentModeScaleAspectFit;
	self.cutout.backgroundColor = OBCheckerboard();
	[self.cutout.heightAnchor constraintEqualToAnchor:self.cutout.widthAnchor].active = YES;
	self.cutoutState = OBLabel(@"", 15, NO);
	self.cutoutState.textColor = OBMutedColor();
	self.redoCutout = OBPillButton(@"Redo cut-out", OBPillOutline);
	[self.redoCutout addTarget:self action:@selector(redoCutoutTapped) forControlEvents:UIControlEventTouchUpInside];
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(cutoutChanged:)
			name:OBCutoutChangedNotification object:nil];

	NSMutableArray *titles = [NSMutableArray array];
	for (int s = 0; s < OB_STATUS_COUNT; s++) [titles addObject:@(ob_status_title(s))];
	self.status = [[UISegmentedControl alloc] initWithItems:titles];
	[self.status addTarget:self action:@selector(statusChanged) forControlEvents:UIControlEventValueChanged];

	self.tagState = OBLabel(@"", 17, YES);
	self.spinner = [[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleGray];
	self.spinner.hidesWhenStopped = YES;
	self.retag = [UIButton buttonWithType:UIButtonTypeSystem];
	[self.retag setTitle:@"Tag again" forState:UIControlStateNormal];
	[self.retag addTarget:self action:@selector(retagItem) forControlEvents:UIControlEventTouchUpInside];
	[self.retag setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
	self.warning = OBLabel(@"", 15, NO);
	self.warning.textColor = OBWarningColor();

	self.form = [UIStackView new];
	self.form.axis = UILayoutConstraintAxisVertical;
	self.form.spacing = 12;
	self.mainColor = [self field:@"navy"];
	[self addLabeled:@"Main color" view:self.mainColor];
	self.accents = [self field:@"white, red"];
	[self addLabeled:@"Accent colors" view:self.accents];
	self.pattern = [self field:@"solid, striped, plaid..."];
	[self addLabeled:@"Pattern" view:self.pattern];
	self.neutral = [UISwitch new];
	[self.neutral addTarget:self action:@selector(edited:) forControlEvents:UIControlEventValueChanged];
	[self addLabeled:@"Neutral" view:OBRow(@[self.neutral, [UIView new]])];
	self.rain = [UISwitch new];
	[self.rain addTarget:self action:@selector(edited:) forControlEvents:UIControlEventValueChanged];
	[self addLabeled:@"OK in rain" view:OBRow(@[self.rain, [UIView new]])];
	self.formality = [self stepper];
	self.formality.maximumValue = OB_FORMALITY_MAX;
	self.formality.value = 5;
	self.formalityLabel = OBLabel(@"", 15, NO);
	[self addLabeled:@"Formality" view:OBRow(@[self.formality, self.formalityLabel])];
	self.warmth = [self stepper];
	self.warmthLabel = OBLabel(@"", 15, NO);
	[self addLabeled:@"Warmth" view:OBRow(@[self.warmth, self.warmthLabel])];
	NSMutableArray *buttons = [NSMutableArray array];
	for (int i = 0; i < 4; i++) {
		UIButton *b = [UIButton buttonWithType:UIButtonTypeCustom];
		[b setTitle:[OBSeasons[i] capitalizedString] forState:UIControlStateNormal];
		b.titleLabel.font = [UIFont systemFontOfSize:14];
		b.layer.cornerRadius = 15; // a small pill
		b.layer.borderWidth = 1;
		b.layer.borderColor = OBAccentColor().CGColor;
		[b addTarget:self action:@selector(seasonTapped:) forControlEvents:UIControlEventTouchUpInside];
		[buttons addObject:b];
	}
	self.seasonButtons = buttons;
	UIStackView *seasons = OBRow(buttons);
	seasons.distribution = UIStackViewDistributionFillEqually;
	seasons.spacing = 6;
	[self addLabeled:@"Seasons" view:seasons];
	self.vibes = [self field:@"casual, church, school"];
	[self addLabeled:@"Vibes" view:self.vibes];

	self.choiceButtons = [NSMutableDictionary dictionary];
	self.choices = [NSMutableDictionary dictionary];
	for (NSArray *c in OBChoiceTags()) {
		UIButton *b = [UIButton buttonWithType:UIButtonTypeSystem];
		b.contentHorizontalAlignment = UIControlContentHorizontalAlignmentLeft;
		b.accessibilityIdentifier = c[0];
		[b addTarget:self action:@selector(choiceTapped:) forControlEvents:UIControlEventTouchUpInside];
		self.choiceButtons[c[0]] = b;
		[self addLabeled:c[1] view:b];
		if ([c[0] isEqualToString:@"fit"]) {
			self.material = [self field:@"cotton, linen, wool, denim..."];
			self.material.accessibilityIdentifier = @"material";
			[self addLabeled:@"Material" view:self.material];
		}
		if ([c[0] isEqualToString:@"print"]) {
			self.printText = [self field:@"the words on it"];
			self.printText.accessibilityIdentifier = @"print_text";
			self.printText.autocapitalizationType = UITextAutocapitalizationTypeSentences;
			[self addLabeled:@"Print says" view:self.printText];
			self.printOkFor = [self field:@"casual, gym"];
			self.printOkFor.accessibilityIdentifier = @"print_ok_for";
			[self addLabeled:@"Print OK for" view:self.printOkFor];
		}
	}
	self.flags = [self field:@"itchy, only with boots"];
	self.flags.accessibilityIdentifier = @"flags";
	self.flags.autocapitalizationType = UITextAutocapitalizationTypeSentences;
	[self addLabeled:@"My notes" view:self.flags];
	[self addDamage];
	[self addAlsoAs];
	self.handNote = OBLabel(@"", 13, NO);
	self.handNote.textColor = OBMutedColor();
	[self.form addArrangedSubview:self.handNote];

	self.save = OBPillButton(@"Save tags", OBPillFilled);
	[self.save addTarget:self action:@selector(saveTags) forControlEvents:UIControlEventTouchUpInside];

	self.kindButton = [UIButton buttonWithType:UIButtonTypeSystem];
	self.kindButton.contentHorizontalAlignment = UIControlContentHorizontalAlignmentLeft;
	self.kindButton.titleLabel.font = OBSerifFont(24);
	[self.kindButton setTitleColor:OBAccentColor() forState:UIControlStateNormal];
	self.kindButton.accessibilityIdentifier = @"kind";
	self.kindButton.accessibilityHint = @"Changes what kind of item this is";
	[self.kindButton addTarget:self action:@selector(kindTapped:) forControlEvents:UIControlEventTouchUpInside];

	self.subkindButton = [UIButton buttonWithType:UIButtonTypeSystem];
	self.subkindButton.contentHorizontalAlignment = UIControlContentHorizontalAlignmentLeft;
	self.subkindButton.titleLabel.font = OBSerifFont(20);
	[self.subkindButton setTitleColor:OBAccentColor() forState:UIControlStateNormal];
	self.subkindButton.accessibilityIdentifier = @"subkind";
	[self.subkindButton addTarget:self action:@selector(subkindTapped:) forControlEvents:UIControlEventTouchUpInside];

	self.cutButton = [UIButton buttonWithType:UIButtonTypeSystem];
	self.cutButton.contentHorizontalAlignment = UIControlContentHorizontalAlignmentLeft;
	self.cutButton.titleLabel.font = [UIFont systemFontOfSize:17];
	[self.cutButton setTitleColor:OBAccentColor() forState:UIControlStateNormal];
	self.cutButton.accessibilityIdentifier = @"cut";
	[self.cutButton addTarget:self action:@selector(cutTapped:) forControlEvents:UIControlEventTouchUpInside];
	self.styleLabel = OBLabel(@"", 15, YES);
	self.styleLabel.accessibilityIdentifier = @"style_text";
	self.styleBox = [[UIStackView alloc] initWithArrangedSubviews:@[self.styleLabel]];
	self.styleBox.axis = UILayoutConstraintAxisVertical;
	self.styleBox.spacing = 6;

	UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:@[
		self.kindButton, self.subkindButton, self.cutButton, self.styleBox, self.photo, self.info, self.outfitWith, OBLabel(@"Cut-out", 17, YES), self.cutout, self.cutoutState, self.redoCutout,
		OBLabel(@"Status", 17, YES), self.status,
		OBRow(@[self.tagState, self.spinner, [UIView new], self.retag]), self.warning, self.form, self.save,
		[self deleteButton],
	]];
	stack.axis = UILayoutConstraintAxisVertical;
	stack.spacing = 14;
	stack.translatesAutoresizingMaskIntoConstraints = NO;
	[self.scroll addSubview:stack];
	[NSLayoutConstraint activateConstraints:@[
		[stack.topAnchor constraintEqualToAnchor:self.scroll.topAnchor constant:16],
		[stack.bottomAnchor constraintEqualToAnchor:self.scroll.bottomAnchor constant:-32],
		[stack.leadingAnchor constraintEqualToAnchor:self.scroll.leadingAnchor constant:16],
		[stack.widthAnchor constraintEqualToAnchor:self.scroll.widthAnchor constant:-32],
	]];
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(keyboard:)
			name:UIKeyboardWillChangeFrameNotification object:nil];
	[self show];
	// The subkind lists (GET /kinds): once here, they hide the subkind line on a kind that has none. The
	// same answer brings the cuts and style words.
	[[OBClient shared] subkinds:^(NSDictionary<NSString *, NSArray<NSString *> *> *lists, NSError *error) {
		if (lists) [self showSubkind];
		if (lists) [self showCutAndStyle];
	}];
}

- (void)dealloc { [NSNotificationCenter.defaultCenter removeObserver:self]; }

- (UIStepper *)stepper {
	UIStepper *s = [UIStepper new];
	s.minimumValue = 1;
	s.maximumValue = 5;
	s.value = 3;
	[s addTarget:self action:@selector(edited:) forControlEvents:UIControlEventValueChanged];
	return s;
}

- (void)keyboard:(NSNotification *)note {
	CGRect end = [self.view convertRect:[note.userInfo[UIKeyboardFrameEndUserInfoKey] CGRectValue] fromView:nil];
	CGFloat cover = MAX(0, CGRectGetMaxY(self.view.bounds) - end.origin.y - self.view.safeAreaInsets.bottom);
	self.scroll.contentInset = UIEdgeInsetsMake(0, 0, cover, 0);
	self.scroll.scrollIndicatorInsets = self.scroll.contentInset;
}

- (BOOL)textFieldShouldReturn:(UITextField *)textField {
	[textField resignFirstResponder];
	return YES;
}

- (void)viewDidAppear:(BOOL)animated {
	[super viewDidAppear:animated];
	[self watchTagging];
}

- (void)viewWillDisappear:(BOOL)animated {
	[super viewWillDisappear:animated];
	[self.poll invalidate];
	self.poll = nil;
}

- (void)reload {
	[[OBClient shared] item:self.item.itemID done:^(OBItem *item, NSError *error) {
		if (error) {
			[self showProblem:error];
			return;
		}
		[self hideProblem];
		self.item = item;
		[self show];
	}];
}

// Asks again every 3 s while Claude is tagging the photo.
- (void)watchTagging {
	if (self.item.isTagging && !self.poll && self.view.window) {
		self.poll = [NSTimer scheduledTimerWithTimeInterval:3 target:self selector:@selector(pollOnce)
				userInfo:nil repeats:YES];
	} else if (!self.item.isTagging) {
		[self.poll invalidate];
		self.poll = nil;
	}
}

- (void)pollOnce {
	[[OBClient shared] item:self.item.itemID done:^(OBItem *item, NSError *error) {
		if (!item) {
			// One lost answer is not worth covering the screen; three in a row (about 9 s) are.
			if (++self.pollFailures >= 3) {
				[self.poll invalidate];
				self.poll = nil;
				self.pollFailures = 0;
				[self showProblem:error]; // Try again reloads, and polling starts again
			}
			return;
		}
		self.pollFailures = 0;
		self.item = item;
		[self show];
	}];
}

static NSString *OBJoined(id list) {
	return [list isKindOfClass:NSArray.class] ? [list componentsJoinedByString:@", "] : @"";
}

static NSString *OBText(id v) { return [v isKindOfClass:NSString.class] ? v : @""; }

static NSArray *OBSplit(NSString *text) {
	NSMutableArray *out = [NSMutableArray array];
	for (NSString *part in [text componentsSeparatedByString:@","]) {
		NSString *word = [part stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet].lowercaseString;
		if (word.length) [out addObject:word];
	}
	return out;
}

static NSString *OBScaleText(NSDictionary *tags, NSString *key, NSString *low, NSString *high) {
	id v = tags[key];
	if (![v isKindOfClass:NSNumber.class]) return @"not set";
	return [NSString stringWithFormat:@"%@ (1 %@, %d %@)", v, low,
			[key isEqualToString:@"formality"] ? OB_FORMALITY_MAX : 5, high];
}

// Fills the screen from self.item. Tag fields the user is editing (touched, not saved) are left alone.
- (void)show {
	OBItem *it = self.item;
	self.title = it.name;
	NSString *added = it.created.length >= 10 ? [it.created substringToIndex:10] : @"?";
	NSString *by = [it.taggedBy isEqualToString:@"user"] ? @"tags edited by you" :
			[it.taggedBy isEqualToString:@"claude"] ? @"tagged by Claude" : @"not tagged yet";
	NSString *kind = it.kindIndex < 0 ? @"Needs a kind" : @(ob_kind_title(it.kindIndex));
	self.info.text = [NSString stringWithFormat:@"%@, added %@, %@", kind, added, by];
	[self showKind];
	[self showSubkind];
	[self showCutAndStyle];
	self.status.selectedSegmentIndex = it.statusIndex;
	[self showOutfitWith];
	[[OBClient shared] photoForItem:it thumbnail:NO done:^(UIImage *image) {
		if (image) self.photo.image = image;
	}];
	[self showCutout];

	self.tagState.text = @(ob_tag_status_title(it.tagStatus.UTF8String));
	if (it.isTagging) [self.spinner startAnimating];
	else [self.spinner stopAnimating];
	self.retag.hidden = it.isTagging;
	NSMutableArray *warnings = [NSMutableArray array];
	if (it.isTagging) [warnings addObject:@"Claude is looking at the photo. The tags appear here when it's done."];
	if ([it.tagStatus isEqualToString:@"failed"] && it.tagError.length)
		[warnings addObject:[@"Tagging failed: " stringByAppendingString:it.tagError]];
	if (it.seenKind)
		[warnings addObject:[NSString stringWithFormat:@"Claude sees %@ in this photo, not %@. Was it added as the "
				"wrong kind? If so, tap the kind at the top to change it.", it.seenKind, it.kind]];
	if (OBBadFit(it.tags[@"fit"]))
		[warnings addObject:[NSString stringWithFormat:@"This fits %@, so outfits leave it out when they can. "
				"If it doesn't fit any more, set its status to Retired.", it.tags[@"fit"]]];
	self.warning.text = [warnings componentsJoinedByString:@"\n"];
	self.warning.hidden = warnings.count == 0;

	NSDictionary *t = it.tags;
	BOOL empty = t.count == 0;
	self.form.hidden = empty && it.isTagging;
	self.save.hidden = self.form.hidden;
	if (![self.touched containsObject:@"main_color"]) self.mainColor.text = OBText(t[@"main_color"]);
	if (![self.touched containsObject:@"accent_colors"]) self.accents.text = OBJoined(t[@"accent_colors"]);
	if (![self.touched containsObject:@"pattern"]) self.pattern.text = OBText(t[@"pattern"]);
	if (![self.touched containsObject:@"neutral"]) self.neutral.on = [t[@"neutral"] boolValue];
	if (![self.touched containsObject:@"ok_in_rain"]) self.rain.on = [t[@"ok_in_rain"] boolValue];
	if (![self.touched containsObject:@"formality"]) {
		self.formality.value = [t[@"formality"] isKindOfClass:NSNumber.class] ? [t[@"formality"] doubleValue] : 5;
		self.formalityLabel.text = OBScaleText(t, @"formality", @"gym", @"black tie");
	}
	if (![self.touched containsObject:@"warmth"]) {
		self.warmth.value = [t[@"warmth"] isKindOfClass:NSNumber.class] ? [t[@"warmth"] doubleValue] : 3;
		self.warmthLabel.text = OBScaleText(t, @"warmth", @"light", @"heavy");
	}
	if (![self.touched containsObject:@"seasons"]) {
		NSArray *seasons = [t[@"seasons"] isKindOfClass:NSArray.class] ? t[@"seasons"] : @[];
		for (int i = 0; i < 4; i++) [self setSeason:i on:[seasons containsObject:OBSeasons[i]]];
	}
	if (![self.touched containsObject:@"vibes"]) self.vibes.text = OBJoined(t[@"vibes"]);
	for (NSArray *c in OBChoiceTags()) {
		if ([self.touched containsObject:c[0]]) continue;
		id v = t[c[0]];
		BOOL known = [v isKindOfClass:NSString.class] || [v isKindOfClass:NSNumber.class];
		[self setChoice:c[0] value:known ? v : NSNull.null];
	}
	if (![self.touched containsObject:@"material"]) self.material.text = OBText(t[@"material"]);
	if (![self.touched containsObject:@"print_text"]) self.printText.text = OBText(t[@"print_text"]);
	if (![self.touched containsObject:@"print_ok_for"]) self.printOkFor.text = OBJoined(t[@"print_ok_for"]);
	if (![self.touched containsObject:@"flags"]) self.flags.text = OBJoined(t[@"flags"]);
	if (![self.touched containsObject:@"damage"]) {
		NSArray *damage = [t[@"damage"] isKindOfClass:NSArray.class] ? t[@"damage"] : @[];
		for (NSUInteger i = 0; i < self.damageButtons.count; i++)
			[self setDamage:i on:[damage containsObject:OBDamages()[i]]];
		self.damageLabel.text = OBDamageText([self tickedDamage]);
	}
	NSString *alsoSlot = OBAlsoAsSlot(it.kind);
	self.alsoAsRow.hidden = alsoSlot == nil;
	self.alsoAsLabel.text = OBAlsoAsText(it.kind);
	if (![self.touched containsObject:@"also_as"])
		self.alsoAs.on = alsoSlot && [t[@"also_as"] isEqual:alsoSlot];
	NSArray *mine = [it.handTags sortedArrayUsingSelector:@selector(compare:)];
	self.handNote.text = mine.count ? [NSString stringWithFormat:@"Set by you, kept when tagged again: %@",
			[[mine componentsJoinedByString:@", "] stringByReplacingOccurrencesOfString:@"_" withString:@" "]] : @"";
	self.handNote.hidden = mine.count == 0;
	[self updateSave];
	[self watchTagging];
}

// The cut-out on its checkerboard, what is happening to it, and Redo cut-out (Make cut-out when there is none).
- (void)showCutout {
	OBItem *it = self.item;
	OBCutoutMaker *maker = [OBCutoutMaker shared];
	BOOL making = [maker isMaking:it.itemID];
	NSString *problem = [maker problemFor:it.itemID];
	[self.redoCutout setTitle:it.hasCutout ? @"Redo cut-out" : @"Make cut-out" forState:UIControlStateNormal];
	self.redoCutout.enabled = !making && it.kindIndex >= 0 && [OBCutoutMaker canMake];
	self.redoCutout.alpha = self.redoCutout.enabled ? 1 : 0.5;
	if (making) self.cutoutState.text = @"Making the cut-out...";
	else if (problem) self.cutoutState.text = [NSString stringWithFormat:@"The cut-out didn't work: %@. "
			"The item is fine; try Redo cut-out, or a clearer photo.", problem];
	else if (![OBCutoutMaker canMake]) self.cutoutState.text = @"Cut-outs need iOS 17 or later.";
	else if (it.kindIndex < 0) self.cutoutState.text = @"Set its kind first: the cut-out keeps only that piece.";
	else if (!it.hasCutout) self.cutoutState.text = @"No cut-out yet.";
	else self.cutoutState.text = @"Only the piece, on a see-through background.";
	self.cutout.hidden = !it.hasCutout;
	if (!it.hasCutout) {
		self.cutout.image = nil;
		return;
	}
	long itemID = it.itemID;
	[[OBClient shared] cutoutForItem:it done:^(UIImage *image) {
		if (self.item.itemID == itemID && image) self.cutout.image = image;
	}];
}

- (void)redoCutoutTapped {
	// The photo on screen is the item's full photo; until it has loaded, the maker fetches it.
	[[OBCutoutMaker shared] makeForItem:self.item photo:self.photo.image];
	[self showCutout];
}

- (void)cutoutChanged:(NSNotification *)note {
	if ([note.userInfo[@"id"] longValue] != self.item.itemID) return;
	OBItem *made = note.userInfo[@"item"];
	if (made) self.item.hasCutout = made.hasCutout; // only the cut-out changed; tags the user is editing stay
	[self showCutout];
}

// The kind line under the title: "Jacket", or "Pick its kind" for an item that needs one. A tap changes it.
- (void)showKind {
	OBItem *it = self.item;
	NSString *title = it.kindIndex < 0 ? @"Pick its kind" : @(ob_kind_title(it.kindIndex));
	[self.kindButton setTitle:title forState:UIControlStateNormal];
	self.kindButton.accessibilityLabel = it.kindIndex < 0 ? title : [@"Kind " stringByAppendingString:title];
}

// The kinds the user can pick, in the order the brief names them (shirt first: the usual fix is a jacket that is a
// shirt). The current one is ticked; a pick is saved at once.
- (void)kindTapped:(UIButton *)b {
	UIAlertController *sheet = [UIAlertController alertControllerWithTitle:@"What kind of item is this?"
			message:nil preferredStyle:UIAlertControllerStyleActionSheet];
	for (NSString *kind in @[@"shirt", @"pants", @"shoes", @"jacket", @"belt", @"watch"]) {
		int index = ob_kind_from_name(kind.UTF8String);
		BOOL now = index == self.item.kindIndex;
		NSString *title = @(ob_kind_title(index));
		if (now) title = [title stringByAppendingString:@" ✓"];
		[sheet addAction:[UIAlertAction actionWithTitle:title style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *action) { if (!now) [self saveKind:kind]; }]];
	}
	[sheet addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	sheet.popoverPresentationController.sourceView = b; // an iPad needs an anchor
	sheet.popoverPresentationController.sourceRect = b.bounds;
	[self presentViewController:sheet animated:YES completion:nil];
}

// PATCH {"kind": kind}: the kind is the user's from then on (server F56 keeps it through a Retag). The server clears a
// subkind the new kind lacks; should the reply still carry one, it is cleared here. Then the subkind pick
// opens for the new kind, so "a jacket that is a shirt" also says what sort of shirt. Tags the user is editing on
// the form stay unsaved, as with the subkind.
- (void)saveKind:(NSString *)kind {
	self.kindButton.enabled = NO;
	[[OBClient shared] changeKindOfItem:self.item.itemID to:kind done:^(OBItem *item, NSError *error) {
		self.kindButton.enabled = YES;
		if (error) {
			[self showError:error];
			return;
		}
		self.item = item;
		[self show];
		NSArray<NSString *> *words = [OBClient shared].cachedSubkinds[item.kind ?: @""];
		if (!item.subkind || !words || [words containsObject:item.subkind]) {
			[self subkindTapped:self.subkindButton];
			return;
		}
		NSMutableDictionary *tags = [item.tags mutableCopy];
		tags[@"subkind"] = NSNull.null; // a word of the old kind's list
		[[OBClient shared] changeItem:item.itemID fields:@{@"tags": tags} done:^(OBItem *cleared, NSError *error2) {
			if (error2) {
				[self showError:error2];
				return;
			}
			self.item = cleared;
			[self show];
			[self subkindTapped:self.subkindButton];
		}];
	}];
}

// The subkind under the title: "V-neck", or "Pick what sort of shirt" when it is not set. Hidden for an item
// that needs a kind, and for a kind with no subkinds in the server's list (belts, watches).
- (void)showSubkind {
	OBItem *it = self.item;
	// Until the lists come (or when GET /kinds fails) only a set subkind shows, so a belt never offers a pick.
	BOOL listed = [[OBClient shared].cachedSubkinds[it.kind ?: @""] count] > 0;
	self.subkindButton.hidden = it.kindIndex < 0 || !(listed || it.subkind);
	NSString *title = it.subkindTitle ?: [@"Pick what sort of " stringByAppendingString:it.kind ?: @"item"];
	[self.subkindButton setTitle:title forState:UIControlStateNormal];
	self.subkindButton.accessibilityLabel = it.subkind ? [@"Subkind " stringByAppendingString:title] : title;
}

// The subkind picker (F59): a full-screen list of the kind's subkinds (GET /kinds, F24a) with a search field,
// and Not set. A pick is saved at once, as the user's; Back changes nothing.
- (void)subkindTapped:(UIButton *)b {
	[[OBClient shared] subkinds:^(NSDictionary<NSString *, NSArray<NSString *> *> *lists, NSError *error) {
		if (error) {
			[self showError:error];
			return;
		}
		[self showSubkind];
		NSArray<NSString *> *words = lists[self.item.kind ?: @""];
		if (!words.count) return; // this kind has none
		OBTypePickerViewController *picker = [[OBTypePickerViewController alloc] initWithKind:self.item.kind
				subkinds:words current:self.item.subkind];
		__weak OBItemViewController *weak = self;
		// Picking the checked one saves too, as before: it makes Claude's word the user's, so a Tag again keeps it.
		picker.onPick = ^(NSString *word) { [weak saveSubkind:word]; };
		[self.navigationController pushViewController:picker animated:YES];
	}];
}

// PATCH the item's tags with this subkind (nil clears it: null, still his) and "subkind" in hand_tags, so a
// Tag again keeps it. Only the subkind changes: other tags the user is editing stay unsaved on the form.
- (void)saveSubkind:(NSString *)word {
	NSMutableDictionary *tags = [self.item.tags mutableCopy];
	tags[@"subkind"] = word ?: NSNull.null;
	self.subkindButton.enabled = NO;
	NSDictionary *fields = @{@"tags": tags, @"hand_tags": @[@"subkind"]};
	[[OBClient shared] changeItem:self.item.itemID fields:fields done:^(OBItem *item, NSError *error) {
		self.subkindButton.enabled = YES;
		if (error) {
			[self showError:error];
			return;
		}
		self.item = item;
		[self show];
	}];
}

// Under the subkind: the cut ("Slim cut", or "Pick the cut" when not set; hidden for a kind with no cuts, a
// belt or a watch, unless one is set), then "Style: casual, smart casual" and a pill per style word: the
// server's words (GET /kinds) and any other word the item has, so each can be cleared.
- (void)showCutAndStyle {
	OBItem *it = self.item;
	OBClient *client = [OBClient shared];
	BOOL cuts = [client.cachedCuts[it.kind ?: @""] count] > 0;
	self.cutButton.hidden = it.kindIndex < 0 || !(cuts || it.cut);
	NSString *cut = it.cut ? [OBSubkindTitle(it.cut) stringByAppendingString:@" cut"] : @"Pick the cut";
	[self.cutButton setTitle:cut forState:UIControlStateNormal];
	self.cutButton.accessibilityLabel = it.cut ? [@"Cut " stringByAppendingString:it.cut] : cut;

	NSArray<NSString *> *mine = it.styles;
	NSMutableArray<NSString *> *words = [(client.cachedStyles ?: @[]) mutableCopy];
	for (NSString *w in mine)
		if (![words containsObject:w]) [words addObject:w];
	self.styleBox.hidden = it.kindIndex < 0 || words.count == 0;
	NSMutableArray *shown = [NSMutableArray array];
	for (NSString *w in mine) [shown addObject:OBSubkindTitle(w).lowercaseString];
	self.styleLabel.text = shown.count ? [@"Style: " stringByAppendingString:[shown componentsJoinedByString:@", "]]
			: @"Style: none";
	if (![words isEqualToArray:self.styleWords ?: @[]]) [self makeStyleButtons:words];
	for (NSUInteger i = 0; i < self.styleButtons.count; i++) {
		UIButton *b = self.styleButtons[i];
		BOOL on = [mine containsObject:words[i]];
		b.selected = on;
		b.enabled = YES;
		b.backgroundColor = on ? OBAccentColor() : OBCardColor();
		[b setTitleColor:on ? OBOnAccentColor() : OBAccentColor() forState:UIControlStateNormal];
	}
}

// A small pill per style word, three to a row, under the style line (like the damage pills).
- (void)makeStyleButtons:(NSArray<NSString *> *)words {
	for (UIView *v in [self.styleBox.arrangedSubviews copy])
		if (v != self.styleLabel) [v removeFromSuperview];
	NSMutableArray *buttons = [NSMutableArray array];
	NSMutableArray *row = [NSMutableArray array];
	for (NSString *word in words) {
		UIButton *b = [UIButton buttonWithType:UIButtonTypeCustom];
		[b setTitle:OBSubkindTitle(word) forState:UIControlStateNormal];
		b.titleLabel.font = [UIFont systemFontOfSize:14];
		b.titleLabel.adjustsFontSizeToFitWidth = YES;
		b.titleLabel.minimumScaleFactor = 0.75;
		b.contentEdgeInsets = UIEdgeInsetsMake(6, 6, 6, 6);
		b.layer.cornerRadius = 15;
		b.layer.borderWidth = 1;
		b.layer.borderColor = OBAccentColor().CGColor;
		b.accessibilityLabel = [@"Style " stringByAppendingString:word];
		[b addTarget:self action:@selector(styleTapped:) forControlEvents:UIControlEventTouchUpInside];
		[buttons addObject:b];
		[row addObject:b];
		if (row.count == 3 || buttons.count == words.count) {
			while (row.count < 3) [row addObject:[UIView new]]; // the last row keeps the same pill width
			UIStackView *line = OBRow(row);
			line.distribution = UIStackViewDistributionFillEqually;
			line.spacing = 6;
			[self.styleBox addArrangedSubview:line];
			row = [NSMutableArray array];
		}
	}
	self.styleButtons = buttons;
	self.styleWords = [words copy];
}

// A tap ticks or clears the word and saves the item's style words at once, as the user's.
- (void)styleTapped:(UIButton *)b {
	NSUInteger i = [self.styleButtons indexOfObject:b];
	if (i == NSNotFound) return;
	NSString *word = self.styleWords[i];
	NSMutableArray *words = [self.item.styles mutableCopy];
	if ([words containsObject:word]) [words removeObject:word];
	else [words addObject:word];
	for (UIButton *one in self.styleButtons) one.enabled = NO; // one save at a time
	[self saveHandTag:@"style" value:words];
}

// A list of the kind's cuts (GET /kinds), and Not set. A pick is saved at once, as the user's.
- (void)cutTapped:(UIButton *)b {
	[[OBClient shared] subkinds:^(NSDictionary<NSString *, NSArray<NSString *> *> *lists, NSError *error) {
		if (error) {
			[self showError:error];
			return;
		}
		[self showCutAndStyle];
		NSArray<NSString *> *words = [OBClient shared].cachedCuts[self.item.kind ?: @""];
		UIAlertController *sheet = [UIAlertController alertControllerWithTitle:
				[NSString stringWithFormat:@"What cut is this %@?", self.item.kind] message:nil
				preferredStyle:UIAlertControllerStyleActionSheet];
		for (NSString *word in words) {
			BOOL now = [word isEqualToString:self.item.cut];
			NSString *title = now ? [OBSubkindTitle(word) stringByAppendingString:@" ✓"] : OBSubkindTitle(word);
			[sheet addAction:[UIAlertAction actionWithTitle:title style:UIAlertActionStyleDefault
					handler:^(UIAlertAction *action) { [self saveHandTag:@"cut" value:word]; }]];
		}
		[sheet addAction:[UIAlertAction actionWithTitle:@"Not set" style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *action) { [self saveHandTag:@"cut" value:nil]; }]];
		[sheet addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
		sheet.popoverPresentationController.sourceView = b; // an iPad needs an anchor
		sheet.popoverPresentationController.sourceRect = b.bounds;
		[self presentViewController:sheet animated:YES completion:nil];
	}];
}

// PATCH the item's tags with this one key changed (nil clears it: null, still his) and the key in hand_tags,
// so a Tag again keeps it; like saveSubkind:, other tags being edited on the form stay unsaved.
- (void)saveHandTag:(NSString *)key value:(id)value {
	NSMutableDictionary *tags = [self.item.tags mutableCopy] ?: [NSMutableDictionary dictionary];
	tags[key] = value ?: NSNull.null;
	self.cutButton.enabled = NO;
	NSDictionary *fields = @{@"tags": tags, @"hand_tags": @[key]};
	[[OBClient shared] changeItem:self.item.itemID fields:fields done:^(OBItem *item, NSError *error) {
		self.cutButton.enabled = YES;
		if (error) {
			[self showCutAndStyle]; // back to what the server has
			[self showError:error];
			return;
		}
		self.item = item;
		[self show];
	}];
}

- (void)setSeason:(int)i on:(BOOL)on {
	UIButton *b = self.seasonButtons[i];
	b.selected = on;
	b.backgroundColor = on ? OBAccentColor() : OBCardColor();
	[b setTitleColor:on ? OBOnAccentColor() : OBAccentColor() forState:UIControlStateNormal];
}

- (void)seasonTapped:(UIButton *)b {
	[self setSeason:(int)[self.seasonButtons indexOfObject:b] on:!b.selected];
	[self edited:b];
}

- (void)setChoice:(NSString *)key value:(id)value {
	self.choices[key] = value;
	[self.choiceButtons[key] setTitle:OBChoiceTitle(value) forState:UIControlStateNormal];
}

// A list of the choices for fit, print, sleeves or collar, and Not set (clears it).
- (void)choiceTapped:(UIButton *)b {
	NSString *key = b.accessibilityIdentifier;
	NSArray *c = nil;
	for (NSArray *one in OBChoiceTags())
		if ([one[0] isEqualToString:key]) c = one;
	UIAlertController *sheet = [UIAlertController alertControllerWithTitle:c[1] message:nil
			preferredStyle:UIAlertControllerStyleActionSheet];
	NSMutableArray *values = [c[2] mutableCopy];
	[values addObject:NSNull.null];
	for (id value in values) {
		[sheet addAction:[UIAlertAction actionWithTitle:OBChoiceTitle(value) style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *action) {
			[self setChoice:key value:value];
			[self edited:b];
		}]];
	}
	[sheet addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	sheet.popoverPresentationController.sourceView = b; // an iPad needs an anchor
	sheet.popoverPresentationController.sourceRect = b.bounds;
	[self presentViewController:sheet animated:YES completion:nil];
}

- (void)edited:(id)sender {
	NSString *named = [sender respondsToSelector:@selector(accessibilityIdentifier)] ?
			[sender accessibilityIdentifier] : nil;
	if (named.length) {
		[self.touched addObject:named];
		[self updateSave];
		return;
	}
	NSString *key = sender == self.mainColor ? @"main_color" : sender == self.accents ? @"accent_colors" :
			sender == self.pattern ? @"pattern" : sender == self.neutral ? @"neutral" :
			sender == self.rain ? @"ok_in_rain" : sender == self.formality ? @"formality" :
			sender == self.warmth ? @"warmth" : sender == self.vibes ? @"vibes" : @"seasons";
	[self.touched addObject:key];
	if (sender == self.formality)
		self.formalityLabel.text = OBScaleText(@{@"formality": @((int)self.formality.value)}, @"formality", @"gym", @"black tie");
	if (sender == self.warmth)
		self.warmthLabel.text = OBScaleText(@{@"warmth": @((int)self.warmth.value)}, @"warmth", @"light", @"heavy");
	[self updateSave];
}

- (void)updateSave {
	self.save.enabled = self.touched.count > 0;
	[self.save setTitle:self.touched.count ? @"Save tags" : @"Tags saved" forState:UIControlStateNormal];
}

// The whole tags object: the item's tags with the touched keys replaced.
- (NSDictionary *)editedTags {
	NSMutableDictionary *t = [self.item.tags mutableCopy];
	for (NSString *key in self.touched) {
		if ([key isEqualToString:@"main_color"] || [key isEqualToString:@"pattern"]) {
			UITextField *f = [key isEqualToString:@"main_color"] ? self.mainColor : self.pattern;
			NSString *v = [f.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet].lowercaseString;
			if (v.length) t[key] = v;
			else [t removeObjectForKey:key];
		} else if ([key isEqualToString:@"accent_colors"]) {
			t[key] = OBSplit(self.accents.text);
		} else if ([key isEqualToString:@"vibes"]) {
			t[key] = OBSplit(self.vibes.text);
		} else if ([key isEqualToString:@"neutral"]) {
			t[key] = @(self.neutral.on);
		} else if ([key isEqualToString:@"ok_in_rain"]) {
			t[key] = @(self.rain.on);
		} else if ([key isEqualToString:@"formality"]) {
			t[key] = @((int)self.formality.value);
		} else if ([key isEqualToString:@"warmth"]) {
			t[key] = @((int)self.warmth.value);
		} else if ([key isEqualToString:@"seasons"]) {
			NSMutableArray *on = [NSMutableArray array];
			for (int i = 0; i < 4; i++)
				if (self.seasonButtons[i].selected) [on addObject:OBSeasons[i]];
			t[key] = on;
		} else if (self.choiceButtons[key]) {
			t[key] = self.choices[key] ?: NSNull.null;
		} else if ([key isEqualToString:@"material"]) {
			NSString *v = [self.material.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet].lowercaseString;
			t[key] = v.length ? v : NSNull.null;
		} else if ([key isEqualToString:@"print_text"]) {
			t[key] = [self.printText.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
		} else if ([key isEqualToString:@"print_ok_for"]) {
			t[key] = OBSplit(self.printOkFor.text);
		} else if ([key isEqualToString:@"flags"]) {
			NSMutableArray *notes = [NSMutableArray array];
			for (NSString *part in [self.flags.text componentsSeparatedByString:@","]) {
				NSString *note = [part stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
				if (note.length) [notes addObject:note];
			}
			t[key] = notes;
		} else if ([key isEqualToString:@"damage"]) {
			t[key] = [self tickedDamage]; // [] clears it: The user says there is none
		} else if ([key isEqualToString:@"also_as"]) {
			NSString *slot = OBAlsoAsSlot(self.item.kind);
			t[key] = self.alsoAs.on && slot ? slot : NSNull.null; // off: null, still his, so a Retag keeps it off
		}
	}
	return t;
}

- (void)saveTags {
	[self.view endEditing:YES];
	NSDictionary *tags = [self editedTags];
	self.save.enabled = NO;
	[self.save setTitle:@"Saving..." forState:UIControlStateNormal];
	NSDictionary *fields = @{@"tags": tags, @"hand_tags": self.touched.allObjects}; // the user's: Tag again keeps them
	[[OBClient shared] changeItem:self.item.itemID fields:fields done:^(OBItem *item, NSError *error) {
		if (error) {
			[self updateSave];
			[self showError:error];
			return;
		}
		[self.touched removeAllObjects];
		self.item = item;
		[self show];
	}];
}

- (void)statusChanged {
	NSInteger picked = self.status.selectedSegmentIndex;
	NSString *status = @(ob_status_name((int)picked));
	[[OBClient shared] changeItem:self.item.itemID fields:@{@"status": status} done:^(OBItem *item, NSError *error) {
		if (error) {
			self.status.selectedSegmentIndex = self.item.statusIndex; // back to what the server has
			[self showError:error];
			return;
		}
		self.item.status = item.status;
		self.status.selectedSegmentIndex = self.item.statusIndex;
		[self showOutfitWith];
	}];
}

// "Make an outfit with this" shows only for a piece the server can build around (POST /outfits "with"): one
// with a kind, and available, not in the laundry, set aside or retired.
- (void)showOutfitWith {
	self.outfitWith.hidden = self.item.kindIndex < 0 || self.item.statusIndex != OB_AVAILABLE;
}

// Opens the Outfit tab's vibe picker with this piece chosen (OBOutfitViewController keeps it until cleared).
- (void)outfitWithTapped {
	[NSNotificationCenter.defaultCenter postNotificationName:OBOutfitWithPieceNotification object:self.item];
}

// The red "Delete item" button at the bottom: removes the item for good, after asking.
- (UIButton *)deleteButton {
	UIButton *b = [UIButton buttonWithType:UIButtonTypeSystem];
	[b setTitle:@"Delete item" forState:UIControlStateNormal];
	[b setTitleColor:OBWarningColor() forState:UIControlStateNormal];
	b.titleLabel.font = [UIFont systemFontOfSize:17];
	b.accessibilityIdentifier = @"delete_item";
	[b addTarget:self action:@selector(askDelete:) forControlEvents:UIControlEventTouchUpInside];
	return b;
}

- (void)askDelete:(UIButton *)button {
	NSString *kind = self.item.kind.length ? self.item.kind : @"item";
	BOOL plural = [kind isEqualToString:@"pants"] || [kind isEqualToString:@"shoes"];
	NSString *title = [NSString stringWithFormat:@"Delete %@ %@?", plural ? @"these" : @"this", kind];
	UIAlertController *a = [UIAlertController alertControllerWithTitle:title
			message:@"Its photo and tags are gone for good. To just hide it, retire it."
			preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"Delete" style:UIAlertActionStyleDestructive
			handler:^(UIAlertAction *action) { [self deleteItem:button]; }]];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

- (void)deleteItem:(UIButton *)button {
	button.enabled = NO;
	[button setTitle:@"Deleting..." forState:UIControlStateNormal];
	[[OBClient shared] deleteItem:self.item.itemID done:^(NSError *error) {
		if (error) { // the item stays; say what the server said
			button.enabled = YES;
			[button setTitle:@"Delete item" forState:UIControlStateNormal];
			[self showError:error];
			return;
		}
		[self.poll invalidate];
		self.poll = nil;
		[self.navigationController popViewControllerAnimated:YES]; // the closet already dropped it
	}];
}

- (void)retagItem {
	self.retag.enabled = NO;
	[[OBClient shared] retagItem:self.item.itemID done:^(OBItem *item, NSError *error) {
		self.retag.enabled = YES;
		if (error) {
			[self showError:error];
			return;
		}
		self.item = item;
		[self show];
	}];
}

@end
