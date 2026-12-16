// The forgotten list: items not worn in 30+ days (OBCore's ob_forgotten), longest first. Retired items are
// left out, and a new item counts only once it was added 30 days ago. Tap one to open its item screen.
#import "OBScreens.h"

@interface OBForgottenViewController () <UITableViewDataSource, UITableViewDelegate>
@property (nonatomic, strong) UITableView *table;
@property (nonatomic, strong) UIRefreshControl *refresh;
@property (nonatomic, strong) NSArray<OBItem *> *items;
@property (nonatomic, strong) NSDictionary<NSNumber *, NSNumber *> *days;     // id -> days since
@property (nonatomic, strong) NSDictionary<NSNumber *, NSNumber *> *neverWorn; // id -> @YES
@property (nonatomic) BOOL loaded;
@property (nonatomic) long today; // the desktop's day (ob_day_number), -1 when unknown
@end

@implementation OBForgottenViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Forgotten";
	self.table = [[UITableView alloc] initWithFrame:self.view.bounds style:UITableViewStylePlain];
	self.table.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.table.dataSource = self;
	self.table.delegate = self;
	self.table.rowHeight = 88;
	self.table.tableFooterView = [UIView new];
	self.refresh = [UIRefreshControl new];
	[self.refresh addTarget:self action:@selector(reload) forControlEvents:UIControlEventValueChanged];
	self.table.refreshControl = self.refresh;
	[self.view addSubview:self.table];
	self.items = @[];
}

- (void)reload {
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) {
			[self.refresh endRefreshing];
			[self showProblem:error];
			return;
		}
		[[OBClient shared] wearsInLastDays:3650 done:^(NSArray<NSDictionary *> *wears, NSError *error2) {
			[self.refresh endRefreshing];
			if (error2) {
				[self showProblem:error2];
				return;
			}
			// Wear dates are the desktop's local day, so "today" is the desktop's too (from /health), with the
			// phone's day only when /health has none.
			[[OBClient shared] health:^(NSDictionary *health, NSError *error3) {
				[self hideProblem];
				NSString *day = [health[@"date"] isKindOfClass:NSString.class] ? health[@"date"] : nil;
				self.today = ob_day_number(day.UTF8String);
				[self findForgotten:items wears:wears];
			}];
		}];
	}];
}

static long OBId(id v) { return [v isKindOfClass:NSNumber.class] ? [v longValue] : 0; }

- (void)findForgotten:(NSArray<OBItem *> *)items wears:(NSArray<NSDictionary *> *)wears {
	size_t n = items.count, nw = wears.count;
	OBForgotten *rows = calloc(n ? n : 1, sizeof *rows);
	long *wearDays = calloc(nw ? nw : 1, sizeof(long));
	long *wearItems = calloc(nw ? nw * OB_WEAR_PIECES : 1, sizeof(long));
	NSMutableDictionary *byID = [NSMutableDictionary dictionary];
	for (size_t i = 0; i < n; i++) {
		OBItem *it = items[i];
		rows[i].id = it.itemID;
		rows[i].status = it.statusIndex;
		rows[i].created_day = ob_day_number(it.created.UTF8String);
		byID[@(it.itemID)] = it;
	}
	for (size_t w = 0; w < nw; w++) {
		NSDictionary *wear = wears[w];
		NSString *date = [wear[@"date"] isKindOfClass:NSString.class] ? wear[@"date"] : nil;
		wearDays[w] = ob_day_number(date.UTF8String);
		// A belt and a watch count as worn like the clothes (null in wears from before them: 0, none).
		NSArray *places = @[@"shirt", @"pants", @"shoes", @"jacket", @"belt", @"watch"];
		for (int k = 0; k < OB_WEAR_PIECES; k++) wearItems[w * OB_WEAR_PIECES + k] = OBId(wear[places[k]]);
	}
	ob_note_wears(rows, n, wearDays, wearItems, nw);
	NSDateFormatter *f = [NSDateFormatter new];
	f.dateFormat = @"yyyy-MM-dd";
	f.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
	long today = self.today >= 0 ? self.today : ob_day_number([f stringFromDate:[NSDate date]].UTF8String);
	size_t kept = ob_forgotten(rows, n, today, OB_FORGOTTEN_DAYS);
	NSMutableArray *list = [NSMutableArray array];
	NSMutableDictionary *days = [NSMutableDictionary dictionary], *never = [NSMutableDictionary dictionary];
	for (size_t i = 0; i < kept; i++) {
		[list addObject:byID[@(rows[i].id)]];
		days[@(rows[i].id)] = @(rows[i].days);
		if (rows[i].last_worn < 0) never[@(rows[i].id)] = @YES;
	}
	free(rows);
	free(wearDays);
	free(wearItems);
	self.items = list;
	self.days = days;
	self.neverWorn = never;
	self.loaded = YES;
	[self.table reloadData];
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
	return self.items.count;
}

- (NSString *)tableView:(UITableView *)tableView titleForHeaderInSection:(NSInteger)section {
	if (!self.loaded) return nil;
	if (!self.items.count) return @"Nothing forgotten: everything was worn in the last 30 days.";
	return @"Not worn in 30 days or more. Wear one soon, or retire it.";
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
	UITableViewCell *cell = [tableView dequeueReusableCellWithIdentifier:@"row"]
			?: [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"row"];
	OBItem *it = self.items[indexPath.row];
	long days = [self.days[@(it.itemID)] longValue];
	cell.textLabel.text = it.name;
	cell.textLabel.textColor = OBInkColor();
	NSString *when = self.neverWorn[@(it.itemID)] ?
			[NSString stringWithFormat:@"Never worn, added %ld days ago", days] :
			[NSString stringWithFormat:@"Not worn in %ld days", days];
	if (it.statusIndex != OB_AVAILABLE)
		when = [NSString stringWithFormat:@"%@ (%@)", when, @(ob_status_title(it.statusIndex)).lowercaseString];
	cell.detailTextLabel.text = when;
	cell.detailTextLabel.textColor = OBMutedColor();
	cell.accessoryType = UITableViewCellAccessoryDisclosureIndicator;
	cell.tag = it.itemID;
	// A fixed-size placeholder so the text lines up, replaced by the photo.
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(54, 72)];
	cell.imageView.image = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[OBLineColor() setFill];
		UIRectFill(CGRectMake(0, 0, 54, 72));
	}];
	[[OBClient shared] photoForItem:it thumbnail:YES done:^(UIImage *image) {
		if (!image || cell.tag != it.itemID) return;
		UIGraphicsImageRenderer *small = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(54, 72)];
		cell.imageView.image = [small imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
			[image drawInRect:CGRectMake(0, 0, 54, 72)];
		}];
		[cell setNeedsLayout];
	}];
	return cell;
}

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
	[tableView deselectRowAtIndexPath:indexPath animated:YES];
	[self.navigationController pushViewController:[[OBItemViewController alloc] initWithItem:self.items[indexPath.row]]
			animated:YES];
}

@end
