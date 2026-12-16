// The Lookbook look in the chosen theme (see OBTheme.h; the themes themselves are in OBThemeCore.c).
#import "OBScreens.h"
#import "OBThemeCore.h"

// A pill button: its corners stay fully round at whatever height it gets.
@interface OBPill : UIButton
@end

@implementation OBPill
- (void)layoutSubviews {
	[super layoutSubviews];
	self.layer.cornerRadius = self.bounds.size.height / 2;
}
@end

NSString *const OBThemeDidChangeNotification = @"OBThemeDidChangeNotification";
static NSString *const OBThemeKey = @"OBTheme"; // the chosen theme's key, saved on the phone

static NSInteger current = -1;

NSInteger OBThemeCurrent(void) {
	if (current < 0) current = ob_theme_index([NSUserDefaults.standardUserDefaults stringForKey:OBThemeKey].UTF8String);
	return current;
}

void OBThemeSelect(NSInteger index) {
	const ob_theme *t = ob_theme_at((int)index);
	if (!t || index == OBThemeCurrent()) return;
	current = index;
	[NSUserDefaults.standardUserDefaults setObject:@(t->key) forKey:OBThemeKey];
	OBThemeApply();
	[NSNotificationCenter.defaultCenter postNotificationName:OBThemeDidChangeNotification object:nil];
}

BOOL OBThemeIsDark(void) { return ob_theme_at((int)OBThemeCurrent())->dark; }

static UIColor *OBToken(int token) {
	long rgb = ob_theme_color((int)OBThemeCurrent(), token);
	if (rgb < 0) rgb = ob_theme_color(0, token); // never happens: tests/test_themes.c checks every token
	return [UIColor colorWithRed:((rgb >> 16) & 0xff) / 255.0 green:((rgb >> 8) & 0xff) / 255.0
			blue:(rgb & 0xff) / 255.0 alpha:1];
}

UIColor *OBPaperColor(void) { return OBToken(OB_TOKEN_PAPER); }
UIColor *OBCardColor(void) { return OBToken(OB_TOKEN_CARD); }
UIColor *OBInkColor(void) { return OBToken(OB_TOKEN_INK); }
UIColor *OBMutedColor(void) { return OBToken(OB_TOKEN_MUTED); }
UIColor *OBLineColor(void) { return OBToken(OB_TOKEN_LINE); }
UIColor *OBCardLineColor(void) { return OBToken(OB_TOKEN_CARD_LINE); }
UIColor *OBRustColor(void) { return OBToken(OB_TOKEN_ACCENT); }
UIColor *OBOnAccentColor(void) { return OBToken(OB_TOKEN_ON_ACCENT); }
UIColor *OBHighlightColor(void) { return OBToken(OB_TOKEN_HIGHLIGHT); }
UIColor *OBWarningColor(void) { return OBToken(OB_TOKEN_WARNING); }
static UIColor *OBTabBarColor(void) { return OBToken(OB_TOKEN_TAB_BAR); }
static UIColor *OBTabOffColor(void) { return OBToken(OB_TOKEN_TAB_OFF); }

UIFont *OBSerifFont(CGFloat size) {
	return [UIFont fontWithName:@"Georgia" size:size] ?: [UIFont systemFontOfSize:size];
}

UIFont *OBSerifItalicFont(CGFloat size) {
	return [UIFont fontWithName:@"Georgia-Italic" size:size] ?: [UIFont italicSystemFontOfSize:size];
}

UIFont *OBSansFont(CGFloat size, UIFontWeight weight) { return [UIFont systemFontOfSize:size weight:weight]; }

void OBThemeApply(void) {
	UINavigationBar *nav = [UINavigationBar appearance];
	BOOL dark = OBThemeIsDark();
	nav.barStyle = dark ? UIBarStyleBlack : UIBarStyleDefault; // the status bar's words: light on Back Room
	nav.barTintColor = OBPaperColor();
	nav.tintColor = OBRustColor();
	nav.titleTextAttributes = @{NSFontAttributeName: OBSerifFont(19), NSForegroundColorAttributeName: OBInkColor()};
	UITabBar *tabs = [UITabBar appearance];
	tabs.barStyle = dark ? UIBarStyleBlack : UIBarStyleDefault;
	tabs.barTintColor = OBTabBarColor();
	tabs.tintColor = OBRustColor();
	tabs.unselectedItemTintColor = OBTabOffColor();
	[[UITabBarItem appearance] setTitleTextAttributes:@{NSFontAttributeName: OBSansFont(10, UIFontWeightMedium)}
			forState:UIControlStateNormal];
	// Only the app's own screens' tables, not ones inside system screens (alerts, pickers).
	NSArray *ours = @[OBScreen.class];
	[UITableView appearanceWhenContainedInInstancesOfClasses:ours].backgroundColor = OBPaperColor();
	[UITableView appearanceWhenContainedInInstancesOfClasses:ours].separatorColor = OBLineColor();
	[UITableViewCell appearanceWhenContainedInInstancesOfClasses:ours].backgroundColor = OBCardColor();
	[UISwitch appearance].onTintColor = OBHighlightColor();
	[UIRefreshControl appearance].tintColor = OBHighlightColor();
	// No keyboardAppearance here: it is not UI_APPEARANCE_SELECTOR, and UIKit threw when it replayed it on the
	// keyboard's own text view (B12, a crash on typing). Each text field sets it from OBThemeIsDark() instead.
}

void OBStylePill(UIButton *b, OBPillStyle style) {
	b.titleLabel.font = OBSansFont(16, UIFontWeightSemibold);
	b.titleLabel.adjustsFontSizeToFitWidth = YES;
	b.titleLabel.minimumScaleFactor = 0.7;
	b.contentEdgeInsets = UIEdgeInsetsMake(11, 14, 11, 14);
	b.layer.cornerRadius = 22; // half the 44 pt minimum height; an OBPill keeps it at half its real height
	b.layer.borderWidth = 1;
	UIColor *fill = style == OBPillFilled ? OBRustColor() : OBCardColor();
	UIColor *words = style == OBPillFilled ? OBOnAccentColor() : style == OBPillOutline ? OBRustColor() : OBInkColor();
	b.backgroundColor = fill;
	b.layer.borderColor = (style == OBPillFilled ? OBRustColor() : OBLineColor()).CGColor;
	[b setTitleColor:words forState:UIControlStateNormal];
	[b setTitleColor:[words colorWithAlphaComponent:0.5] forState:UIControlStateDisabled];
	b.tintColor = words;
}

UIButton *OBPillButton(NSString *title, OBPillStyle style) {
	UIButton *b = [OBPill buttonWithType:UIButtonTypeSystem];
	[b setTitle:title forState:UIControlStateNormal];
	OBStylePill(b, style);
	[b.heightAnchor constraintGreaterThanOrEqualToConstant:44].active = YES;
	return b;
}

NSAttributedString *OBCaption(NSString *text, UIColor *color) {
	return [[NSAttributedString alloc] initWithString:text.uppercaseString ?: @"" attributes:@{
		NSFontAttributeName: OBSansFont(10, UIFontWeightMedium),
		NSForegroundColorAttributeName: color ?: OBMutedColor(),
		NSKernAttributeName: @(1.2),
	}];
}

UILabel *OBEmptyLabel(NSString *text) {
	UILabel *l = [UILabel new];
	l.text = text;
	l.font = OBSerifItalicFont(17);
	l.textColor = OBMutedColor();
	l.numberOfLines = 0;
	l.textAlignment = NSTextAlignmentCenter;
	return l;
}

UILabel *OBHeading(NSString *text, CGFloat size) {
	UILabel *l = [UILabel new];
	l.text = text;
	l.font = OBSerifFont(size);
	l.textColor = OBInkColor();
	l.numberOfLines = 0;
	return l;
}

void OBStyleCard(UIView *v) {
	v.backgroundColor = OBCardColor();
	v.layer.cornerRadius = 4;
	v.layer.borderWidth = 1;
	v.layer.borderColor = OBCardLineColor().CGColor;
}

const CGFloat OBTilePadding = 8;

void OBStyleTile(UIView *v) {
	v.backgroundColor = OBCardColor();
	v.layer.cornerRadius = 8;
	v.layer.borderWidth = 1;
	v.layer.borderColor = OBLineColor().CGColor;
	v.clipsToBounds = YES;
}

// The mannequin: a muted dress form, lighter down its middle, on a slim darker stand (the theme's form colours).
UIColor *OBFormColor(void) { return OBToken(OB_TOKEN_FORM); }
UIColor *OBFormLightColor(void) { return OBToken(OB_TOKEN_FORM_LIGHT); }
UIColor *OBFormShadeColor(void) { return OBToken(OB_TOKEN_FORM_SHADE); }
UIColor *OBStandColor(void) { return OBToken(OB_TOKEN_STAND); }

UIButton *OBSmallPillButton(NSString *title) {
	UIButton *b = [OBPill buttonWithType:UIButtonTypeSystem];
	[b setTitle:title forState:UIControlStateNormal];
	OBStylePill(b, OBPillPlain);
	b.titleLabel.font = OBSansFont(13, UIFontWeightMedium);
	b.contentEdgeInsets = UIEdgeInsetsMake(6, 12, 6, 12);
	b.layer.cornerRadius = 15;
	[b.heightAnchor constraintEqualToConstant:30].active = YES;
	return b;
}
