# Outfit Buddy for the iPhone 14 Pro (outfits, feedback, favorites and rules; the closet: add item, grid, item screen, forgotten list, Settings). Build with bash app/build.sh, or by hand:
#   make package FINALPACKAGE=1        -> packages/com.outfitbuddy.app_<version>.ipa
# Theos builds it with the 12.4 SDK in ~/theos (a spike: newer SDKs from theos/sdks are untested here);
# the app is arm64 and its minimum iOS is 14.0, so it runs on the phone's iOS 27.
TARGET := iphone:clang:12.4:14.0
ARCHS := arm64
THEOS_PACKAGE_SCHEME :=
PACKAGE_FORMAT := ipa

include $(THEOS)/makefiles/common.mk

APPLICATION_NAME = OutfitBuddy

OutfitBuddy_FILES = main.m OBCore.c OBClient.m OBScreen.m OBClosetViewController.m OBItemViewController.m \
	OBAddItemViewController.m OBForgottenViewController.m OBSettingsViewController.m \
	OBOutfitCore.c OBOutfit.m OBOutfitView.m OBOutfitViewController.m OBDoesntWorkViewController.m \
	OBFavoritesViewController.m OBRulesViewController.m OBTheme.m OBCutoutCore.c OBCutout.m \
	OBPhotoCore.c OBMannequinCore.c OBMannequinView.m
OutfitBuddy_FILES += OBPastWearsViewController.m
OutfitBuddy_FILES += OBThemeCore.c
OutfitBuddy_FILES += OBTypePickerViewController.m
OutfitBuddy_FILES += OBPixelArt.m
OutfitBuddy_FRAMEWORKS = UIKit Foundation Security AVFoundation Vision CoreVideo ImageIO
OutfitBuddy_FRAMEWORKS += QuartzCore
OutfitBuddy_CFLAGS = -fobjc-arc -Wall -Werror

include $(THEOS_MAKE_PATH)/application.mk
