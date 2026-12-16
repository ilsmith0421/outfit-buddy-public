// The app's look: "Lookbook" (concept K1, option B), warm like a fashion magazine. Cream paper background,
// Georgia serif headings, one rust colour for accents, pill-shaped buttons, small capital-letter captions
// under photos. Every colour and font lives here, so changing the look later is one file. Built with the
// iOS 12.4 SDK: no SF Symbols, no system dark mode, no .rounded system font.
// The colours come from the chosen app theme (OBThemeCore.c): Thrift Shop (the default), Back Room (dark) or
// Linen. Screens ask for the colours below and never use colours of their own.
#import <UIKit/UIKit.h>

UIColor *OBPaperColor(void); // the screens' background
UIColor *OBCardColor(void);  // cards, pill buttons and fields
UIColor *OBInkColor(void);   // text
UIColor *OBMutedColor(void); // secondary text: notes, captions, counts
UIColor *OBLineColor(void);  // hairlines and borders
UIColor *OBCardLineColor(void); // a card's border
UIColor *OBRustColor(void);  // the one accent (rust in Thrift Shop; OBAccentColor returns it)
UIColor *OBOnAccentColor(void);  // words on the accent
UIColor *OBHighlightColor(void); // a quieter second accent: switches, the refresh spinner
UIColor *OBWarningColor(void);   // a problem worth seeing: a deleted piece, a warning on the item screen

// The app themes. The chosen one is saved on the phone. OBThemeSelect saves a new choice, sets the bars again
// (OBThemeApply) and posts OBThemeDidChangeNotification, on which the app builds its screens again.
extern NSString *const OBThemeDidChangeNotification;
NSInteger OBThemeCurrent(void); // index into OBThemeCore's themes
void OBThemeSelect(NSInteger index);
BOOL OBThemeIsDark(void);

UIFont *OBSerifFont(CGFloat size);       // Georgia: titles and headings
UIFont *OBSerifItalicFont(CGFloat size); // Georgia italic: notes, quotes, empty states
UIFont *OBSansFont(CGFloat size, UIFontWeight weight);

// Sets the navigation bar, tab bar, tables and switches through UIAppearance. Call once at launch.
void OBThemeApply(void);

typedef NS_ENUM(NSInteger, OBPillStyle) {
	OBPillFilled,  // rust with white words: the main action
	OBPillOutline, // cream with rust words
	OBPillPlain,   // cream with ink words: a choice among equals (the vibes, Dislike)
};
// Restyles a button as a fully rounded pill in the given style (safe to call again to switch styles).
void OBStylePill(UIButton *b, OBPillStyle style);
// A new pill button, 44 pt high or more.
UIButton *OBPillButton(NSString *title, OBPillStyle style);

// The mannequin's colours: the warm grey form, its lighter middle and shaded sides, and its stand.
UIColor *OBFormColor(void);
UIColor *OBFormLightColor(void);
UIColor *OBFormShadeColor(void);
UIColor *OBStandColor(void);
// A small plain pill, 30 pt high: a quiet switch on a card (Collage, Hide jacket, Save picture).
UIButton *OBSmallPillButton(NSString *title);

// A small caption in spaced capitals (photo names in the outfit card and the closet grid).
NSAttributedString *OBCaption(NSString *text, UIColor *color);
// A label for an empty list or section: Georgia italic, muted, centred.
UILabel *OBEmptyLabel(NSString *text);
// A heading label in Georgia.
UILabel *OBHeading(NSString *text, CGFloat size);
// Styles a view as a lookbook card: lighter cream, a thin border, nearly square corners.
void OBStyleCard(UIView *v);
// The space between a Closet tile's frame and the cut-out centred in it.
extern const CGFloat OBTilePadding;
// Styles a view as a Closet tile, the frame a piece sits in like a catalogue picture: lighter cream, a thin
// border, rounded corners; clips what it holds (a photo cropped to the tile) to those corners.
void OBStyleTile(UIView *v);
