# Outfit Buddy iPhone app

The iPhone app for Outfit Buddy. Objective-C and UIKit, built with Theos against the iOS 12.4 SDK.
Minimum iOS 14, arm64. It talks to the closet server on your computer over HTTPS.

## What it does

The app has five tabs: Outfit, Closet, Favorites, Forgotten and Settings. Add item opens from Closet's + button.
Rules opens from the Outfit tab.

**The look.** The Lookbook look, like a fashion magazine. Cream paper background #f5efe6, lighter cream cards
#fffaf3, Georgia serif headings, and one rust accent #b4532a (OBAccentColor returns it). Buttons are pill-shaped.
The Closet grid shows 3:4 photos with the names under them. Items in the wash or retired are greyed out, with
their status in rust. An empty closet section says "Your jackets will hang here. Tap + to add the first one.", with that kind's name (belts, watches and the rest too).
The look is light only: an app built with the 12.4 SDK cannot follow dark mode. To change the look, edit
`OBTheme.m`.

**Outfit.** The Outfit tab picks an outfit from the closet, the weather and the user's rules. It opens on the
Vibe picker.

**Vibe picker.** The question is "What's the vibe today?" in Georgia. Fourteen presets, two to a row, casual
ones first and dressy last: Casual, Laid-back, Lounge, Outdoors, Gym, Athletic, School, Night out, Smart casual, Work,
Date night, Semi-formal, Church and Formal. Each asks the picker for its own formality range (server `picker.py`
VIBE_FORMALITY). Or type your own words, up to 200 characters. Pick sends the vibe to `POST /outfits`. The Rules button
(here and beside Reroll on the outfit) opens the Rules screen.

**Thinking state.** While Claude picks, the screen shows a spinner, the seconds so far and "Picks take
5-15 seconds". Stop waiting goes back to the Vibe picker. The app waits up to 3 minutes, because a pick can
be up to 6 Claude runs. A real pick took about 20 s.

**The outfit.** The outfit is shown with its alternates as pages. Swipe sideways for the alternates; the
page label reads "1 / 3 · swipe for alternates".

The Outfit card shows the photos as a collage on a cream card, in the stacking order: the jacket first when
the outfit has one and it is shown, then the shirt, pants and shoes. With the jacket they sit two to a row
(jacket and shirt, then pants and shoes). Without the jacket, the shirt and pants sit side by side and the
shoes take a wide 2:1 strip. Each photo is a square crop of the middle of the photo, with its name in small
capitals under it. The why line is in quotes, in Georgia italic. The weather line comes under the photos.
Tap a photo to open the Item screen with the whole photo.

When the outfit has a belt and/or a watch, a Belt and watch row shows under the clothes, in both the collage and
the mannequin look: small square photos, each a third of the card wide, with the name under each, belt first. The
mannequin itself does not draw a belt or watch. With neither, the card is as before. Tap one to open its Item screen.

Buttons:
- With jacket / Without jacket: the Jacket toggle. It shows only when the outfit has a jacket.
- Wearing this today: sends `POST /wears`. The jacket is sent only when it is shown. The belt and watch are sent
  when the outfit has them.
- Like: saves the outfit to Favorites at once and keeps it on screen. The fresh outfit the server answers
  with is added as more pages.
- Dislike: the Thinking state, then the fresh outfit.
- Doesn't work: opens the form below.
- Reroll: a new pick for the same vibe.
- Vibe: back to the Vibe picker.

Errors: when the server can't be reached, the can't-reach cover shows. A 409 shows "Not enough clean
clothes". A 422 or 502 shows "No outfit this time". Both are alerts with Try again.

**Doesn't work.** A form, with three parts:
- Which pieces: tap the pieces that don't work. The jacket is there too when the outfit has one. Or All of it.
  Belt and watch have no chips yet, so they are not listed.
- Why: a reason chip. There are 11 chips, the server's reasons. A line under the chips says what the chosen
  reason does.
- Or say it in your own words, up to 500 characters. Typed words with no chip are sent as Other.

After Send, the "Got it" screen shows:
- Done now: a piece retired or made unavailable, with Undo. A never-pair is saved.
- "Save this rule?": each proposed rule, with Save and Edit. Nothing proposed is saved until you tap
  Save (`POST /rules/confirm`). Edit changes a note's words, or a tag change's value (pick 1-5). A
  never-pair or a status change gets Save only.
- Not done: what was skipped.
- Show the next outfit goes back to the Outfit tab with the fresh outfit.

**Favorites.** The Favorites list: the outfits the user liked, newest like first. Each time the tab opens, the list
comes from the server's `GET /favorites` (docs/API.md). The phone's own list shows first. It stays as the
fallback when the server cannot be reached, and a like the server does not list stays too. Each row shows
small photos: the clothes, then a belt and watch as a column of two small square photos after them when the outfit
has them (with neither, the row is as before), then the vibe and the day it was liked. Tap a row for the stacked
outfit, with the Jacket toggle, Wearing this today and the Belt and watch row. Swipe to Remove. The phone keeps that outfit off the list, even when `GET /favorites`
still lists it. The app also sends `DELETE /favorites/OUTFIT_ID`. The server does not have that route yet
(task F12), so the call fails quietly and the like stays on the server. Liking the outfit again puts it back.

**Rules.** The Rules screen shows the server's rules, oldest first (`GET /rules`). Tap a note to edit its
words. Tap a never-pair to swap one of its pieces for another of the same kind (`PATCH /rules/ID`). Swipe to
delete (`DELETE /rules/ID`). Pull down to refresh.

**Closet.** The Closet grid shows every item's photo. It has a section per kind, in this order:
Jackets, Shirts, Pants, Shoes, Belts, Watches. Photos are in 3 columns. An item can show a badge: Laundry, Unavailable,
Retired, Tagging... or Tagging failed. Retired items are hidden until you tap Show retired. Each kind's heading has a Regrade button on the
right (not on Needs a kind or an empty section). Tap it to have Claude tag that kind's items again; the line over
the title counts them down, and only one regrade runs at a time. Pull down to refresh. The + button opens Add item. The screens load Photo copies from the server instead of the full photo:
lists use `GET /photos/NAME?size=small` (960 px), and the item and outfit screens and Make cut-outs use
`?size=screen` (1600 px). The app decodes at most those sizes, so the closet grid never holds full photos in memory.

**Cut-outs.** A cut-out is a PNG of only the item's piece on a see-through background, at most 1200 px a side.
The phone makes it and sends it to the server with `POST /items/ID/cutout` (docs/API.md, Cut-outs). After a single
add (Use photo) the app makes the cut-out in the background from the same photo. Photos added with Choose several
have no kind yet, so they get theirs from Make cut-outs.

How it is made: Vision's body pose (iOS 14) finds the body. When it sees one, the photo is cropped to the kind's
zone: shirt and jacket from the shoulders to a bit past the hips, with the arms; pants from just above the hips to
the ankles; shoes from the ankles down. With no body (a piece laid flat) the whole photo is used. Vision's
foreground request (VNGenerateForegroundInstanceMaskRequest, iOS 17) finds the piece. Both requests are reached
through the objc runtime, because the 12.4 SDK has no headers for them. Then OBCutoutCore.c (plain C, tested on
Linux by tests/test_app_cutout.py) does the rest:
- It takes out bare skin, its colour sampled at the face and hands. The skin filter is left out when the piece itself
  is mostly skin-coloured, and when no body is seen.
- It keeps only the piece's own colours past its ends, so the next piece up or down goes.
- It keeps the parts touching the piece when it is worn, or the big parts when it is flat, so both shoes stay.
- It fills pinholes, softens the edge inside the outline (no halo), then trims to the piece and scales to fit 1200 px.

Item screen: under the photo, "Cut-out" shows the cut-out on a grey and white checkerboard. A line says what is
happening ("Making the cut-out...", "No cut-out yet.", or why it didn't work). Redo cut-out remakes it, and reads
Make cut-out when there is none. An item that needs a kind gets one once its kind is set. The feature needs iOS 17;
on older iOS the screen says so.

Closet: Make cut-outs, top right beside +, makes a cut-out for every item that has none, one at a time. It includes
retired items and skips Needs a kind items. The line over the title counts "Making cut-out 3 of 12", then "Made 11 of
12 cut-outs; 1 didn't work (open one to see why)". A failed cut-out leaves the item as it was.

**Mannequin view.** The outfit card (Outfit tab, and a favorite's screen) shows the outfit on a mannequin instead of the
photo collage. It is a soft, faceless dress form drawn in code: warm grey on a cream panel, on a slim stand with a faint
floor shadow, at a fixed 440 pt height. Each piece's cut-out is scaled to its body zone by kind. A shirt runs from the
collar to the hips, arm to arm. A jacket is a bit larger over it. Pants run from the waist to the ankles. Shoes stand on
the floor. A cut-out keeps its shape and hangs from the top of its zone; shoes sit on the bottom. Layers go back to front:
pants, shirt, jacket, shoes. Each jacket is drawn as its cut-out shows it (zipped, buttoned, hoodie or open). The shirt
shows only where the jacket leaves it visible. Each piece has a soft shadow under it. The figure and pieces are drawn into
one picture. When a cut-out loads, the picture cross-fades so the piece fades in. A piece with no cut-out, or whose
cut-out cannot load, shows its photo in a rounded card in its zone. A cut-out made on the phone replaces what the figure
shows. Small switches sit above the figure. Collage switches every card back to the old collage, where it reads Mannequin
to come back; the choice is kept on the phone. Hide jacket (Show jacket when hidden) appears only with a jacket. It fades
the jacket out to show the shirt, and keeps the screen's With jacket / Without jacket switch in step, so Wearing this today
follows it. Save picture saves the dressed figure as one PNG, 1120x2160 px on the cream page, through the share sheet
(Save Image, AirDrop, Messages). Info.plist has NSPhotoLibraryAddUsageDescription for saving. Tapping a piece opens its
item screen. A see-through part of a cut-out lets the tap through to the piece behind, such as the shirt in an open
jacket's gap. A belt and watch are not drawn on the figure; they show in the Belt and watch row under it.

**Add item.** Pick Jacket, Shirt, Pants, Shoes, Belt or Watch. The camera opens. It takes 4:3 photos, and the preview
shows the whole photo. Each kind has a Framing guide: smooth, body-like outlines, dashed white over a faint dark line.
The camera shows the crop square, the middle square the app crops each photo to, faintly. The rest of the frame is a little darker,
and the square has a thin edge. Each guide puts the piece of clothing inside that square. Under the square is a
short hint line for the kind.
- Shirt: chest up, a small head above the square, the neckline and shoulders in it. Hint: "Chest up, shirt centered".
- Jacket: chest up, worn open over a plain shirt. Its lapels and open front edges are drawn. Hint: "Chest up, jacket open".
- Pants: waist to ankles, waistband at the top of the square, hems near its bottom. Hint: "Waistband on the top line".
- Shoes: both feet from above, heels up and toes down, with the bottom of each leg. Hint: "Both feet in the outlines".
- Belt: a close-up of the waist, the sides of the body down the frame. The belt is a band across the middle of the
  square and the buckle a box in the middle. Hint: "Buckle in the middle box".
- Watch: a close-up of the forearm coming up from the bottom, widening into the hand, a strap band round the wrist and
  the watch face a circle on it. Hint: "Watch face in the circle".
Belt and watch are small, so their guides are close-ups.

Or tap Library to choose a photo already on the phone. If the camera is off or missing, the hint says to
tap Library.

Buttons:
- Flip camera switches front and back.
- Timer runs a 5 s countdown, for a phone on a stand.
- Library opens the phone's photo library. It uses UIImagePickerController, because the Theos 12.4 SDK has
  no PHPickerViewController. It runs outside the app, so iOS does not ask for photo access. Info.plist has
  NSPhotoLibraryUsageDescription in case it does.
- Retake and Use photo. For a library photo, Retake reads "Choose again" and opens the library again.
  Closing the library without a photo leaves you on the camera.

A library photo goes through the same check step as a taken one.

After Use photo, the photo is sent at the camera's full resolution (long side at most 4032 px, so a 12 MP
photo is not scaled) as JPEG to `POST /items?kind=...`, so tagging's close-ups show fine weaves. Then the
Item screen opens.

**Forgotten.** The Forgotten list. It shows items not worn in 30 or more days, longest first. It reads
`GET /items` and `GET /wears?days=3650`. Retired items are left out. A never-worn item counts only once
it was added 30 or more days ago, so a new item is not forgotten. A belt or watch worn in a wear counts as worn.

**Settings.** The Repeat window for each kind (Belts and Watches after Shoes), with steppers from 0 to 365. It reads and saves
`GET /settings` and `PATCH /settings`. A change is sent 0.8 s after the last tap. This tab also shows
the server's `/health` line.

### Item screen

Opened from the Closet grid or after adding an item. It shows:
- The photo.
- A status control: Available, Laundry, Unavailable, Retired. A change is sent at once with
  `PATCH /items/ID`. If it fails, the control goes back to the old status.
- The tagging state, with a spinner. While `tag_status` is "tagging", the screen polls
  `GET /items/ID` every 3 s, so the tags appear when tagging ends.
- Tag again, which sends `POST /items/ID/retag`.
- A warning when Claude's `tags.kind` differs from the item's kind.
- A tags form: main color, accent colors, pattern, neutral, OK in rain, formality 1-5, warmth 1-5,
  seasons and vibes. Save sends the whole tags object, because PATCH replaces it. Only the keys you
  touched are changed.

## Can't reach your computer

If a screen fails to load, it covers itself with a message: "Can't reach your computer", then "Are you on
home Wi-Fi?" and a note to check that Settings > Outfit Buddy > Local Network is on. It has a Try again
button. Timeouts, a host that can't be found or connected to, and no network all count as can't reach.

If the server does not chain to the Home CA, the message is "That isn't your your computer".

Before the cover shows, a request that can't reach your computer is tried again by itself up to 3 times, waiting
0.5 s, then 1 s, then 2 s. Whether it is tried again depends on whether it may have reached the server:

- A request that never left the phone (host not found, connection refused, no network) is tried again whatever it is.
- A request that may have reached the server (a timeout or a lost connection) is tried again only when sending it
  twice does no harm: GET and PATCH. Not a POST such as adding an item or asking for an outfit, and not a DELETE
  (a second one would answer "not found" for something that worked). A timeout is tried again only once.

While the cover shows, the screen tries again by itself after 3, 6, 12 and 24 s, then every 30 s. It does this only
while the screen is on screen and the app is open, and only when the request never left the phone (host not found,
connection refused, no network): after a timeout the outfit pick may already have reached the server, and "That
isn't your your computer" does not get better by trying. Try again is always there.

Try again starts a new connection (a new URL session), so a stuck one can't keep failing. Coming back to the app
from the background also starts a new connection, and the screen reloads on view.

The app does not fall back to your computer's LAN IP address. The server certificate names only
your-computer.local (no IP address), so the app would refuse the IP. The IP also comes from DHCP and can change.

The retry rules are in `OBCore.c` (`ob_retry_delay`, `ob_cover_retry_delay`) and are tested by
`app/tests/core_test.c`.

A change that fails shows an alert instead of the cover.

## Server address

The address is typed in the app (Server address, on the can't-reach cover and in Settings) and kept on the phone.
`my-pc.local` becomes `https://my-pc.local:8446`. An Info.plist key `OutfitBuddyServerURL` is used when nothing was typed.

Trust: by default the app trusts what the phone trusts, so install and turn on the Outfit Buddy Home CA that
`setup.sh` makes (see the main README). A build with `CA_CERT=...` bundles that CA as `home-ca.der`, and then the
app trusts only servers whose certificate chains to it.

## Files

- `OutfitBuddy/main.m`: the five tabs.
- `OutfitBuddy/OBCore.h`, `OBCore.c`: the rules, in plain C. Kinds, statuses, dates, the `/items` path,
  the Forgotten list, the network problem kinds and the Framing guide shapes.
- `OutfitBuddy/OBOutfitCore.h`, `OBOutfitCore.c`: the outfit rules, in plain C. The vibe presets, the
  stacking order, the weather line, the Doesn't work reasons and checks, and the tag change words.
- `OutfitBuddy/OBOutfit.h`, `OBOutfit.m`: the outfit models (OBOutfit, OBPick, OBFeedback, OBRule), the
  outfit, feedback and rules calls, and the Favorites store (OBFavorites).
- `OutfitBuddy/OBOutfitScreens.h`: the headers of the outfit screens.
- `OutfitBuddy/OBOutfitView.m`: the Outfit card: one outfit's photos as a collage, with the Belt and watch row and the why and weather lines.
- `OutfitBuddy/OBOutfitViewController.m`: the Outfit tab: the Vibe picker, the Thinking state, the pages
  and the feedback buttons.
- `OutfitBuddy/OBDoesntWorkViewController.m`: the Doesn't work form and the "Got it" screen.
- `OutfitBuddy/OBFavoritesViewController.m`: the Favorites list.
- `OutfitBuddy/OBRulesViewController.m`: the Rules screen.
- `OutfitBuddy/OBClient.h`, `OBClient.m`: the API client, the models OBItem and OBSettings, TLS trust
  and the photo cache.
- `OutfitBuddy/OBTheme.h`, `OBTheme.m`: the app's look (Lookbook): every colour and font, the pill buttons, the
  card and empty-state helpers, and the nav and tab bar set up through UIAppearance (OBThemeApply, called in
  main.m).
- `OutfitBuddy/OBScreens.h`, `OBScreen.m`: the base screen with the can't-reach cover, OBGuideView and
  the tab icons.
- `OutfitBuddy/OBClosetViewController.m`: the Closet grid.
- `OutfitBuddy/OBAddItemViewController.m`: Add item and the camera.
- `OutfitBuddy/OBItemViewController.m`: the Item screen.
- `OutfitBuddy/OBForgottenViewController.m`: the Forgotten list.
- `OutfitBuddy/OBSettingsViewController.m`: Settings.
- `OutfitBuddy/Resources/AppIcon60x60@2x.png`, `AppIcon60x60@3x.png`, `AppIcon1024.png`: the home screen icon
  (120, 180 and 1024 px).
- `icon/AppIcon.svg`, `icon/render.sh`: the icon's source and the script that renders the PNGs.

## Build

    bash app/build.sh

This writes `app/OutfitBuddy/packages/com.outfitbuddy.app_0.1.0.ipa` and checks it with `app/check_ipa.py`.
The install steps are in `docs/research/ios-app.md`. The user does the install.

**Home screen icon.** The icon is a flat cream clothes hanger, #f5efe6 (the app's background colour), on the app's
rust accent, #b4532a, in the Lookbook look. Edit `app/icon/AppIcon.svg` and run `bash app/icon/render.sh` to remake
the PNGs. It needs
rsvg-convert and ImageMagick. The PNGs have no alpha channel. Info.plist names them with CFBundleIcons >
CFBundlePrimaryIcon > CFBundleIconFiles = `AppIcon60x60`, so iOS picks @2x or @3x itself. There is no asset
catalog, because Theos builds without actool. So `AppIcon1024.png` is not used by iOS; it is the full-size copy.
`app/check_ipa.py` fails the .ipa when those keys are missing, or when a PNG is missing, is not a PNG, is the
wrong size or has an alpha channel.

## Tests

Theos and iOS code cannot run on Linux. There is no simulator and no Foundation here. So the rules live in
plain C. `tests/test_app_core.py` (run by `sh tests/run.sh`) builds `app/tests/core_test.c` with the host
cc and runs it. It also checks that the app's kinds and statuses match `server/outfit_buddy/db.py`.

`tests/test_app_outfits.py` (also run by `sh tests/run.sh`) builds `app/tests/outfit_core_test.c` with
`OBOutfitCore.c` and runs it. It checks that the Doesn't work reasons match `server/outfit_buddy/feedback.py`
REASONS, and that the vibe presets match `server/outfit_buddy/picker.py` VIBES. It also checks that every app
source file is in the Makefile.

`tests/test_app_icon.py` (also run by `sh tests/run.sh`) checks the icon PNG sizes and that they have no alpha, checks
the Info.plist icon keys, and checks that `check_ipa.py` fails a stand-in .ipa that leaves them out.

`tests/test_app_theme.py` (also run by `sh tests/run.sh`) reads the source: the palette matches the approved Lookbook
concept, the theme is applied at launch, the accent is the rust, the screens use no plain white or 0.92 grey
backgrounds, nothing from iOS 13 (dark mode, SF Symbols, the rounded font) is used, the Outfit card is a collage,
and the empty closet sections show the box text.

To look at a Framing guide, run `core_test svg <kind>`. It prints the guide as SVG, drawn as the camera draws it: the
dimmed outside of the crop square, the outlines and the hint. `rsvg-convert` turns that SVG into a PNG.
