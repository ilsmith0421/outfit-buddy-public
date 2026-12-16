// Doesn't work (POST /outfits/ID/doesnt-work). First a form: which pieces (the jacket too when the outfit has
// one, or all of it), a reason chip, and words of the user's own (typed words with no chip are sent as Other). Then,
// while the server works (it picks the next outfit too), a spinner. Then what came back:
//   - changes made at once (a piece retired or unavailable, with Undo; a never-pair saved);
//   - each proposed rule (a tag change or a note) with Save and Edit: nothing proposed is saved until the user taps
//     Save (POST /rules/confirm);
//   - what was skipped.
// Show the next outfit hands the answer back to the Outfit tab.
#import "OBOutfitScreens.h"
#import <objc/runtime.h>

@interface OBDoesntWorkViewController () <UITextViewDelegate>
@property (nonatomic, strong) OBOutfit *outfit;
@property (nonatomic) BOOL showJacket;
@property (nonatomic) int pieces;  // 1 << OB_SHIRT ... or OB_PIECES_ALL
@property (nonatomic) int reason;  // OB_REASON_..., -1 for none
@property (nonatomic, strong) NSMutableArray<UIButton *> *pieceButtons, *reasonButtons;
@property (nonatomic, strong) UILabel *effect, *placeholder, *count;
@property (nonatomic, strong) UITextView *text;
@property (nonatomic, strong) UIScrollView *scroll;
@property (nonatomic, strong) UIStackView *stack;
@property (nonatomic, strong) OBFeedback *feedback;
@property (nonatomic, strong) NSTimer *clock;
@end

@implementation OBDoesntWorkViewController

- (instancetype)initWithOutfit:(OBOutfit *)outfit showJacket:(BOOL)showJacket {
	if ((self = [super init])) {
		_outfit = outfit;
		_showJacket = showJacket;
		_reason = -1;
	}
	return self;
}

static UILabel *OBDWLabel(NSString *text, CGFloat size, BOOL bold) {
	UILabel *l = [UILabel new];
	l.text = text;
	l.font = bold ? OBSerifFont(size) : [UIFont systemFontOfSize:size];
	l.textColor = bold ? OBInkColor() : OBMutedColor();
	l.numberOfLines = 0;
	return l;
}

static UIButton *OBChip(NSString *title) {
	UIButton *b = [UIButton buttonWithType:UIButtonTypeCustom];
	[b setTitle:title forState:UIControlStateNormal];
	b.titleLabel.font = [UIFont systemFontOfSize:16];
	b.titleLabel.adjustsFontSizeToFitWidth = YES;
	b.titleLabel.minimumScaleFactor = 0.7;
	b.contentEdgeInsets = UIEdgeInsetsMake(9, 6, 9, 6);
	b.layer.cornerRadius = 17;
	b.layer.borderWidth = 1.5;
	b.layer.borderColor = OBAccentColor().CGColor;
	return b;
}

static void OBChipOn(UIButton *b, BOOL on) {
	b.backgroundColor = on ? OBAccentColor() : OBCardColor();
	[b setTitleColor:on ? OBOnAccentColor() : OBAccentColor() forState:UIControlStateNormal];
}

// Lays buttons out in rows of perRow, equal widths.
static NSArray<UIStackView *> *OBRows(NSArray<UIView *> *views, NSUInteger perRow) {
	NSMutableArray *rows = [NSMutableArray array];
	for (NSUInteger i = 0; i < views.count; i += perRow) {
		NSMutableArray *row = [[views subarrayWithRange:NSMakeRange(i, MIN(perRow, views.count - i))] mutableCopy];
		while (row.count < perRow) [row addObject:[UIView new]];
		UIStackView *s = [[UIStackView alloc] initWithArrangedSubviews:row];
		s.spacing = 8;
		s.distribution = UIStackViewDistributionFillEqually;
		[rows addObject:s];
	}
	return rows;
}

- (void)viewDidLoad {
	[super viewDidLoad];
	self.view.backgroundColor = OBPaperColor();
	self.title = @"Doesn't work";
	self.navigationItem.leftBarButtonItem = [[UIBarButtonItem alloc]
			initWithBarButtonSystemItem:UIBarButtonSystemItemCancel target:self action:@selector(cancel)];
	self.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc] initWithTitle:@"Send"
			style:UIBarButtonItemStyleDone target:self action:@selector(send)];
	self.scroll = [[UIScrollView alloc] initWithFrame:self.view.bounds];
	self.scroll.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.scroll.keyboardDismissMode = UIScrollViewKeyboardDismissModeInteractive;
	self.scroll.alwaysBounceVertical = YES;
	[self.view addSubview:self.scroll];
	self.stack = [UIStackView new];
	self.stack.axis = UILayoutConstraintAxisVertical;
	self.stack.spacing = 12;
	self.stack.translatesAutoresizingMaskIntoConstraints = NO;
	[self.scroll addSubview:self.stack];
	[NSLayoutConstraint activateConstraints:@[
		[self.stack.topAnchor constraintEqualToAnchor:self.scroll.contentLayoutGuide.topAnchor constant:16],
		[self.stack.bottomAnchor constraintEqualToAnchor:self.scroll.contentLayoutGuide.bottomAnchor constant:-24],
		[self.stack.leadingAnchor constraintEqualToAnchor:self.scroll.contentLayoutGuide.leadingAnchor constant:16],
		[self.stack.trailingAnchor constraintEqualToAnchor:self.scroll.contentLayoutGuide.trailingAnchor constant:-16],
		[self.stack.widthAnchor constraintEqualToAnchor:self.scroll.frameLayoutGuide.widthAnchor constant:-32],
	]];
	[self buildForm];
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(keyboard:)
			name:UIKeyboardWillChangeFrameNotification object:nil];
}

- (void)dealloc {
	[self.clock invalidate];
	[NSNotificationCenter.defaultCenter removeObserver:self];
}

- (void)keyboard:(NSNotification *)n {
	CGRect end = [self.view convertRect:[n.userInfo[UIKeyboardFrameEndUserInfoKey] CGRectValue] fromView:nil];
	CGFloat cover = MAX(0, CGRectGetMaxY(self.view.bounds) - end.origin.y - self.view.safeAreaInsets.bottom);
	self.scroll.contentInset = UIEdgeInsetsMake(0, 0, cover, 0);
	if (cover > 0 && self.text.isFirstResponder)
		[self.scroll scrollRectToVisible:[self.scroll convertRect:self.text.bounds fromView:self.text] animated:YES];
}

- (void)clear {
	for (UIView *v in self.stack.arrangedSubviews) {
		[self.stack removeArrangedSubview:v];
		[v removeFromSuperview];
	}
}

#pragma mark The form

- (void)buildForm {
	[self.stack addArrangedSubview:OBDWLabel(@"Which pieces don't work?", 19, YES)];
	self.pieceButtons = [NSMutableArray array];
	int order[4];
	size_t n = ob_stack_order(self.outfit.hasJacket, YES, order); // the jacket can be named even when hidden
	for (size_t i = 0; i < n; i++) {
		OBItem *it = [self.outfit pieceOfKind:order[i]];
		UIButton *b = OBChip(it ? it.name : @(ob_kind_title(order[i])));
		b.tag = 1 << order[i];
		[self.pieceButtons addObject:b];
	}
	UIButton *all = OBChip(@"All of it");
	all.tag = OB_PIECES_ALL;
	[self.pieceButtons addObject:all];
	for (UIButton *b in self.pieceButtons) {
		[b addTarget:self action:@selector(pieceTapped:) forControlEvents:UIControlEventTouchUpInside];
		OBChipOn(b, NO);
	}
	for (UIStackView *row in OBRows(self.pieceButtons, 2)) [self.stack addArrangedSubview:row];

	[self.stack addArrangedSubview:OBDWLabel(@"Why?", 19, YES)];
	self.reasonButtons = [NSMutableArray array];
	for (int r = 0; r < OB_REASON_COUNT; r++) {
		UIButton *b = OBChip(@(ob_reason_title(r)));
		b.tag = r;
		[b addTarget:self action:@selector(reasonTapped:) forControlEvents:UIControlEventTouchUpInside];
		OBChipOn(b, NO);
		[self.reasonButtons addObject:b];
	}
	for (UIStackView *row in OBRows(self.reasonButtons, 3)) [self.stack addArrangedSubview:row];
	self.effect = OBDWLabel(@"", 14, NO);
	[self.stack addArrangedSubview:self.effect];

	[self.stack addArrangedSubview:OBDWLabel(@"Or say it in your own words", 19, YES)];
	self.text = [UITextView new];
	self.text.font = [UIFont systemFontOfSize:17];
	self.text.layer.borderWidth = 1;
	self.text.layer.borderColor = OBLineColor().CGColor;
	self.text.layer.cornerRadius = 12;
	self.text.backgroundColor = OBCardColor();
	self.text.textColor = OBInkColor();
	self.text.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	self.text.delegate = self;
	[self.text.heightAnchor constraintEqualToConstant:90].active = YES;
	self.placeholder = OBDWLabel(@"The blue and the green fight...", 17, NO);
	self.placeholder.textColor = OBMutedColor();
	self.placeholder.translatesAutoresizingMaskIntoConstraints = NO;
	[self.text addSubview:self.placeholder];
	[self.placeholder.topAnchor constraintEqualToAnchor:self.text.topAnchor constant:8].active = YES;
	[self.placeholder.leadingAnchor constraintEqualToAnchor:self.text.leadingAnchor constant:5].active = YES;
	[self.stack addArrangedSubview:self.text];
	self.count = OBDWLabel(@"", 13, NO);
	self.count.textAlignment = NSTextAlignmentRight;
	[self.stack addArrangedSubview:self.count];
	UIButton *send = OBWideButton(@"Send", OBAccentColor());
	[send addTarget:self action:@selector(send) forControlEvents:UIControlEventTouchUpInside];
	[self.stack addArrangedSubview:send];
	[self updateForm];
}

- (void)pieceTapped:(UIButton *)b {
	int bit = (int)b.tag;
	if (bit == OB_PIECES_ALL) self.pieces = (self.pieces & OB_PIECES_ALL) ? 0 : OB_PIECES_ALL;
	else self.pieces = (self.pieces & ~OB_PIECES_ALL) ^ bit;
	[self updateForm];
}

- (void)reasonTapped:(UIButton *)b {
	self.reason = self.reason == (int)b.tag ? -1 : (int)b.tag;
	[self updateForm];
}

- (void)textViewDidChange:(UITextView *)textView {
	[self updateForm];
}

- (NSString *)typed {
	return [self.text.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
}

- (void)updateForm {
	for (UIButton *b in self.pieceButtons) OBChipOn(b, (self.pieces & b.tag) != 0);
	for (UIButton *b in self.reasonButtons) OBChipOn(b, b.tag == self.reason);
	int r = ob_doesnt_work_reason(self.reason, self.typed.length);
	self.effect.text = r >= 0 ? @(ob_reason_effect(r)) : @"Choose a reason, or type one below.";
	self.placeholder.hidden = self.text.text.length > 0;
	NSUInteger len = self.typed.length;
	self.count.text = len ? [NSString stringWithFormat:@"%lu / %d", (unsigned long)len, OB_TEXT_MAX] : @"";
	self.count.textColor = len > OB_TEXT_MAX ? OBWarningColor() : OBMutedColor();
}

- (void)cancel {
	[self.view endEditing:YES];
	[self dismissViewControllerAnimated:YES completion:nil];
}

- (NSArray<NSString *> *)pieceNames {
	if (self.pieces & OB_PIECES_ALL) return @[@"all"];
	NSMutableArray *names = [NSMutableArray array];
	for (int k = 0; k < OB_KIND_COUNT; k++)
		if (self.pieces & (1 << k)) [names addObject:@(ob_kind_name(k))];
	return names;
}

- (void)send {
	if (self.feedback || self.clock) return;
	[self.view endEditing:YES];
	NSString *typed = self.typed;
	const char *problem = ob_doesnt_work_problem(self.pieces, self.outfit.hasJacket, self.reason, typed.length);
	if (problem) {
		UIAlertController *a = [UIAlertController alertControllerWithTitle:@(problem) message:nil
				preferredStyle:UIAlertControllerStyleAlert];
		[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
		[self presentViewController:a animated:YES completion:nil];
		return;
	}
	NSMutableDictionary *body = [@{@"pieces": self.pieceNames,
			@"reason": @(ob_reason_name(ob_doesnt_work_reason(self.reason, typed.length)))} mutableCopy];
	if (typed.length) body[@"text"] = typed;
	[self showSending];
	__weak OBDoesntWorkViewController *weak = self;
	[[OBClient shared] sendFeedback:@"doesnt-work" outfit:self.outfit.outfitID body:body
			done:^(OBFeedback *f, NSError *error) {
		[weak sent:f error:error];
	}];
}

#pragma mark Sending

- (void)showSending {
	self.navigationItem.rightBarButtonItem.enabled = NO;
	[self clear];
	UIActivityIndicatorView *spinner = [[UIActivityIndicatorView alloc]
			initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleWhiteLarge];
	spinner.color = OBAccentColor();
	[spinner startAnimating];
	UILabel *title = OBDWLabel(@"Sending...", 22, YES);
	title.textAlignment = NSTextAlignmentCenter;
	UILabel *time = OBDWLabel(@"0 s", 17, NO);
	time.textAlignment = NSTextAlignmentCenter;
	time.font = [UIFont monospacedDigitSystemFontOfSize:17 weight:UIFontWeightRegular];
	UILabel *note = OBDWLabel(@"Claude is also picking your next outfit. That takes 5-15 seconds, longer when it "
			"has to try again.", 15, NO);
	note.textAlignment = NSTextAlignmentCenter;
	for (UIView *v in @[[UIView new], spinner, title, time, note]) [self.stack addArrangedSubview:v];
	[self.stack.arrangedSubviews.firstObject.heightAnchor constraintEqualToConstant:80].active = YES;
	NSDate *started = [NSDate date];
	self.clock = [NSTimer scheduledTimerWithTimeInterval:1 repeats:YES block:^(NSTimer *t) {
		time.text = [NSString stringWithFormat:@"%.0f s", -[started timeIntervalSinceNow]];
	}];
}

- (void)sent:(OBFeedback *)f error:(NSError *)error {
	[self.clock invalidate];
	self.clock = nil;
	if (error) {
		// Back to the form as the user left it: pieces, reason and words.
		NSString *typed = self.text.text;
		[self clear];
		[self buildForm];
		self.text.text = typed;
		[self updateForm];
		self.navigationItem.rightBarButtonItem.enabled = YES;
		NSString *message = [OBClient messageFor:error];
		// A timeout may come after the server saved it (it saves, then picks the next outfit).
		if ([error.domain isEqualToString:NSURLErrorDomain] && error.code == NSURLErrorTimedOut)
			message = @"The closet server took too long to answer. It may have saved this already: check Rules "
					"and your closet before sending it again.";
		UIAlertController *a = [UIAlertController alertControllerWithTitle:[OBClient titleFor:error]
				message:message preferredStyle:UIAlertControllerStyleAlert];
		[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
		[self presentViewController:a animated:YES completion:nil];
		return;
	}
	self.feedback = f;
	[self showAnswer];
}

#pragma mark The answer

- (NSString *)nameOfItem:(id)itemID {
	if (![itemID isKindOfClass:NSNumber.class]) return @"A piece";
	for (OBItem *it in self.outfit.pieces.allValues)
		if (it.itemID == [itemID longValue]) return it.name;
	return [NSString stringWithFormat:@"Item %@", itemID];
}

- (NSString *)describeRule:(NSDictionary *)rule {
	NSArray *items = [rule[@"items"] isKindOfClass:NSArray.class] ? rule[@"items"] : @[];
	NSMutableArray *names = [NSMutableArray array];
	for (id n in items) [names addObject:[self nameOfItem:n]];
	return [NSString stringWithFormat:@"Never pair %@", [names componentsJoinedByString:@" + "]];
}

// A proposal in words: "Navy shirt: Formality 3 to 4 (it is dressier than tagged)", or the note.
- (NSString *)describeProposal:(NSDictionary *)p {
	NSString *type = p[@"type"];
	if ([type isEqualToString:@"note"]) return [NSString stringWithFormat:@"Note: “%@”", p[@"text"] ?: @""];
	if ([type isEqualToString:@"tag_change"]) {
		char buf[128];
		NSString *tag = [p[@"tag"] isKindOfClass:NSString.class] ? p[@"tag"] : @"";
		if (ob_tag_change_line(buf, sizeof buf, tag.UTF8String, [p[@"from"] intValue], [p[@"to"] intValue]) > 0)
			return [NSString stringWithFormat:@"%@: %s", [self nameOfItem:p[@"item"]], buf];
	}
	if ([type isEqualToString:@"never_pair"]) return [self describeRule:p];
	if ([type isEqualToString:@"status"])
		return [NSString stringWithFormat:@"Mark %@ %@", [self nameOfItem:p[@"item"]], p[@"status"]];
	return @"A change";
}

- (void)showAnswer {
	[self clear];
	self.title = @"Got it";
	self.navigationItem.leftBarButtonItem = nil;
	self.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc] initWithTitle:@"Next outfit"
			style:UIBarButtonItemStyleDone target:self action:@selector(finish)];
	OBFeedback *f = self.feedback;
	if (f.understood.length)
		[self.stack addArrangedSubview:OBDWLabel([NSString stringWithFormat:@"Claude understood: %@", f.understood], 16, NO)];

	if (f.applied.count) [self.stack addArrangedSubview:OBDWLabel(@"Done now", 19, YES)];
	for (NSDictionary *a in f.applied) [self.stack addArrangedSubview:[self appliedRow:a]];

	if (f.proposed.count) {
		[self.stack addArrangedSubview:OBDWLabel(@"Save this rule?", 19, YES)];
		[self.stack addArrangedSubview:OBDWLabel(@"Nothing here is saved until you tap Save.", 14, NO)];
	}
	for (NSUInteger i = 0; i < f.proposed.count; i++) [self.stack addArrangedSubview:[self proposalRow:i]];

	if (f.skipped.count) [self.stack addArrangedSubview:OBDWLabel(@"Not done", 19, YES)];
	for (NSString *s in f.skipped) [self.stack addArrangedSubview:OBDWLabel(s, 15, NO)];
	if (!f.applied.count && !f.proposed.count && !f.skipped.count)
		[self.stack addArrangedSubview:OBDWLabel(@"Saved. Claude will keep it in mind.", 17, NO)];

	UIButton *next = OBWideButton(f.pick ? @"Show the next outfit" : @"Back to the outfit", OBAccentColor());
	[next addTarget:self action:@selector(finish) forControlEvents:UIControlEventTouchUpInside];
	[self.stack addArrangedSubview:next];
}

- (UIStackView *)rowWithText:(NSString *)text buttons:(NSArray<UIButton *> *)buttons {
	UILabel *l = OBDWLabel(text, 16, NO);
	l.textColor = OBInkColor();
	UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:[@[l] arrayByAddingObjectsFromArray:buttons]];
	row.spacing = 8;
	row.alignment = UIStackViewAlignmentCenter;
	for (UIButton *b in buttons) [b setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
	return row;
}

- (UIButton *)smallButton:(NSString *)title {
	UIButton *b = [UIButton buttonWithType:UIButtonTypeSystem];
	[b setTitle:title forState:UIControlStateNormal];
	b.titleLabel.font = [UIFont boldSystemFontOfSize:16];
	return b;
}

- (UIView *)appliedRow:(NSDictionary *)a {
	if ([a[@"type"] isEqualToString:@"never_pair"]) {
		NSDictionary *rule = [a[@"rule"] isKindOfClass:NSDictionary.class] ? a[@"rule"] : @{};
		NSString *text = [self describeRule:rule];
		return [self rowWithText:[text stringByAppendingString:[a[@"already"] boolValue] || [rule[@"already"] boolValue]
				? @" (was already saved)" : @": saved"] buttons:@[]];
	}
	OBItem *item = [OBItem itemWithJSON:a[@"item"]];
	NSString *text = [NSString stringWithFormat:@"%@ is now %@", item.name ?: @"A piece",
			item ? @(ob_status_title(item.statusIndex)).lowercaseString : @"changed"];
	NSDictionary *undo = [a[@"undo"] isKindOfClass:NSDictionary.class] ? a[@"undo"] : nil;
	if (!undo) return [self rowWithText:text buttons:@[]];
	UIButton *b = [self smallButton:@"Undo"];
	UIStackView *row = [self rowWithText:text buttons:@[b]];
	__weak OBDoesntWorkViewController *weak = self;
	__weak UIButton *weakB = b;
	__weak UILabel *label = row.arrangedSubviews.firstObject;
	[b addTarget:self action:@selector(runAction:) forControlEvents:UIControlEventTouchUpInside];
	[self setAction:^{
		weakB.enabled = NO;
		[[OBClient shared] sendUndo:undo done:^(NSError *error) {
			if (error) {
				weakB.enabled = YES;
				[weak showError:error];
				return;
			}
			[weakB setTitle:@"Undone" forState:UIControlStateNormal];
			label.text = [NSString stringWithFormat:@"%@ is back to %@", item.name ?: @"The piece",
					a[@"was"] ?: @"how it was"];
		}];
	} on:b];
	return row;
}

- (UIView *)proposalRow:(NSUInteger)index {
	NSDictionary *p = self.feedback.proposed[index];
	UIButton *save = [self smallButton:@"Save"], *edit = [self smallButton:@"Edit"];
	BOOL editable = [p[@"type"] isEqualToString:@"note"] || [p[@"type"] isEqualToString:@"tag_change"];
	UIStackView *row = [self rowWithText:[self describeProposal:p] buttons:editable ? @[edit, save] : @[save]];
	__weak OBDoesntWorkViewController *weak = self;
	__weak UIStackView *weakRow = row;
	[save addTarget:self action:@selector(runAction:) forControlEvents:UIControlEventTouchUpInside];
	[self setAction:^{ [weak confirm:index row:weakRow]; } on:save];
	if (editable) {
		[edit addTarget:self action:@selector(runAction:) forControlEvents:UIControlEventTouchUpInside];
		[self setAction:^{ [weak edit:index row:weakRow]; } on:edit];
	}
	return row;
}

// Buttons keep their block as an associated action (the iOS 12 SDK has no UIAction).
static char OBActionKey;
- (void)setAction:(void (^)(void))action on:(UIButton *)b {
	objc_setAssociatedObject(b, &OBActionKey, action, OBJC_ASSOCIATION_COPY_NONATOMIC);
}
- (void)runAction:(UIButton *)b {
	void (^action)(void) = objc_getAssociatedObject(b, &OBActionKey);
	if (action) action();
}

- (void)edit:(NSUInteger)index row:(UIStackView *)row {
	NSDictionary *p = self.feedback.proposed[index];
	__weak OBDoesntWorkViewController *weak = self;
	if ([p[@"type"] isEqualToString:@"note"]) {
		UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Edit the note" message:nil
				preferredStyle:UIAlertControllerStyleAlert];
		[a addTextFieldWithConfigurationHandler:^(UITextField *field) {
			field.text = [p[@"text"] isKindOfClass:NSString.class] ? p[@"text"] : @"";
			field.autocapitalizationType = UITextAutocapitalizationTypeSentences;
			field.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
		}];
		[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
		[a addAction:[UIAlertAction actionWithTitle:@"Save" style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
			NSString *text = [a.textFields.firstObject.text
					stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
			if (!text.length) return;
			if (text.length > OB_NOTE_MAX) {
				[weak showError:[NSError errorWithDomain:OBServerErrorDomain code:400 userInfo:@{
					NSLocalizedDescriptionKey: @"A note can be at most 300 characters. Make it shorter and save again."}]];
				return;
			}
			[weak replace:index with:@{@"type": @"note", @"text": text} row:row];
			[weak confirm:index row:row];
		}]];
		[self presentViewController:a animated:YES completion:nil];
		return;
	}
	// A tag change: pick the value to set, 1 to 10 for formality, 1 to 5 for warmth.
	UIAlertController *a = [UIAlertController alertControllerWithTitle:[self describeProposal:p]
			message:@"Set it to" preferredStyle:UIAlertControllerStyleActionSheet];
	int high = [p[@"tag"] isEqual:@"formality"] ? 10 : 5;
	for (int v = 1; v <= high; v++)
		[a addAction:[UIAlertAction actionWithTitle:[NSString stringWithFormat:@"%d", v] style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *x) {
			NSMutableDictionary *changed = [p mutableCopy];
			changed[@"to"] = @(v);
			[weak replace:index with:changed row:row];
			[weak confirm:index row:row];
		}]];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	a.popoverPresentationController.sourceView = row;
	[self presentViewController:a animated:YES completion:nil];
}

- (void)replace:(NSUInteger)index with:(NSDictionary *)proposal row:(UIStackView *)row {
	NSMutableArray *proposed = [self.feedback.proposed mutableCopy];
	proposed[index] = proposal;
	self.feedback.proposed = proposed;
	((UILabel *)row.arrangedSubviews.firstObject).text = [self describeProposal:proposal];
}

- (void)confirm:(NSUInteger)index row:(UIStackView *)row {
	NSDictionary *p = self.feedback.proposed[index];
	for (UIView *v in row.arrangedSubviews)
		if ([v isKindOfClass:UIButton.class]) ((UIButton *)v).enabled = NO;
	__weak OBDoesntWorkViewController *weak = self;
	[[OBClient shared] confirmProposal:p done:^(NSDictionary *answer, NSError *error) {
		if (error) {
			for (UIView *v in row.arrangedSubviews)
				if ([v isKindOfClass:UIButton.class]) ((UIButton *)v).enabled = YES;
			[weak showError:error];
			return;
		}
		for (UIView *v in [row.arrangedSubviews copy])
			if ([v isKindOfClass:UIButton.class]) {
				[row removeArrangedSubview:v];
				[v removeFromSuperview];
			}
		UILabel *done = OBDWLabel([answer[@"already"] boolValue] ? @"Already saved" : @"Saved ✓", 16, YES);
		done.textColor = OBAccentColor();
		[done setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
		[row addArrangedSubview:done];
	}];
}

- (void)showError:(NSError *)error {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:[OBClient titleFor:error]
			message:[OBClient messageFor:error] preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

- (void)finish {
	OBFeedback *f = self.feedback;
	void (^onDone)(OBFeedback *) = self.onDone;
	[self dismissViewControllerAnimated:YES completion:^{
		if (onDone && f) onDone(f);
	}];
}

@end
