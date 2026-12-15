// Outfits, feedback, rules and favorites for the app (docs/API.md, Outfits, Feedback and Rules), on top of
// OBClient. The outfit rules in plain C are in OBOutfitCore.h.
#import "OBClient.h"
#include "OBOutfitCore.h"

// One outfit the picker showed: the main pick or an alternate. Each has its own id for feedback.
@interface OBOutfit : NSObject
@property (nonatomic) long outfitID;
@property (nonatomic, copy) NSString *vibe;
@property (nonatomic, copy) NSString *why;
// shirt, pants, shoes and the optional jacket, belt and watch -> item id (a null one is left out)
@property (nonatomic, copy) NSDictionary<NSString *, NSNumber *> *ids;
@property (nonatomic, copy) NSDictionary<NSString *, OBItem *> *pieces; // the items, by kind
@property (nonatomic, copy) NSDictionary *weather;                       // nil when there is no forecast
- (BOOL)hasJacket;
- (BOOL)hasBelt;
- (BOOL)hasWatch;
// The belt and watch the outfit has, in the order the screens show them under the clothes
// (ob_belt_watch_order): fills out[2] and returns how many, 0 when it has neither.
- (size_t)beltWatchOrder:(int *)out;
- (OBItem *)pieceOfKind:(int)kind; // OB_SHIRT...; nil when missing
// The weather line ("High 58° / low 36°, feels like 47°, 10% rain"), or nil.
- (NSString *)weatherLine;
// The POST /wears body: shirt, pants, shoes, the belt and watch when there are, and, when withJacket and
// there is one, the jacket.
- (NSDictionary *)wearBodyWithJacket:(BOOL)withJacket;
@end

// A POST /outfits answer, or the fresh outfit in a feedback answer: the main pick, then its alternates.
@interface OBPick : NSObject
@property (nonatomic, copy) NSString *vibe;
@property (nonatomic, copy) NSArray<OBOutfit *> *outfits; // the main pick first
+ (instancetype)pickWithJSON:(id)json;
@end

// A feedback answer (like, dislike, doesnt-work).
@interface OBFeedback : NSObject
@property (nonatomic, copy) NSString *type;            // like, dislike, doesnt_work
@property (nonatomic, strong) OBPick *pick;            // the next outfit; nil when none could be picked
@property (nonatomic, strong) NSError *pickError;      // why no outfit came back (outfit_error)
@property (nonatomic, copy) NSArray<NSDictionary *> *applied;  // changes made at once
@property (nonatomic, copy) NSArray<NSDictionary *> *proposed; // changes to Save or Edit (POST /rules/confirm)
@property (nonatomic, copy) NSArray<NSString *> *skipped;
@property (nonatomic, copy) NSString *understood;      // Claude's few words, for Other
+ (instancetype)feedbackWithJSON:(id)json;
@end

// A saved rule: a never-pair or a note.
@interface OBRule : NSObject
@property (nonatomic) long ruleID;
@property (nonatomic, copy) NSString *type;  // never_pair, note
@property (nonatomic, copy) NSString *text;  // a note's words
@property (nonatomic, copy) NSArray<NSNumber *> *items;  // a never-pair's two item ids
@property (nonatomic, copy) NSArray<OBItem *> *pieces;   // the never-pair's items that still exist
@property (nonatomic, copy) NSString *reason;
+ (instancetype)ruleWithJSON:(id)json;
- (BOOL)isNote;
- (NSString *)line; // "Never pair: Navy shirt + Green pants", or the note
@end

// A saved note's words are at most 300 characters (POST /rules/confirm, PATCH /rules/ID).
#define OB_NOTE_MAX 300

// Picks take 5-15 s, and up to 6 Claude runs when the picks break the rules: the app waits 3 minutes.
#define OB_PICK_TIMEOUT 180

@interface OBClient (Outfits)
- (void)pickOutfitForVibe:(NSString *)vibe done:(void (^)(OBPick *pick, NSError *error))done;
// The same, built around chosen pieces: POST /outfits {"vibe", "with": [ids]} (docs/API.md). Empty or nil
// with sends no "with".
- (void)pickOutfitForVibe:(NSString *)vibe with:(NSArray<NSNumber *> *)with
		done:(void (^)(OBPick *pick, NSError *error))done;
// action: "like", "dislike" or "doesnt-work" (with body {pieces, reason, text}).
- (void)sendFeedback:(NSString *)action outfit:(long)outfitID body:(NSDictionary *)body
		done:(void (^)(OBFeedback *feedback, NSError *error))done;
// POST /rules/confirm with a proposal as it came or as the user edited it. Answers the server's JSON.
- (void)confirmProposal:(NSDictionary *)proposal done:(void (^)(NSDictionary *answer, NSError *error))done;
// Sends an applied change's undo ({"method", "path", "body"}).
- (void)sendUndo:(NSDictionary *)undo done:(void (^)(NSError *error))done;
- (void)rules:(void (^)(NSArray<OBRule *> *rules, NSError *error))done;
// PATCH /rules/ID: {"text": ...} for a note, {"items": [a, b]} for a never-pair.
- (void)changeRule:(long)ruleID fields:(NSDictionary *)fields done:(void (^)(OBRule *rule, NSError *error))done;
- (void)deleteRule:(long)ruleID done:(void (^)(NSError *error))done;
- (void)addWear:(NSDictionary *)body done:(void (^)(NSDictionary *wear, NSError *error))done;
// GET /favorites: the server's favorites list, as it came (OBFavorites mergeServer: reads it).
- (void)favorites:(void (^)(NSArray *favorites, NSError *error))done;
// DELETE /favorites/ID. Until the server has that route it answers an error, which callers may ignore.
- (void)removeFavorite:(long)outfitID done:(void (^)(NSError *error))done;
@end

// Favorites: the outfits the user liked. The server's GET /favorites is the source; the phone keeps its own copy
// as the fallback when the server cannot be reached, and for likes the server does not list.
@interface OBFavorites : NSObject
+ (NSArray<NSDictionary *> *)all; // newest first: {outfit_id, vibe, why, ids, liked}
+ (void)add:(OBOutfit *)outfit;   // also clears an earlier unfavorite: of the outfit
+ (void)removeOutfit:(long)outfitID;
// the user took the outfit off the favorites list: removes it and keeps it off when the server still lists it.
+ (void)unfavorite:(long)outfitID;
// Merges the GET /favorites answer with the phone's list (the server's entry wins; outfits the user took off stay
// off), saves it on the phone and answers it, newest like first.
+ (NSArray<NSDictionary *> *)mergeServer:(NSArray *)server;
// A favorite in the app's shape from a GET /favorites entry, or nil. A null id (no jacket) is left out.
+ (NSDictionary *)favoriteWithJSON:(id)json;
+ (BOOL)has:(long)outfitID;
// An outfit from a saved favorite, its pieces looked up in items (by id). A piece that was deleted is left
// out of pieces (its id stays in ids).
+ (OBOutfit *)outfitFrom:(NSDictionary *)favorite items:(NSArray<OBItem *> *)items;
@end
