// The closet server's API (docs/API.md) for the app: items, wears, settings, health and photos, over HTTPS
// to your computer, trusting the phone's certificates, or only a bundled home-ca.der when the build has one.
#import <UIKit/UIKit.h>
#include "OBCore.h"

// An item of clothing (docs/API.md, Items).
@interface OBItem : NSObject
@property (nonatomic) long itemID;
@property (nonatomic, copy) NSString *kind;      // shirt, pants, shoes, jacket
@property (nonatomic, copy) NSString *photo;     // the photo's file name
@property (nonatomic, copy) NSString *photoURL;  // /photos/<photo>
@property (nonatomic, copy) NSDictionary *tags;
@property (nonatomic, copy) NSString *taggedBy;  // nil, claude, user
@property (nonatomic, copy) NSArray<NSString *> *handTags; // tag keys the user set by hand: Tag again keeps them
@property (nonatomic, copy) NSString *tagStatus; // nil, tagging, tagged, failed
@property (nonatomic, copy) NSString *tagError;
@property (nonatomic) BOOL hasCutout;            // the server keeps a cut-out of it (has_cutout)
@property (nonatomic, copy) NSString *status;    // available, laundry, unavailable, retired
@property (nonatomic, copy) NSString *created;   // YYYY-MM-DDTHH:MM:SS
// nil when json is not an item (no id, an unknown kind or status).
+ (instancetype)itemWithJSON:(id)json;
- (int)kindIndex;   // OB_SHIRT...
- (int)statusIndex; // OB_AVAILABLE...
- (BOOL)isTagging;
- (NSString *)name; // "Navy shirt", or "Shirt 3" before tagging
// The kind Claude saw in the photo when it differs from the item's kind, else nil.
- (NSString *)seenKind;
// The subkind tag (what sort of piece it is within its kind: "v-neck", "jeans"), or nil when not set.
- (NSString *)subkind;
// The subkind as shown: "V-neck", "Long sleeve tee", "Dress shoes"; nil when not set.
- (NSString *)subkindTitle;
// The cut tag (how the piece is made to sit: "slim", "chunky"), or nil when not set.
- (NSString *)cut;
// The style tag's words ("casual", "smart-casual"); empty when there are none.
- (NSArray<NSString *> *)styles;
@end

// A subkind word as shown: hyphens become spaces except after one letter ("t-shirt" is "T-shirt"), and the
// first letter is capitalized.
NSString *OBSubkindTitle(NSString *subkind);

// The server's settings: each kind's repeat window in days.
@interface OBSettings : NSObject
@property (nonatomic, copy) NSDictionary<NSString *, NSNumber *> *repeatDays;
+ (instancetype)settingsWithJSON:(id)json;
@end

// Errors the server answered with: code = the HTTP status, localizedDescription = its "error".
extern NSString *const OBServerErrorDomain;
// Posted on the main queue after deleteItem: removed an item; userInfo @"id" is its NSNumber id.
extern NSString *const OBItemDeletedNotification;
// Posted by the item screen's "Make an outfit with this"; object is the OBItem. The Outfit tab keeps it as the
// chosen piece (sent as POST /outfits "with") and shows its vibe picker.
extern NSString *const OBOutfitWithPieceNotification;

@interface OBClient : NSObject <NSURLSessionDelegate>
+ (instancetype)shared;
@property (nonatomic, readonly) NSURL *baseURL; // the address typed in the app, else Info.plist OutfitBuddyServerURL
@property (nonatomic, readonly) BOOL hasServer;  // NO until an address is set
// Saves the closet server's address ("my-pc.local:8446" or "https://..."); NO when it is not one.
- (BOOL)setServerAddress:(NSString *)text;
- (NSString *)serverName;                        // your computer
// Every request that cannot reach the server is tried again a few times (OBCore's ob_retry_delay) before
// its error comes back. resetSession starts a new URL session (no stale connections or lookups): the app
// calls it on Try again and when it comes back to the foreground. Main queue only.
- (void)resetSession;

// Every callback runs on the main queue.
- (void)items:(void (^)(NSArray<OBItem *> *items, NSError *error))done;
- (void)item:(long)itemID done:(void (^)(OBItem *item, NSError *error))done;
- (void)addItemOfKind:(NSString *)kind jpeg:(NSData *)jpeg done:(void (^)(OBItem *item, NSError *error))done;
// PATCH /items/ID with {"status": ...} and/or {"tags": {...}}.
- (void)changeItem:(long)itemID fields:(NSDictionary *)fields done:(void (^)(OBItem *item, NSError *error))done;
// PATCH /items/ID {"kind": kind}: The user sets the item's kind by hand ("shirt" for a jacket that is a shirt). The
// kind is his from then on (server F56: a Retag keeps it); the server clears a subkind or cut the new kind lacks.
- (void)changeKindOfItem:(long)itemID to:(NSString *)kind done:(void (^)(OBItem *item, NSError *error))done;
- (void)retagItem:(long)itemID done:(void (^)(OBItem *item, NSError *error))done;
// Regrade: POST /items/retag {"kind": kind} tags every item of that kind again (not retired ones; hand-set
// tags kept). done gets the items it queued, each with tag_status "tagging".
- (void)regradeKind:(NSString *)kind done:(void (^)(NSArray<OBItem *> *items, NSError *error))done;
// DELETE /items/ID: the item and its photo are gone for good (past wears keep its id). On success it posts
// OBItemDeletedNotification before done runs.
- (void)deleteItem:(long)itemID done:(void (^)(NSError *error))done;
// A rule the user makes on the Rules screen, with no outfit rated: POST /rules/confirm {"type": "note", "text"}
// (at most 300 characters, OB_NOTE_MAX) or {"type": "never_pair", "items": [first, second]}. done gets the
// server's answer ({"type", "rule": {...}}; an existing never-pair has "already": true).
- (void)addNoteRule:(NSString *)text done:(void (^)(NSDictionary *answer, NSError *error))done;
- (void)addNeverPair:(long)first with:(long)second done:(void (^)(NSDictionary *answer, NSError *error))done;
- (void)wearsInLastDays:(long)days done:(void (^)(NSArray<NSDictionary *> *wears, NSError *error))done;
// DELETE /wears/ID: undoes a wear (the id POST /wears returned), as if it was never worn.
- (void)deleteWear:(long)wearID done:(void (^)(NSError *error))done;
- (void)settings:(void (^)(OBSettings *settings, NSError *error))done;
// PATCH /settings with {"repeat_days": days}.
- (void)changeRepeatDays:(NSDictionary<NSString *, NSNumber *> *)days
		done:(void (^)(OBSettings *settings, NSError *error))done;
- (void)health:(void (^)(NSDictionary *health, NSError *error))done;
// GET /kinds: each kind's subkind list ({"shirt": ["t-shirt", ..., "other"], "belt": []}), from the server so
// the app keeps no copy. Kept after the first answer (cachedSubkinds), so later calls answer at once.
- (void)subkinds:(void (^)(NSDictionary<NSString *, NSArray<NSString *> *> *subkinds, NSError *error))done;
@property (nonatomic, readonly) NSDictionary<NSString *, NSArray<NSString *> *> *cachedSubkinds; // nil until loaded
// The same answer's cuts per kind ({"shirt": ["slim", ...], "belt": []}) and style words, kept with the
// subkinds: subkinds: loads them too. Empty (not nil) once loaded from a server that sends none.
@property (nonatomic, readonly) NSDictionary<NSString *, NSArray<NSString *> *> *cachedCuts; // nil until loaded
@property (nonatomic, readonly) NSArray<NSString *> *cachedStyles;                           // nil until loaded
// The item's photo, at screen size (long side at most OB_SCREEN_SIDE: the server's ?size=screen copy) or as a
// small thumbnail (from the ?size=small copy); cached. The upload itself is full resolution, for tagging; the
// app never loads that. nil when it cannot be loaded.
- (void)photoForItem:(OBItem *)item thumbnail:(BOOL)thumbnail done:(void (^)(UIImage *image))done;
// POST /items/ID/cutout with the PNG (docs/API.md, Cut-outs): done gets the item, has_cutout true. The
// cut-out is cached, so cutoutForItem shows the new one at once.
- (void)addCutout:(NSData *)png toItem:(long)itemID done:(void (^)(OBItem *item, NSError *error))done;
// GET /items/ID/cutout; cached. nil when the item has none or it cannot be loaded.
- (void)cutoutForItem:(OBItem *)item done:(void (^)(UIImage *image))done;
// The picture for the item's Closet tile: its cut-out (has_cutout; a small copy, cached like the photo
// thumbnails) with cutout YES, else its photo thumbnail with cutout NO, as also when the cut-out cannot be
// loaded. image nil when neither can.
- (void)tileForItem:(OBItem *)item done:(void (^)(UIImage *image, BOOL cutout))done;
// POST /worn-pictures (See it worn, docs/API.md): an AI picture of a mannequin wearing the outfit. ids: shirt,
// pants, shoes and, when shown, jacket (OBOutfit's wearBodyWithJacket:). The first time for an outfit the
// image model takes up to about a minute; after that the server's kept copy comes back at once. Cached here too.
- (void)wornPictureFor:(NSDictionary *)ids done:(void (^)(UIImage *image, NSError *error))done;

// OB_NET_UNREACHABLE, OB_NET_UNTRUSTED or OB_NET_OTHER (OB_NET_OK for nil).
+ (int)problemWith:(NSError *)error;
// What to tell the user about a failed request.
+ (NSString *)titleFor:(NSError *)error;
+ (NSString *)messageFor:(NSError *)error;
@end
