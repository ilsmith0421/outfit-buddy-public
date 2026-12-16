# How to use Outfit Buddy

Not set up yet? Start with the [README](../README.md). Your phone needs to be on the same Wi-Fi as the
computer that runs Outfit Buddy.

The app has five tabs: **Outfit**, **Closet**, **Favorites**, **Forgotten** and **Settings**.

## 1. Fill your closet

**Closet > +**, then pick a kind: Jacket, Shirt, Pants, Shoes, Belt or Watch.

- The camera shows a dashed **framing guide** for that kind, with a hint under it ("Chest up, shirt
  centered", "Waistband on the top line", "Both feet in the outlines"...). Line yourself up with it.
- Photos look best **worn**, all taken the same way: same spot, good light, phone on a stand. **Timer** gives
  you 5 seconds. **Flip camera** switches cameras.
- **Library** uses photos you already have. To add many at once, use **Choose several**. Claude works out
  each item's kind, and any it can't tell show up under **Needs a kind** for you to pick.
- Tap **Use photo**. The item opens, and Claude tags it in the background: color, pattern, material,
  formality (1-10), warmth (1-5), cut, style, seasons, fit and any visible damage. It takes a few seconds.

Start with at least a few shirts, two pairs of pants and two pairs of shoes. Picks get better the more you add.

### The item screen

Tap any item in the Closet.

- **Kind:** the kind at the top (Jacket, Shirt...). Tap it to change it, for example when a jacket is really
  a shirt. Then pick its type for the new kind. A kind you set stays, even when Claude tags it again.
- **Type:** under the kind (V-neck, Oxford, Chinos...). Tap it for the kind's whole list, with a search
  field at the top. **Not set** is at the bottom.
- **Fix a tag:** change it and Save. Tags you set by hand are yours: Claude never overwrites them when it
  tags again.
- **Status:** **Laundry** or **Unavailable** keeps it out of picks for now. **Retired** hides it for good
  (bring retired items back with **Show retired**).
- **Also works as a jacket / shirt:** for an overshirt or a light cardigan that can fill either slot.
- **Cut-out** (iOS 17+): the piece cut out of the photo, used for the mannequin view. **Redo cut-out** makes
  it again. **Closet > Make cut-outs** makes the missing ones in one go.
- **Make an outfit with this:** builds outfits around this piece.
- **Delete** removes it.

**Regrade** (beside each kind's heading in the Closet) has Claude tag that kind again, for example after
you've added many items.

## 2. Get an outfit

**Outfit** asks "What's the vibe today?". Tap a preset (Casual, Laid-back, Lounge, Outdoors, Gym, Athletic,
School, Night out, Smart casual, Work, Date night, Semi-formal, Church, Formal) or type your own ("job
interview", "beach bonfire").

A pick takes about 5-20 seconds. You get **three outfits**: a main pick and two alternates in different
directions (dressier, everyday, relaxed). **Swipe sideways** to see them. Each one says **why** it works,
and the weather line shows what today's forecast means for it.

The picker follows:

- **the vibe's formality**, with every piece within two steps of the others
- **color and style rules:** shirt and pants not the same color, the belt matches the shoes, no dress
  shoes with shorts, no clashing patterns, the cuts balance ([the full list](fashion-rules.md))
- **optional style points:** one bold piece at most, mixed textures, fabrics and colors for the season.
  Of the three outfits, the one that meets the most is shown first
- **the weather** for your town, if you set one: warmth, rain-safe shoes, and when a layer is needed
- **repeat windows:** nothing worn too recently (see Settings)
- **your likes, dislikes and rules** (below)

Buttons under an outfit:

| Button | What it does |
|---|---|
| **Wearing this today** | Logs the outfit as worn. Its pieces then rest for their repeat window. |
| **Like** | Saves it to Favorites. Liked pairings also guide future picks. |
| **Dislike** | Gives you a fresh outfit and avoids that combination. |
| **Doesn't work** | Tells it *why* (see below). |
| **Reroll** | A new set for the same vibe, clearly different from the last ones. |
| **With / Without jacket** | Shows the outfit with or without its jacket. |
| **See it worn** | An AI picture of a mannequin wearing it (needs the optional Gemini key). |
| **Vibe** | Back to the vibe picker. |

**Mannequin / Collage:** the card shows the pieces on a mannequin (from their cut-outs) or as a photo
collage. Switch at the top of the card. **Save picture** saves the dressed mannequin to your photos.

## 3. Teach it your taste

**Doesn't work** opens a short form:

1. Tap the pieces that don't work, or **All of it**.
2. Pick a reason: too formal, too casual, colors clash, too warm, in the wash, and so on. Or type it in your
   own words ("these shoes pinch", "never wear the red tee with jeans").
3. **Send.** Some things happen right away, like taking a piece out or saving a never-pair, and you can
   **Undo** them. Anything else comes back as **"Save this rule?"**. Nothing is saved until you tap **Save**,
   and **Edit** lets you change it first.

Then **Show the next outfit**.

**Rules** (on the Outfit tab) lists everything it has learned. Tap a rule to edit it, or swipe to delete it.

## 4. Favorites, Forgotten and past wears

- **Favorites:** every outfit you liked, newest first. Tap one to see it and log it as worn again. Swipe to
  remove it.
- **Forgotten:** pieces you haven't worn in 30+ days, longest first. Good for "what am I ignoring?" or
  "what should I donate?".
- **Settings > Past wears:** what you wore each day. Logged something by mistake? Delete that wear there.

## 5. Settings

- **Repeat windows:** how many days a piece rests after you wear it, per kind (e.g. shirts 10, pants 2,
  shoes 0). 0 means any day.
- **Theme:** Thrift Shop, Back Room or Linen. The app's colors and its pixel-art pictures change right away.
- **Server address:** the computer the app talks to.

On the computer you can run `./setup.sh` again to change your town (weather), birth year or style. Or run
`cd server && python3 -m outfit_buddy.setup_questions`.

## Tips

- Tags wrong? Fix them by hand once and they stay fixed.
- "Not enough clean clothes" means too many pieces are in Laundry or still inside their repeat window.
  Lower a repeat window in Settings, or mark things clean.
- Away from home the app can't reach your closet. That's expected: everything stays on your computer.
