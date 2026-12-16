// Settings: each kind's repeat window (GET/PATCH /settings): how many days after a piece is worn before the
// picker may pick it again, 0 to 365. A change is sent a moment after the last tap. Below, the closet server's
// health. A 'Past wears' row opens the list of recent wears, where one can be undone. A Theme row picks the
// app theme (Thrift Shop, Back Room, Linen).
#import "OBScreens.h"
#import "OBThemeCore.h"
#import "OBPastWearsViewController.h"

@interface OBSettingsViewController ()
@property (nonatomic, strong) NSArray<UIStepper *> *steppers; // one per kind, OB_JACKET first
@property (nonatomic, strong) NSArray<UILabel *> *labels;
@property (nonatomic, strong) UILabel *saved;
@property (nonatomic, strong) UILabel *server;
@property (nonatomic, strong) NSMutableDictionary<NSString *, NSNumber *> *pending;
@end

@implementation OBSettingsViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Settings";
	self.pending = [NSMutableDictionary dictionary];
	UILabel *heading = [UILabel new];
	heading.text = @"Repeat windows";
	heading.font = OBSerifFont(24);
	heading.textColor = OBInkColor();
	UILabel *explain = [UILabel new];
	explain.text = @"How many days after you wear a piece before Outfit Buddy picks it again. 0 means any day.";
	explain.numberOfLines = 0;
	explain.font = OBSerifItalicFont(15);
	explain.textColor = OBMutedColor();
	NSMutableArray *views = [NSMutableArray arrayWithArray:@[heading, explain]];
	NSMutableArray *steppers = [NSMutableArray array], *labels = [NSMutableArray array];
	int order[OB_KIND_COUNT] = {OB_SHIRT, OB_JACKET, OB_PANTS, OB_SHOES, OB_BELT, OB_WATCH};
	NSMutableArray *rows = [NSMutableArray array];
	for (int k = 0; k < OB_KIND_COUNT; k++) {
		UIStepper *s = [UIStepper new];
		s.minimumValue = 0;
		s.maximumValue = 365;
		s.enabled = NO;
		s.tag = k;
		[s addTarget:self action:@selector(changed:) forControlEvents:UIControlEventValueChanged];
		UILabel *l = [UILabel new];
		l.font = [UIFont systemFontOfSize:18];
		l.textColor = OBInkColor();
		l.text = [NSString stringWithFormat:@"%@: ...", @(ob_kind_section(k))];
		[steppers addObject:s];
		[labels addObject:l];
	}
	for (int i = 0; i < OB_KIND_COUNT; i++) {
		UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:@[labels[order[i]], steppers[order[i]]]];
		row.alignment = UIStackViewAlignmentCenter;
		[rows addObject:row];
	}
	[views addObjectsFromArray:rows];
	self.steppers = steppers;
	self.labels = labels;
	self.saved = [UILabel new];
	self.saved.font = [UIFont systemFontOfSize:15];
	self.saved.textColor = OBMutedColor();
	self.server = [UILabel new];
	self.server.numberOfLines = 0;
	self.server.font = [UIFont systemFontOfSize:15];
	self.server.textColor = OBMutedColor();
	UIView *pastWears = [self pastWearsRow];
	UILabel *themeHeading = OBHeading(@"Theme", 20);
	UIView *themes = [self themeRow];
	UIButton *address = OBPillButton(@"Server address", OBPillOutline);
	[address addTarget:self action:@selector(askAddress) forControlEvents:UIControlEventTouchUpInside];
	[views addObjectsFromArray:@[self.saved, pastWears, themeHeading, themes, self.server, address]];
	UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:views];
	stack.axis = UILayoutConstraintAxisVertical;
	stack.spacing = 16;
	[stack setCustomSpacing:32 afterView:rows.lastObject];
	[stack setCustomSpacing:24 afterView:pastWears];
	[stack setCustomSpacing:10 afterView:themeHeading];
	[stack setCustomSpacing:24 afterView:themes];
	stack.translatesAutoresizingMaskIntoConstraints = NO;
	// In a scroll view: with the Theme row the page can be taller than a small screen.
	UIScrollView *scroll = [UIScrollView new];
	scroll.alwaysBounceVertical = YES;
	scroll.translatesAutoresizingMaskIntoConstraints = NO;
	[scroll addSubview:stack];
	[self.view addSubview:scroll];
	UILayoutGuide *content = scroll.contentLayoutGuide, *frame = scroll.frameLayoutGuide;
	[NSLayoutConstraint activateConstraints:@[
		[scroll.topAnchor constraintEqualToAnchor:self.view.topAnchor],
		[scroll.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
		[scroll.leadingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.leadingAnchor],
		[scroll.trailingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.trailingAnchor],
		[stack.topAnchor constraintEqualToAnchor:content.topAnchor constant:20],
		[stack.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-20],
		[stack.leadingAnchor constraintEqualToAnchor:frame.leadingAnchor constant:20],
		[stack.trailingAnchor constraintEqualToAnchor:frame.trailingAnchor constant:-20],
		[content.widthAnchor constraintEqualToAnchor:frame.widthAnchor], // scrolls up and down only
	]];
}

// The 'Past wears' row: a card with a chevron that opens the Past wears list (OBPastWearsViewController).
- (UIView *)pastWearsRow {
	UIButton *b = [UIButton buttonWithType:UIButtonTypeSystem];
	OBStyleCard(b);
	b.contentHorizontalAlignment = UIControlContentHorizontalAlignmentFill;
	b.accessibilityLabel = @"Past wears";
	b.accessibilityHint = @"Undo wears from the last 60 days";
	UILabel *title = [UILabel new];
	title.text = @"Past wears";
	title.font = [UIFont systemFontOfSize:18];
	title.textColor = OBInkColor();
	UILabel *chevron = [UILabel new];
	chevron.text = @"›";
	chevron.font = [UIFont systemFontOfSize:24];
	chevron.textColor = OBMutedColor();
	UIStackView *line = [[UIStackView alloc] initWithArrangedSubviews:@[title, chevron]];
	line.alignment = UIStackViewAlignmentCenter;
	line.userInteractionEnabled = NO;
	line.translatesAutoresizingMaskIntoConstraints = NO;
	[b addSubview:line];
	[NSLayoutConstraint activateConstraints:@[
		[line.topAnchor constraintEqualToAnchor:b.topAnchor constant:12],
		[line.bottomAnchor constraintEqualToAnchor:b.bottomAnchor constant:-12],
		[line.leadingAnchor constraintEqualToAnchor:b.leadingAnchor constant:16],
		[line.trailingAnchor constraintEqualToAnchor:b.trailingAnchor constant:-16],
	]];
	[b addTarget:self action:@selector(openPastWears) forControlEvents:UIControlEventTouchUpInside];
	return b;
}

// The Theme row: one pill per app theme (OBThemeCore), the chosen one filled. A tap saves the choice on the
// phone and the app builds its screens again in the new colours (OBThemeSelect), coming back to Settings.
- (UIView *)themeRow {
	NSMutableArray *pills = [NSMutableArray array];
	for (int i = 0; i < ob_theme_count(); i++) {
		BOOL chosen = i == OBThemeCurrent();
		UIButton *b = OBPillButton(@(ob_theme_at(i)->title), chosen ? OBPillFilled : OBPillPlain);
		b.tag = i;
		b.accessibilityLabel = [NSString stringWithFormat:@"%s theme", ob_theme_at(i)->title];
		if (chosen) b.accessibilityTraits |= UIAccessibilityTraitSelected;
		[b addTarget:self action:@selector(pickTheme:) forControlEvents:UIControlEventTouchUpInside];
		[pills addObject:b];
	}
	UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:pills];
	row.distribution = UIStackViewDistributionFillEqually;
	row.spacing = 8;
	return row;
}

- (void)pickTheme:(UIButton *)b {
	OBThemeSelect(b.tag);
}

- (void)askAddress {
	__weak typeof(self) me = self;
	OBAskServerAddress(self, ^{ [me reload]; });
}

- (void)openPastWears {
	[self.navigationController pushViewController:[OBPastWearsViewController new] animated:YES];
}

- (void)reload {
	[[OBClient shared] settings:^(OBSettings *settings, NSError *error) {
		if (error) {
			[self showProblem:error];
			return;
		}
		[self hideProblem];
		for (int k = 0; k < OB_KIND_COUNT; k++) {
			NSNumber *days = settings.repeatDays[@(ob_kind_name(k))];
			self.steppers[k].enabled = days != nil;
			if (days && !self.pending[@(ob_kind_name(k))]) self.steppers[k].value = days.doubleValue;
			[self label:k days:days];
		}
	}];
	[[OBClient shared] health:^(NSDictionary *health, NSError *error) {
		NSString *where = [OBClient shared].baseURL.host;
		self.server.text = health ? [NSString stringWithFormat:@"Closet server on %@: version %@, %@ items.", where,
				health[@"version"], health[@"items"]] : [NSString stringWithFormat:@"Closet server on %@", where];
	}];
}

- (void)label:(int)k days:(NSNumber *)days {
	NSString *title = @(ob_kind_section(k));
	long n = days.longValue;
	self.labels[k].text = !days ? [NSString stringWithFormat:@"%@: not set", title] :
			n == 0 ? [NSString stringWithFormat:@"%@: any day", title] :
			[NSString stringWithFormat:@"%@: %ld day%@", title, n, n == 1 ? @"" : @"s"];
}

- (void)changed:(UIStepper *)s {
	int k = (int)s.tag;
	long days = (long)s.value;
	if (!ob_repeat_days_ok(days)) return;
	self.pending[@(ob_kind_name(k))] = @(days);
	[self label:k days:@(days)];
	self.saved.text = @"Saving...";
	[NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(send) object:nil];
	[self performSelector:@selector(send) withObject:nil afterDelay:0.8];
}

- (void)send {
	NSDictionary *days = [self.pending copy];
	[self.pending removeAllObjects];
	if (!days.count) return;
	[[OBClient shared] changeRepeatDays:days done:^(OBSettings *settings, NSError *error) {
		if (error) {
			self.saved.text = @"Not saved.";
			[self showError:error];
			[self reload]; // back to what the server has
			return;
		}
		self.saved.text = @"Saved.";
	}];
}

@end
