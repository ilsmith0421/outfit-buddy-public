// The Rules screen (GET /rules): never-pairs and notes, oldest first. Tap a note to edit its words, or a
// never-pair to swap one of its pieces for another of the same kind (PATCH /rules/ID). Swipe to delete
// (DELETE /rules/ID). The + button adds a note or a never-pair with no outfit rated (POST /rules/confirm).
// Opened from the Outfit tab's Rules button.
#import "OBOutfitScreens.h"
#import "OBPixelArt.h"

@interface OBRulesViewController () <UITableViewDataSource, UITableViewDelegate>
@property (nonatomic, strong) UITableView *table;
@property (nonatomic, strong) UILabel *empty;
@property (nonatomic, strong) NSMutableArray<OBRule *> *rules;
@end

@implementation OBRulesViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Rules";
	self.rules = [NSMutableArray array];
	self.table = [[UITableView alloc] initWithFrame:self.view.bounds style:UITableViewStylePlain];
	self.table.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.table.dataSource = self;
	self.table.delegate = self;
	self.table.estimatedRowHeight = 60;
	self.table.rowHeight = UITableViewAutomaticDimension;
	self.table.tableFooterView = [UIView new];
	[self.view addSubview:self.table];
	self.empty = OBEmptySpotLabel(@"No rules yet.\nTap + to add one, or Doesn't work on an outfit.", @"magnifier");
	self.empty.hidden = YES;
	self.table.backgroundView = self.empty;
	UIRefreshControl *refresh = [UIRefreshControl new];
	[refresh addTarget:self action:@selector(reload) forControlEvents:UIControlEventValueChanged];
	self.table.refreshControl = refresh;
	self.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc]
			initWithBarButtonSystemItem:UIBarButtonSystemItemAdd target:self action:@selector(addTapped:)];
}

// The + button: a rule with no outfit rated, a note in the user's words or a never-pair of two pieces.
- (void)addTapped:(UIBarButtonItem *)button {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Add a rule" message:nil
			preferredStyle:UIAlertControllerStyleActionSheet];
	__weak OBRulesViewController *weak = self;
	[a addAction:[UIAlertAction actionWithTitle:@"New rule" style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
		[weak newNote:@""];
	}]];
	[a addAction:[UIAlertAction actionWithTitle:@"Never pair two pieces" style:UIAlertActionStyleDefault
			handler:^(UIAlertAction *x) { [weak newPair]; }]];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	a.popoverPresentationController.barButtonItem = button;
	[self presentViewController:a animated:YES completion:nil];
}

// A new note: Save sends POST /rules/confirm {type: note, text}, then the list reloads (the new rule is last).
- (void)newNote:(NSString *)draft {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"New rule"
			message:@"In your own words, at most 300 characters." preferredStyle:UIAlertControllerStyleAlert];
	[a addTextFieldWithConfigurationHandler:^(UITextField *field) {
		field.text = draft;
		field.placeholder = @"No shorts to church";
		field.autocapitalizationType = UITextAutocapitalizationTypeSentences;
		field.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	}];
	__weak OBRulesViewController *weak = self;
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	[a addAction:[UIAlertAction actionWithTitle:@"Save" style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
		// Spaces tidied and characters counted as the server does (runs of spaces as one, an emoji as one).
		NSArray *words = [a.textFields.firstObject.text
				componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
		NSString *text = [[words filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"length > 0"]]
				componentsJoinedByString:@" "];
		if (!text.length) return;
		if ([text lengthOfBytesUsingEncoding:NSUTF32StringEncoding] / 4 > OB_NOTE_MAX) {
			UIAlertController *e = [UIAlertController alertControllerWithTitle:@"Too long"
					message:@"A rule can be at most 300 characters. Make it shorter and save again."
					preferredStyle:UIAlertControllerStyleAlert];
			[e addAction:[UIAlertAction actionWithTitle:@"Edit" style:UIAlertActionStyleDefault
					handler:^(UIAlertAction *y) { [weak newNote:text]; }]];
			[weak presentViewController:e animated:YES completion:nil];
			return;
		}
		[[OBClient shared] addNoteRule:text done:^(NSDictionary *answer, NSError *error) {
			if (error) [weak showError:error];
			else [weak reload];
		}];
	}]];
	[self presentViewController:a animated:YES completion:nil];
}

// A new never-pair: pick the first piece (its kind, then the piece), then the second, then POST /rules/confirm
// {type: never_pair, items}. Retired pieces are left out.
- (void)newPair {
	__weak OBRulesViewController *weak = self;
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) {
			[weak showError:error];
			return;
		}
		[weak pickPiece:@"Never pair" items:items except:nil done:^(OBItem *first) {
			[weak pickPiece:[NSString stringWithFormat:@"Never pair %@ with", first.name] items:items except:first
					done:^(OBItem *second) {
				[[OBClient shared] addNeverPair:first.itemID with:second.itemID
						done:^(NSDictionary *answer, NSError *error) {
					if (error) {
						[weak showError:error];
						return;
					}
					[weak reload];
					NSDictionary *rule = [answer[@"rule"] isKindOfClass:NSDictionary.class] ? answer[@"rule"] : @{};
					if ([answer[@"already"] boolValue] || [rule[@"already"] boolValue]) {
						UIAlertController *e = [UIAlertController alertControllerWithTitle:@"Already a rule"
								message:[NSString stringWithFormat:@"%@ and %@ are already never paired.",
										first.name, second.name] preferredStyle:UIAlertControllerStyleAlert];
						[e addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleDefault handler:nil]];
						[weak presentViewController:e animated:YES completion:nil];
					}
				}];
			}];
		}];
	}];
}

- (void)pickPiece:(NSString *)title items:(NSArray<OBItem *> *)items except:(OBItem *)except
		done:(void (^)(OBItem *piece))done {
	NSMutableArray<OBItem *> *usable = [NSMutableArray array];
	for (OBItem *it in items)
		if (it.statusIndex != OB_RETIRED && it.itemID != except.itemID) [usable addObject:it];
	if (!usable.count) {
		[self showError:[NSError errorWithDomain:OBServerErrorDomain code:400 userInfo:@{
			NSLocalizedDescriptionKey: @"There are not two pieces in the closet to pair. Add some on the Closet tab."}]];
		return;
	}
	UIAlertController *a = [UIAlertController alertControllerWithTitle:title message:@"Which kind of piece?"
			preferredStyle:UIAlertControllerStyleActionSheet];
	__weak OBRulesViewController *weak = self;
	for (int k = 0; k < OB_KIND_COUNT; k++) {
		NSMutableArray<OBItem *> *ofKind = [NSMutableArray array];
		for (OBItem *it in usable)
			if (it.kindIndex == k) [ofKind addObject:it];
		if (!ofKind.count) continue;
		[a addAction:[UIAlertAction actionWithTitle:@(ob_kind_title(k)) style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *x) { [weak pickPiece:title of:ofKind done:done]; }]];
	}
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	a.popoverPresentationController.barButtonItem = self.navigationItem.rightBarButtonItem;
	[self presentViewController:a animated:YES completion:nil];
}

- (void)pickPiece:(NSString *)title of:(NSArray<OBItem *> *)pieces done:(void (^)(OBItem *piece))done {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:title message:nil
			preferredStyle:UIAlertControllerStyleActionSheet];
	for (OBItem *it in pieces)
		[a addAction:[UIAlertAction actionWithTitle:it.name style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *x) { done(it); }]];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	a.popoverPresentationController.barButtonItem = self.navigationItem.rightBarButtonItem;
	[self presentViewController:a animated:YES completion:nil];
}

- (void)reload {
	__weak OBRulesViewController *weak = self;
	[[OBClient shared] rules:^(NSArray<OBRule *> *rules, NSError *error) {
		[weak.table.refreshControl endRefreshing];
		if (error) {
			[weak showProblem:error];
			return;
		}
		[weak hideProblem];
		[weak.rules setArray:rules];
		weak.empty.hidden = rules.count > 0;
		[weak.table reloadData];
	}];
}

- (NSInteger)tableView:(UITableView *)tv numberOfRowsInSection:(NSInteger)section {
	return self.rules.count;
}

static NSString *OBReasonWords(NSString *reason) {
	int r = ob_reason_from_name(reason.UTF8String);
	return r >= 0 ? [NSString stringWithFormat:@"Never pair, from “%s”", ob_reason_title(r)] : @"Never pair";
}

- (UITableViewCell *)tableView:(UITableView *)tv cellForRowAtIndexPath:(NSIndexPath *)ip {
	UITableViewCell *cell = [tv dequeueReusableCellWithIdentifier:@"rule"];
	if (!cell) cell = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"rule"];
	OBRule *rule = self.rules[ip.row];
	cell.textLabel.numberOfLines = 0;
	cell.textLabel.textColor = OBInkColor();
	cell.textLabel.text = rule.isNote ? rule.text : [rule.line substringFromIndex:@"Never pair: ".length];
	cell.detailTextLabel.text = rule.isNote ? @"Note" : OBReasonWords(rule.reason);
	cell.detailTextLabel.textColor = OBMutedColor();
	cell.accessoryType = UITableViewCellAccessoryDisclosureIndicator;
	return cell;
}

- (void)tableView:(UITableView *)tv commitEditingStyle:(UITableViewCellEditingStyle)style
		forRowAtIndexPath:(NSIndexPath *)ip {
	if (style != UITableViewCellEditingStyleDelete) return;
	OBRule *rule = self.rules[ip.row];
	__weak OBRulesViewController *weak = self;
	[[OBClient shared] deleteRule:rule.ruleID done:^(NSError *error) {
		if (error) {
			[weak showError:error];
			return;
		}
		NSUInteger row = [weak.rules indexOfObject:rule];
		if (row == NSNotFound) return;
		[weak.rules removeObjectAtIndex:row];
		[weak.table deleteRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:row inSection:0]]
				withRowAnimation:UITableViewRowAnimationAutomatic];
		weak.empty.hidden = weak.rules.count > 0;
	}];
}

- (void)tableView:(UITableView *)tv didSelectRowAtIndexPath:(NSIndexPath *)ip {
	[tv deselectRowAtIndexPath:ip animated:YES];
	OBRule *rule = self.rules[ip.row];
	if (rule.isNote) [self editNote:rule];
	else [self editPair:rule cell:[tv cellForRowAtIndexPath:ip]];
}

- (void)save:(OBRule *)rule fields:(NSDictionary *)fields {
	__weak OBRulesViewController *weak = self;
	[[OBClient shared] changeRule:rule.ruleID fields:fields done:^(OBRule *changed, NSError *error) {
		if (error) {
			[weak showError:error];
			return;
		}
		NSUInteger row = [weak.rules indexOfObject:rule];
		if (row == NSNotFound) return;
		weak.rules[row] = changed;
		[weak.table reloadRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:row inSection:0]]
				withRowAnimation:UITableViewRowAnimationAutomatic];
	}];
}

- (void)editNote:(OBRule *)rule {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Edit the note" message:nil
			preferredStyle:UIAlertControllerStyleAlert];
	[a addTextFieldWithConfigurationHandler:^(UITextField *field) {
		field.text = rule.text;
		field.autocapitalizationType = UITextAutocapitalizationTypeSentences;
		field.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	}];
	__weak OBRulesViewController *weak = self;
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	[a addAction:[UIAlertAction actionWithTitle:@"Save" style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
		NSString *text = [a.textFields.firstObject.text
				stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
		if (text.length > OB_NOTE_MAX) {
			[weak showError:[NSError errorWithDomain:OBServerErrorDomain code:400 userInfo:@{
				NSLocalizedDescriptionKey: @"A note can be at most 300 characters. Make it shorter and save again."}]];
			return;
		}
		if (text.length && ![text isEqualToString:rule.text]) [weak save:rule fields:@{@"text": text}];
	}]];
	[self presentViewController:a animated:YES completion:nil];
}

// A never-pair: choose which piece to swap, then the piece to put in its place (same kind, not retired).
- (void)editPair:(OBRule *)rule cell:(UIView *)cell {
	if (rule.items.count != 2) return;
	__weak OBRulesViewController *weak = self;
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) {
			[weak showError:error];
			return;
		}
		UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Swap which piece?"
				message:[rule line] preferredStyle:UIAlertControllerStyleActionSheet];
		for (NSUInteger i = 0; i < 2; i++) {
			OBItem *piece = nil;
			for (OBItem *it in items)
				if (it.itemID == rule.items[i].longValue) piece = it;
			NSString *title = piece ? piece.name : [NSString stringWithFormat:@"Item %@ (gone)", rule.items[i]];
			[a addAction:[UIAlertAction actionWithTitle:title style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
				[weak swap:i of:rule kind:piece.kind items:items cell:cell];
			}]];
		}
		[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
		a.popoverPresentationController.sourceView = cell;
		[weak presentViewController:a animated:YES completion:nil];
	}];
}

- (void)swap:(NSUInteger)index of:(OBRule *)rule kind:(NSString *)kind items:(NSArray<OBItem *> *)items
		cell:(UIView *)cell {
	long other = rule.items[1 - index].longValue;
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Never pair with" message:nil
			preferredStyle:UIAlertControllerStyleActionSheet];
	__weak OBRulesViewController *weak = self;
	for (OBItem *it in items) {
		if (it.statusIndex == OB_RETIRED || it.itemID == other || (kind && ![it.kind isEqualToString:kind])) continue;
		[a addAction:[UIAlertAction actionWithTitle:it.name style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
			NSMutableArray *ids = [rule.items mutableCopy];
			ids[index] = @(it.itemID);
			[weak save:rule fields:@{@"items": ids}];
		}]];
	}
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	a.popoverPresentationController.sourceView = cell;
	[self presentViewController:a animated:YES completion:nil];
}

@end
