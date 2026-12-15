// Outfits, feedback, rules and favorites (see OBOutfit.h and docs/API.md).
#import "OBOutfit.h"

static NSString *OBStr(id v) { return [v isKindOfClass:NSString.class] ? v : nil; }
static NSNumber *OBNum(id v) { return [v isKindOfClass:NSNumber.class] ? v : nil; }
static NSArray *OBList(id v) { return [v isKindOfClass:NSArray.class] ? v : @[]; }

static NSError *OBUnreadable(NSString *what) {
	return [NSError errorWithDomain:OBServerErrorDomain code:0 userInfo:@{
		NSLocalizedDescriptionKey: [NSString stringWithFormat:@"The closet server sent %@ the app cannot read.", what]}];
}

// OBClient's own request helpers (OBClient.m), used here for the outfit routes.
@interface OBClient (Requests)
- (void)send:(NSMutableURLRequest *)req done:(void (^)(id json, NSError *error))done;
- (NSMutableURLRequest *)request:(NSString *)method path:(NSString *)path json:(id)body;
@end

// Whether item may fill slot: its own kind, or the slot its also_as tag names (a two-way piece: a shirt worn
// open as the layer in the jacket's place, or a jacket worn as the shirt; the server's db.fits_slot()).
static BOOL OBFitsSlot(OBItem *item, NSString *slot) {
	if ([item.kind isEqualToString:slot]) return YES;
	NSString *other = [item.kind isEqualToString:@"shirt"] ? @"jacket" : [item.kind isEqualToString:@"jacket"] ? @"shirt" : nil;
	return other && [other isEqualToString:slot] && [item.tags[@"also_as"] isEqual:slot];
}

// A saved favorite: the server took it, so a shirt or jacket in either of those two slots stays, even when the user
// has since turned its also_as off (else the card would say "Jacket missing" beside a Hide jacket toggle).
static BOOL OBFitsSavedSlot(OBItem *item, NSString *slot) {
	if (OBFitsSlot(item, slot)) return YES;
	NSArray *twoWay = @[@"shirt", @"jacket"];
	return [twoWay containsObject:item.kind] && [twoWay containsObject:slot];
}

@implementation OBOutfit

+ (instancetype)outfitWithJSON:(id)json vibe:(NSString *)vibe weather:(NSDictionary *)weather {
	if (![json isKindOfClass:NSDictionary.class] || !OBNum(json[@"id"])) return nil;
	NSDictionary *d = json;
	OBOutfit *o = [OBOutfit new];
	o.outfitID = [d[@"id"] longValue];
	o.vibe = OBStr(d[@"vibe"]) ?: vibe;
	o.why = OBStr(d[@"why"]) ?: @"";
	NSMutableDictionary *ids = [NSMutableDictionary dictionary];
	if ([d[@"outfit"] isKindOfClass:NSDictionary.class])
		[d[@"outfit"] enumerateKeysAndObjectsUsingBlock:^(id key, id value, BOOL *stop) {
			if (OBNum(value) && ob_kind_from_name(OBStr(key).UTF8String) >= 0) ids[key] = value;
		}];
	NSMutableDictionary *pieces = [NSMutableDictionary dictionary];
	if ([d[@"pieces"] isKindOfClass:NSDictionary.class])
		[d[@"pieces"] enumerateKeysAndObjectsUsingBlock:^(id key, id value, BOOL *stop) {
			OBItem *it = [OBItem itemWithJSON:value];
			if (it && OBStr(key) && OBFitsSlot(it, key)) pieces[key] = it;
		}];
	if (!ids[@"shirt"] || !ids[@"pants"] || !ids[@"shoes"]) return nil;
	o.ids = ids;
	o.pieces = pieces;
	o.weather = [d[@"weather"] isKindOfClass:NSDictionary.class] ? d[@"weather"] : weather;
	return o;
}

- (BOOL)hasJacket { return self.ids[@"jacket"] != nil; }
- (BOOL)hasBelt { return self.ids[@"belt"] != nil; }
- (BOOL)hasWatch { return self.ids[@"watch"] != nil; }
- (size_t)beltWatchOrder:(int *)out { return ob_belt_watch_order(self.hasBelt, self.hasWatch, out); }

- (OBItem *)pieceOfKind:(int)kind {
	const char *name = ob_kind_name(kind);
	return name ? self.pieces[@(name)] : nil;
}

- (NSString *)weatherLine {
	if (!self.weather) return nil;
	double v[4];
	NSArray *keys = @[@"high", @"low", @"feels_like", @"rain_chance"];
	for (int i = 0; i < 4; i++) {
		NSNumber *n = OBNum(self.weather[keys[i]]);
		v[i] = n ? n.doubleValue : OB_NO_VALUE;
	}
	char buf[160];
	int n = ob_weather_line(buf, sizeof buf, v[0], v[1], v[2], v[3]);
	return n > 0 ? @(buf) : nil;
}

- (NSDictionary *)wearBodyWithJacket:(BOOL)withJacket {
	NSMutableDictionary *body = [NSMutableDictionary dictionary];
	for (NSString *k in @[@"shirt", @"pants", @"shoes", @"belt", @"watch"]) body[k] = self.ids[k]; // nil: left out
	if (withJacket && self.ids[@"jacket"]) body[@"jacket"] = self.ids[@"jacket"];
	return body;
}

@end

@implementation OBPick

+ (instancetype)pickWithJSON:(id)json {
	if (![json isKindOfClass:NSDictionary.class]) return nil;
	NSString *vibe = OBStr(json[@"vibe"]) ?: @"";
	NSDictionary *weather = [json[@"weather"] isKindOfClass:NSDictionary.class] ? json[@"weather"] : nil;
	OBOutfit *main = [OBOutfit outfitWithJSON:json vibe:vibe weather:weather];
	if (!main) return nil;
	NSMutableArray *outfits = [NSMutableArray arrayWithObject:main];
	for (id alt in OBList(json[@"alternates"])) {
		OBOutfit *o = [OBOutfit outfitWithJSON:alt vibe:vibe weather:weather];
		if (o) [outfits addObject:o];
	}
	OBPick *p = [OBPick new];
	p.vibe = vibe;
	p.outfits = outfits;
	return p;
}

@end

@implementation OBFeedback

+ (instancetype)feedbackWithJSON:(id)json {
	if (![json isKindOfClass:NSDictionary.class]) return nil;
	OBFeedback *f = [OBFeedback new];
	f.type = OBStr(json[@"type"]) ?: @"";
	f.pick = [OBPick pickWithJSON:json[@"outfit"]];
	if (!f.pick) {
		NSDictionary *e = [json[@"outfit_error"] isKindOfClass:NSDictionary.class] ? json[@"outfit_error"] : @{};
		NSString *why = OBStr(e[@"error"]) ?: @"No outfit came back.";
		f.pickError = [NSError errorWithDomain:OBServerErrorDomain code:[OBNum(e[@"status"]) integerValue]
				userInfo:@{NSLocalizedDescriptionKey: why}];
	}
	NSMutableArray *applied = [NSMutableArray array], *proposed = [NSMutableArray array];
	for (id a in OBList(json[@"applied"]))
		if ([a isKindOfClass:NSDictionary.class]) [applied addObject:a];
	for (id p in OBList(json[@"proposed"]))
		if ([p isKindOfClass:NSDictionary.class]) [proposed addObject:p];
	NSMutableArray *skipped = [NSMutableArray array];
	for (id s in OBList(json[@"skipped"]))
		if (OBStr(s)) [skipped addObject:s];
	f.applied = applied;
	f.proposed = proposed;
	f.skipped = skipped;
	f.understood = OBStr(json[@"understood"]);
	return f;
}

@end

@implementation OBRule

+ (instancetype)ruleWithJSON:(id)json {
	if (![json isKindOfClass:NSDictionary.class] || !OBNum(json[@"id"]) || !OBStr(json[@"type"])) return nil;
	OBRule *r = [OBRule new];
	r.ruleID = [json[@"id"] longValue];
	r.type = json[@"type"];
	r.text = OBStr(json[@"text"]);
	r.reason = OBStr(json[@"reason"]);
	NSMutableArray *items = [NSMutableArray array], *pieces = [NSMutableArray array];
	for (id n in OBList(json[@"items"]))
		if (OBNum(n)) [items addObject:n];
	for (id p in OBList(json[@"pieces"])) {
		OBItem *it = [OBItem itemWithJSON:p];
		if (it) [pieces addObject:it];
	}
	r.items = items;
	r.pieces = pieces;
	return r;
}

- (BOOL)isNote { return [self.type isEqualToString:@"note"]; }

- (OBItem *)pieceWithID:(NSNumber *)itemID {
	for (OBItem *it in self.pieces)
		if (it.itemID == itemID.longValue) return it;
	return nil;
}

- (NSString *)line {
	if (self.isNote) return self.text ?: @"";
	NSMutableArray *names = [NSMutableArray array];
	for (NSNumber *n in self.items) [names addObject:[self pieceWithID:n].name ?: [NSString stringWithFormat:@"Item %@ (gone)", n]];
	return [@"Never pair: " stringByAppendingString:[names componentsJoinedByString:@" + "]];
}

@end

@implementation OBClient (Outfits)

- (void)pickRequest:(NSMutableURLRequest *)req done:(void (^)(OBPick *, NSError *))done {
	req.timeoutInterval = OB_PICK_TIMEOUT;
	[self send:req done:^(id json, NSError *error) {
		OBPick *pick = error ? nil : [OBPick pickWithJSON:json];
		if (!error && !pick) error = OBUnreadable(@"an outfit");
		done(pick, error);
	}];
}

- (void)pickOutfitForVibe:(NSString *)vibe done:(void (^)(OBPick *, NSError *))done {
	[self pickOutfitForVibe:vibe with:nil done:done];
}

- (void)pickOutfitForVibe:(NSString *)vibe with:(NSArray<NSNumber *> *)with
		done:(void (^)(OBPick *, NSError *))done {
	NSMutableDictionary *body = [NSMutableDictionary dictionaryWithObject:vibe forKey:@"vibe"];
	if (with.count) body[@"with"] = with;
	[self pickRequest:[self request:@"POST" path:@"/outfits" json:body] done:done];
}

- (void)sendFeedback:(NSString *)action outfit:(long)outfitID body:(NSDictionary *)body
		done:(void (^)(OBFeedback *, NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/outfits/%ld/%@", outfitID, action];
	NSMutableURLRequest *req = [self request:@"POST" path:path json:body ?: @{}];
	req.timeoutInterval = OB_PICK_TIMEOUT;
	[self send:req done:^(id json, NSError *error) {
		OBFeedback *f = error ? nil : [OBFeedback feedbackWithJSON:json];
		if (!error && !f) error = OBUnreadable(@"an answer");
		done(f, error);
	}];
}

- (void)confirmProposal:(NSDictionary *)proposal done:(void (^)(NSDictionary *, NSError *))done {
	[self send:[self request:@"POST" path:@"/rules/confirm" json:proposal] done:^(id json, NSError *error) {
		done([json isKindOfClass:NSDictionary.class] ? json : nil, error);
	}];
}

- (void)sendUndo:(NSDictionary *)undo done:(void (^)(NSError *))done {
	NSString *method = OBStr(undo[@"method"]), *path = OBStr(undo[@"path"]);
	if (!method.length || ![path hasPrefix:@"/"]) {
		done(OBUnreadable(@"an undo"));
		return;
	}
	[self send:[self request:method path:path json:undo[@"body"]] done:^(id json, NSError *error) { done(error); }];
}

- (void)rules:(void (^)(NSArray<OBRule *> *, NSError *))done {
	[self send:[self request:@"GET" path:@"/rules" json:nil] done:^(id json, NSError *error) {
		NSMutableArray *rules = [NSMutableArray array];
		for (id r in OBList(json)) {
			OBRule *rule = [OBRule ruleWithJSON:r];
			if (rule) [rules addObject:rule];
		}
		done(error ? nil : rules, error);
	}];
}

- (void)changeRule:(long)ruleID fields:(NSDictionary *)fields done:(void (^)(OBRule *, NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/rules/%ld", ruleID];
	[self send:[self request:@"PATCH" path:path json:fields] done:^(id json, NSError *error) {
		OBRule *rule = error ? nil : [OBRule ruleWithJSON:json];
		if (!error && !rule) error = OBUnreadable(@"a rule");
		done(rule, error);
	}];
}

- (void)deleteRule:(long)ruleID done:(void (^)(NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/rules/%ld", ruleID];
	[self send:[self request:@"DELETE" path:path json:nil] done:^(id json, NSError *error) { done(error); }];
}

- (void)addWear:(NSDictionary *)body done:(void (^)(NSDictionary *, NSError *))done {
	[self send:[self request:@"POST" path:@"/wears" json:body] done:^(id json, NSError *error) {
		done([json isKindOfClass:NSDictionary.class] ? json : nil, error);
	}];
}

- (void)favorites:(void (^)(NSArray *, NSError *))done {
	[self send:[self request:@"GET" path:@"/favorites" json:nil] done:^(id json, NSError *error) {
		if (error) done(nil, error);
		else if (![json isKindOfClass:NSArray.class]) done(nil, OBUnreadable(@"a favorites list"));
		else done(json, nil);
	}];
}

- (void)removeFavorite:(long)outfitID done:(void (^)(NSError *))done {
	NSString *path = [NSString stringWithFormat:@"/favorites/%ld", outfitID];
	[self send:[self request:@"DELETE" path:path json:nil] done:^(id json, NSError *error) {
		if (done) done(error);
	}];
}

@end

static NSString *const OBFavoritesKey = @"OBFavorites";
// Outfit ids the user took off the favorites list, kept off when GET /favorites still lists them.
static NSString *const OBUnfavoritedKey = @"OBUnfavorited";

@implementation OBFavorites

+ (NSArray<NSDictionary *> *)all {
	NSMutableArray *out = [NSMutableArray array];
	for (id f in OBList([NSUserDefaults.standardUserDefaults objectForKey:OBFavoritesKey]))
		if ([f isKindOfClass:NSDictionary.class] && OBNum(f[@"outfit_id"])) [out addObject:f];
	return out;
}

+ (void)save:(NSArray *)favorites {
	[NSUserDefaults.standardUserDefaults setObject:favorites forKey:OBFavoritesKey];
}

+ (void)add:(OBOutfit *)outfit {
	[self removeOutfit:outfit.outfitID];
	NSMutableArray *all = [[self all] mutableCopy];
	NSDateFormatter *f = [NSDateFormatter new];
	f.dateFormat = @"yyyy-MM-dd";
	[all insertObject:@{@"outfit_id": @(outfit.outfitID), @"vibe": outfit.vibe ?: @"", @"why": outfit.why ?: @"",
			@"ids": outfit.ids ?: @{}, @"liked": [f stringFromDate:[NSDate date]]} atIndex:0];
	[self save:all];
	NSMutableArray *off = [OBList([NSUserDefaults.standardUserDefaults objectForKey:OBUnfavoritedKey]) mutableCopy];
	[off removeObject:@(outfit.outfitID)];
	[NSUserDefaults.standardUserDefaults setObject:off forKey:OBUnfavoritedKey];
}

+ (void)unfavorite:(long)outfitID {
	[self removeOutfit:outfitID];
	NSMutableArray *off = [OBList([NSUserDefaults.standardUserDefaults objectForKey:OBUnfavoritedKey]) mutableCopy];
	if (![off containsObject:@(outfitID)]) [off addObject:@(outfitID)];
	[NSUserDefaults.standardUserDefaults setObject:off forKey:OBUnfavoritedKey];
}

+ (NSDictionary *)favoriteWithJSON:(id)json {
	if (![json isKindOfClass:NSDictionary.class] || !OBNum(json[@"outfit_id"])) return nil;
	NSMutableDictionary *ids = [NSMutableDictionary dictionary];
	if ([json[@"ids"] isKindOfClass:NSDictionary.class])
		[json[@"ids"] enumerateKeysAndObjectsUsingBlock:^(id key, id value, BOOL *stop) {
			if (OBNum(value) && OBStr(key) && ob_kind_from_name([key UTF8String]) >= 0) ids[key] = value;
		}];
	return @{@"outfit_id": json[@"outfit_id"], @"vibe": OBStr(json[@"vibe"]) ?: @"", @"why": OBStr(json[@"why"]) ?: @"",
		@"ids": ids, @"liked": OBStr(json[@"liked"]) ?: @""};
}

+ (NSArray<NSDictionary *> *)mergeServer:(NSArray *)server {
	NSArray *off = OBList([NSUserDefaults.standardUserDefaults objectForKey:OBUnfavoritedKey]);
	NSMutableDictionary<NSNumber *, NSDictionary *> *phone = [NSMutableDictionary dictionary];
	for (NSDictionary *f in [self all]) phone[f[@"outfit_id"]] = f;
	NSMutableArray *out = [NSMutableArray array];
	NSMutableSet *seen = [NSMutableSet set];
	NSMutableArray *stillOff = [NSMutableArray array];
	for (id json in OBList(server)) {
		NSDictionary *f = [self favoriteWithJSON:json];
		if (f && [off containsObject:f[@"outfit_id"]] && ![stillOff containsObject:f[@"outfit_id"]])
			[stillOff addObject:f[@"outfit_id"]];
		if (!f || [off containsObject:f[@"outfit_id"]] || [seen containsObject:f[@"outfit_id"]]) continue;
		[seen addObject:f[@"outfit_id"]];
		// The server leaves vibe and why empty when its saved outfit is gone: keep the phone's words then.
		NSDictionary *mine = phone[f[@"outfit_id"]];
		if (mine && ![f[@"vibe"] length]) {
			NSMutableDictionary *m = [f mutableCopy];
			m[@"vibe"] = OBStr(mine[@"vibe"]) ?: @"";
			m[@"why"] = OBStr(mine[@"why"]) ?: @"";
			f = m;
		}
		[out addObject:f];
	}
	// Likes the server does not list (another server, or a like it never got): the phone's copy stays.
	for (NSDictionary *f in [self all])
		if (![seen containsObject:f[@"outfit_id"]]) [out addObject:f];
	[out sortWithOptions:NSSortStable usingComparator:^NSComparisonResult(NSDictionary *a, NSDictionary *b) {
		return [OBStr(b[@"liked"]) ?: @"" compare:OBStr(a[@"liked"]) ?: @""];
	}];
	[self save:out];
	// A mark is needed only while the server still lists the outfit (once DELETE /favorites took it off, it goes).
	[NSUserDefaults.standardUserDefaults setObject:stillOff forKey:OBUnfavoritedKey];
	return out;
}

+ (void)removeOutfit:(long)outfitID {
	NSMutableArray *all = [[self all] mutableCopy];
	[all filterUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(NSDictionary *f, NSDictionary *bindings) {
		return [f[@"outfit_id"] longValue] != outfitID;
	}]];
	[self save:all];
}

+ (BOOL)has:(long)outfitID {
	for (NSDictionary *f in [self all])
		if ([f[@"outfit_id"] longValue] == outfitID) return YES;
	return NO;
}

+ (OBOutfit *)outfitFrom:(NSDictionary *)favorite items:(NSArray<OBItem *> *)items {
	NSDictionary *ids = [favorite[@"ids"] isKindOfClass:NSDictionary.class] ? favorite[@"ids"] : @{};
	NSMutableDictionary *pieces = [NSMutableDictionary dictionary];
	for (NSString *kind in ids)
		for (OBItem *it in items)
			if (it.itemID == [ids[kind] longValue] && OBFitsSavedSlot(it, kind)) pieces[kind] = it;
	OBOutfit *o = [OBOutfit new];
	o.outfitID = [favorite[@"outfit_id"] longValue];
	o.vibe = OBStr(favorite[@"vibe"]) ?: @"";
	o.why = OBStr(favorite[@"why"]) ?: @"";
	o.ids = ids;
	o.pieces = pieces;
	return o;
}

@end
