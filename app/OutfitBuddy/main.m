// Outfit Buddy for the iPhone: five tabs, Outfit (the vibe picker, the outfit and feedback, and Rules), Closet
// (the grid and add item), Favorites, Forgotten and Settings. Everything comes from the closet server on
// your computer (docs/API.md), over HTTPS.
#import "OBScreens.h"
#import "OBOutfitScreens.h"

@interface OBAppDelegate : UIResponder <UIApplicationDelegate>
@property (nonatomic, strong) UIWindow *window;
@end

@implementation OBAppDelegate

static UINavigationController *OBTab(UIViewController *root, NSString *title, NSString *icon) {
	UINavigationController *nav = [[UINavigationController alloc] initWithRootViewController:root];
	nav.tabBarItem = [[UITabBarItem alloc] initWithTitle:title image:OBTabIcon(icon) tag:0];
	return nav;
}

- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
	OBThemeApply(); // the Lookbook look: nav and tab bars, tables (OBTheme.h)
	self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
	self.window.tintColor = OBAccentColor();
	UITabBarController *tabs = [UITabBarController new];
	UINavigationController *outfit = OBTab([OBOutfitViewController new], @"Outfit", @"closet");
	outfit.tabBarItem.image = OBOutfitTabIcon(@"outfit");
	UINavigationController *favorites = OBTab([OBFavoritesViewController new], @"Favorites", @"closet");
	favorites.tabBarItem.image = OBOutfitTabIcon(@"favorites");
	tabs.viewControllers = @[
		outfit,
		OBTab([OBClosetViewController new], @"Closet", @"closet"),
		favorites,
		OBTab([OBForgottenViewController new], @"Forgotten", @"forgotten"),
		OBTab([OBSettingsViewController new], @"Settings", @"settings"),
	];
	self.window.rootViewController = tabs;
	[self.window makeKeyAndVisible];
	return YES;
}

// Connections and mDNS answers can go stale while the app is in the background or the Wi-Fi changes: start
// a new URL session before the screen on view reloads (OBScreen, on UIApplicationWillEnterForeground).
- (void)applicationWillEnterForeground:(UIApplication *)application {
	[[OBClient shared] resetSession];
}

@end

int main(int argc, char *argv[]) {
	@autoreleasepool {
		return UIApplicationMain(argc, argv, nil, NSStringFromClass([OBAppDelegate class]));
	}
}
