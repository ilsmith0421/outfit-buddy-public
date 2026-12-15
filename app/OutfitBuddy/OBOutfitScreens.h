// The outfit screens: the Outfit tab (vibe picker, thinking state, the stacked outfit with alternates and
// feedback), Doesn't work, the Favorites list and the Rules screen. Built with the iOS 12.4 SDK.
#import "OBScreens.h"
#import "OBOutfit.h"

// One outfit as a lookbook card: the pieces dressed on the mannequin (or, with the Collage switch, its photos
// as a collage two to a row) with their names, the why line and the weather line, in a vertical scroll.
// Tapping a piece calls onPiece. Hide jacket on the card fades the jacket out and calls onShowJacket.
@interface OBOutfitView : UIScrollView
@property (nonatomic, strong) OBOutfit *outfit;
@property (nonatomic) BOOL showJacket; // default YES
@property (nonatomic, copy) void (^onPiece)(OBItem *item);
@property (nonatomic, copy) void (^onShowJacket)(BOOL showJacket); // the card's Hide jacket was tapped
@end

// The Outfit tab: pick a vibe, wait while Claude picks, then the outfit, its alternates and feedback.
@interface OBOutfitViewController : OBScreen
@end

// Doesn't work: choose pieces, a reason chip or typed words, send; then the applied changes (with Undo) and
// each proposed rule to Save or Edit. onDone gets the feedback answer when the user is finished with it.
@interface OBDoesntWorkViewController : UIViewController
- (instancetype)initWithOutfit:(OBOutfit *)outfit showJacket:(BOOL)showJacket;
@property (nonatomic, copy) void (^onDone)(OBFeedback *feedback);
@end

// Favorites: the outfits the user liked, newest first.
@interface OBFavoritesViewController : OBScreen
@end

// The Rules screen: never-pairs and notes, to edit or delete.
@interface OBRulesViewController : OBScreen
@end

// Tab bar pictures for the outfit tabs: "outfit", "favorites".
UIImage *OBOutfitTabIcon(NSString *name);
// A pill button, filled with color (nil: cream, with words in the accent color).
UIButton *OBWideButton(NSString *title, UIColor *color);
// Sends "Wearing this today" (POST /wears) for the outfit and shows how it went on button; done (may be nil)
// gets whether it was saved.
void OBWearToday(OBScreen *screen, OBOutfit *outfit, BOOL withJacket, UIButton *button, void (^done)(BOOL ok));
