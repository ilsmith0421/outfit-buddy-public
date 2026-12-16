// The subkind picker (F59): opened full screen by the item screen's subkind tap. A list of the kind's
// subkinds (GET /kinds, in the server's order) under a search field that filters as the user types (OBCore's
// ob_subkind_search: "long sleeve" finds long-sleeve-tee), the current one checked, and Not set at the bottom.
// A tap goes back and hands the pick to onPick (nil for Not set); Back picks nothing.
#import <UIKit/UIKit.h>

@interface OBTypePickerViewController : UIViewController
- (instancetype)initWithKind:(NSString *)kind subkinds:(NSArray<NSString *> *)subkinds current:(NSString *)current;
@property (nonatomic, copy) void (^onPick)(NSString *subkind); // nil: Not set
@end
