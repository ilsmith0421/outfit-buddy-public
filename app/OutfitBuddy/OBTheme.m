// The Lookbook look (see OBTheme.h).
#import "OBScreens.h"

// A pill button: its corners stay fully round at whatever height it gets.
@interface OBPill : UIButton
@end

@implementation OBPill
- (void)layoutSubviews {
	[super layoutSubviews];
	self.layer.cornerRadius = self.bounds.size.height / 2;
}
@end

static UIColor *OBHex(unsigned rgb) {
	return [UIColor colorWithRed:((rgb >> 16) & 0xff) / 255.0 green:((rgb >> 8) & 0xff) / 255.0
			blue:(rgb & 0xff) / 255.0 alpha:1];
}

UIColor *OBPaperColor(void) { return OBHex(0xf5efe6); }
UIColor *OBCardColor(void) { return OBHex(0xfffaf3); }
UIColor *OBInkColor(void) { return OBHex(0x2a2420); }
UIColor *OBMutedColor(void) { return OBHex(0x8a7c6c); }
UIColor *OBLineColor(void) { return OBHex(0xe2d6c5); }
UIColor *OBRustColor(void) { return OBHex(0xb4532a); }
static UIColor *OBTabBarColor(void) { return OBHex(0xefe7db); }
static UIColor *OBTabOffColor(void) { return OBHex(0xa89a8a); }

UIFont *OBSerifFont(CGFloat size) {
	return [UIFont fontWithName:@"Georgia" size:size] ?: [UIFont systemFontOfSize:size];
}

UIFont *OBSerifItalicFont(CGFloat size) {
	return [UIFont fontWithName:@"Georgia-Italic" size:size] ?: [UIFont italicSystemFontOfSize:size];
}

UIFont *OBSansFont(CGFloat size, UIFontWeight weight) { return [UIFont systemFontOfSize:size weight:weight]; }

void OBThemeApply(void) {
	UINavigationBar *nav = [UINavigationBar appearance];
	nav.barTintColor = OBPaperColor();
	nav.tintColor = OBRustColor();
	nav.titleTextAttributes = @{NSFontAttributeName: OBSerifFont(19), NSForegroundColorAttributeName: OBInkColor()};
	UITabBar *tabs = [UITabBar appearance];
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
	[UISwitch appearance].onTintColor = OBRustColor();
	[UIRefreshControl appearance].tintColor = OBMutedColor();
}

void OBStylePill(UIButton *b, OBPillStyle style) {
	b.titleLabel.font = OBSansFont(16, UIFontWeightSemibold);
	b.titleLabel.adjustsFontSizeToFitWidth = YES;
	b.titleLabel.minimumScaleFactor = 0.7;
	b.contentEdgeInsets = UIEdgeInsetsMake(11, 14, 11, 14);
	b.layer.cornerRadius = 22; // half the 44 pt minimum height; an OBPill keeps it at half its real height
	b.layer.borderWidth = 1;
	UIColor *fill = style == OBPillFilled ? OBRustColor() : OBCardColor();
	UIColor *words = style == OBPillFilled ? UIColor.whiteColor : style == OBPillOutline ? OBRustColor() : OBInkColor();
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
	v.layer.borderColor = OBHex(0xe9dfd1).CGColor;
}

const CGFloat OBTilePadding = 8;

void OBStyleTile(UIView *v) {
	v.backgroundColor = OBCardColor();
	v.layer.cornerRadius = 8;
	v.layer.borderWidth = 1;
	v.layer.borderColor = OBLineColor().CGColor;
	v.clipsToBounds = YES;
}

// The mannequin: a muted warm grey dress form, lighter down its middle, on a slim darker stand.
UIColor *OBFormColor(void) { return OBHex(0xc6beb4); }
UIColor *OBFormLightColor(void) { return OBHex(0xd6cfc6); }
UIColor *OBFormShadeColor(void) { return OBHex(0xaba297); }
UIColor *OBStandColor(void) { return OBHex(0xa0978c); }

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
