// The app's screens: the closet grid, add item (camera with a framing guide), the item screen, the forgotten
// list and Settings. Built with the iOS 12.4 SDK, so nothing newer than iOS 12 APIs is used.
#import <UIKit/UIKit.h>
#import "OBClient.h"
#import "OBTheme.h"

// A screen that loads from the closet server. On a failed load it covers itself with the problem
// ("Can't reach your computer / Are you on home Wi-Fi?") and a Try again button that resets the URL session
// and calls -reload. While the cover shows, the screen also tries again by itself (3, 6, 12, 24, then every
// 30 s), and a screen on view reloads when the app comes back to the foreground.
@interface OBScreen : UIViewController
- (void)reload; // subclasses load here; called on viewWillAppear, by Try again, by the cover's own tries
                // and on coming back to the foreground
- (void)showProblem:(NSError *)error;
- (void)hideProblem;
- (void)showError:(NSError *)error; // an alert, for a failed change (the screen stays)
@end

// The ghost framing guide for a kind (OBCore's ob_guide), drawn over the camera preview, with the crop square
// shown faintly and the kind's short hint (ob_guide_hint) under it.
@interface OBGuideView : UIView
@property (nonatomic) int kind; // OB_SHIRT...
@end

// Asks for the closet server's address (an alert with a text field) and saves it; done runs after a save.
void OBAskServerAddress(UIViewController *vc, void (^done)(void));

// Small tab bar pictures: "closet", "forgotten", "settings".
UIImage *OBTabIcon(NSString *name);
UIColor *OBAccentColor(void);

@interface OBClosetViewController : OBScreen
@end

@interface OBForgottenViewController : OBScreen
@end

@interface OBSettingsViewController : OBScreen
@end

@interface OBItemViewController : OBScreen
- (instancetype)initWithItem:(OBItem *)item;
@end

// Pick a kind, take the photo through the framing guide, upload it. onAdded gets the new item, or nil after
// Choose several added many (kind=auto).
@interface OBAddItemViewController : UIViewController
@property (nonatomic, copy) void (^onAdded)(OBItem *item);
@end
