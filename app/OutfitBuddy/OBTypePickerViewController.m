// The subkind picker: see OBTypePickerViewController.h. The filtering is plain C (OBCore's
// ob_subkind_search, tested by tests/test_type_search.c); this screen only shows its answer.
#import "OBTypePickerViewController.h"
#import "OBClient.h"
#import "OBCore.h"
#import "OBTheme.h"

@interface OBTypePickerViewController () <UITableViewDataSource, UITableViewDelegate, UISearchBarDelegate>
@property (nonatomic, copy) NSString *kind;
@property (nonatomic, copy) NSArray<NSString *> *subkinds; // the kind's whole list
@property (nonatomic, copy) NSString *current;             // nil when not set
@property (nonatomic, copy) NSArray<NSString *> *shown;    // the subkinds the search keeps, in the list's order
@property (nonatomic, strong) UISearchBar *search;
@property (nonatomic, strong) UITableView *table;
@end

// The picker's two sections: the subkinds, then Not set.
enum { OBPickWords, OBPickNotSet, OBPickSections };

@implementation OBTypePickerViewController

- (instancetype)initWithKind:(NSString *)kind subkinds:(NSArray<NSString *> *)subkinds current:(NSString *)current {
	if ((self = [super initWithNibName:nil bundle:nil])) {
		_kind = [kind copy];
		_subkinds = [subkinds copy];
		_current = [current copy];
		_shown = [subkinds copy];
	}
	return self;
}

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = [NSString stringWithFormat:@"What sort of %@?", self.kind ?: @"item"];
	self.view.backgroundColor = OBPaperColor();

	self.search = [[UISearchBar alloc] initWithFrame:CGRectMake(0, 0, self.view.bounds.size.width, 56)];
	self.search.delegate = self;
	self.search.placeholder = [NSString stringWithFormat:@"Search %@ sorts", self.kind ?: @"item"];
	self.search.barTintColor = OBPaperColor();
	self.search.tintColor = OBRustColor();
	self.search.autocapitalizationType = UITextAutocapitalizationTypeNone;
	self.search.autocorrectionType = UITextAutocorrectionTypeNo;
	self.search.keyboardAppearance = OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight;
	self.search.returnKeyType = UIReturnKeyDone;
	self.search.enablesReturnKeyAutomatically = NO;
	self.search.accessibilityIdentifier = @"subkind-search";

	self.table = [[UITableView alloc] initWithFrame:self.view.bounds style:UITableViewStylePlain];
	self.table.dataSource = self;
	self.table.delegate = self;
	self.table.backgroundColor = OBPaperColor();
	self.table.separatorColor = OBLineColor();
	self.table.keyboardDismissMode = UIScrollViewKeyboardDismissModeOnDrag;
	self.table.tableFooterView = [UIView new];
	[self.view addSubview:self.table];
	[self.view addSubview:self.search]; // stays at the top while the list scrolls under it
}

// The search field under the navigation bar, the list filling the rest.
- (void)viewWillLayoutSubviews {
	[super viewWillLayoutSubviews];
	CGRect b = self.view.bounds;
	CGFloat top = self.view.safeAreaInsets.top, h = 56;
	self.search.frame = CGRectMake(0, top, b.size.width, h);
	self.table.frame = CGRectMake(0, top + h, b.size.width, MAX(0, b.size.height - top - h));
}

// Keeps the subkinds that match the search, through OBCore's ob_subkind_search.
- (void)filter {
	NSUInteger n = self.subkinds.count;
	const char **words = calloc(n ?: 1, sizeof *words);
	size_t *found = calloc(n ?: 1, sizeof *found);
	if (!words || !found) {
		free(words);
		free(found);
		self.shown = self.subkinds;
		return;
	}
	for (NSUInteger i = 0; i < n; i++) words[i] = self.subkinds[i].UTF8String;
	size_t count = ob_subkind_search(words, n, self.search.text.UTF8String ?: "", found);
	NSMutableArray<NSString *> *shown = [NSMutableArray arrayWithCapacity:count];
	for (size_t i = 0; i < count; i++) [shown addObject:self.subkinds[found[i]]];
	free(words);
	free(found);
	self.shown = shown;
}

- (void)searchBar:(UISearchBar *)bar textDidChange:(NSString *)text {
	[self filter];
	[self.table reloadData];
}

- (void)searchBarSearchButtonClicked:(UISearchBar *)bar {
	[bar resignFirstResponder];
}

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tv {
	return OBPickSections;
}

- (NSInteger)tableView:(UITableView *)tv numberOfRowsInSection:(NSInteger)section {
	return section == OBPickWords ? (NSInteger)self.shown.count : 1;
}

- (UITableViewCell *)tableView:(UITableView *)tv cellForRowAtIndexPath:(NSIndexPath *)ip {
	UITableViewCell *cell = [tv dequeueReusableCellWithIdentifier:@"subkind"]
			?: [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:@"subkind"];
	cell.backgroundColor = OBCardColor();
	cell.tintColor = OBRustColor();
	cell.textLabel.font = OBSerifFont(18);
	BOOL notSet = ip.section == OBPickNotSet;
	NSString *word = notSet ? nil : self.shown[ip.row];
	cell.textLabel.text = notSet ? @"Not set" : OBSubkindTitle(word);
	cell.textLabel.textColor = notSet ? OBMutedColor() : OBInkColor();
	BOOL now = notSet ? self.current == nil : [word isEqualToString:self.current];
	cell.accessoryType = now ? UITableViewCellAccessoryCheckmark : UITableViewCellAccessoryNone;
	cell.accessibilityTraits = now ? UIAccessibilityTraitButton | UIAccessibilityTraitSelected : UIAccessibilityTraitButton;
	return cell;
}

- (void)tableView:(UITableView *)tv didSelectRowAtIndexPath:(NSIndexPath *)ip {
	[tv deselectRowAtIndexPath:ip animated:YES];
	NSString *word = ip.section == OBPickNotSet ? nil : self.shown[ip.row];
	[self.search resignFirstResponder];
	void (^pick)(NSString *) = self.onPick;
	[self.navigationController popViewControllerAnimated:YES];
	if (pick) pick(word);
}

@end
