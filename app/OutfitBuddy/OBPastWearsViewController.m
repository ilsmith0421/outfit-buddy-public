// Past wears: see OBPastWearsViewController.h. A wear whose piece was deleted from the closet still shows,
// with "Deleted shirt" in that piece's place.
#import "OBPastWearsViewController.h"
#import "OBMannequinView.h"
#import "OBPixelArt.h"

@interface OBPastWearsViewController () <UITableViewDataSource, UITableViewDelegate>
@property (nonatomic, strong) UITableView *table;
@property (nonatomic, strong) UILabel *empty;
@property (nonatomic, strong) NSMutableArray<NSDictionary *> *wears;
@property (nonatomic, strong) NSDictionary<NSNumber *, OBItem *> *items; // id -> item
@end

@implementation OBPastWearsViewController

- (void)viewDidLoad {
	[super viewDidLoad];
	self.title = @"Past wears";
	self.wears = [NSMutableArray array];
	self.items = @{};
	self.table = [[UITableView alloc] initWithFrame:self.view.bounds style:UITableViewStylePlain];
	self.table.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
	self.table.dataSource = self;
	self.table.delegate = self;
	self.table.estimatedRowHeight = 88;
	self.table.rowHeight = UITableViewAutomaticDimension;
	self.table.tableFooterView = [UIView new];
	[self.view addSubview:self.table];
	self.empty = OBEmptySpotLabel(@"No wears yet", @"basket");
	self.empty.hidden = YES;
	self.table.backgroundView = self.empty;
	UIRefreshControl *refresh = [UIRefreshControl new];
	[refresh addTarget:self action:@selector(reload) forControlEvents:UIControlEventValueChanged];
	self.table.refreshControl = refresh;
}

- (void)reload {
	__weak OBPastWearsViewController *weak = self;
	[[OBClient shared] items:^(NSArray<OBItem *> *items, NSError *error) {
		if (error) {
			[weak.table.refreshControl endRefreshing];
			[weak showProblem:error];
			return;
		}
		[[OBClient shared] wearsInLastDays:OB_PAST_WEARS_DAYS done:^(NSArray<NSDictionary *> *wears, NSError *error2) {
			[weak.table.refreshControl endRefreshing];
			if (error2) {
				[weak showProblem:error2];
				return;
			}
			[weak hideProblem];
			NSMutableDictionary *byID = [NSMutableDictionary dictionary];
			for (OBItem *it in items) byID[@(it.itemID)] = it;
			weak.items = byID;
			[weak.wears setArray:wears]; // the server sends them newest first
			weak.empty.hidden = wears.count > 0;
			[weak.table reloadData];
		}];
	}];
}

static long OBWearPiece(NSDictionary *wear, NSString *place) {
	id v = wear[place];
	return [v isKindOfClass:NSNumber.class] ? [v longValue] : 0;
}

// "Sat 12 Dec" for a "YYYY-MM-DD" day (the year too when it is not this year); the text as sent otherwise.
static NSString *OBPastWearDay(NSString *date) {
	if (![date isKindOfClass:NSString.class]) return @"";
	NSDateFormatter *parse = [NSDateFormatter new];
	parse.dateFormat = @"yyyy-MM-dd";
	parse.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
	NSDate *day = [parse dateFromString:date];
	if (!day) return date;
	NSString *thisYear = [[parse stringFromDate:[NSDate date]] substringToIndex:4];
	NSDateFormatter *out = [NSDateFormatter new];
	out.locale = [NSLocale localeWithLocaleIdentifier:@"en_GB"];
	out.dateFormat = [date hasPrefix:thisYear] ? @"EEE d MMM" : @"EEE d MMM yyyy";
	return [out stringFromDate:day];
}

// The wear's pieces in the order shirt, pants, shoes, jacket, belt, watch: "Navy shirt, Jeans, Brown boots".
- (NSString *)piecesOf:(NSDictionary *)wear {
	NSArray *places = @[@"shirt", @"pants", @"shoes", @"jacket", @"belt", @"watch"];
	int kinds[] = {OB_SHIRT, OB_PANTS, OB_SHOES, OB_JACKET, OB_BELT, OB_WATCH};
	NSMutableArray *names = [NSMutableArray array];
	for (NSUInteger i = 0; i < places.count; i++) {
		long itemID = OBWearPiece(wear, places[i]);
		if (!itemID) continue; // a jacket, belt or watch not worn
		OBItem *it = self.items[@(itemID)];
		[names addObject:it ? OBPieceNameInSlot(it, kinds[i]) : [NSString stringWithFormat:@"Deleted %@", places[i]]];
	}
	return [names componentsJoinedByString:@", "];
}

- (NSInteger)tableView:(UITableView *)tv numberOfRowsInSection:(NSInteger)section {
	return self.wears.count;
}

- (UITableViewCell *)tableView:(UITableView *)tv cellForRowAtIndexPath:(NSIndexPath *)ip {
	UITableViewCell *cell = [tv dequeueReusableCellWithIdentifier:@"wear"]
			?: [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"wear"];
	NSDictionary *wear = self.wears[ip.row];
	cell.selectionStyle = UITableViewCellSelectionStyleNone;
	cell.textLabel.text = OBPastWearDay(wear[@"date"]);
	cell.textLabel.font = OBSerifFont(18);
	cell.textLabel.textColor = OBInkColor();
	cell.detailTextLabel.text = [self piecesOf:wear];
	cell.detailTextLabel.numberOfLines = 0;
	cell.detailTextLabel.font = [UIFont systemFontOfSize:13];
	cell.detailTextLabel.textColor = OBMutedColor();
	// The shirt's small photo; a fixed-size placeholder first so the text lines up.
	OBItem *shirt = self.items[@(OBWearPiece(wear, @"shirt"))];
	cell.tag = shirt.itemID;
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(42, 56)];
	cell.imageView.image = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[OBLineColor() setFill];
		UIRectFill(CGRectMake(0, 0, 42, 56));
	}];
	if (shirt) [[OBClient shared] photoForItem:shirt thumbnail:YES done:^(UIImage *image) {
		if (!image || cell.tag != shirt.itemID) return;
		UIGraphicsImageRenderer *small = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(42, 56)];
		cell.imageView.image = [small imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
			[image drawInRect:CGRectMake(0, 0, 42, 56)];
		}];
		[cell setNeedsLayout];
	}];
	return cell;
}

// Swipe left shows Delete; tapping it asks first, and only Remove sends DELETE /wears/ID.
- (void)tableView:(UITableView *)tv commitEditingStyle:(UITableViewCellEditingStyle)style
		forRowAtIndexPath:(NSIndexPath *)ip {
	if (style != UITableViewCellEditingStyleDelete) return;
	NSDictionary *wear = self.wears[ip.row];
	__weak OBPastWearsViewController *weak = self;
	UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Remove this wear?"
			message:[NSString stringWithFormat:@"%@: %@", OBPastWearDay(wear[@"date"]), [self piecesOf:wear]]
			preferredStyle:UIAlertControllerStyleAlert];
	[a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:^(UIAlertAction *x) {
		[weak.table setEditing:NO animated:YES];
	}]];
	[a addAction:[UIAlertAction actionWithTitle:@"Remove" style:UIAlertActionStyleDestructive
			handler:^(UIAlertAction *x) {
		[weak removeWear:wear];
	}]];
	[self presentViewController:a animated:YES completion:nil];
}

- (void)removeWear:(NSDictionary *)wear {
	__weak OBPastWearsViewController *weak = self;
	[[OBClient shared] deleteWear:OBWearPiece(wear, @"id") done:^(NSError *error) {
		[weak.table setEditing:NO animated:YES];
		if (error) {
			[weak showError:error];
			[weak reload]; // back to what the server has
			return;
		}
		// by id: a reload while DELETE was out may have put new dictionaries in the list
		long wearID = OBWearPiece(wear, @"id");
		NSUInteger row = [weak.wears indexOfObjectPassingTest:^BOOL(NSDictionary *w, NSUInteger i, BOOL *stop) {
			return OBWearPiece(w, @"id") == wearID;
		}];
		if (row == NSNotFound) return;
		[weak.wears removeObjectAtIndex:row];
		[weak.table deleteRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:row inSection:0]]
				withRowAnimation:UITableViewRowAnimationAutomatic];
		weak.empty.hidden = weak.wears.count > 0;
	}];
}

@end
