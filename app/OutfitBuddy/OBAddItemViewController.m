// Add item: pick the kind, line up in the ghost framing guide on the camera, take the photo (now or with a
// 5 s timer, for the phone on a stand) or choose one from the photo library, check it, and upload it as a
// JPEG. The item screen then shows the tags when Claude has tagged it.
#import "OBScreens.h"
#import "OBCutout.h"
#include "OBPhotoCore.h"
#import <AVFoundation/AVFoundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <dlfcn.h>

static const int OBBulkTries = 2;           // each photo of Choose several: the upload and one retry

// The 12.4 SDK has no PHPickerViewController (iOS 14), so the single photo uses UIImagePickerController and
// Choose several reaches PHPickerViewController through the objc runtime (OBSeveralPhotosPicker).
@interface OBAddItemViewController () <AVCapturePhotoCaptureDelegate, UIImagePickerControllerDelegate,
		UINavigationControllerDelegate>
@property (nonatomic, strong) UIButton *library;
@property (nonatomic, strong) UIButton *several; // Choose several: many library photos, each with kind=auto
@property (nonatomic) BOOL pickingSeveral;       // the single picker is open as Choose several's fallback
@property (nonatomic) BOOL bulkRunning;
@property (nonatomic) BOOL capturing;            // a camera photo is on its way (capture until captureOutput)
@property (nonatomic) NSUInteger bulkAdded;      // items Choose several added in this screen
@property (nonatomic) BOOL shootWas, libraryWas; // the buttons' state before Choose several turned them off
@property (nonatomic) BOOL fromLibrary; // the photo being checked came from the library: Retake is Choose again
@property (nonatomic, strong) UISegmentedControl *kinds;
@property (nonatomic, strong) UIView *frameView; // 3:4: the camera preview, or the photo taken
@property (nonatomic, strong) AVCaptureSession *session;
@property (nonatomic, strong) AVCaptureVideoPreviewLayer *preview;
@property (nonatomic, strong) AVCapturePhotoOutput *output;
@property (nonatomic, strong) AVCaptureDeviceInput *input;
@property (nonatomic, strong) OBGuideView *guide;
@property (nonatomic, strong) UIImageView *taken;
@property (nonatomic, strong) UILabel *hint;
@property (nonatomic, strong) UILabel *countdown;
@property (nonatomic, strong) UIButton *shoot, *flip, *timer, *retake, *use;
@property (nonatomic, strong) UIActivityIndicatorView *spinner;
@property (nonatomic, strong) NSData *jpeg;
@property (nonatomic) int secondsLeft;
@property (nonatomic) BOOL useTimer;
@end

@implementation OBAddItemViewController

static UIButton *OBButton(NSString *title, id target, SEL action) {
	UIButton *b = [UIButton buttonWithType:UIButtonTypeSystem];
	[b setTitle:title forState:UIControlStateNormal];
	b.titleLabel.font = [UIFont boldSystemFontOfSize:18];
	[b addTarget:target action:action forControlEvents:UIControlEventTouchUpInside];
	return b;
}

- (void)viewDidLoad {
	[super viewDidLoad];
	self.view.backgroundColor = UIColor.blackColor;
	self.title = @"Add item";
	self.navigationItem.leftBarButtonItem = [[UIBarButtonItem alloc]
			initWithBarButtonSystemItem:UIBarButtonSystemItemCancel target:self action:@selector(cancel)];

	NSMutableArray *titles = [NSMutableArray array];
	for (int k = 0; k < OB_KIND_COUNT; k++) [titles addObject:@(ob_kind_title(k))];
	self.kinds = [[UISegmentedControl alloc] initWithItems:titles];
	self.kinds.selectedSegmentIndex = OB_SHIRT;
	self.kinds.tintColor = UIColor.whiteColor;
	[self.kinds addTarget:self action:@selector(kindChanged) forControlEvents:UIControlEventValueChanged];

	self.frameView = [UIView new];
	self.frameView.backgroundColor = [UIColor colorWithWhite:0.15 alpha:1];
	self.frameView.clipsToBounds = YES;
	self.taken = [UIImageView new];
	self.taken.contentMode = UIViewContentModeScaleAspectFit;
	self.taken.hidden = YES;
	self.guide = [OBGuideView new];
	self.countdown = [UILabel new];
	self.countdown.font = [UIFont boldSystemFontOfSize:96];
	self.countdown.textColor = UIColor.whiteColor;
	self.countdown.textAlignment = NSTextAlignmentCenter;
	self.countdown.hidden = YES;
	self.spinner = [[UIActivityIndicatorView alloc]
			initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleWhiteLarge];
	self.spinner.hidesWhenStopped = YES;
	for (UIView *v in @[self.taken, self.guide, self.countdown, self.spinner]) {
		v.frame = self.frameView.bounds;
		v.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
		[self.frameView addSubview:v];
	}

	self.hint = [UILabel new];
	self.hint.textColor = UIColor.whiteColor;
	self.hint.font = [UIFont systemFontOfSize:15];
	self.hint.numberOfLines = 0;
	self.hint.textAlignment = NSTextAlignmentCenter;

	self.flip = OBButton(@"Flip", self, @selector(flipCamera));
	self.shoot = OBButton(@"Take photo", self, @selector(shootTapped));
	self.shoot.titleLabel.font = [UIFont boldSystemFontOfSize:22];
	self.timer = OBButton(@"Timer: off", self, @selector(toggleTimer));
	self.retake = OBButton(@"Retake", self, @selector(retakePhoto));
	self.use = OBButton(@"Use photo", self, @selector(usePhoto));
	self.use.titleLabel.font = [UIFont boldSystemFontOfSize:22];
	self.library = OBButton(@"Library", self, @selector(chooseFromLibrary));
	self.library.enabled = [UIImagePickerController
			isSourceTypeAvailable:UIImagePickerControllerSourceTypePhotoLibrary];
	for (UIButton *b in @[self.flip, self.shoot, self.timer, self.library, self.retake, self.use])
		[b setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];
	UIStackView *buttons = [[UIStackView alloc] initWithArrangedSubviews:@[
		self.flip, self.shoot, self.timer, self.library, self.retake, self.use]];
	buttons.distribution = UIStackViewDistributionEqualSpacing;

	self.several = OBButton(@"Choose several", self, @selector(chooseSeveral));
	[self.several setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];
	self.several.enabled = self.library.enabled;

	UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:@[
		self.kinds, self.frameView, self.hint, buttons, self.several]];
	stack.axis = UILayoutConstraintAxisVertical;
	stack.spacing = 10;
	stack.translatesAutoresizingMaskIntoConstraints = NO;
	[self.view addSubview:stack];
	UILayoutGuide *g = self.view.safeAreaLayoutGuide;
	NSLayoutConstraint *tall = [self.frameView.heightAnchor constraintEqualToAnchor:self.frameView.widthAnchor
			multiplier:4.0 / 3.0];
	tall.priority = UILayoutPriorityDefaultHigh; // gives way on a short screen
	[NSLayoutConstraint activateConstraints:@[
		[stack.topAnchor constraintEqualToAnchor:g.topAnchor constant:8],
		[stack.bottomAnchor constraintLessThanOrEqualToAnchor:g.bottomAnchor constant:-8],
		[stack.leadingAnchor constraintEqualToAnchor:g.leadingAnchor constant:12],
		[stack.trailingAnchor constraintEqualToAnchor:g.trailingAnchor constant:-12],
		tall,
	]];
	[self kindChanged];
	[self showCamera:YES];
	[self startCamera];
}

- (void)viewDidLayoutSubviews {
	[super viewDidLayoutSubviews];
	self.preview.frame = self.frameView.bounds;
}

- (void)viewWillDisappear:(BOOL)animated {
	[super viewWillDisappear:animated];
	[NSObject cancelPreviousPerformRequestsWithTarget:self]; // a running timer countdown
	[self.session stopRunning];
}

- (void)cancel { [self dismissViewControllerAnimated:YES completion:nil]; }

- (int)kind { return (int)self.kinds.selectedSegmentIndex; }

- (void)kindChanged {
	self.guide.kind = self.kind;
	self.hint.text = @(ob_kind_hint(self.kind));
}

// Camera mode (preview, guide, Take photo) or check mode (the photo, Retake, Use photo).
- (void)showCamera:(BOOL)camera {
	self.taken.hidden = camera;
	self.guide.hidden = !camera;
	self.flip.hidden = self.shoot.hidden = self.timer.hidden = self.library.hidden = self.several.hidden = !camera;
	self.retake.hidden = self.use.hidden = camera;
	[self.retake setTitle:self.fromLibrary ? @"Choose again" : @"Retake" forState:UIControlStateNormal];
	self.kinds.enabled = YES;
}

- (void)say:(NSString *)text {
	self.hint.text = text;
}

- (void)startCamera {
	AVAuthorizationStatus auth = [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeVideo];
	if (auth == AVAuthorizationStatusNotDetermined) {
		[AVCaptureDevice requestAccessForMediaType:AVMediaTypeVideo completionHandler:^(BOOL granted) {
			dispatch_async(dispatch_get_main_queue(), ^{ [self startCamera]; });
		}];
		return;
	}
	if (auth != AVAuthorizationStatusAuthorized) {
		[self say:@"The camera is off for Outfit Buddy. Turn it on in Settings > Outfit Buddy > Camera, "
				"or tap Library to choose a photo you have."];
		self.shoot.enabled = self.flip.enabled = NO;
		return;
	}
	self.session = [AVCaptureSession new];
	self.session.sessionPreset = AVCaptureSessionPresetPhoto; // 4:3, the frame the guide is drawn for
	self.output = [AVCapturePhotoOutput new];
	if ([self.session canAddOutput:self.output]) [self.session addOutput:self.output];
	if (![self useCamera:AVCaptureDevicePositionBack] && ![self useCamera:AVCaptureDevicePositionFront]) {
		[self say:@"No camera found. Tap Library to choose a photo you have."];
		self.shoot.enabled = self.flip.enabled = NO;
		return;
	}
	self.preview = [AVCaptureVideoPreviewLayer layerWithSession:self.session];
	self.preview.videoGravity = AVLayerVideoGravityResizeAspect; // the whole photo, as the guide expects
	self.preview.connection.videoOrientation = AVCaptureVideoOrientationPortrait;
	self.preview.frame = self.frameView.bounds;
	[self.frameView.layer insertSublayer:self.preview atIndex:0];
	AVCaptureSession *session = self.session;
	dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{ [session startRunning]; });
}

- (BOOL)useCamera:(AVCaptureDevicePosition)position {
	AVCaptureDevice *device = [AVCaptureDevice defaultDeviceWithDeviceType:AVCaptureDeviceTypeBuiltInWideAngleCamera
			mediaType:AVMediaTypeVideo position:position];
	AVCaptureDeviceInput *input = device ? [AVCaptureDeviceInput deviceInputWithDevice:device error:NULL] : nil;
	if (!input) return NO;
	[self.session beginConfiguration];
	if (self.input) [self.session removeInput:self.input];
	BOOL ok = [self.session canAddInput:input];
	if (ok) {
		[self.session addInput:input];
		self.input = input;
	} else if (self.input) {
		[self.session addInput:self.input];
	}
	[self.session commitConfiguration];
	return ok;
}

- (void)flipCamera {
	BOOL back = self.input.device.position == AVCaptureDevicePositionBack;
	[self useCamera:back ? AVCaptureDevicePositionFront : AVCaptureDevicePositionBack];
}

- (void)toggleTimer {
	self.useTimer = !self.useTimer;
	[self.timer setTitle:self.useTimer ? @"Timer: 5 s" : @"Timer: off" forState:UIControlStateNormal];
}

- (void)shootTapped {
	if (!self.useTimer) {
		[self capture];
		return;
	}
	self.shoot.enabled = self.library.enabled = NO;
	self.secondsLeft = 5;
	self.countdown.hidden = NO;
	[self tick];
}

- (void)tick {
	if (self.secondsLeft == 0) {
		self.countdown.hidden = YES;
		[self capture];
		return;
	}
	self.countdown.text = [NSString stringWithFormat:@"%d", self.secondsLeft];
	self.secondsLeft--;
	[self performSelector:@selector(tick) withObject:nil afterDelay:1];
}

- (void)capture {
	self.shoot.enabled = self.library.enabled = NO;
	AVCaptureConnection *c = [self.output connectionWithMediaType:AVMediaTypeVideo];
	if (!c) {
		[self say:@"The camera is not ready yet. Try again."];
		self.shoot.enabled = self.library.enabled = YES;
		return;
	}
	c.videoOrientation = AVCaptureVideoOrientationPortrait;
	self.capturing = YES;
	AVCapturePhotoSettings *settings = [AVCapturePhotoSettings
			photoSettingsWithFormat:@{AVVideoCodecKey: AVVideoCodecTypeJPEG}];
	[self.output capturePhotoWithSettings:settings delegate:self];
}

// The photo at the camera's full resolution (its long side at most OB_UPLOAD_MAX_SIDE pixels, so a 12 MP
// photo is never scaled), upright, as a JPEG: tagging's close-ups are crops of it, and a fine weave needs
// every pixel.
static NSData *OBUploadJPEG(UIImage *image) {
	int w = 0, h = 0;
	ob_photo_fit((int)round(image.size.width * image.scale), (int)round(image.size.height * image.scale),
			OB_UPLOAD_MAX_SIDE, &w, &h);
	if (w <= 0 || h <= 0) return nil;
	CGSize size = CGSizeMake(w, h);
	UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
	format.scale = 1;
	format.opaque = YES;
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:size format:format];
	return [r JPEGDataWithCompressionQuality:0.85 actions:^(UIGraphicsImageRendererContext *ctx) {
		[image drawInRect:CGRectMake(0, 0, size.width, size.height)];
	}];
}

- (void)captureOutput:(AVCapturePhotoOutput *)output didFinishProcessingPhoto:(AVCapturePhoto *)photo
		error:(NSError *)error {
	NSData *data = error ? nil : photo.fileDataRepresentation;
	UIImage *image = data ? [UIImage imageWithData:data] : nil;
	NSData *jpeg = image ? OBUploadJPEG(image) : nil;
	dispatch_async(dispatch_get_main_queue(), ^{
		self.capturing = NO;
		self.shoot.enabled = self.library.enabled = YES;
		if (!jpeg) {
			[self say:[NSString stringWithFormat:@"The photo didn't work: %@",
					error.localizedDescription ?: @"no picture came back"]];
			return;
		}
		self.jpeg = jpeg;
		self.taken.image = [UIImage imageWithData:jpeg];
		[self.session stopRunning];
		self.fromLibrary = NO;
		[self showCamera:NO];
		[self say:[NSString stringWithFormat:@"Is the %@ in the frame? Use it, or retake it.",
				[@(ob_kind_title(self.kind)) lowercaseString]]];
	});
}

// Choose a photo already on the phone. UIImagePickerController runs outside the app (iOS 11 and later), so
// it shows the whole library without asking for photo access; Info.plist still says why, in case iOS asks.
- (void)chooseFromLibrary {
	if (![UIImagePickerController isSourceTypeAvailable:UIImagePickerControllerSourceTypePhotoLibrary]) {
		[self say:@"The photo library is not available."];
		return;
	}
	UIImagePickerController *picker = [UIImagePickerController new];
	picker.sourceType = UIImagePickerControllerSourceTypePhotoLibrary;
	picker.delegate = self;
	[self presentViewController:picker animated:YES completion:nil];
}

- (void)imagePickerControllerDidCancel:(UIImagePickerController *)picker {
	self.pickingSeveral = NO;
	[picker dismissViewControllerAnimated:YES completion:nil];
	[self resumeCamera];
}

- (void)imagePickerController:(UIImagePickerController *)picker
		didFinishPickingMediaWithInfo:(NSDictionary<UIImagePickerControllerInfoKey, id> *)info {
	UIImage *image = info[UIImagePickerControllerOriginalImage];
	[picker dismissViewControllerAnimated:YES completion:nil];
	if (self.pickingSeveral) { // Choose several's fallback: this one photo goes up with kind=auto
		self.pickingSeveral = NO;
		if (image) [self startBulk:@[image]];
		else {
			[self say:@"That photo could not be opened. Choose another one."];
			[self resumeCamera];
		}
		return;
	}
	if (!image) {
		[self say:@"That photo could not be opened. Choose another one."];
		[self resumeCamera];
		return;
	}
	BOOL shootWas = self.shoot.enabled, libraryWas = self.library.enabled; // Take photo stays off with no camera
	self.shoot.enabled = self.library.enabled = NO;
	[self.spinner startAnimating];
	dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
		NSData *jpeg = OBUploadJPEG(image); // the same size and format as a camera photo
		dispatch_async(dispatch_get_main_queue(), ^{
			[self.spinner stopAnimating];
			self.shoot.enabled = shootWas;
			self.library.enabled = libraryWas;
			if (!jpeg) {
				[self say:@"That photo could not be opened. Choose another one."];
				[self resumeCamera];
				return;
			}
			self.jpeg = jpeg;
			self.taken.image = [UIImage imageWithData:jpeg];
			[self.session stopRunning];
			self.fromLibrary = YES;
			[self showCamera:NO];
			[self say:[NSString stringWithFormat:@"Is this the %@? Use it, or choose again.",
					[@(ob_kind_title(self.kind)) lowercaseString]]];
		});
	});
}

// Choose several's picker: PHPickerViewController with no selection limit, made through the objc runtime as
// the 12.4 SDK has no headers for it (the phone's iOS has the class). nil when this iOS has none.
static UIViewController *OBSeveralPhotosPicker(id delegate) {
	dlopen("/System/Library/Frameworks/PhotosUI.framework/PhotosUI", RTLD_LAZY); // in case nothing loaded it
	Class pickerClass = NSClassFromString(@"PHPickerViewController");
	Class configClass = NSClassFromString(@"PHPickerConfiguration");
	Class filterClass = NSClassFromString(@"PHPickerFilter");
	if (!pickerClass || !configClass) return nil;
	Protocol *conforms = objc_getProtocol("PHPickerViewControllerDelegate");
	if (conforms) class_addProtocol([delegate class], conforms);
	@try {
		id config = [configClass new];
		[config setValue:@0 forKey:@"selectionLimit"]; // 0: as many as the user likes
		SEL images = NSSelectorFromString(@"imagesFilter");
		if ([filterClass respondsToSelector:images])
			[config setValue:((id (*)(id, SEL))objc_msgSend)(filterClass, images) forKey:@"filter"];
		id picker = ((id (*)(id, SEL, id))objc_msgSend)([pickerClass alloc],
				NSSelectorFromString(@"initWithConfiguration:"), config);
		[picker setValue:delegate forKey:@"delegate"];
		return [picker isKindOfClass:UIViewController.class] ? picker : nil;
	} @catch (NSException *e) {
		NSLog(@"PHPickerViewController could not be made: %@", e);
		return nil;
	}
}

// Choose several: pick many photos from the library at once; each goes up with kind=auto, so tagging names
// its kind. With no PHPickerViewController the single-photo picker stands in (one photo, kind=auto too).
- (void)chooseSeveral {
	if (self.bulkRunning || self.capturing || !self.countdown.hidden) return; // a camera photo is on its way
	UIViewController *picker = OBSeveralPhotosPicker(self);
	if (!picker) {
		if (![UIImagePickerController isSourceTypeAvailable:UIImagePickerControllerSourceTypePhotoLibrary]) {
			[self say:@"The photo library is not available."];
			return;
		}
		UIImagePickerController *single = [UIImagePickerController new];
		single.sourceType = UIImagePickerControllerSourceTypePhotoLibrary;
		single.delegate = self;
		self.pickingSeveral = YES;
		picker = single;
	}
	[self presentViewController:picker animated:YES completion:nil];
}

// PHPickerViewControllerDelegate: the photos picked (PHPickerResult, each with its itemProvider), or none.
- (void)picker:(UIViewController *)picker didFinishPicking:(NSArray *)results {
	[picker dismissViewControllerAnimated:YES completion:nil];
	NSMutableArray *photos = [NSMutableArray array];
	for (id result in results) {
		id provider = nil;
		@try {
			provider = [result valueForKey:@"itemProvider"];
		} @catch (NSException *e) {
		}
		if ([provider isKindOfClass:NSItemProvider.class]) [photos addObject:provider];
	}
	if (!photos.count) {
		[self resumeCamera];
		return;
	}
	[self startBulk:photos];
}

// Uploads the photos (UIImage or NSItemProvider) one after another with kind=auto.
- (void)startBulk:(NSArray *)photos {
	self.bulkRunning = YES;
	self.shootWas = self.shoot.enabled;
	self.libraryWas = self.library.enabled;
	self.shoot.enabled = self.library.enabled = self.several.enabled = self.flip.enabled = self.timer.enabled = NO;
	self.kinds.enabled = NO;
	self.navigationItem.leftBarButtonItem.enabled = NO;
	SEL modal = NSSelectorFromString(@"setModalInPresentation:"); // no swipe-down while it uploads (iOS 13)
	if ([self respondsToSelector:modal]) [self setValue:@YES forKey:@"modalInPresentation"];
	[self.spinner startAnimating];
	[self bulkPhoto:0 of:photos failed:[NSMutableArray array]];
}

// The photo as the same upload JPEG as a single add (full resolution, long side at most OB_UPLOAD_MAX_SIDE),
// or nil.
- (void)bulkJPEG:(id)photo done:(void (^)(NSData *jpeg))done {
	void (^encode)(UIImage *) = ^(UIImage *image) {
		dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
			NSData *jpeg = nil;
			@autoreleasepool {
				jpeg = image ? OBUploadJPEG(image) : nil;
			}
			dispatch_async(dispatch_get_main_queue(), ^{ done(jpeg); });
		});
	};
	if ([photo isKindOfClass:UIImage.class]) {
		encode(photo);
		return;
	}
	NSItemProvider *provider = photo;
	if (![provider canLoadObjectOfClass:UIImage.class]) {
		encode(nil);
		return;
	}
	[provider loadObjectOfClass:UIImage.class completionHandler:^(id<NSItemProviderReading> object, NSError *error) {
		encode([(id)object isKindOfClass:UIImage.class] ? (UIImage *)object : nil);
	}];
}

- (void)bulkPhoto:(NSUInteger)i of:(NSArray *)photos failed:(NSMutableArray<NSString *> *)failed {
	if (i == photos.count) {
		[self finishBulk:photos.count failed:failed];
		return;
	}
	[self say:[NSString stringWithFormat:@"Uploading %lu of %lu", (unsigned long)i + 1, (unsigned long)photos.count]];
	[self bulkJPEG:photos[i] done:^(NSData *jpeg) {
		if (!jpeg) {
			[failed addObject:[NSString stringWithFormat:@"photo %lu could not be opened", (unsigned long)i + 1]];
			[self bulkPhoto:i + 1 of:photos failed:failed];
			return;
		}
		[self bulkUpload:jpeg photo:i of:photos try:1 failed:failed];
	}];
}

// One upload; a failed one is tried again (OBBulkTries in all) before it goes on the failed list.
- (void)bulkUpload:(NSData *)jpeg photo:(NSUInteger)i of:(NSArray *)photos try:(int)attempt
		failed:(NSMutableArray<NSString *> *)failed {
	[[OBClient shared] addItemOfKind:@"auto" jpeg:jpeg done:^(OBItem *item, NSError *error) {
		if (!error) {
			self.bulkAdded++;
			[self bulkPhoto:i + 1 of:photos failed:failed];
			return;
		}
		if (attempt < OBBulkTries) {
			[self say:[NSString stringWithFormat:@"Uploading %lu of %lu (trying again)", (unsigned long)i + 1,
					(unsigned long)photos.count]];
			dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(3 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
				[self bulkUpload:jpeg photo:i of:photos try:attempt + 1 failed:failed];
			}); // a short pause, so a brief drop in the network has passed
			return;
		}
		[failed addObject:[NSString stringWithFormat:@"photo %lu: %@", (unsigned long)i + 1,
				[OBClient titleFor:error]]];
		[self bulkPhoto:i + 1 of:photos failed:failed];
	}];
}

- (void)finishBulk:(NSUInteger)count failed:(NSArray<NSString *> *)failed {
	self.bulkRunning = NO;
	[self.spinner stopAnimating];
	self.shoot.enabled = self.shootWas;
	self.flip.enabled = self.shootWas;
	self.timer.enabled = YES;
	self.library.enabled = self.several.enabled = self.libraryWas;
	self.kinds.enabled = YES;
	SEL modal = NSSelectorFromString(@"setModalInPresentation:");
	if ([self respondsToSelector:modal]) [self setValue:@NO forKey:@"modalInPresentation"];
	if (self.bulkAdded) // Done closes Add item and the closet loads the new items
		self.navigationItem.leftBarButtonItem = [[UIBarButtonItem alloc]
				initWithBarButtonSystemItem:UIBarButtonSystemItemDone target:self action:@selector(bulkDone)];
	self.navigationItem.leftBarButtonItem.enabled = YES;
	NSMutableString *text = [NSMutableString stringWithFormat:@"Added %lu of %lu. Claude names each one's kind; "
			"any it cannot name wait in the closet under Needs a kind.", (unsigned long)(count - failed.count),
			(unsigned long)count];
	if (failed.count)
		[text appendFormat:@"\nThese did not upload: %@. Choose them again to retry.",
				[failed componentsJoinedByString:@"; "]];
	[self say:text];
	[self resumeCamera];
}

// Done after Choose several: onAdded with no item, so the closet reloads instead of opening one item.
- (void)bulkDone {
	if (self.onAdded) self.onAdded(nil);
	else [self cancel];
}

// Back on the camera after the library closed with no photo: the preview runs again (a full-screen picker
// stops it in viewWillDisappear).
- (void)resumeCamera {
	if (!self.taken.hidden || !self.session || self.session.isRunning) return;
	AVCaptureSession *session = self.session;
	dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{ [session startRunning]; });
}

- (void)retakePhoto {
	BOOL choose = self.fromLibrary;
	self.fromLibrary = NO;
	self.jpeg = nil;
	self.taken.image = nil;
	[self showCamera:YES];
	[self kindChanged];
	AVCaptureSession *session = self.session;
	dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{ [session startRunning]; });
	if (choose) [self chooseFromLibrary]; // Choose again; closing the library leaves the camera
}

- (void)usePhoto {
	if (!self.jpeg) return;
	self.use.enabled = self.retake.enabled = self.kinds.enabled = NO;
	self.navigationItem.leftBarButtonItem.enabled = NO;
	[self.spinner startAnimating];
	[self say:@"Uploading..."];
	NSString *kind = @(ob_kind_name(self.kind));
	[[OBClient shared] addItemOfKind:kind jpeg:self.jpeg done:^(OBItem *item, NSError *error) {
		[self.spinner stopAnimating];
		self.use.enabled = self.retake.enabled = self.kinds.enabled = YES;
		self.navigationItem.leftBarButtonItem.enabled = YES;
		if (error) {
			[self say:[NSString stringWithFormat:@"%@. %@", [OBClient titleFor:error], [OBClient messageFor:error]]];
			[self.use setTitle:@"Try again" forState:UIControlStateNormal];
			return;
		}
		// The cut-out is made in the background from the same photo; the item screen shows it when it lands.
		// Choose several's photos have no kind yet, so they get theirs from the closet's Make cut-outs.
		if ([OBCutoutMaker canMake]) [[OBCutoutMaker shared] makeForItem:item photo:[UIImage imageWithData:self.jpeg]];
		if (self.onAdded) self.onAdded(item);
	}];
}

@end
