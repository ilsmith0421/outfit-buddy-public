// Past wears (opened from Settings): the last 60 days of wears (GET /wears?days=60), newest first, each row
// the day, the pieces' names (shirt, pants, shoes, jacket, belt, watch) and the shirt's small photo. Swipe a
// row left for Delete; after 'Remove this wear?' it sends DELETE /wears/ID and the row goes, as if it was
// never worn.
#import "OBScreens.h"

#define OB_PAST_WEARS_DAYS 60

@interface OBPastWearsViewController : OBScreen
@end
