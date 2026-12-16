// Favorites: the outfits the user liked (OBFavorites: the server's GET /favorites, with the phone's list as the
// fallback), newest first, each with small photos of its pieces, the vibe and the day it was liked. Tap one for
// the stacked outfit and Wearing this today; swipe to take it off the list. The photos come from GET /items.
#import "OBOutfitScreens.h"
#import "OBPixelArt.h"

@interface OBFavoriteViewController : OBScreen
- (instancetype)initWithOutfit:(OBOutfit *)outfit;
@end

@interface OBFavoritesViewController () <UITableViewDataSource, UITableViewDelegate>
@property (nonatomic, strong) UITableView *table;
@property (nonatomic, strong) UILabel *empty;
@property (nonatomic, copy) NSArray<NSDictionary *> *favorites;
@property (nonatomic, copy) NSArray<OBItem *> *items;
@end

@implementation OBFavoritesViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Favorites";
	self.table = [[UITableView alloc] initWithFrame:self.view.bounds style:UITableViewStylePlain];
	self.table.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.table.dataSource = self;
	self.table.delegate = self;
	self.table.rowHeight = 96;
	self.table.tableFooterView = [UIView new];
	[self.view addSubview:self.table];
	self.empty = OBEmptySpotLabel(@"No favorites yet.\nTap Like on an outfit you love and it shows up here.",
			@"hanger");
	self.table.backgroundView = self.empty;
}

- (void)reload {
	// The phone's list shows at once; the server's GET /favorites then replaces it. When the server cannot be
	// reached, the phone's list stays.
	[self showFavorites:[OBFavorites all]];
	// The photos load at once for the phone's list; after the server's list only when none were loaded yet.
	BOOL loading = self.favorites.count > 0;
	if (loading) [self loadItems];
	__weak OBFavoritesViewController *weak = self;
	[[OBClient shared] favorites:^(NSArray *favorites, NSError *error) {
		if (!error) [weak showFavorites:[OBFavorites mergeServer:favorites]];
		if (!loading) [weak loadItems];
	}];
}

- (void)showFavorites:(NSArray<NSDictionary *> *)favorites {
	self.favorites = favorites;
	self.empty.hidden = self.favorites.count > 0;
	[self.table reloadData];
}

- (void)loadItems {
	if (!self.favorites.count) {
		[self hideProblem];
		return;
	}
	__weak OBFavoritesViewController *weak = self;
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) {
			[weak showProblem:error];
			return;
		}
		[weak hideProblem];
		weak.items = items;
		[weak.table reloadData];
	}];
}

- (NSInteger)tableView:(UITableView *)tv numberOfRowsInSection:(NSInteger)section {
	return self.favorites.count;
}

- (UITableViewCell *)tableView:(UITableView *)tv cellForRowAtIndexPath:(NSIndexPath *)ip {
	UITableViewCell *cell = [tv dequeueReusableCellWithIdentifier:@"fav"];
	if (!cell) {
		cell = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:@"fav"];
		cell.accessoryType = UITableViewCellAccessoryDisclosureIndicator;
		// Four tall photos for the clothes (tags 100-103), then two small ones for a belt and a watch (104,
		// 105), placed when the row is filled in.
		for (int i = 0; i < 6; i++) {
			UIImageView *thumb = [[UIImageView alloc] initWithFrame:CGRectMake(12 + i * 50, 12, 46, 72)];
			thumb.contentMode = UIViewContentModeScaleAspectFill;
			thumb.clipsToBounds = YES;
			thumb.layer.cornerRadius = 4;
			thumb.backgroundColor = OBLineColor();
			thumb.tag = 100 + i;
			[cell.contentView addSubview:thumb];
		}
		UILabel *text = [UILabel new];
		text.numberOfLines = 3;
		text.tag = 200;
		[cell.contentView addSubview:text];
	}
	NSDictionary *fav = self.favorites[ip.row];
	OBOutfit *o = [OBFavorites outfitFrom:fav items:self.items ?: @[]];
	int order[4];
	size_t n = ob_stack_order(o.hasJacket, YES, order);
	// The belt and watch, when the outfit has them: a column of two small squares after the clothes, belt on
	// top. With neither the row is as before.
	int small[2];
	size_t m = [o beltWatchOrder:small];
	for (int i = 0; i < 6; i++) {
		UIImageView *thumb = [cell.contentView viewWithTag:100 + i];
		thumb.image = nil;
		thumb.accessibilityIdentifier = nil;
		int kind = -1;
		if (i < 4 && (size_t)i < n) kind = order[i];
		if (i >= 4 && (size_t)(i - 4) < m) {
			kind = small[i - 4];
			thumb.frame = CGRectMake(12 + n * 50, 12 + (i - 4) * 38, 34, 34);
		}
		thumb.hidden = kind < 0;
		OBItem *it = kind >= 0 ? [o pieceOfKind:kind] : nil;
		if (!it) continue;
		thumb.accessibilityIdentifier = it.photoURL;
		[[OBClient shared] photoForItem:it thumbnail:YES done:^(UIImage *image) {
			if ([thumb.accessibilityIdentifier isEqualToString:it.photoURL]) thumb.image = image;
		}];
	}
	UILabel *text = [cell.contentView viewWithTag:200];
	CGFloat x = 12 + n * 50 + (m ? 38 : 0) + 4;
	text.frame = CGRectMake(x, 8, MAX(40, cell.contentView.bounds.size.width - x - 8), 80);
	text.autoresizingMask = UIViewAutoresizingFlexibleWidth;
	NSMutableAttributedString *s = [[NSMutableAttributedString alloc] initWithString:o.vibe.capitalizedString
			attributes:@{NSFontAttributeName: OBSerifFont(18), NSForegroundColorAttributeName: OBInkColor()}];
	NSString *liked = [fav[@"liked"] isKindOfClass:NSString.class] ? fav[@"liked"] : @"";
	[s appendAttributedString:[[NSAttributedString alloc] initWithString:[NSString stringWithFormat:@"\nLiked %@", liked]
			attributes:@{NSFontAttributeName: [UIFont systemFontOfSize:13], NSForegroundColorAttributeName: OBMutedColor()}]];
	if (o.pieces.count < o.ids.count)
		[s appendAttributedString:[[NSAttributedString alloc] initWithString:@"\nA piece was deleted"
				attributes:@{NSFontAttributeName: [UIFont systemFontOfSize:13],
					NSForegroundColorAttributeName: OBWarningColor()}]];
	text.attributedText = s;
	return cell;
}

- (void)tableView:(UITableView *)tv didSelectRowAtIndexPath:(NSIndexPath *)ip {
	[tv deselectRowAtIndexPath:ip animated:YES];
	if (!self.items) {
		// The photos are not loaded yet (or failed): load them first, so no piece looks deleted.
		[self reload];
		return;
	}
	OBOutfit *o = [OBFavorites outfitFrom:self.favorites[ip.row] items:self.items];
	[self.navigationController pushViewController:[[OBFavoriteViewController alloc] initWithOutfit:o] animated:YES];
}

- (NSString *)tableView:(UITableView *)tv titleForDeleteConfirmationButtonForRowAtIndexPath:(NSIndexPath *)ip {
	return @"Remove";
}

- (void)tableView:(UITableView *)tv commitEditingStyle:(UITableViewCellEditingStyle)style
		forRowAtIndexPath:(NSIndexPath *)ip {
	if (style != UITableViewCellEditingStyleDelete) return;
	long outfitID = [self.favorites[ip.row][@"outfit_id"] longValue];
	[OBFavorites unfavorite:outfitID];
	// Best effort: a server without DELETE /favorites answers an error, and the phone keeps it off anyway.
	[[OBClient shared] removeFavorite:outfitID done:nil];
	self.favorites = [OBFavorites all];
	[tv deleteRowsAtIndexPaths:@[ip] withRowAnimation:UITableViewRowAnimationAutomatic];
	self.empty.hidden = self.favorites.count > 0;
}

@end

// One favorite: the stacked outfit, a jacket toggle when it has one, and Wearing this today.
@interface OBFavoriteViewController ()
@property (nonatomic, strong) OBOutfit *outfit;
@property (nonatomic, strong) OBOutfitView *stackView;
@property (nonatomic, strong) UISegmentedControl *jacketToggle;
@property (nonatomic, strong) UIButton *wear;
@end

@implementation OBFavoriteViewController

- (instancetype)initWithOutfit:(OBOutfit *)outfit {
	if ((self = [super init])) _outfit = outfit;
	return self;
}

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = self.outfit.vibe.capitalizedString;
	self.stackView = [OBOutfitView new];
	self.stackView.outfit = self.outfit;
	__weak OBFavoriteViewController *weak = self;
	self.stackView.onPiece = ^(OBItem *item) {
		[weak.navigationController pushViewController:[[OBItemViewController alloc] initWithItem:item] animated:YES];
	};
	self.stackView.onShowJacket = ^(BOOL show) {
		weak.jacketToggle.selectedSegmentIndex = show ? 0 : 1;
	};
	self.jacketToggle =[[UISegmentedControl alloc] initWithItems:@[@"With jacket", @"Without jacket"]];
	self.jacketToggle.selectedSegmentIndex = 0;
	self.jacketToggle.hidden = !self.outfit.hasJacket;
	[self.jacketToggle addTarget:self action:@selector(jacketToggled) forControlEvents:UIControlEventValueChanged];
	self.wear = OBWideButton(@"Wearing this today", OBAccentColor());
	[self.wear addTarget:self action:@selector(wearTapped) forControlEvents:UIControlEventTouchUpInside];
	// Every piece must still exist to wear it.
	self.wear.enabled = self.outfit.pieces.count == self.outfit.ids.count;
	UIStackView *bar = [[UIStackView alloc] initWithArrangedSubviews:@[self.jacketToggle, self.wear]];
	bar.axis = UILayoutConstraintAxisVertical;
	bar.spacing = 8;
	UIStackView *all = [[UIStackView alloc] initWithArrangedSubviews:@[self.stackView, bar]];
	all.axis = UILayoutConstraintAxisVertical;
	all.spacing = 8;
	all.translatesAutoresizingMaskIntoConstraints = NO;
	[self.view addSubview:all];
	UILayoutGuide *g = self.view.safeAreaLayoutGuide;
	[NSLayoutConstraint activateConstraints:@[
		[all.topAnchor constraintEqualToAnchor:g.topAnchor],
		[all.bottomAnchor constraintEqualToAnchor:g.bottomAnchor constant:-8],
		[all.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
		[all.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
		[bar.leadingAnchor constraintEqualToAnchor:all.leadingAnchor constant:16],
		[bar.trailingAnchor constraintEqualToAnchor:all.trailingAnchor constant:-16],
	]];
	bar.translatesAutoresizingMaskIntoConstraints = NO;
	all.alignment = UIStackViewAlignmentCenter;
	[self.stackView.widthAnchor constraintEqualToAnchor:all.widthAnchor].active = YES;
}

- (void)jacketToggled {
	self.stackView.showJacket = self.jacketToggle.selectedSegmentIndex == 0;
}

- (void)wearTapped {
	OBWearToday(self, self.outfit, self.stackView.showJacket, self.wear, nil);
}

@end
