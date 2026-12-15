// Cut-outs made on the phone: a PNG of only the item's piece, on a transparent background (docs/API.md,
// Cut-outs). Vision finds the body (to crop to the piece's zone by kind) and the foreground; OBCutoutCore.c
// keeps only the piece. The 12.4 SDK has no headers for the requests used (iOS 14 and 17), so they are
// reached through the objc runtime; the phone's iOS has them.
#import <UIKit/UIKit.h>
#import "OBClient.h"

// Posted on the main queue when a cut-out starts, is made or fails. userInfo: @"id" (NSNumber), @"state"
// (@"making", @"made", @"failed"), @"item" (the item from the server, when made), @"why" (when failed).
extern NSString *const OBCutoutChangedNotification;

// The PNG of the piece of kind (OB_SHIRT...) in photo, at most 1200 px a side; nil, with *why, when it fails.
// Slow (Vision): call it off the main queue.
NSData *OBMakeCutoutPNG(UIImage *photo, int kind, NSString **why);

// Makes cut-outs one at a time and sends each to the server. A failed one leaves the item as it was.
@interface OBCutoutMaker : NSObject
+ (instancetype)shared;
// This iOS can make cut-outs (Vision's foreground request, iOS 17).
+ (BOOL)canMake;
// Queues the item's cut-out, from photo (nil: the item's photo from the server). Main queue only.
- (void)makeForItem:(OBItem *)item photo:(UIImage *)photo;
- (BOOL)isMaking:(long)itemID; // queued or under way
- (NSString *)problemFor:(long)itemID; // why its last cut-out failed, or nil
@end
