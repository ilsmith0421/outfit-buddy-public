// Cut-outs made on the phone (see OBCutout.h).
#import "OBCutout.h"
#include "OBCutoutCore.h"
#import <CoreVideo/CoreVideo.h>
#import <Vision/Vision.h>
#import <dlfcn.h>
#import <objc/message.h>

NSString *const OBCutoutChangedNotification = @"OBCutoutChanged";

static const CGFloat OBCutoutWorkSide = 1600; // the photo is worked on at most this big (the screen copy's size, OB_SCREEN_SIDE)

// Vision's body pose joint names (VNHumanBodyPoseObservationJointName...), in OBCutoutCore's order: the
// exported constants when this iOS has them, else their known values.
static NSArray<NSString *> *OBJointNames(void) {
	static NSArray *names;
	static dispatch_once_t once;
	dispatch_once(&once, ^{
		const char *symbols[OB_JOINT_COUNT] = {"Nose", "Neck", "LeftShoulder", "RightShoulder", "LeftElbow",
				"RightElbow", "LeftWrist", "RightWrist", "LeftHip", "RightHip", "LeftKnee", "RightKnee", "LeftAnkle",
				"RightAnkle"};
		NSString *known[OB_JOINT_COUNT] = {@"head_joint", @"neck_1_joint", @"left_shoulder_1_joint",
				@"right_shoulder_1_joint", @"left_forearm_joint", @"right_forearm_joint", @"left_hand_joint",
				@"right_hand_joint", @"left_upLeg_joint", @"right_upLeg_joint", @"left_leg_joint", @"right_leg_joint",
				@"left_foot_joint", @"right_foot_joint"};
		NSMutableArray *found = [NSMutableArray array];
		for (int i = 0; i < OB_JOINT_COUNT; i++) {
			char symbol[96];
			snprintf(symbol, sizeof symbol, "VNHumanBodyPoseObservationJointName%s", symbols[i]);
			void *at = dlsym(RTLD_DEFAULT, symbol);
			NSString *name = at ? (__bridge NSString *)*(CFStringRef *)at : nil;
			[found addObject:[name isKindOfClass:NSString.class] ? name : known[i]];
		}
		names = found;
	});
	return names;
}

// The body's points in the photo (w x h pixels, top left origin), from VNDetectHumanBodyPoseRequest (iOS 14).
// Returns NO when no body was seen (a piece laid flat).
static BOOL OBFindBody(VNImageRequestHandler *handler, int w, int h, OBPoint *joints) {
	Class poseClass = NSClassFromString(@"VNDetectHumanBodyPoseRequest");
	SEL pointSel = NSSelectorFromString(@"recognizedPointForJointName:error:");
	if (!poseClass) return NO;
	VNRequest *pose = [poseClass new];
	NSError *error = nil;
	if (![handler performRequests:@[pose] error:&error]) {
		NSLog(@"OutfitBuddy: body pose failed: %@", error);
		return NO;
	}
	NSArray<NSString *> *names = OBJointNames();
	float best = 0;
	for (id body in pose.results) { // the person seen best, when there are several
		if (![body respondsToSelector:pointSel]) continue;
		OBPoint points[OB_JOINT_COUNT];
		float total = 0;
		for (int i = 0; i < OB_JOINT_COUNT; i++) {
			NSError *pointError = nil;
			id point = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(body, pointSel, names[i],
					&pointError);
			points[i] = (OBPoint){0, 0, 0};
			if (!point) continue;
			CGPoint at = [[point valueForKey:@"location"] CGPointValue]; // 0..1, bottom left origin
			float conf = [[point valueForKey:@"confidence"] floatValue];
			points[i] = (OBPoint){(float)(at.x * w), (float)((1 - at.y) * h), conf};
			if (conf >= OB_JOINT_SEEN) total += conf;
		}
		if (total > best) {
			best = total;
			memcpy(joints, points, sizeof points);
		}
	}
	return best > 0;
}

// The foreground of the zone (Vision's VNGenerateForegroundInstanceMaskRequest, iOS 17), 0..1 per pixel of
// a w x h zone, every instance it found. NULL, with *why, when there is none.
static float *OBForeground(CGImageRef zone, int w, int h, NSString **why) {
	Class fgClass = NSClassFromString(@"VNGenerateForegroundInstanceMaskRequest");
	SEL scaledSel = NSSelectorFromString(@"generateScaledMaskForImageForInstances:fromRequestHandler:error:");
	if (!fgClass) {
		*why = @"cut-outs need iOS 17 or later";
		return NULL;
	}
	VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:zone options:@{}];
	VNRequest *request = [fgClass new];
	NSError *error = nil;
	if (![handler performRequests:@[request] error:&error]) {
		*why = error.localizedDescription ?: @"Vision could not look at the photo";
		return NULL;
	}
	id seen = request.results.firstObject;
	NSIndexSet *instances = [seen respondsToSelector:NSSelectorFromString(@"allInstances")] ?
			[seen valueForKey:@"allInstances"] : nil;
	if (!instances.count || ![seen respondsToSelector:scaledSel]) {
		*why = @"no piece was found in the photo";
		return NULL;
	}
	CVPixelBufferRef buffer = ((CVPixelBufferRef (*)(id, SEL, id, id, NSError *__autoreleasing *))objc_msgSend)(
			seen, scaledSel, instances, handler, &error);
	if (!buffer) {
		*why = error.localizedDescription ?: @"no piece was found in the photo";
		return NULL;
	}
	CVPixelBufferRetain(buffer);
	OSType format = CVPixelBufferGetPixelFormatType(buffer);
	size_t bw = CVPixelBufferGetWidth(buffer), bh = CVPixelBufferGetHeight(buffer);
	float *fg = NULL;
	if ((format == kCVPixelFormatType_OneComponent32Float || format == kCVPixelFormatType_OneComponent8) && bw && bh) {
		fg = malloc(sizeof(float) * (size_t)w * h);
		CVPixelBufferLockBaseAddress(buffer, kCVPixelBufferLock_ReadOnly);
		const unsigned char *base = CVPixelBufferGetBaseAddress(buffer);
		size_t row = CVPixelBufferGetBytesPerRow(buffer);
		for (int y = 0; fg && y < h; y++) {
			const unsigned char *line = base + row * (size_t)((long)y * bh / h); // the nearest row, if sizes differ
			for (int x = 0; x < w; x++) {
				size_t bx = (size_t)((long)x * bw / w);
				fg[(long)y * w + x] = format == kCVPixelFormatType_OneComponent8 ? line[bx] / 255.0f :
						((const float *)line)[bx];
			}
		}
		CVPixelBufferUnlockBaseAddress(buffer, kCVPixelBufferLock_ReadOnly);
	}
	CVPixelBufferRelease(buffer);
	if (!fg) *why = @"Vision answered in a form the app cannot read";
	return fg;
}

static CGContextRef OBBitmap(void *data, int w, int h) {
	CGColorSpaceRef rgb = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
	CGContextRef ctx = CGBitmapContextCreate(data, (size_t)w, (size_t)h, 8, (size_t)w * 4, rgb,
			kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
	CGColorSpaceRelease(rgb);
	return ctx;
}

NSData *OBMakeCutoutPNG(UIImage *photo, int kind, NSString **whyOut) {
	// A strong local, not the out parameter, takes the reason: it is set inside the autorelease pool below.
	NSString *reason = nil;
	NSString *__strong *why = &reason;
	if (whyOut) *whyOut = nil;
	if (!photo || kind < 0) {
		if (whyOut) *whyOut = !photo ? @"the photo could not be loaded" : @"the item needs a kind first";
		return nil;
	}
	// The photo upright, at most OBCutoutWorkSide pixels long, as RGBA pixels.
	CGFloat longest = MAX(photo.size.width, photo.size.height) * photo.scale;
	CGFloat factor = longest > 0 ? MIN(1, OBCutoutWorkSide / longest) : 1;
	int w = (int)round(photo.size.width * photo.scale * factor), h = (int)round(photo.size.height * photo.scale * factor);
	if (w < 16 || h < 16) {
		if (whyOut) *whyOut = @"the photo is too small";
		return nil;
	}
	unsigned char *pixels = calloc((size_t)w * h, 4);
	CGContextRef ctx = pixels ? OBBitmap(pixels, w, h) : NULL;
	if (!ctx) {
		free(pixels);
		if (whyOut) *whyOut = @"out of memory";
		return nil;
	}
	UIGraphicsPushContext(ctx); // UIKit draws the photo upright, whatever its orientation
	CGContextTranslateCTM(ctx, 0, h);
	CGContextScaleCTM(ctx, 1, -1);
	[photo drawInRect:CGRectMake(0, 0, w, h)];
	UIGraphicsPopContext();
	CGImageRef whole = CGBitmapContextCreateImage(ctx);
	CGContextRelease(ctx);

	NSData *png = nil;
	float *fg = NULL;
	unsigned char *zonePixels = NULL;
	CGImageRef zoneImage = NULL;
	@autoreleasepool {
		// The piece's zone: its part of the body when worn, the whole photo when laid flat.
		OBPoint joints[OB_JOINT_COUNT];
		VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:whole options:@{}];
		BOOL body = OBFindBody(handler, w, h, joints);
		OBCutoutPlan plan;
		ob_cutout_plan(kind, body ? joints : NULL, w, h, &plan);
		OBSkin skin = ob_cutout_skin(pixels, w, h, &plan);
		OBBox z = plan.zone;
		zoneImage = CGImageCreateWithImageInRect(whole, CGRectMake(z.x, z.y, z.w, z.h));
		fg = zoneImage ? OBForeground(zoneImage, z.w, z.h, &reason) : NULL;
		zonePixels = fg ? malloc((size_t)z.w * z.h * 4) : NULL;
		if (zonePixels) {
			for (int y = 0; y < z.h; y++)
				memcpy(zonePixels + (size_t)y * z.w * 4, pixels + ((size_t)(y + z.y) * w + z.x) * 4, (size_t)z.w * 4);
			OBBox bounds;
			if (!ob_cutout_finish(zonePixels, fg, &plan, skin, &bounds)) {
				*why = plan.worn ? @"nothing of the piece was left once skin and the next pieces were taken out" :
						@"no piece was found in the photo";
			} else {
				// Trimmed to the piece and scaled to fit the server's limit.
				CGContextRef zoneCtx = OBBitmap(zonePixels, z.w, z.h);
				CGImageRef zoneCut = zoneCtx ? CGBitmapContextCreateImage(zoneCtx) : NULL;
				CGImageRef trimmed = zoneCut ? CGImageCreateWithImageInRect(zoneCut,
						CGRectMake(bounds.x, bounds.y, bounds.w, bounds.h)) : NULL;
				int ow, oh;
				ob_cutout_fit(bounds.w, bounds.h, OB_CUTOUT_MAX_SIDE, &ow, &oh);
				CGContextRef out = trimmed ? OBBitmap(NULL, ow, oh) : NULL;
				if (out) {
					CGContextSetInterpolationQuality(out, kCGInterpolationHigh);
					CGContextDrawImage(out, CGRectMake(0, 0, ow, oh), trimmed);
					CGImageRef final = CGBitmapContextCreateImage(out);
					if (final) png = UIImagePNGRepresentation([UIImage imageWithCGImage:final]);
					CGImageRelease(final);
					CGContextRelease(out);
				}
				CGImageRelease(trimmed);
				CGImageRelease(zoneCut);
				CGContextRelease(zoneCtx);
				if (!png) *why = @"the PNG could not be made";
			}
		} else if (fg) {
			*why = @"out of memory";
		}
	}
	CGImageRelease(zoneImage);
	CGImageRelease(whole);
	free(zonePixels);
	free(fg);
	free(pixels);
	if (!png && !reason) reason = @"the photo could not be read";
	if (whyOut) *whyOut = reason;
	return png;
}

@interface OBCutoutJob : NSObject
@property (nonatomic, strong) OBItem *item;
@property (nonatomic, strong) UIImage *photo;
@end

@implementation OBCutoutJob
@end

@interface OBCutoutMaker ()
@property (nonatomic, strong) NSMutableArray<OBCutoutJob *> *queue;
@property (nonatomic, strong) OBCutoutJob *current;
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, NSString *> *problems;
@property (nonatomic, strong) dispatch_queue_t work;
@end

@implementation OBCutoutMaker

+ (instancetype)shared {
	static OBCutoutMaker *maker;
	static dispatch_once_t once;
	dispatch_once(&once, ^{ maker = [OBCutoutMaker new]; });
	return maker;
}

+ (BOOL)canMake { return NSClassFromString(@"VNGenerateForegroundInstanceMaskRequest") != nil; }

- (instancetype)init {
	if ((self = [super init])) {
		_queue = [NSMutableArray array];
		_problems = [NSMutableDictionary dictionary];
		_work = dispatch_queue_create("outfitbuddy.cutouts", DISPATCH_QUEUE_SERIAL);
	}
	return self;
}

- (BOOL)isMaking:(long)itemID {
	if (self.current.item.itemID == itemID && self.current) return YES;
	for (OBCutoutJob *job in self.queue)
		if (job.item.itemID == itemID) return YES;
	return NO;
}

- (NSString *)problemFor:(long)itemID { return self.problems[@(itemID)]; }

- (void)post:(long)itemID state:(NSString *)state extra:(NSDictionary *)extra {
	NSMutableDictionary *info = [@{@"id": @(itemID), @"state": state} mutableCopy];
	if (extra) [info addEntriesFromDictionary:extra];
	[NSNotificationCenter.defaultCenter postNotificationName:OBCutoutChangedNotification object:self userInfo:info];
}

- (void)makeForItem:(OBItem *)item photo:(UIImage *)photo {
	if (!item || [self isMaking:item.itemID]) return;
	OBCutoutJob *job = [OBCutoutJob new];
	job.item = item;
	job.photo = photo;
	[self.problems removeObjectForKey:@(item.itemID)];
	[self.queue addObject:job];
	[self post:item.itemID state:@"making" extra:nil];
	[self next];
}

- (void)next {
	if (self.current || !self.queue.count) return;
	self.current = self.queue.firstObject;
	[self.queue removeObjectAtIndex:0];
	OBCutoutJob *job = self.current;
	if (job.photo) {
		[self cut:job];
		return;
	}
	[[OBClient shared] photoForItem:job.item thumbnail:NO done:^(UIImage *image) {
		job.photo = image;
		[self cut:job];
	}];
}

- (void)cut:(OBCutoutJob *)job {
	int kind = job.item.kindIndex;
	UIImage *photo = job.photo;
	dispatch_async(self.work, ^{
		NSString *why = nil;
		NSData *png = nil;
		@autoreleasepool {
			png = OBMakeCutoutPNG(photo, kind, &why);
		}
		dispatch_async(dispatch_get_main_queue(), ^{
			job.photo = nil; // the memory goes back now
			if (!png) {
				[self finish:job item:nil why:why];
				return;
			}
			[[OBClient shared] addCutout:png toItem:job.item.itemID done:^(OBItem *item, NSError *error) {
				[self finish:job item:item why:error ? [OBClient titleFor:error] : nil];
			}];
		});
	});
}

- (void)finish:(OBCutoutJob *)job item:(OBItem *)item why:(NSString *)why {
	long itemID = job.item.itemID;
	self.current = nil;
	if (item) {
		[self post:itemID state:@"made" extra:@{@"item": item}];
	} else {
		NSLog(@"OutfitBuddy: no cut-out for item %ld: %@", itemID, why);
		self.problems[@(itemID)] = why ?: @"it did not work";
		[self post:itemID state:@"failed" extra:@{@"why": self.problems[@(itemID)]}];
	}
	[self next];
}

@end
