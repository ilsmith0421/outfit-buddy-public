// The mannequin view: an outfit as one picture of its cut-outs on the cream page, lined up the way they are
// worn (the worn chain: shirt over the pants top, jacket over the shirt, shoes under the pants hem), with no
// figure drawn under them. Drawn back to front (shoes, pants, shirt, jacket), each with a soft shadow; a piece
// with no cut-out shows its photo in a rounded card. The layout is plain C in OBMannequinCore.c. Built with the
// iOS 12.4 SDK.
#import <UIKit/UIKit.h>
#import "OBOutfit.h"

// The figure's height on the outfit card, in points (its width follows the figure's shape).
#define OB_MANNEQUIN_HEIGHT 440.0

// A piece's name as the outfit card shows it in slot kind (OB_JACKET...): a two-way piece worn in its other
// slot says so, "Red flannel (as the layer)" or "Cardigan (as the shirt)"; any other piece is just its name.
NSString *OBPieceNameInSlot(OBItem *item, int kind);

@interface OBMannequinView : UIView
@property (nonatomic, strong) OBOutfit *outfit;
// Default YES. Setting it fades the jacket out (the shirt underneath shows) or back in.
@property (nonatomic) BOOL showJacket;
// Tapping a piece calls onPiece with its item (a see-through part of a cut-out lets the tap through).
@property (nonatomic, copy) void (^onPiece)(OBItem *item);
// The whole figure dressed as shown, as one picture on the cream page, for Save picture.
- (UIImage *)picture;
@end
