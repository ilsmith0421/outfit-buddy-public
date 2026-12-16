// The closet grid: every item's cut-out (or photo) in a framed tile, in a section per kind (Jackets, Shirts, Pants, Shoes, Belts, Watches). Retired items
// are hidden until "Show retired". Each section is sorted by subkind, with the subkind under each photo.
// The + button adds an item.
#import "OBScreens.h"
#import "OBCutout.h"
#import "OBPixelArt.h"

// The caption strip under each photo in the grid.
static const CGFloat OBCaptionHeight = 20;
// The subkind line under the caption ("V-neck"), blank when the item has none.
static const CGFloat OBSubkindHeight = 16;
// The heading row of a section, and the empty box under it when the section has no items (tall enough for its
// 64 point empty-state spot).
static const CGFloat OBHeaderHeight = 44, OBEmptyBoxHeight = 88, OBEmptySpotSize = 64;

// The empty-state spot of an empty section, by kind: a hanger for jackets, folded shirts, the laundry basket for
// pants and belts, a shoebox, the magnifier for watches.
static NSString *OBEmptySpotForKind(int kind) {
	switch (kind) {
	case OB_JACKET: return @"hanger";
	case OB_SHIRT: return @"shirts";
	case OB_SHOES: return @"shoebox";
	case OB_WATCH: return @"magnifier";
	default: return @"basket";
	}
}

// A grid cell: the 3:4 tile, a framed card (OBStyleTile) with the item's cut-out centred and fitted whole inside
// it, or, until it has one, its photo cropped to the tile; under it the item's name in small capitals, or its
// status in rust (Laundry, Retired, tagging) with the picture greyed out.
@interface OBItemCell : UICollectionViewCell
@property (nonatomic, strong) UIView *tile;      // the frame
@property (nonatomic, strong) UIImageView *photo; // the cut-out or the photo, inside the frame
@property (nonatomic, strong) UILabel *badge;
@property (nonatomic, strong) UIView *damageDot; // shown when the item has damage
@property (nonatomic, strong) UILabel *subkindLabel; // "V-neck" under the caption
@property (nonatomic) long itemID;
@end

@implementation OBItemCell
- (instancetype)initWithFrame:(CGRect)frame {
	if ((self = [super initWithFrame:frame])) {
		CGFloat w = frame.size.width, h = frame.size.height - OBCaptionHeight - OBSubkindHeight;
		self.tile = [[UIView alloc] initWithFrame:CGRectMake(0, 0, w, h)];
		OBStyleTile(self.tile);
		self.tile.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
		[self.contentView addSubview:self.tile];
		self.photo = [[UIImageView alloc] initWithFrame:self.tile.bounds];
		self.photo.clipsToBounds = YES;
		self.photo.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
		[self.tile addSubview:self.photo];
		[self showCutout:NO];
		self.badge = [[UILabel alloc] initWithFrame:CGRectMake(0, h, w, OBCaptionHeight)];
		self.badge.lineBreakMode = NSLineBreakByTruncatingTail;
		self.badge.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleTopMargin;
		[self.contentView addSubview:self.badge];
		self.subkindLabel = [[UILabel alloc] initWithFrame:CGRectMake(0, h + OBCaptionHeight, w, OBSubkindHeight)];
		self.subkindLabel.font = OBSerifItalicFont(12);
		self.subkindLabel.textColor = OBMutedColor();
		self.subkindLabel.lineBreakMode = NSLineBreakByTruncatingTail;
		self.subkindLabel.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleTopMargin;
		[self.contentView addSubview:self.subkindLabel];
		// The damage mark: a small red dot with a white ring in the photo's top right corner.
		self.damageDot = [[UIView alloc] initWithFrame:CGRectMake(w - 18, 6, 12, 12)];
		self.damageDot.backgroundColor = OBWarningColor();
		self.damageDot.layer.cornerRadius = 6;
		self.damageDot.layer.borderWidth = 1.5;
		self.damageDot.layer.borderColor = OBCardColor().CGColor;
		self.damageDot.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin;
		self.damageDot.isAccessibilityElement = YES;
		self.damageDot.accessibilityLabel = @"Damaged";
		self.damageDot.hidden = YES;
		[self.contentView addSubview:self.damageDot];
	}
	return self;
}

// A cut-out sits whole in the middle of the frame with OBTilePadding around it (aspect fit); a photo fills the
// frame, cropped (aspect fill), so every tile is the same size.
- (void)showCutout:(BOOL)cutout {
	CGFloat pad = cutout ? OBTilePadding : 0;
	self.photo.frame = CGRectInset(self.tile.bounds, pad, pad);
	self.photo.contentMode = cutout ? UIViewContentModeScaleAspectFit : UIViewContentModeScaleAspectFill;
}
@end

// An item with damage (its "damage" tag lists at least one word, from Claude or the user).
static BOOL OBIsDamaged(OBItem *it) {
	id damage = it.tags[@"damage"];
	return [damage isKindOfClass:NSArray.class] && [damage count] > 0;
}

// A section's heading in Georgia over a hairline; when the section is empty, a cream box under it that
// says what goes there.
// A kind's heading also has a Regrade button on the right (hidden for "Needs a kind" and empty sections).
@interface OBSectionHeader : UICollectionReusableView
@property (nonatomic, strong) UILabel *label;
@property (nonatomic, strong) UILabel *empty;
@property (nonatomic, strong) UIView *emptyBox;       // the cream box holding the spot and the words
@property (nonatomic, strong) UIImageView *emptySpot; // the kind's empty-state spot, at the box's left
@property (nonatomic, strong) UIButton *regrade; // its tag is the section's kind (OB_SHIRT, ...)
@end

static const CGFloat OBRegradeWidth = 84;

@implementation OBSectionHeader
- (instancetype)initWithFrame:(CGRect)frame {
	if ((self = [super initWithFrame:frame])) {
		CGFloat w = frame.size.width;
		self.regrade = [UIButton buttonWithType:UIButtonTypeSystem];
		[self.regrade setTitle:@"Regrade" forState:UIControlStateNormal];
		self.regrade.titleLabel.font = [UIFont systemFontOfSize:15];
		self.regrade.contentHorizontalAlignment = UIControlContentHorizontalAlignmentRight;
		self.regrade.frame = CGRectMake(w - 16 - OBRegradeWidth, 8, OBRegradeWidth, OBHeaderHeight - 12);
		self.regrade.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin;
		[self addSubview:self.regrade];
		self.label = [[UILabel alloc] initWithFrame:CGRectMake(16, 8, w - 40 - OBRegradeWidth, OBHeaderHeight - 12)];
		self.label.autoresizingMask = UIViewAutoresizingFlexibleWidth;
		self.label.font = OBSerifFont(20);
		self.label.textColor = OBInkColor();
		[self addSubview:self.label];
		UIView *line = [[UIView alloc] initWithFrame:CGRectMake(16, OBHeaderHeight - 4, w - 32, 1)];
		line.autoresizingMask = UIViewAutoresizingFlexibleWidth;
		line.backgroundColor = OBLineColor();
		[self addSubview:line];
		self.emptyBox = [[UIView alloc] initWithFrame:CGRectMake(16, OBHeaderHeight + 4, w - 32, OBEmptyBoxHeight - 16)];
		OBStyleCard(self.emptyBox);
		self.emptyBox.clipsToBounds = YES;
		self.emptyBox.autoresizingMask = UIViewAutoresizingFlexibleWidth;
		[self addSubview:self.emptyBox];
		CGFloat boxH = OBEmptyBoxHeight - 16, pad = (boxH - OBEmptySpotSize) / 2;
		self.emptySpot = OBEmptySpot(@"basket", OBEmptySpotSize);
		self.emptySpot.frame = CGRectMake(pad, pad, OBEmptySpotSize, OBEmptySpotSize);
		[self.emptyBox addSubview:self.emptySpot];
		CGFloat textX = pad + OBEmptySpotSize + 4;
		self.empty = OBEmptyLabel(@"");
		self.empty.font = OBSerifItalicFont(15);
		self.empty.frame = CGRectMake(textX, 0, w - 32 - textX - 12, boxH);
		self.empty.autoresizingMask = UIViewAutoresizingFlexibleWidth;
		[self.emptyBox addSubview:self.empty];
	}
	return self;
}
@end

@interface OBClosetViewController () <UICollectionViewDataSource, UICollectionViewDelegateFlowLayout>
@property (nonatomic, strong) UICollectionView *grid;
@property (nonatomic, strong) UIRefreshControl *refresh;
@property (nonatomic, strong) NSArray<NSArray<OBItem *> *> *sections; // one per kind, OB_JACKET first
// Items whose kind is unknown (added with Choose several, kind=auto, and tagging could not name them): a
// "Needs a kind" section above the others while there are any; tapping one sets its kind.
@property (nonatomic, strong) NSArray<OBItem *> *needsKind;
@property (nonatomic, strong) NSArray<OBItem *> *allItems;
@property (nonatomic) BOOL showRetired;
@property (nonatomic, strong) NSMutableSet<NSNumber *> *deletedIDs; // deleted here: never shown again
@property (nonatomic) BOOL loaded;
// Make cut-outs: the items queued, and how many have ended (made or failed).
@property (nonatomic, strong) NSMutableSet<NSNumber *> *cutoutBatch;
@property (nonatomic) NSUInteger cutoutCount, cutoutsMade, cutoutsFailed;
// Regrade: the ids of the items one kind's Regrade queued, and that kind's section title ("Shirts").
@property (nonatomic, strong) NSSet<NSNumber *> *regradeBatch;
@property (nonatomic, copy) NSString *regradeTitle;
@end

@implementation OBClosetViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Closet";
	self.navigationItem.rightBarButtonItems = @[
		[[UIBarButtonItem alloc] initWithBarButtonSystemItem:UIBarButtonSystemItemAdd target:self action:@selector(addItem)],
		[[UIBarButtonItem alloc] initWithTitle:@"Make cut-outs" style:UIBarButtonItemStylePlain target:self
				action:@selector(makeCutouts)],
	];
	self.navigationItem.leftBarButtonItem = [[UIBarButtonItem alloc] initWithTitle:@"Show retired"
			style:UIBarButtonItemStylePlain target:self action:@selector(toggleRetired)];
	UICollectionViewFlowLayout *layout = [UICollectionViewFlowLayout new];
	layout.minimumInteritemSpacing = 8;
	layout.minimumLineSpacing = 12;
	layout.sectionInset = UIEdgeInsetsMake(8, 16, 16, 16); // header sizes: referenceSizeForHeaderInSection
	self.grid = [[UICollectionView alloc] initWithFrame:self.view.bounds collectionViewLayout:layout];
	self.grid.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.grid.backgroundColor = OBPaperColor();
	self.grid.alwaysBounceVertical = YES;
	self.grid.dataSource = self;
	self.grid.delegate = self;
	[self.grid registerClass:OBItemCell.class forCellWithReuseIdentifier:@"item"];
	[self.grid registerClass:OBSectionHeader.class
			forSupplementaryViewOfKind:UICollectionElementKindSectionHeader withReuseIdentifier:@"header"];
	self.refresh = [UIRefreshControl new];
	[self.refresh addTarget:self action:@selector(reload) forControlEvents:UIControlEventValueChanged];
	self.grid.refreshControl = self.refresh;
	// The theme's shop banner (pixel art) over the first section, scrolling with the grid.
	self.grid.contentInset = UIEdgeInsetsMake(OBArtBannerHeight, 0, 0, 0);
	UIImageView *banner = OBArtBanner();
	banner.frame = CGRectMake(0, -OBArtBannerHeight, self.grid.bounds.size.width, OBArtBannerHeight);
	banner.autoresizingMask = UIViewAutoresizingFlexibleWidth;
	[self.grid addSubview:banner];
	[self.view addSubview:self.grid];
	// One empty section per kind until the closet loads (the grid asks for all OB_KIND_COUNT at once).
	NSMutableArray *empty = [NSMutableArray array];
	for (int k = 0; k < OB_KIND_COUNT; k++) [empty addObject:@[]];
	self.sections = empty;
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(itemDeleted:)
			name:OBItemDeletedNotification object:nil];
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(cutoutChanged:)
			name:OBCutoutChangedNotification object:nil];
}

// Make cut-outs: a cut-out for every item without one (an item that needs a kind waits for its kind). The
// progress line over the title counts them; a failed one leaves its item as it was.
- (void)makeCutouts {
	if (self.cutoutBatch.count) return; // one batch at a time
	if (![OBCutoutMaker canMake]) {
		[self tell:@"Cut-outs need iOS 17 or later" message:nil];
		return;
	}
	NSMutableArray<OBItem *> *todo = [NSMutableArray array];
	NSUInteger noKind = 0;
	for (OBItem *it in self.allItems) {
		if (it.hasCutout || [[OBCutoutMaker shared] isMaking:it.itemID]) continue;
		if (it.kindIndex < 0) noKind++;
		else [todo addObject:it];
	}
	if (!todo.count) {
		[self tell:noKind ? @"Set their kinds first" : @"Every item has a cut-out"
				message:noKind ? @"The items under Needs a kind get a cut-out once you pick their kind." : nil];
		return;
	}
	self.cutoutBatch = [NSMutableSet set];
	self.cutoutCount = todo.count;
	self.cutoutsMade = self.cutoutsFailed = 0;
	for (OBItem *it in todo) [self.cutoutBatch addObject:@(it.itemID)];
	self.navigationItem.rightBarButtonItems.lastObject.enabled = NO;
	[self showCutoutProgress];
	for (OBItem *it in todo) [[OBCutoutMaker shared] makeForItem:it photo:nil];
}

- (void)tell:(NSString *)title message:(NSString *)message {
	UIAlertController *a = [UIAlertController alertControllerWithTitle:title message:message
			preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleCancel handler:nil]];
	[self presentViewController:a animated:YES completion:nil];
}

- (void)showCutoutProgress {
	NSUInteger ended = self.cutoutsMade + self.cutoutsFailed;
	if (ended < self.cutoutCount) {
		self.navigationItem.prompt = [NSString stringWithFormat:@"Making cut-out %lu of %lu",
				(unsigned long)ended + 1, (unsigned long)self.cutoutCount];
		return;
	}
	NSString *line = [NSString stringWithFormat:@"Made %lu of %lu cut-outs", (unsigned long)self.cutoutsMade,
			(unsigned long)self.cutoutCount];
	if (self.cutoutsFailed) line = [line stringByAppendingFormat:@"; %lu didn't work (open one to see why)",
			(unsigned long)self.cutoutsFailed];
	self.navigationItem.prompt = line;
	self.cutoutBatch = nil;
	self.navigationItem.rightBarButtonItems.lastObject.enabled = YES;
	dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(6 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
		if (!self.cutoutBatch && [self.navigationItem.prompt isEqualToString:line]) self.navigationItem.prompt = nil;
	});
}

- (void)cutoutChanged:(NSNotification *)note {
	NSNumber *itemID = note.userInfo[@"id"];
	NSString *state = note.userInfo[@"state"];
	OBItem *made = note.userInfo[@"item"];
	if (made) { // the closet knows it has one now, so Make cut-outs skips it, and its tile shows the cut-out
		NSMutableArray *items = [NSMutableArray array];
		for (OBItem *it in self.allItems) [items addObject:it.itemID == made.itemID ? made : it];
		self.allItems = [self withoutDeleted:items];
		[self regroup];
	}
	if ([state isEqualToString:@"making"] || ![self.cutoutBatch containsObject:itemID]) return;
	[self.cutoutBatch removeObject:itemID];
	if (made) self.cutoutsMade++;
	else self.cutoutsFailed++;
	[self showCutoutProgress];
}

// Regrade: after a confirm, the server tags every (not retired) item of the section's kind again, more carefully;
// tags the user set by hand stay. The line over the title counts them while the grid reloads every few seconds.
- (void)regradeTapped:(UIButton *)sender {
	int kind = (int)sender.tag;
	const char *name = ob_kind_name(kind);
	if (!name || self.regradeBatch) return;
	NSUInteger count = 0;
	for (OBItem *it in self.allItems)
		if (it.kindIndex == kind && it.statusIndex != OB_RETIRED) count++;
	NSString *title = @(ob_kind_section(kind));
	if (!count) {
		[self tell:[NSString stringWithFormat:@"No %@ to regrade", title.lowercaseString]
				message:@"Retired pieces are not regraded."];
		return;
	}
	UIAlertController *a = [UIAlertController alertControllerWithTitle:[NSString stringWithFormat:@"Regrade %lu %@?",
			(unsigned long)count, title.lowercaseString]
			message:@"Claude looks at each one again, closely, and tags it anew. Tags you set by hand stay. "
					@"Each takes a minute or two, two at a time."
			preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	[a addAction:[UIAlertAction actionWithTitle:@"Regrade" style:UIAlertActionStyleDefault
			handler:^(UIAlertAction *action) { [self startRegrade:@(name) title:title]; }]];
	[self presentViewController:a animated:YES completion:nil];
}

- (void)startRegrade:(NSString *)kind title:(NSString *)title {
	self.regradeBatch = [NSSet set]; // a second tap waits for this one
	self.regradeTitle = title;
	[self.grid reloadData];
	self.navigationItem.prompt = [NSString stringWithFormat:@"Starting to regrade %@", title.lowercaseString];
	[[OBClient shared] regradeKind:kind done:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) {
			self.regradeBatch = nil;
			self.navigationItem.prompt = nil;
			[self.grid reloadData];
			[self tell:@"Couldn't regrade" message:error.localizedDescription];
			return;
		}
		NSMutableSet *ids = [NSMutableSet set];
		NSMutableDictionary *queued = [NSMutableDictionary dictionary];
		for (OBItem *it in items) {
			[ids addObject:@(it.itemID)];
			queued[@(it.itemID)] = it;
		}
		self.regradeBatch = ids;
		NSMutableArray *all = [NSMutableArray array]; // their badges say Tagging at once
		for (OBItem *it in self.allItems) [all addObject:queued[@(it.itemID)] ?: it];
		self.allItems = all;
		[self regroup];
		[self regradeProgress:items];
	}];
}

// Counts the batch's items in a fresh list (or the queued items themselves at first); polls again until
// none is still tagging.
- (void)regradeProgress:(NSArray<OBItem *> *)items {
	NSUInteger total = self.regradeBatch.count, tagging = 0, failed = 0;
	for (OBItem *it in items) {
		if (![self.regradeBatch containsObject:@(it.itemID)]) continue;
		if (it.isTagging) tagging++;
		else if ([it.tagStatus isEqualToString:@"failed"]) failed++;
	}
	NSString *what = self.regradeTitle.lowercaseString;
	if (tagging) {
		self.navigationItem.prompt = [NSString stringWithFormat:@"Regrading %@: %lu of %lu done", what,
				(unsigned long)(total - tagging), (unsigned long)total];
		__weak typeof(self) weakSelf = self;
		dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(4 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
			[weakSelf pollRegrade];
		});
		return;
	}
	NSString *line = [NSString stringWithFormat:@"Regraded %lu %@", (unsigned long)(total - failed), what];
	if (failed) line = [line stringByAppendingFormat:@"; %lu didn't work (open one to see why)", (unsigned long)failed];
	self.navigationItem.prompt = line;
	self.regradeBatch = nil;
	[self.grid reloadData];
	dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(6 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
		if (!self.regradeBatch && [self.navigationItem.prompt isEqualToString:line]) self.navigationItem.prompt = nil;
	});
}

- (void)pollRegrade {
	if (!self.regradeBatch) return;
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) { // the server is busy or away for a moment: keep counting with what we had
			[self regradeProgress:self.allItems];
			return;
		}
		self.allItems = [self withoutDeleted:items];
		[self regroup];
		[self regradeProgress:items];
	}];
}

// OBScreen's dealloc removes the observer. An item deleted on its item screen leaves the grid at once, before any reload.
- (void)itemDeleted:(NSNotification *)note {
	if (!self.deletedIDs) self.deletedIDs = [NSMutableSet set];
	[self.deletedIDs addObject:note.userInfo[@"id"]];
	self.allItems = [self withoutDeleted:self.allItems];
	[self regroup];
}

// Also keeps out an item that a reload already on its way when it was deleted would bring back.
- (NSArray<OBItem *> *)withoutDeleted:(NSArray<OBItem *> *)items {
	if (!self.deletedIDs.count) return items;
	NSMutableArray *kept = [NSMutableArray array];
	for (OBItem *it in items)
		if (![self.deletedIDs containsObject:@(it.itemID)]) [kept addObject:it];
	return kept;
}

- (void)reload {
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		[self.refresh endRefreshing];
		if (error) {
			[self showProblem:error];
			return;
		}
		[self hideProblem];
		self.allItems = [self withoutDeleted:items];
		self.loaded = YES;
		[self regroup];
		// The subkind lists set the sort order; until they come (once per launch) the sort is by the word.
		if (![OBClient shared].cachedSubkinds)
			[[OBClient shared] subkinds:^(NSDictionary<NSString *, NSArray<NSString *> *> *lists, NSError *e) {
				if (lists) [self regroup];
			}];
	}];
}

// A subkind's place in its kind's list from the server (GET /kinds): t-shirts before v-necks before polos.
// NSNotFound when the lists are not loaded yet or the word is not in them; nil (no subkind) sorts last.
static NSUInteger OBSubkindRank(OBItem *it) {
	NSArray *words = [OBClient shared].cachedSubkinds[it.kind ?: @""];
	return it.subkind && words ? [words indexOfObject:it.subkind] : NSNotFound; // nil words would answer 0
}

// Sorts one kind's section by subkind: in the list's order, then by the word when a rank is missing, and the
// items with no subkind last. Stable, so items of one subkind keep the server's order.
static void OBSortBySubkind(NSMutableArray<OBItem *> *section) {
	[section sortWithOptions:NSSortStable usingComparator:^NSComparisonResult(OBItem *a, OBItem *b) {
		if (!a.subkind || !b.subkind) return a.subkind ? NSOrderedAscending : b.subkind ? NSOrderedDescending : NSOrderedSame;
		NSUInteger ra = OBSubkindRank(a), rb = OBSubkindRank(b);
		if (ra != rb) return ra < rb ? NSOrderedAscending : NSOrderedDescending;
		return [a.subkind compare:b.subkind];
	}];
}

- (void)regroup {
	NSMutableArray *sections = [NSMutableArray array];
	NSMutableArray *needsKind = [NSMutableArray array];
	for (int k = 0; k < OB_KIND_COUNT; k++) [sections addObject:[NSMutableArray array]];
	for (OBItem *it in self.allItems) {
		if (it.statusIndex == OB_RETIRED && !self.showRetired) continue;
		if (it.kindIndex < 0) [needsKind addObject:it];
		else [sections[it.kindIndex] addObject:it];
	}
	for (NSMutableArray *section in sections) OBSortBySubkind(section);
	self.sections = sections;
	self.needsKind = needsKind;
	[self.grid reloadData];
}

- (void)toggleRetired {
	self.showRetired = !self.showRetired;
	self.navigationItem.leftBarButtonItem.title = self.showRetired ? @"Hide retired" : @"Show retired";
	[self regroup];
}

- (void)addItem {
	OBAddItemViewController *add = [OBAddItemViewController new];
	__weak typeof(self) weakSelf = self;
	add.onAdded = ^(OBItem *item) {
		[weakSelf dismissViewControllerAnimated:YES completion:nil];
		if (!item) { // Choose several added many: show them all
			[weakSelf reload];
			return;
		}
		[weakSelf.navigationController pushViewController:[[OBItemViewController alloc] initWithItem:item]
				animated:NO];
	};
	UINavigationController *nav = [[UINavigationController alloc] initWithRootViewController:add];
	[self presentViewController:nav animated:YES completion:nil];
}

// The grid's sections: "Needs a kind" first while it has items, then one per kind.
- (NSInteger)firstKindSection { return self.needsKind.count ? 1 : 0; }

// The kind a grid section shows, or -1 for "Needs a kind".
- (int)kindOfSection:(NSInteger)section { return (int)(section - self.firstKindSection); }

- (NSArray<OBItem *> *)itemsInSection:(NSInteger)section {
	int kind = [self kindOfSection:section];
	return kind < 0 ? self.needsKind : self.sections[kind];
}

- (NSInteger)numberOfSectionsInCollectionView:(UICollectionView *)collectionView {
	return OB_KIND_COUNT + self.firstKindSection;
}

- (NSInteger)collectionView:(UICollectionView *)collectionView numberOfItemsInSection:(NSInteger)section {
	return [self itemsInSection:section].count;
}

- (CGSize)collectionView:(UICollectionView *)cv layout:(UICollectionViewLayout *)layout
		sizeForItemAtIndexPath:(NSIndexPath *)indexPath {
	CGFloat w = floor((cv.bounds.size.width - 32 - 16) / 3);
	return CGSizeMake(w, floor(w * 4 / 3) + OBCaptionHeight + OBSubkindHeight);
}

- (BOOL)sectionIsEmpty:(NSInteger)section { return self.loaded && [self itemsInSection:section].count == 0; }

- (CGSize)collectionView:(UICollectionView *)cv layout:(UICollectionViewLayout *)layout
		referenceSizeForHeaderInSection:(NSInteger)section {
	return CGSizeMake(cv.bounds.size.width, OBHeaderHeight + ([self sectionIsEmpty:section] ? OBEmptyBoxHeight : 0));
}

- (UICollectionReusableView *)collectionView:(UICollectionView *)cv viewForSupplementaryElementOfKind:(NSString *)kind
		atIndexPath:(NSIndexPath *)indexPath {
	OBSectionHeader *h = [cv dequeueReusableSupplementaryViewOfKind:kind withReuseIdentifier:@"header"
			forIndexPath:indexPath];
	NSUInteger count = [self itemsInSection:indexPath.section].count;
	int sectionKind = [self kindOfSection:indexPath.section];
	NSString *title = sectionKind < 0 ? @"Needs a kind" : @(ob_kind_section(sectionKind));
	h.label.text = count ? [NSString stringWithFormat:@"%@ · %lu", title, (unsigned long)count] : title;
	BOOL empty = [self sectionIsEmpty:indexPath.section];
	h.emptyBox.hidden = !empty;
	if (empty) h.emptySpot.image = OBArtImage([@"empty_" stringByAppendingString:OBEmptySpotForKind(sectionKind)]);
	h.regrade.hidden = sectionKind < 0 || empty || !count;
	h.regrade.enabled = !self.regradeBatch;
	h.regrade.tag = sectionKind;
	[h.regrade removeTarget:nil action:NULL forControlEvents:UIControlEventAllEvents];
	[h.regrade addTarget:self action:@selector(regradeTapped:) forControlEvents:UIControlEventTouchUpInside];
	if (empty) h.empty.text = [NSString stringWithFormat:@"Your %@ will hang here.\nTap + to add the first one.",
			title.lowercaseString];
	return h;
}

static NSString *OBBadge(OBItem *it) {
	if (it.statusIndex != OB_AVAILABLE) return @(ob_status_title(it.statusIndex));
	if (it.isTagging || [it.tagStatus isEqualToString:@"failed"]) return @(ob_tag_status_title(it.tagStatus.UTF8String));
	if (it.kindIndex < 0) return @"Tap to set kind";
	return nil;
}

- (UICollectionViewCell *)collectionView:(UICollectionView *)cv cellForItemAtIndexPath:(NSIndexPath *)indexPath {
	OBItemCell *cell = [cv dequeueReusableCellWithReuseIdentifier:@"item" forIndexPath:indexPath];
	OBItem *it = [self itemsInSection:indexPath.section][indexPath.item];
	cell.itemID = it.itemID;
	cell.photo.image = nil;
	[cell showCutout:it.hasCutout];
	NSString *badge = OBBadge(it);
	cell.badge.attributedText = badge ? OBCaption(badge, OBRustColor()) : OBCaption(it.name, OBMutedColor());
	cell.photo.alpha = it.statusIndex == OB_AVAILABLE ? 1 : 0.45;
	cell.damageDot.hidden = !OBIsDamaged(it);
	cell.subkindLabel.text = it.subkindTitle ?: @"";
	[[OBClient shared] tileForItem:it done:^(UIImage *image, BOOL cutout) {
		if (cell.itemID != it.itemID) return;
		[cell showCutout:cutout];
		cell.photo.image = image;
	}];
	return cell;
}

- (void)collectionView:(UICollectionView *)cv didSelectItemAtIndexPath:(NSIndexPath *)indexPath {
	OBItem *it = [self itemsInSection:indexPath.section][indexPath.item];
	if (it.kindIndex < 0) {
		[self askKindOf:it from:[cv cellForItemAtIndexPath:indexPath]];
		return;
	}
	[self.navigationController pushViewController:[[OBItemViewController alloc] initWithItem:it] animated:YES];
}

// A "Needs a kind" item: The user picks its kind (PATCH kind), and it moves to that kind's section; or opens it.
- (void)askKindOf:(OBItem *)item from:(UIView *)cell {
	UIAlertController *sheet = [UIAlertController alertControllerWithTitle:@"What is this?"
			message:@"Claude could not tell from the photo. Pick its kind." preferredStyle:UIAlertControllerStyleActionSheet];
	for (int k = 0; k < OB_KIND_COUNT; k++) {
		NSString *name = @(ob_kind_name(k));
		[sheet addAction:[UIAlertAction actionWithTitle:@(ob_kind_title(k)) style:UIAlertActionStyleDefault
				handler:^(UIAlertAction *action) { [self setKind:name ofItem:item]; }]];
	}
	[sheet addAction:[UIAlertAction actionWithTitle:@"Open item" style:UIAlertActionStyleDefault
			handler:^(UIAlertAction *action) {
		[self.navigationController pushViewController:[[OBItemViewController alloc] initWithItem:item] animated:YES];
	}]];
	[sheet addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
	sheet.popoverPresentationController.sourceView = cell ?: self.view; // an iPad shows it as a popover
	sheet.popoverPresentationController.sourceRect = (cell ?: self.view).bounds;
	[self presentViewController:sheet animated:YES completion:nil];
}

- (void)setKind:(NSString *)kind ofItem:(OBItem *)item {
	[[OBClient shared] changeItem:item.itemID fields:@{@"kind": kind} done:^(OBItem *changed, NSError *error) {
		if (error) {
			[self showError:error];
			return;
		}
		NSMutableArray *items = [NSMutableArray array];
		for (OBItem *it in self.allItems) [items addObject:it.itemID == changed.itemID ? changed : it];
		self.allItems = [self withoutDeleted:items];
		[self regroup];
	}];
}

@end
