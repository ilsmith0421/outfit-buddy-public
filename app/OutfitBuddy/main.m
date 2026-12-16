// Outfit Buddy for the iPhone: five tabs, Outfit (the vibe picker, the outfit and feedback, and Rules), Closet
// (the grid and add item), Favorites, Forgotten and Settings. Everything comes from the closet server on
// your computer (docs/API.md), over HTTPS.
#import "OBScreens.h"
#import "OBOutfitScreens.h"
#import "OBPixelArt.h"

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
	OBThemeApply(); // the Lookbook look in the saved theme: nav and tab bars, tables (OBTheme.h)
	self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
	self.window.rootViewController = [self tabs];
	[self.window makeKeyAndVisible];
	[NSNotificationCenter.defaultCenter addObserver:self selector:@selector(themeChanged)
			name:OBThemeDidChangeNotification object:nil];
	return YES;
}

// A new theme was picked in Settings: every screen is built again in its colours, and Settings stays open.
- (void)themeChanged {
	UITabBarController *tabs = [self tabs];
	for (UINavigationController *nav in tabs.viewControllers)
		if ([nav.viewControllers.firstObject isKindOfClass:OBSettingsViewController.class]) tabs.selectedViewController = nav;
	[UIView transitionWithView:self.window duration:0.3 options:UIViewAnimationOptionTransitionCrossDissolve
			animations:^{ self.window.rootViewController = tabs; } completion:nil];
}

- (UITabBarController *)tabs {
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
	OBArtFloorOverTabBar(tabs); // the theme's floorboards along the tab bar (pixel art)
	return tabs;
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
