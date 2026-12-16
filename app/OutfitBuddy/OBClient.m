// The closet server's API for the app (see OBClient.h and docs/API.md).
#import "OBClient.h"
#import <Security/Security.h>
#import <ImageIO/ImageIO.h>
#include "OBPhotoCore.h"

NSString *const OBServerErrorDomain = @"OutfitBuddyServer";
NSString *const OBItemDeletedNotification = @"OBItemDeleted";
NSString *const OBOutfitWithPieceNotification = @"OBOutfitWithPiece";

static NSString *OBString(id v) { return [v isKindOfClass:NSString.class] ? v : nil; }

@implementation OBItem

+ (instancetype)itemWithJSON:(id)json {
	if (![json isKindOfClass:NSDictionary.class]) return nil;
	NSDictionary *d = json;
	if (![d[@"id"] isKindOfClass:NSNumber.class]) return nil;
	OBItem *it = [OBItem new];
	it.itemID = [d[@"id"] longValue];
	it.kind = OBString(d[@"kind"]);
	it.status = OBString(d[@"status"]);
	// kind "unknown": added with kind=auto, and tagging has not named it yet (the closet's "Needs a kind").
	BOOL needsKind = [it.kind isEqualToString:@"unknown"];
	if ((!needsKind && ob_kind_from_name(it.kind.UTF8String) < 0) || ob_status_from_name(it.status.UTF8String) < 0)
		return nil;
	it.photo = OBString(d[@"photo"]);
	it.photoURL = OBString(d[@"photo_url"]) ?: (it.photo ? [@"/photos/" stringByAppendingString:it.photo] : nil);
	it.tags = [d[@"tags"] isKindOfClass:NSDictionary.class] ? d[@"tags"] : @{};
	it.taggedBy = OBString(d[@"tagged_by"]);
	it.handTags = [d[@"hand_tags"] isKindOfClass:NSArray.class] ? d[@"hand_tags"] : @[];
	it.tagStatus = OBString(d[@"tag_status"]);
	it.tagError = OBString(d[@"tag_error"]);
	it.hasCutout = [d[@"has_cutout"] isKindOfClass:NSNumber.class] && [d[@"has_cutout"] boolValue];
	it.created = OBString(d[@"created"]);
	return it;
}

- (int)kindIndex { return ob_kind_from_name(self.kind.UTF8String); }
- (int)statusIndex { return ob_status_from_name(self.status.UTF8String); }
- (BOOL)isTagging { return [self.tagStatus isEqualToString:@"tagging"]; }

- (NSString *)name {
	NSString *title = self.kindIndex < 0 ? @"Item" : @(ob_kind_title(self.kindIndex)); // -1: needs a kind
	NSString *color = OBString(self.tags[@"main_color"]);
	if (color.length) {
		NSString *first = [[color substringToIndex:1] uppercaseString];
		return [NSString stringWithFormat:@"%@%@ %@", first, [color substringFromIndex:1], title.lowercaseString];
	}
	return [NSString stringWithFormat:@"%@ %ld", title, self.itemID];
}

- (NSString *)seenKind {
	NSString *seen = OBString(self.tags[@"kind"]);
	// "unknown": Claude could not tell (a kind=auto item), so it says nothing against the kind the user set.
	return seen.length && ![seen isEqualToString:@"unknown"] && ![seen isEqualToString:self.kind] ? seen : nil;
}

- (NSString *)subkind {
	NSString *s = OBString(self.tags[@"subkind"]);
	return s.length ? s : nil;
}

- (NSString *)subkindTitle { return OBSubkindTitle(self.subkind); }

- (NSString *)cut {
	NSString *s = OBString(self.tags[@"cut"]);
	return s.length ? s : nil;
}

- (NSArray<NSString *> *)styles {
	NSMutableArray *out = [NSMutableArray array];
	id list = self.tags[@"style"];
	if ([list isKindOfClass:NSArray.class])
		for (id w in list)
			if ([w isKindOfClass:NSString.class] && [w length]) [out addObject:w];
	return out;
}

@end

NSString *OBSubkindTitle(NSString *subkind) {
	if (!subkind.length) return nil;
	NSArray<NSString *> *parts = [subkind componentsSeparatedByString:@"-"];
	NSMutableString *out = [parts[0] mutableCopy];
	for (NSUInteger i = 1; i < parts.count; i++)
		[out appendFormat:@"%@%@", parts[i - 1].length == 1 ? @"-" : @" ", parts[i]]; // T-shirt, V-neck
	return [[out substringToIndex:1].uppercaseString stringByAppendingString:[out substringFromIndex:1]];
}

@implementation OBSettings
+ (instancetype)settingsWithJSON:(id)json {
	if (![json isKindOfClass:NSDictionary.class] || ![json[@"repeat_days"] isKindOfClass:NSDictionary.class]) return nil;
	NSMutableDictionary *days = [NSMutableDictionary dictionary];
	[json[@"repeat_days"] enumerateKeysAndObjectsUsingBlock:^(id key, id value, BOOL *stop) {
		if ([key isKindOfClass:NSString.class] && [value isKindOfClass:NSNumber.class]) days[key] = value;
	}];
	OBSettings *s = [OBSettings new];
	s.repeatDays = days;
	return s;
}
@end

static SecCertificateRef OBHomeCA(void) {
	static SecCertificateRef ca = NULL;
	static dispatch_once_t once;
	dispatch_once(&once, ^{
		NSString *path = [[NSBundle mainBundle] pathForResource:@"home-ca" ofType:@"der"];
		NSData *der = path ? [NSData dataWithContentsOfFile:path] : nil;
		if (der.length) ca = SecCertificateCreateWithData(NULL, (__bridge CFDataRef)der);
		if (!ca) NSLog(@"OutfitBuddy: no home-ca.der built in; using the phone's trusted certificates");
	});
	return ca;
}

@interface OBClient ()
@property (nonatomic, strong) NSURLSession *session;
@property (nonatomic, strong) NSCache *photos;
@end

@implementation OBClient

+ (instancetype)shared {
	static OBClient *client;
	static dispatch_once_t once;
	dispatch_once(&once, ^{ client = [OBClient new]; });
	return client;
}

- (instancetype)init {
	if ((self = [super init])) {
		NSString *s = [[NSUserDefaults standardUserDefaults] stringForKey:@"OBServerURL"];
		if (!s.length) s = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"OutfitBuddyServerURL"];
		_hasServer = s.length > 0;
		// No address yet: a name that never resolves, so every load shows the cover with its Server address button.
		_baseURL = [NSURL URLWithString:(s.length ? s : @"https://outfit-buddy.invalid")];
		_session = [self makeSession];
		_photos = [NSCache new];
		_photos.countLimit = 200;
	}
	return self;
}

- (BOOL)setServerAddress:(NSString *)text {
	NSString *s = [text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
	if (!s.length) return NO;
	if (![s.lowercaseString hasPrefix:@"https://"] && ![s.lowercaseString hasPrefix:@"http://"]) s = [@"https://" stringByAppendingString:s];
	while ([s hasSuffix:@"/"]) s = [s substringToIndex:s.length - 1];
	NSURL *url = [NSURL URLWithString:s];
	if (!url.host.length) return NO;
	if (!url.port && ![s.lowercaseString hasPrefix:@"http://"]) {
		url = [NSURL URLWithString:[NSString stringWithFormat:@"%@://%@:8446", url.scheme, url.host]];
	}
	[[NSUserDefaults standardUserDefaults] setObject:url.absoluteString forKey:@"OBServerURL"];
	_baseURL = url;
	_hasServer = YES;
	[self.photos removeAllObjects];
	[self resetSession];
	return YES;
}

- (NSString *)serverName {
	if (!self.hasServer) return @"your closet server";
	NSString *host = self.baseURL.host ?: @"your computer";
	return [host hasSuffix:@".local"] ? [host substringToIndex:host.length - 6] : host;
}

- (NSURL *)urlFor:(NSString *)path {
	return [NSURL URLWithString:path relativeToURL:self.baseURL].absoluteURL;
}

- (NSURLSession *)makeSession {
	NSURLSessionConfiguration *config = [NSURLSessionConfiguration ephemeralSessionConfiguration];
	config.timeoutIntervalForRequest = 15;
	return [NSURLSession sessionWithConfiguration:config delegate:self delegateQueue:nil];
}

// A new session: drops connections (and mDNS answers) that went stale while the app was in the background
// or the Wi-Fi changed. Requests already running finish on the old one. Main queue only.
- (void)resetSession {
	[self resetSessionIf:self.session];
}

// Resets only when `used` is still the current session: many requests failing on one stuck session (a
// closet grid of photos) reset it once, not once each.
- (void)resetSessionIf:(NSURLSession *)used {
	if (used != self.session) return;
	NSURLSession *old = self.session;
	self.session = [self makeSession];
	[old finishTasksAndInvalidate];
}

// Runs a request, trying again after a can't-reach failure as ob_retry_delay says; after the last failure
// the session is reset, so the next request (Try again) starts fresh. done runs on the main queue.
- (void)run:(NSURLRequest *)req failures:(int)failures
		done:(void (^)(NSData *data, NSURLResponse *resp, NSError *error))done {
	NSURLSession *used = self.session;
	[[used dataTaskWithRequest:req completionHandler:^(NSData *data, NSURLResponse *resp, NSError *error) {
		dispatch_async(dispatch_get_main_queue(), ^{
			if (!error) {
				done(data, resp, nil);
				return;
			}
			int n = failures + 1;
			int urlError = [error.domain isEqualToString:NSURLErrorDomain];
			double wait = ob_retry_delay(req.HTTPMethod.UTF8String, n, urlError, (long)error.code);
			if (wait < 0) {
				if (ob_net_problem(urlError, (long)error.code) == OB_NET_UNREACHABLE) [self resetSessionIf:used];
				NSLog(@"OutfitBuddy: %@ %@ failed after %d tries: %@", req.HTTPMethod, req.URL.path, n, error);
				done(data, resp, error);
				return;
			}
			if (n >= 2) [self resetSessionIf:used]; // a second failure: maybe the session itself is stuck
			dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(wait * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
				[self run:req failures:n done:done];
			});
		});
	}] resume];
}

// Sends a request and hands back the parsed JSON, or an error: a network one, or OBServerErrorDomain for a
// 4xx/5xx answer (with the server's "error" text).
- (void)send:(NSMutableURLRequest *)req done:(void (^)(id json, NSError *error))done {
	[self run:[req copy] failures:0 done:^(NSData *data, NSURLResponse *resp, NSError *error) {
		id json = nil;
		if (!error) {
			NSInteger code = [resp isKindOfClass:NSHTTPURLResponse.class] ? [(NSHTTPURLResponse *)resp statusCode] : 0;
			json = data.length ? [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL] : nil;
			if (code < 200 || code >= 300) {
				NSString *why = [json isKindOfClass:NSDictionary.class] ? OBString(json[@"error"]) : nil;
				error = [NSError errorWithDomain:OBServerErrorDomain code:code userInfo:@{
					NSLocalizedDescriptionKey: why ?: [NSString stringWithFormat:@"The closet server answered %ld.", (long)code]}];
				json = nil;
			} else if (!json && code != 204) { // 204 No Content (DELETE /wears/ID): success, no body
				error = [NSError errorWithDomain:OBServerErrorDomain code:code userInfo:@{
					NSLocalizedDescriptionKey: @"The closet server's answer was not JSON."}];
			}
		}
		done(json, error);
	}];
}

- (NSMutableURLRequest *)request:(NSString *)method path:(NSString *)path json:(id)body {
	NSMutableURLRequest *req = [NSMutableURLRequest requestWithURL:[self urlFor:path]];
	req.HTTPMethod = method;
	if (body) {
		req.HTTPBody = [NSJSONSerialization dataWithJSONObject:body options:0 error:NULL];
		[req setValue:@"application/json" forHTTPHeaderField:@"Content-Type"];
	}
	return req;
}

- (void)itemRequest:(NSMutableURLRequest *)req done:(void (^)(OBItem *, NSError *))done {
	[self send:req done:^(id json, NSError *error) {
		OBItem *item = error ? nil : [OBItem itemWithJSON:json];
		if (!error && !item) error = [NSError errorWithDomain:OBServerErrorDomain code:0
				userInfo:@{NSLocalizedDescriptionKey: @"The closet server sent an item the app cannot read."}];
		done(item, error);
	}];
}

- (void)items:(void (^)(NSArray<OBItem *> *, NSError *))done {
	char path[64];
	ob_items_path(path, sizeof path, NULL, NULL);
	[self send:[self request:@"GET" path:@(path) json:nil] done:^(id json, NSError *error) {
		NSMutableArray *items = [NSMutableArray array];
		if ([json isKindOfClass:NSArray.class])
			for (id d in json) {
				OBItem *it = [OBItem itemWithJSON:d];
				if (it) [items addObject:it];
			}
		done(error ? nil : items, error);
	}];
}

- (void)item:(long)itemID done:(void (^)(OBItem *, NSError *))done {
	[self itemRequest:[self request:@"GET" path:[NSString stringWithFormat:@"/items/%ld", itemID] json:nil] done:done];
}

- (void)addItemOfKind:(NSString *)kind jpeg:(NSData *)jpeg done:(void (^)(OBItem *, NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/items?kind=%@", kind];
	NSMutableURLRequest *req = [self request:@"POST" path:path json:nil];
	req.HTTPBody = jpeg;
	req.timeoutInterval = 60;
	[req setValue:@"image/jpeg" forHTTPHeaderField:@"Content-Type"];
	[self itemRequest:req done:done];
}

- (void)changeItem:(long)itemID fields:(NSDictionary *)fields done:(void (^)(OBItem *, NSError *))done {
	[self itemRequest:[self request:@"PATCH" path:[NSString stringWithFormat:@"/items/%ld", itemID] json:fields]
			done:done];
}

- (void)changeKindOfItem:(long)itemID to:(NSString *)kind done:(void (^)(OBItem *, NSError *))done {
	[self changeItem:itemID fields:@{@"kind": kind} done:done];
}

- (void)retagItem:(long)itemID done:(void (^)(OBItem *, NSError *))done {
	[self itemRequest:[self request:@"POST" path:[NSString stringWithFormat:@"/items/%ld/retag", itemID] json:nil]
			done:done];
}

- (void)regradeKind:(NSString *)kind done:(void (^)(NSArray<OBItem *> *, NSError *))done {
	[self send:[self request:@"POST" path:@"/items/retag" json:@{@"kind": kind}] done:^(id json, NSError *error) {
		NSMutableArray *items = [NSMutableArray array];
		id list = [json isKindOfClass:NSDictionary.class] ? json[@"items"] : nil;
		if ([list isKindOfClass:NSArray.class])
			for (id d in list) {
				OBItem *it = [OBItem itemWithJSON:d];
				if (it) [items addObject:it];
			}
		done(error ? nil : items, error);
	}];
}

- (void)deleteItem:(long)itemID done:(void (^)(NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/items/%ld", itemID];
	[self send:[self request:@"DELETE" path:path json:nil] done:^(id json, NSError *error) {
		if (!error) {
			[NSNotificationCenter.defaultCenter postNotificationName:OBItemDeletedNotification object:self
					userInfo:@{@"id": @(itemID)}];
		}
		done(error);
	}];
}

- (void)addRule:(NSDictionary *)body done:(void (^)(NSDictionary *, NSError *))done {
	[self send:[self request:@"POST" path:@"/rules/confirm" json:body] done:^(id json, NSError *error) {
		done([json isKindOfClass:NSDictionary.class] ? json : nil, error);
	}];
}

- (void)addNoteRule:(NSString *)text done:(void (^)(NSDictionary *, NSError *))done {
	[self addRule:@{@"type": @"note", @"text": text} done:done];
}

- (void)addNeverPair:(long)first with:(long)second done:(void (^)(NSDictionary *, NSError *))done {
	[self addRule:@{@"type": @"never_pair", @"items": @[@(first), @(second)]} done:done];
}

- (void)wearsInLastDays:(long)days done:(void (^)(NSArray<NSDictionary *> *, NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/wears?days=%ld", MAX(1L, MIN(days, 3650L))];
	[self send:[self request:@"GET" path:path json:nil] done:^(id json, NSError *error) {
		NSMutableArray *wears = [NSMutableArray array];
		if ([json isKindOfClass:NSArray.class])
			for (id w in json)
				if ([w isKindOfClass:NSDictionary.class]) [wears addObject:w];
		done(error ? nil : wears, error);
	}];
}

- (void)deleteWear:(long)wearID done:(void (^)(NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/wears/%ld", wearID];
	[self send:[self request:@"DELETE" path:path json:nil] done:^(id json, NSError *error) {
		if (done) done(error);
	}];
}

- (void)settingsRequest:(NSMutableURLRequest *)req done:(void (^)(OBSettings *, NSError *))done {
	[self send:req done:^(id json, NSError *error) {
		OBSettings *s = error ? nil : [OBSettings settingsWithJSON:json];
		if (!error && !s) error = [NSError errorWithDomain:OBServerErrorDomain code:0
				userInfo:@{NSLocalizedDescriptionKey: @"The closet server sent settings the app cannot read."}];
		done(s, error);
	}];
}

- (void)settings:(void (^)(OBSettings *, NSError *))done {
	[self settingsRequest:[self request:@"GET" path:@"/settings" json:nil] done:done];
}

- (void)changeRepeatDays:(NSDictionary<NSString *, NSNumber *> *)days done:(void (^)(OBSettings *, NSError *))done {
	[self settingsRequest:[self request:@"PATCH" path:@"/settings" json:@{@"repeat_days": days}] done:done];
}

// The strings in a JSON list (others left out); empty for anything else.
static NSArray<NSString *> *OBWords(id list) {
	NSMutableArray *words = [NSMutableArray array];
	if ([list isKindOfClass:NSArray.class])
		for (id w in list)
			if ([w isKindOfClass:NSString.class]) [words addObject:w];
	return words;
}

// A JSON object of word lists per kind ({"shirt": [...], "belt": []}); empty for anything else.
static NSDictionary<NSString *, NSArray<NSString *> *> *OBWordLists(id lists) {
	NSMutableDictionary *out = [NSMutableDictionary dictionary];
	if (![lists isKindOfClass:NSDictionary.class]) return out;
	for (id kind in lists)
		if ([kind isKindOfClass:NSString.class]) out[kind] = OBWords(lists[kind]);
	return out;
}

- (void)subkinds:(void (^)(NSDictionary<NSString *, NSArray<NSString *> *> *, NSError *))done {
	if (_cachedSubkinds) {
		done(_cachedSubkinds, nil);
		return;
	}
	[self send:[self request:@"GET" path:@"/kinds" json:nil] done:^(id json, NSError *error) {
		id lists = [json isKindOfClass:NSDictionary.class] ? json[@"subkinds"] : nil;
		if (error || ![lists isKindOfClass:NSDictionary.class]) {
			done(nil, error ?: [NSError errorWithDomain:OBServerErrorDomain code:0
					userInfo:@{NSLocalizedDescriptionKey: @"The closet server sent subkinds the app cannot read."}]);
			return;
		}
		NSDictionary *out = OBWordLists(lists);
		self->_cachedCuts = OBWordLists(json[@"cuts"]); // an older server sends none: no cut line
		self->_cachedStyles = OBWords(json[@"styles"]);
		self->_cachedSubkinds = out;
		done(out, nil);
	}];
}

- (void)health:(void (^)(NSDictionary *, NSError *))done {
	[self send:[self request:@"GET" path:@"/health" json:nil] done:^(id json, NSError *error) {
		done([json isKindOfClass:NSDictionary.class] ? json : nil, error);
	}];
}

static UIImage *OBThumbnail(UIImage *image) {
	CGFloat w = 240, h = 320; // 3:4, about three columns on a phone at 2x-3x
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(w, h)];
	return [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		CGFloat scale = MAX(w / image.size.width, h / image.size.height);
		CGSize s = CGSizeMake(image.size.width * scale, image.size.height * scale);
		[image drawInRect:CGRectMake((w - s.width) / 2, (h - s.height) / 2, s.width, s.height)];
	}];
}

// The JPEG decoded upright with its long side at most maxSide pixels: a full-resolution photo (when the server
// sends the original, as one without Pillow does) never sits in memory at 4032 px. nil when unreadable.
static UIImage *OBDecodePhoto(NSData *data, int maxSide) {
	if (!data.length) return nil;
	CGImageSourceRef source = CGImageSourceCreateWithData((__bridge CFDataRef)data, NULL);
	if (!source) return nil;
	NSDictionary *options = @{(id)kCGImageSourceCreateThumbnailFromImageAlways: @YES,
			(id)kCGImageSourceCreateThumbnailWithTransform: @YES, (id)kCGImageSourceShouldCacheImmediately: @YES,
			(id)kCGImageSourceThumbnailMaxPixelSize: @(maxSide)};
	CGImageRef cg = CGImageSourceCreateThumbnailAtIndex(source, 0, (__bridge CFDictionaryRef)options);
	CFRelease(source);
	if (!cg) return nil;
	UIImage *image = [UIImage imageWithCGImage:cg];
	CGImageRelease(cg);
	return image;
}

- (void)photoForItem:(OBItem *)item thumbnail:(BOOL)thumbnail done:(void (^)(UIImage *))done {
	if (!item.photoURL) {
		done(nil);
		return;
	}
	NSString *key = [item.photoURL stringByAppendingString:thumbnail ? @"#thumb" : @""];
	UIImage *cached = [self.photos objectForKey:key];
	if (cached) {
		done(cached);
		return;
	}
	NSString *sized = [item.photoURL stringByAppendingString:thumbnail ? @"?size=small" : @"?size=screen"];
	NSURLRequest *req = [NSURLRequest requestWithURL:[self urlFor:sized]];
	[self run:req failures:0 done:^(NSData *data, NSURLResponse *resp, NSError *error) {
		dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{ // decode off the main queue
			UIImage *image = error ? nil : OBDecodePhoto(data, thumbnail ? OB_SMALL_SIDE : OB_SCREEN_SIDE);
			if (image && thumbnail) image = OBThumbnail(image);
			if (image) [self.photos setObject:image forKey:key];
			dispatch_async(dispatch_get_main_queue(), ^{ done(image); });
		});
	}];
}

static NSString *OBCutoutKey(long itemID) { return [NSString stringWithFormat:@"cutout#%ld", itemID]; }
static NSString *OBCutoutTileKey(long itemID) { return [NSString stringWithFormat:@"cutout#%ld#tile", itemID]; }

// A cut-out made small for a Closet tile: fitted whole (aspect fit) in the thumbnails' 240 x 320, its clear
// background kept, so a 1200 px PNG never sits in the grid at full size.
static UIImage *OBCutoutTile(UIImage *image) {
	CGFloat scale = MIN(1, MIN(240 / image.size.width, 320 / image.size.height));
	CGSize s = CGSizeMake(MAX(1, round(image.size.width * scale)), MAX(1, round(image.size.height * scale)));
	UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
	format.opaque = NO;
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:s format:format];
	return [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
		[image drawInRect:CGRectMake(0, 0, s.width, s.height)];
	}];
}

- (void)tileForItem:(OBItem *)item done:(void (^)(UIImage *, BOOL))done {
	void (^photo)(void) = ^{
		[self photoForItem:item thumbnail:YES done:^(UIImage *image) { done(image, NO); }];
	};
	if (!item.hasCutout) {
		photo();
		return;
	}
	NSString *key = OBCutoutTileKey(item.itemID);
	UIImage *cached = [self.photos objectForKey:key];
	if (cached) {
		done(cached, YES);
		return;
	}
	[self cutoutForItem:item done:^(UIImage *cutout) {
		if (!cutout) { // not loaded (the server is away, or lost it): the photo keeps the grid even
			photo();
			return;
		}
		dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{ // draw off the main queue
			UIImage *tile = OBCutoutTile(cutout);
			[self.photos setObject:tile forKey:key];
			dispatch_async(dispatch_get_main_queue(), ^{ done(tile, YES); });
		});
	}];
}

- (void)addCutout:(NSData *)png toItem:(long)itemID done:(void (^)(OBItem *, NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/items/%ld/cutout", itemID];
	NSMutableURLRequest *req = [self request:@"POST" path:path json:nil];
	req.HTTPBody = png;
	req.timeoutInterval = 60;
	[req setValue:@"image/png" forHTTPHeaderField:@"Content-Type"];
	[self itemRequest:req done:^(OBItem *item, NSError *error) {
		UIImage *image = error ? nil : [UIImage imageWithData:png];
		if (image) [self.photos setObject:image forKey:OBCutoutKey(itemID)];
		if (!error) [self.photos removeObjectForKey:OBCutoutTileKey(itemID)]; // the tile shows the new one
		done(item, error);
	}];
}

- (void)cutoutForItem:(OBItem *)item done:(void (^)(UIImage *))done {
	NSString *key = OBCutoutKey(item.itemID);
	UIImage *cached = [self.photos objectForKey:key];
	if (cached || !item.hasCutout) {
		done(cached);
		return;
	}
	NSString *path = [NSString stringWithFormat:@"/items/%ld/cutout", item.itemID];
	[self run:[NSURLRequest requestWithURL:[self urlFor:path]] failures:0
			done:^(NSData *data, NSURLResponse *resp, NSError *error) {
		NSInteger code = [resp isKindOfClass:NSHTTPURLResponse.class] ? [(NSHTTPURLResponse *)resp statusCode] : 0;
		UIImage *image = error || code != 200 ? nil : [UIImage imageWithData:data];
		if (image) [self.photos setObject:image forKey:key];
		done(image);
	}];
}

- (void)wornPictureFor:(NSDictionary *)ids done:(void (^)(UIImage *, NSError *))done {
	NSString *key = [NSString stringWithFormat:@"worn#%@-%@-%@-%@", ids[@"shirt"], ids[@"pants"], ids[@"shoes"],
			ids[@"jacket"] ?: @0];
	UIImage *cached = [self.photos objectForKey:key];
	if (cached) {
		done(cached, nil);
		return;
	}
	NSMutableURLRequest *req = [self request:@"POST" path:@"/worn-pictures" json:ids];
	req.timeoutInterval = 120; // the image model takes 10-60 s
	[self run:[req copy] failures:0 done:^(NSData *data, NSURLResponse *resp, NSError *error) {
		UIImage *image = nil;
		if (!error) {
			NSInteger code = [resp isKindOfClass:NSHTTPURLResponse.class] ? [(NSHTTPURLResponse *)resp statusCode] : 0;
			if (code == 200) image = [UIImage imageWithData:data];
			if (!image) {
				id json = data.length ? [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL] : nil;
				NSString *why = [json isKindOfClass:NSDictionary.class] ? OBString(json[@"error"]) : nil;
				error = [NSError errorWithDomain:OBServerErrorDomain code:code userInfo:@{
					NSLocalizedDescriptionKey: why ?: [NSString stringWithFormat:@"The closet server answered %ld.", (long)code]}];
			}
		}
		if (image) [self.photos setObject:image forKey:key];
		done(image, error);
	}];
}

+ (int)problemWith:(NSError *)error {
	if (!error) return OB_NET_OK;
	return ob_net_problem([error.domain isEqualToString:NSURLErrorDomain], (long)error.code);
}

+ (NSString *)titleFor:(NSError *)error {
	NSString *server = [OBClient shared].serverName;
	if (![OBClient shared].hasServer) return @"Connect to your closet";
	switch ([self problemWith:error]) {
	case OB_NET_UNREACHABLE: return [NSString stringWithFormat:@"Can't reach %@", server];
	case OB_NET_UNTRUSTED: return [NSString stringWithFormat:@"That isn't your %@", server];
	default: return @"Something went wrong";
	}
}

+ (NSString *)messageFor:(NSError *)error {
	if (![OBClient shared].hasServer)
		return @"Tap Server address and type the address setup.sh printed on your computer, like my-pc.local:8446.";
	switch ([self problemWith:error]) {
	case OB_NET_UNREACHABLE:
		return @"Is your phone on the same Wi-Fi as the computer, and is Outfit Buddy running there? "
				"Check the address with Server address, and that Settings > Outfit Buddy > Local Network is on.";
	case OB_NET_UNTRUSTED:
		return @"A server answered, but its certificate isn't trusted. Install and trust the Outfit Buddy Home CA "
				"from your computer (see the README), then Try again.";
	default:
		return error.localizedDescription ?: @"Unknown error.";
	}
}

// Trust only servers that chain to the Home CA (anchors only, system roots ignored).
// A server that does not is refused, whatever the host.
- (void)URLSession:(NSURLSession *)session didReceiveChallenge:(NSURLAuthenticationChallenge *)challenge
		completionHandler:(void (^)(NSURLSessionAuthChallengeDisposition, NSURLCredential *))completion {
	NSURLProtectionSpace *space = challenge.protectionSpace;
	if (![space.authenticationMethod isEqualToString:NSURLAuthenticationMethodServerTrust]) {
		completion(NSURLSessionAuthChallengePerformDefaultHandling, nil);
		return;
	}
	SecTrustRef trust = space.serverTrust;
	SecCertificateRef ca = OBHomeCA();
	if (!ca) { // no CA built in: iOS decides, which trusts the Home CA once it is installed and turned on in Settings
		completion(NSURLSessionAuthChallengePerformDefaultHandling, nil);
		return;
	}
	if (!trust) {
		completion(NSURLSessionAuthChallengeCancelAuthenticationChallenge, nil);
		return;
	}
	SecPolicyRef policy = SecPolicyCreateSSL(true, (__bridge CFStringRef)space.host);
	SecTrustSetPolicies(trust, policy);
	CFRelease(policy);
	NSArray *anchors = @[(__bridge id)ca];
	SecTrustSetAnchorCertificates(trust, (__bridge CFArrayRef)anchors);
	SecTrustSetAnchorCertificatesOnly(trust, true);
	CFErrorRef error = NULL;
	if (SecTrustEvaluateWithError(trust, &error)) {
		completion(NSURLSessionAuthChallengeUseCredential, [NSURLCredential credentialForTrust:trust]);
	} else {
		NSLog(@"OutfitBuddy: %@ does not chain to the Home CA: %@", space.host, (__bridge NSError *)error);
		if (error) CFRelease(error);
		completion(NSURLSessionAuthChallengeCancelAuthenticationChallenge, nil);
	}
}

@end
