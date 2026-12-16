# Closet server API

The closet server runs on your computer and keeps the user's closet: items (one photo each), what they wore
(wears) and settings. The iPhone app is built from this page.

- **Run it:** `cd server && python3 -m outfit_buddy --port 8791 --data ~/.local/share/outfit-buddy`.
  Both flags are optional (those are the defaults). It listens on `127.0.0.1` only; the phone reaches it
  through Caddy.
- **Data dir:** `closet.db` (SQLite), `photos/` and `jobs/` (where Claude runs for tagging), and `worn/` (See it worn
  pictures). Made on first start.
- **Format:** JSON in and out (`Content-Type: application/json`), except photo upload, cut-out upload,
  `GET /photos/NAME`, `GET /items/ID/cutout` and `POST /worn-pictures` (its answer is the picture).
- **Errors:** a 4xx or 5xx status with `{"error": "what is wrong"}`. 400 for a bad value, 404 for no such
  item or path, 405 for a known path with the wrong method, 413 for a body over 25 MB.
- **Dates** are `YYYY-MM-DD` (the desktop's local day). `created` is a local time,
  `YYYY-MM-DDTHH:MM:SS`.

## Items

An item is one piece of clothing with one photo of the user wearing it.

| Field | Meaning |
|---|---|
| `id` | number |
| `kind` | `shirt`, `pants`, `shoes`, `jacket`, `belt` or `watch` (a jacket, belt and watch are optional pieces of an outfit; shirt, pants and shoes are required), or `unknown` for an item added with `kind=auto` that tagging has not named yet ("Needs a kind"). The user sets it by PATCH. The picker and wears skip an `unknown` item until it has a kind. |
| `photo` | the photo's file name |
| `photo_url` | where to fetch the photo: `/photos/<photo>` |
| `has_cutout` | `true` when the item has a cut-out (see [Cut-outs](#cut-outs)), else `false` |
| `tags` | a JSON object; filled by Claude after upload, or by the user (warmth, colors, ...) |
| `tagged_by` | null = never tagged, `"claude"`, or `"user"` once the user changed any tag with PATCH; only the keys in `hand_tags` are protected from Claude now, not all tags |
| `hand_tags` | list of the tag keys the user set by hand (his hand-set tags); a Retag never replaces them; `[]` for none. `"kind"` is in it once the user set the kind by PATCH: then no Retag, Regrade or sweatshirt move changes the kind; PATCH `{"kind": null}` takes it out again |
| `tag_status` | null, `"tagging"` while Claude looks at the photo, `"tagged"`, `"failed"` |
| `tag_error` | why the last tagging failed, else null |
| `status` | `available`, `laundry`, `unavailable` (stained, lent out) or `retired` (hidden, kept) |
| `created` | when it was added |

```json
{
  "id": 1,
  "kind": "shirt",
  "photo": "shirt-3f9a1c2b7d4e8a60.jpg",
  "photo_url": "/photos/shirt-3f9a1c2b7d4e8a60.jpg",
  "has_cutout": false,
  "tags": {"kind": "shirt", "main_color": "navy", "accent_colors": [], "neutral": true,
           "pattern": "solid", "formality": 2, "warmth": 1, "ok_in_rain": true,
           "seasons": ["spring", "summer", "fall"], "vibes": ["casual", "school", "lounge", "outdoors"]},
  "tagged_by": "claude",
  "tag_status": "tagged",
  "tag_error": null,
  "status": "available",
  "created": "2026-12-12T09:30:00"
}
```

### POST /items

Adds an item from a JPEG photo. Answers **201** with the new item, status `available`.

Either a multipart form with fields `kind` and `photo` (the JPEG file):

```
curl -F kind=shirt -F photo=@shirt.jpg http://127.0.0.1:8791/items
```

or the raw JPEG as the body, with the kind in the query:

```
curl -H 'Content-Type: image/jpeg' --data-binary @shirt.jpg 'http://127.0.0.1:8791/items?kind=shirt'
```

400 when `kind` is missing or unknown, or the photo is missing or not a JPEG. `kind=unknown` is refused (400).

After the 201 the server tags the photo in the background (see [Tagging](#tagging)). The answer has
`tag_status: "tagging"` and empty tags. Poll `GET /items/ID` until `tag_status` is `tagged` or `failed`.

#### Bulk add: kind=auto

`kind=auto` adds a photo without saying what it is, for bulk adds. Claude names the kind when it tags the photo:

```
curl -F kind=auto -F photo=@photo.jpg http://127.0.0.1:8791/items
```

```
curl -H 'Content-Type: image/jpeg' --data-binary @photo.jpg 'http://127.0.0.1:8791/items?kind=auto'
```

The item is saved with `kind` `unknown` (its photo name starts with `item-`). Tagging then sets `kind` to
what Claude sees (`tags.kind`), and the item is a normal item. If Claude cannot tell (it replies `unknown`),
or tagging fails or is off, the item stays `unknown`. A Retag of an `unknown` item can still name it. Tagging
never changes a kind that is already `shirt`, `pants`, `shoes`, `jacket`, `belt` or `watch`, with one exception: when Claude names a sweatshirt or hoodie (subkind `sweatshirt` or `hoodie`) for an item of kind `shirt`, tagging (upload or Retag) moves it to kind `jacket`, because a sweatshirt or hoodie is a layer worn over a shirt. The user's own hand-set subkind wins: a shirt they set to `sweater` stays a shirt. A moved item's `also_as` `jacket` is cleared, since a jacket's `also_as` may only name the shirt slot. The user can also set the kind by PATCH. A kind the user set that way is kept (F56): it goes into `hand_tags` as `"kind"`, and a Retag,
a Regrade and the sweatshirt move never change it, so the sweatshirt move does not apply to it (see PATCH /items/ID).

### GET /items

All items, oldest first. Optional filters: `?kind=shirt`, `?status=laundry` (both may be given).
`?kind=unknown` lists the items that need a kind ("Needs a kind").

```json
[
  {"id": 1, "kind": "shirt", "photo": "shirt-3f9a1c2b7d4e8a60.jpg",
   "photo_url": "/photos/shirt-3f9a1c2b7d4e8a60.jpg", "has_cutout": false,
   "tags": {"kind": "shirt", "main_color": "navy", "accent_colors": [], "neutral": true,
            "pattern": "solid", "formality": 2, "warmth": 1, "ok_in_rain": true,
            "seasons": ["spring", "summer", "fall"], "vibes": ["casual", "school", "lounge", "outdoors"]},
   "tagged_by": "claude", "tag_status": "tagged", "tag_error": null,
   "status": "available", "created": "2026-12-12T09:30:00"},
  {"id": 2, "kind": "pants", "photo": "pants-0c1d2e3f4a5b6c7d.jpg",
   "photo_url": "/photos/pants-0c1d2e3f4a5b6c7d.jpg", "has_cutout": false,
   "tags": {"kind": "pants", "main_color": "khaki", "accent_colors": [], "neutral": true,
            "pattern": "solid", "formality": 3, "warmth": 2, "ok_in_rain": true,
            "seasons": ["fall", "winter"], "vibes": ["work", "casual"]},
   "tagged_by": "user", "tag_status": "tagged", "tag_error": null,
   "status": "laundry", "created": "2026-12-12T09:31:10"}
]
```

### GET /items/ID

One item (as above), or 404.

### PATCH /items/ID

Changes `tags`, `hand_tags`, `status` and/or `kind`; nothing else can be changed. `tags` **replaces** the whole tags object, so
send all of it. Answers 200 with the changed item.

`kind` is one of `shirt`, `pants`, `shoes`, `jacket`, `belt` or `watch`, or `null` (gives the kind back to Claude, see below); not `unknown` and not `auto`. It changes the kind only: no tags,
and `tagged_by` stays as it was. Use it to name an item that tagging left `unknown`, or to fix a wrong kind. It may be
sent with `tags` and/or `status`.

A PATCH that sends `kind` adds `"kind"` to `hand_tags` (his hand-set kind). If the new `tags` object has a `kind` key, it is set
to the new kind too, also when `tags` is sent in the same PATCH. `"kind"` stays in `hand_tags` when the tags object has no `kind`
key, and a later tags-only PATCH keeps it. While `"kind"` is in `hand_tags`, Claude's reply cannot change the kind (see Tagging).

```json
{"kind": "shirt"}
```

Giving the kind back (F62): `"kind": null` takes `"kind"` out of `hand_tags`, so the next Retag, Regrade or sweatshirt move may
change the kind again. The kind itself does not change, and the other hand-set tags stay. It may be sent with `tags` and/or
`status`; it wins over a `kind` tag in the tags sent beside it (that tag does not make the kind his, and is saved as the item's kind). On an item whose kind
Claude named, it changes nothing.

```json
{"kind": null}
```

Sending `tags` sets `tagged_by` to `"user"`, `tag_status` to `"tagged"` and clears `tag_error`. A status-only
PATCH leaves `tagged_by` as it was.

`hand_tags` may be sent only with `tags`: the list of tag keys the user set himself, even when their values did not
change. Besides those keys, every key that is new or has a changed value becomes a hand-set tag. A key that is
not in the new `tags` drops out of `hand_tags` (a Retag fills it again). A `null` value clears that tag, and the
key stays his.

The F19 tags (`fit`, `material`, `print`, `print_text`, `print_ok_for`, `sleeves`, `collar`, `wrinkles_easily`,
`needs_undershirt`), `damage`, `also_as` and `flags` are checked, and 400 says what is wrong (e.g. `fit` "baggy", a word not in
the `damage` list or `damage` not a list, e.g. `"damage": ["rip"]`, `faded`, `washed` or `distressed` as damage (400 says
`'faded' is a style, not damage: put it in 'style'`), a flag over 40 characters, more than 10 flags,
`hand_tags` without `tags`). `print` "none" clears `print_text` and
`print_ok_for`; `pants` and `shoes` always get `sleeves` and `collar` "none". `also_as` must be `"jacket"` on a shirt or
`"shirt"` on a jacket; `null`, `""` or `"none"` clear it. Anything else is 400 (e.g. `"also_as"` on pants, a number, a list).
`subkind` must be a word from the item's kind's list (see GET /kinds) or `"other"`; spaces become hyphens (`"Dress Pants"`
is `"dress-pants"`), and `null`, `""`, `"none"` or `"null"` clear it. Anything else is 400 (e.g. `"jeans"` on a shirt,
`"other"` on a belt or watch).

A PATCH of `kind` clears a `subkind` the new kind does not list (a shirt's `"flannel"` when it becomes a jacket);
`"other"` stays, except on a belt or watch. A cleared `subkind` is no longer hand-set, so a Retag names one for the new kind.
`cut` must be a word the item's kind takes (`slim`, `regular`, `relaxed`, `oversized` or `athletic` for a shirt, pants
or jacket; `sleek`, `chunky` or `regular` for shoes; none for a belt or watch), or `null`, `""` or `"none"` to clear
it; anything else is 400. A PATCH of `kind` clears a `cut` the new kind does not take, the same way as `subkind`.
`style` must be a list of words (at most 10, each at most 30 characters); spaces become hyphens and repeats drop;
anything else (a string, a number in the list) is 400.

```json
{"status": "laundry"}
```

```json
{"tags": {"kind": "shirt", "main_color": "navy", "accent_colors": [], "neutral": true,
          "pattern": "solid", "formality": 2, "warmth": 1, "ok_in_rain": true,
          "seasons": ["spring", "summer", "fall"], "vibes": ["casual", "school"],
          "fit": "loose", "material": "linen", "print": "none", "print_text": "", "print_ok_for": [],
          "sleeves": "long", "collar": "button-down", "wrinkles_easily": true, "needs_undershirt": false,
          "damage": [], "also_as": null, "subkind": "button-down", "cut": "relaxed",
          "style": ["casual", "preppy"], "flags": ["itchy", "only with boots"]},
 "hand_tags": ["fit", "flags"]}
```

The body above has every tag key a shirt has, since `tags` replaces the whole object. The user's `flags` are sent the same
way: the whole list, every time.

Laundry toggle: `{"status": "laundry"}` and back with `{"status": "available"}`.

400 for an unknown status, a `kind` that is not one of the six (`unknown` and `auto` too), tags that are not an object,
`hand_tags` without `tags` or not a list of keys, an empty body or another field; 404 for no such item.

### DELETE /items/ID

Removes the item, its photo and its cut-out for good. Answers `{"deleted": 1}`. Past wears keep the id. To hide an item
but keep it, PATCH its status to `retired` instead.

## Cut-outs

A cut-out is a PNG of the piece alone on a transparent background, made on the phone. The server keeps it beside
the item's photo in `photos/` as `<photo name without .jpg>.cutout.png`. One per item.

### POST /items/ID/cutout

The body is the raw PNG (`Content-Type: image/png`):

```
curl -H 'Content-Type: image/png' --data-binary @piece.png http://127.0.0.1:8791/items/1/cutout
```

or a multipart form with the PNG in field `cutout`:

```
curl -F cutout=@piece.png http://127.0.0.1:8791/items/1/cutout
```

It must be a PNG, at most 1200 px on each side, and able to be transparent: an alpha channel (RGBA or grey+alpha)
or a `tRNS` chunk. A second POST replaces the cut-out. Answers **200** with the item (`has_cutout: true`).

Errors: 400 for no body, not a PNG, over 1200 px a side, or no transparency; 404 for no such item; 413 for a body
over 25 MB.

### GET /items/ID/cutout

The PNG (`Content-Type: image/png`). 404 when the item has no cut-out or there is no such item.

### DELETE /items/ID/cutout

Removes the cut-out and keeps the item and its photo. Answers **200** with the item (`has_cutout: false`).
404 when the item had no cut-out or there is no such item.

## See it worn

An AI picture of a plain faceless mannequin wearing an outfit. The user asks for it with the app's **See it worn**
button; the server never makes one on its own. The mannequin view stays the true one.

### POST /worn-pictures

The body is JSON with the outfit's item ids: `shirt`, `pants` and `shoes` (required) and `jacket` (optional;
`null` or left out for none). Any other field is a 400.

```
curl -H 'Content-Type: application/json' -d '{"shirt": 7, "pants": 5, "shoes": 3, "jacket": null}' --output worn.png http://127.0.0.1:8791/worn-pictures
```

The server sends the image model each piece's cut-out, or its photo (a 960 px copy) when it has none, plus a
prompt that says to keep each piece as its picture shows it: colors, patterns and prints unchanged, and a zipped
or buttoned jacket stays closed.

Answers **200** with the picture bytes, `Content-Type: image/png` (or `image/jpeg` or `image/webp`, whatever the
model sent).

The picture is kept in the data dir's `worn/` folder, named by the outfit's item ids, e.g. `s3-p5-sh7-j0.png`
(shirt 3, pants 5, shoes 7, `j0` = no jacket). Asking again for the same outfit answers from that file at once
and does not ask the model. When a piece's cut-out is newer than the kept picture, the picture is made again.

The first picture takes 10-60 s. The server waits up to 90 s for the model.

The model is Google Gemini 2.5 Flash Image (`gemini-2.5-flash-image`) through the Gemini API `generateContent`,
about $0.039 a picture. The key is the file `worn-picture.key` in the data dir (one line, `chmod 600`, never in
git), or the env var `OUTFIT_BUDDY_IMAGE_KEY`. `OUTFIT_BUDDY_IMAGE_MODEL` picks another model and
`OUTFIT_BUDDY_IMAGE_API` another API base URL (the tests point it at a fake model).

Errors: 400 for a bad body, a missing shirt, pants or shoes, an item of the wrong kind, or a piece with no photo
or cut-out; 404 for no such item; 502 when the model fails or sends no picture (the error says why, e.g. its quota
message); 503 when there is no key (the error says where to put it).

## Photos

### GET /photos/NAME

The JPEG (`Content-Type: image/jpeg`), NAME as in the item's `photo`. 404 for anything else.

The photo is kept as the app uploaded it: the camera's full resolution (about 4032 x 3024), so tagging's
close-ups show fine weaves. `?size=small` (long side at most 960 px, for lists) or `?size=screen` (at most
1600 px, for the item and outfit screens) answer a smaller upright copy, made with Pillow on each request
and not kept. A photo that already fits, or any photo when Pillow is missing or cannot read it, comes back
as it is. Any other `size` is a 400.

## Wears

A wear is what the user wore on a day: a shirt, pants, shoes and optional jacket, belt and watch (item ids).

### POST /wears

```json
{"shirt": 1, "pants": 2, "shoes": 3, "jacket": 4, "belt": 5, "watch": null, "date": "2026-12-12"}
```

`jacket`, `belt` and `watch` may be left out or `null`; `date` defaults to today and cannot be in the future. Each id must be
an item of that kind (400 otherwise). A two-way piece (`also_as`) is the exception: a shirt whose `also_as` is `"jacket"`
may be sent as `jacket`, and a jacket whose `also_as` is `"shirt"` as `shirt`. The same id as both `shirt` and `jacket`
is 400 (`item N cannot be both the shirt and the jacket`). Other wrong kinds stay 400. Wears always carry `belt` and `watch` (null when not worn); wears recorded before belts and watches existed have them null.
Answers **201**:

```json
{"id": 7, "date": "2026-12-12", "shirt": 1, "pants": 2, "shoes": 3, "jacket": 4, "belt": 5, "watch": null,
 "created": "2026-12-12T07:45:02"}
```

The answer's `id` is the new wear's id, which `DELETE /wears/ID` takes.

### GET /wears?days=N

Wears from the last N days, today included (default 30, at most 3650), newest first. `days=1` is today
only. 400 for anything but a whole number from 1 to 3650. Each wear carries its `id`.

```json
[
  {"id": 7, "date": "2026-12-12", "shirt": 1, "pants": 2, "shoes": 3, "jacket": 4, "belt": 5, "watch": null,
   "created": "2026-12-12T07:45:02"},
  {"id": 6, "date": "2026-12-11", "shirt": 5, "pants": 2, "shoes": 3, "jacket": null, "belt": null, "watch": null,
   "created": "2026-12-11T07:50:40"}
]
```

### DELETE /wears/ID

Undoes a wear when the user changes their mind. The wear is removed for good. Answers **204** with no body. 404
`{"error": "no wear N"}` when there is no such wear, also when it was already deleted. Once deleted, the wear no
longer counts anywhere: GET /wears, the repeat windows, the Forgotten list and the vibe picker's last-worn lines
and "not the same as last worn" check. Nothing else changes; the items stay.

## Settings

### GET /settings

```json
{"repeat_days": {"shirt": 10, "jacket": 4, "pants": 2, "shoes": 0, "belt": 0, "watch": 0},
 "profile": {"born": "1998-06", "gender": "male"}}
```

`profile` is who the picks are for. `born` is a birth date, `YYYY-MM` (the 1st of the month counts) or
`YYYY-MM-DD`; `gender` is `male`, `female` or `other`. The age is never stored: each pick works it out
from `born` on the day, so it moves on the birthday. The picking prompt says who the user is ("a 22-year-old
man") and asks for what someone their age wears now: current menswear, nothing dated or too old for them.

`repeat_days` is the repeat window per kind: how many days after a piece is worn before it can be
picked again (0 means no wait). These are the defaults; belt and watch default to 0 (no limit) and can be changed here like any kind. The no-repeat rules (a later module) read them.

### PATCH /settings

Changes some of them; the rest stay. Days are whole numbers from 0 to 365. Answers with all settings.

```json
{"repeat_days": {"shoes": 1}}
```

```json
{"profile": {"born": "1998-06-15"}}
```

`PUT /settings` does the same as PATCH (keys left out keep their values). A profile change keeps the
keys it leaves out. A bad value (a `born` that is not a past date, an unknown
`gender` or key) is a 400, and then nothing in the request is saved.

## Health

### GET /health

```json
{"ok": true, "version": "0.1.0", "items": 12, "date": "2026-12-12"}
```

## Tagging

After each upload the server runs `claude -p` on the photo in the background. It uses the user's signed-in
Claude account (headless Claude Code, never the API), in `<data dir>/jobs`. At most 2 tagging runs run at
once.

Each tagging run uses the `opus` model at high effort, with a 240 s limit (`tagging.TAG_MODEL`, `TAG_EFFORT`,
`TAG_TIMEOUT`). The tags drive the outfit picks, so Claude takes more care over each photo: formality, cut and
style are judged from the photo, not guessed from the kind. The picker, feedback and other jobs use the account's
default model.

Claude returns these tag keys:

| Key | Meaning |
|---|---|
| `kind` | what Claude sees in the photo: `shirt`, `pants`, `shoes` or `jacket`, or `unknown` when it cannot tell (asked only for a `kind=auto` item). If it differs from the item's kind, the photo may have been uploaded under the wrong kind; for an `unknown` item it becomes the item's kind. For a sweatshirt or hoodie reply naming `shirt` or `jacket`, on a `shirt` or `jacket` item, the saved `kind` is `jacket` whatever Claude said (see Tagging above). When `"kind"` is in `hand_tags` (the user set the kind by hand), the saved `kind` is that kind whatever kind Claude names, with no error (a word that is no kind is still sent back once); the tagging prompt says the kind is fixed. |
| `main_color` | lower-case words, e.g. `navy` |
| `accent_colors` | list of lower-case colors; may be empty |
| `neutral` | `true` or `false` |
| `pattern` | `solid`, `striped`, `plaid`, ... |
| `formality` | whole number 1 to 10: 1 gym wear, 2 lounge or sweats, 3 graphic tee, 4 plain tee or jeans, 5 polo or henley, 6 casual button-up or chinos, 7 oxford shirt with chinos (date night), 8 blazer (church), 9 suit, 10 black tie. Shoes: running shoes 1-2, sneakers 3-4, boots 5-6, loafers 7, dress shoes 8-9 |
| `warmth` | 1 (light) to 5 (heavy); for a jacket the prompt stresses warmth |
| `ok_in_rain` | `true` or `false` |
| `seasons` | list from `spring`, `summer`, `fall`, `winter`; at least one |
| `vibes` | list, at least one: `casual`, `church`, `school`, `date`, `gym`, `work`, `formal`, `outdoors`, `lounge`, `party`, or other words |
| `fit` | `good`, `loose` (baggy, too big), `tight`, `short` (sleeves, hem or legs too short), `long` (too long, bunching), or `unknown` (not worn in the photo: a flat lay, a hanger) |
| `material` | one plain word, e.g. `cotton`, `linen`, `wool`, `denim`, `polyester`, `fleece`, `leather`, `suede`, `knit`. The prompt has Claude let it guide `warmth` (linen and mesh are light, wool and fleece warm) and `ok_in_rain` (suede, canvas and mesh are not) |
| `print` | `none`, `words` (text on it), `logo`, `team` (a sports team), or `graphic` (a picture or design) |
| `print_text` | the words printed on it, at most 60 characters; `""` when none |
| `print_ok_for` | list of the vibes the print suits; `[]` when `print` is `none` |
| `sleeves` | `short`, `long` or `none` (sleeveless); `none` for pants and shoes |
| `collar` | `crew`, `v-neck`, `polo`, `button-down`, `dress`, `hood` or `none`; `none` for pants and shoes |
| `wrinkles_easily` | `true` when it creases and wants ironing or steaming (linen, dress shirts), else `false` |
| `needs_undershirt` | `true` when it is see-through or thin enough to want a shirt under it, else `false` |
| `damage` | list of the damage Claude can see on the piece in the photo or close-ups: `stain`, `hole`, `tear`, `frayed`, `pilling`, `missing-button`, `broken-zipper`, `scuffed`, `worn-sole` or `other`; `[]` for none. Only damage it can see, never a guess. Wear made on purpose (washed, faded, distressed, ripped jeans, a raw hem) is a style, not damage: it goes in `style`, and a damage word `faded`, `washed` or `distressed` is refused. A reply without the key counts as `[]`. Words are lower-cased, repeats dropped, and spaces or underscores become hyphens (`missing button` becomes `missing-button`) |
| `also_as` | `"jacket"` on a shirt that also works open as a layer over another shirt (an overshirt, a flannel, an open button-up, a shacket); `"shirt"` on a jacket that also works on its own as the shirt (a light cardigan, an overshirt); `null` otherwise. A reply without the key, or a value the kind cannot take, reads as `null`. A word other than `shirt`, `jacket`, `none` or `null` makes Claude be asked again |
| `subkind` | what sort of piece it is within its kind, one word from the item's kind's list (GET /kinds), or `"other"` when none fits; `null` for a belt or watch. It is checked against the item's kind (Claude's kind for a `kind=auto` item); a word that kind does not list reads as `"other"`, and a reply without the key as `null`. Spaces become hyphens. Exception: `sweatshirt` or `hoodie` on a `shirt` or `jacket` item, when Claude's `kind` is `shirt` or `jacket`, is checked against `jacket` and kept, not read as `"other"`. When `"kind"` is in `hand_tags`, it is checked against that kind, whatever Claude's `kind` says. The prompt tells close words apart (a sweatshirt, fleece-backed with ribbed cuffs and hem, is a jacket; a lighter crewneck knit is a `crewneck` or `long-sleeve-tee`, a shirt). |
| `cut` | how the piece is made to sit, apart from `fit` (how it fits the user): `slim`, `regular`, `relaxed`, `oversized` or `athletic` for a shirt, pants or jacket; `sleek`, `chunky` or `regular` for shoes; `null` for a belt or watch. Checked against the item's kind like `subkind`; a word that kind does not take, or a reply without the key, reads as `null` |
| `style` | list of the styles it belongs to: `athletic`, `casual`, `streetwear`, `preppy`, `classic`, `workwear`, `outdoor`, `smart-casual`, `dressy`, `formal`, or other plain words; `[]` for none or a reply without the key. Lower-cased, spaces become hyphens (`smart casual` is `smart-casual`), repeats dropped; at most 10 words of at most 30 characters. The worn-look words `faded`, `washed` and `distressed` are styles too (see `damage`) |

`formality` is on the 1-10 scale above. A closet made before that (`closet.db` with a `formality` 1-5 scale) is
moved once, when the server first opens it: every item's `formality` becomes `x * 2 - 1` (1 to 1, 2 to 3, 3 to 5,
4 to 7, 5 to 9). A settings row `formality_scale` = `"10"` marks that it has run, so it never runs twice. A Retag
then gives the finer value.

`flags` is not from Claude: it is the user's own short notes on an item (My notes, e.g. `"itchy"`, `"only with boots"`),
which the outfit picker reads. Claude never sets them. At most 10 flags, each at most 40 characters; set them with PATCH.

Items tagged before F19 have none of the new keys (`fit` and the rest) and keep working: the picker treats a
missing `fit` or `print` as fine. A Retag fills them in.

The user can set `damage` with PATCH /items/ID, the same way as `flags`. Then it is a hand-set tag: a Retag keeps it,
also when they sets it to `[]`. Items tagged before F23a have no `damage` key. They load, PATCH and work; the picker
does not use `damage`. A Retag fills it in.

On every server start, a `faded` word is moved out of each item's `damage` tag and into its `style` words (appended, not added twice, and not added when `style` already has the 10-word maximum; the rest of both lists stays). Once moved, nothing matches, so it runs in effect once. An item whose `damage` was hand-set keeps its damage in `hand_tags`; its `style` hand-set state is not changed. The tagging prompt also says real damage (stain, hole, tear, missing-button, broken-zipper, worn-sole) lowers `formality` a step or two from what the piece would be whole; the picker still never leaves a piece out for damage.

The user can set `also_as` with PATCH /items/ID, the same way as `damage`: it is a hand-set tag, a Retag keeps it, also
when they sets it to `null`. Items tagged before F33 have no `also_as` key. They read as `null`. A Retag fills it in.
A PATCH of `kind` to a kind that cannot take the saved `also_as` (a shirt with `"jacket"` made pants) sets it to `null`.

The user can set `subkind` with PATCH /items/ID the same way: a hand-set tag, kept by a Retag, also when they sets it to
`null`. Items tagged before F24a have no `subkind` key. They load and PATCH; a Retag fills it in.

The user can set `cut` and `style` with PATCH /items/ID the same way: hand-set tags, kept by a Retag. Items tagged
before F29 have neither key. They load and PATCH; a Retag fills them in.

A hand-set tag (one the user set, listed in `hand_tags`) is kept by a Retag, as the next section says.

A reply that is not valid JSON or breaks these rules is sent back to Claude once, with what was wrong.
A second bad reply, a failed run or a 240 s timeout leaves the tags as they were, sets `tag_status` to
`failed` and says why in `tag_error`.

If the server stops while tagging, the next start shows that item as `failed` with
"the server stopped while tagging; retag it".

To run the server with no tagging (no Claude login, or tests), set `OUTFIT_BUDDY_TAGGING=off`: uploads then
leave `tag_status` null, and a retag answers 503.

### POST /items/ID/retag

Runs tagging again in the background. Answers **202** with the item (`tag_status` is `"tagging"`).
A retag while one is already running for that item does not start a second one. 404 for no such item.

The keys in `hand_tags` stay as the user set them, and so does `flags` (any key Claude does not give stays too). Claude
replaces the other keys and fills in the missing ones. A kind the user set by hand (`"kind"` in `hand_tags`) stays too: the item's
kind does not change, and Claude's `kind` is ignored. `tagged_by` stays `"user"` once it is set. Items the user edited
before `hand_tags` existed have all their tags at that time counted as hand-set (done on server start).

```
curl -X POST http://127.0.0.1:8791/items/1/retag
```

### POST /items/retag

Retags a whole kind in the background. The body is `{"kind": "shirt"}`; `kind` is one of `shirt`, `pants`,
`shoes`, `jacket`, `belt` or `watch`. Every item of that kind is queued except retired ones, one tagging run per
item, at most 2 at once, as with uploads. An item already being tagged is not started twice. Hand-set tags and
`flags` stay, as with the per-item retag. A kind the user set by hand stays too: a Regrade never moves that item to another kind,
even when Claude names it differently.

Answers **202** with `{"kind": "shirt", "queued": [1, 2], "items": [...]}`; each item has `tag_status` `"tagging"`.
A kind with no items answers 202 with `"queued": []`. 400 when `kind` is missing or not one of those, or the body
is not a JSON object. 503 when tagging is off (`OUTFIT_BUDDY_TAGGING=off`).

```
curl -X POST -d '{"kind": "shirt"}' http://127.0.0.1:8791/items/retag
```

### GET /kinds

The kinds an item may have, each kind's subkinds, each kind's cuts and the style words, so the app need not
copy the lists. Each subkind list ends in `"other"`; a belt and a watch have no subkinds and no cuts (`[]`).
`"styles"` are the usual style words; the `style` tag may hold other plain words too.

F58 added more words per kind; every word used before stays, so saved items keep theirs, and the new words come after the old ones.

```json
{"kinds": ["shirt", "pants", "shoes", "jacket", "belt", "watch"],
 "subkinds": {"shirt": ["t-shirt", "v-neck", "long-sleeve-tee", "henley", "polo", "button-down", "oxford", "flannel",
                        "dress-shirt", "tank-top", "sweater", "crewneck", "quarter-zip", "mock-neck", "turtleneck",
                        "rugby", "camp-collar", "linen-shirt", "chambray", "graphic-tee", "pocket-tee", "muscle-tee",
                        "jersey", "other"],
              "pants": ["jeans", "chinos", "dress-pants", "joggers", "sweatpants", "shorts", "cargo", "corduroys",
                        "trousers", "pleated-trousers", "khakis", "linen-pants", "track-pants", "carpenter",
                        "cargo-shorts", "chino-shorts", "athletic-shorts", "swim-trunks", "other"],
              "shoes": ["sneakers", "running-shoes", "boots", "chelsea-boots", "dress-shoes", "loafers", "sandals",
                        "slip-ons", "trainers", "high-tops", "derby", "oxford-shoes", "brogues", "boat-shoes",
                        "hiking-boots", "work-boots", "desert-boots", "slides", "other"],
              "jacket": ["denim-jacket", "bomber", "blazer", "rain-jacket", "puffer", "fleece", "parka",
                         "leather-jacket", "overshirt", "cardigan", "coat", "sweatshirt", "hoodie", "windbreaker",
                         "varsity", "field-jacket", "chore-coat", "harrington", "trucker", "quilted", "vest",
                         "puffer-vest", "peacoat", "trench", "topcoat", "anorak", "softshell", "shacket",
                         "track-jacket", "other"],
              "belt": [], "watch": []},
 "cuts": {"shirt": ["slim", "regular", "relaxed", "oversized", "athletic"],
          "pants": ["slim", "regular", "relaxed", "oversized", "athletic"],
          "shoes": ["sleek", "chunky", "regular"],
          "jacket": ["slim", "regular", "relaxed", "oversized", "athletic"],
          "belt": [], "watch": []},
 "styles": ["athletic", "casual", "streetwear", "preppy", "classic", "workwear", "outdoor", "smart-casual",
            "dressy", "formal"]}
```

## Outfits

The picker picks an outfit for a vibe. Claude Code does the picking (`claude -p`, run in the data dir's
`jobs` folder). Every pick is checked by `rules.py` before it is shown.

### POST /outfits

Body:

```json
{"vibe": "church", "with": [3, 14]}
```

`vibe` is a preset (`casual`, `church`, `school`, `date night`, `gym`) or the user's own words. Spaces are tidied.
It is at most 200 characters. Any other field is a 400.

Chosen pieces (`with`): an optional list of item ids. Any kinds may be chosen (shirt, pants, shoes, jacket, belt,
watch), at most one per kind. Every outfit given (the main pick and every alternate) has every chosen piece, in its
own slot or in the slot its `also_as` names. The prompt tells Claude to build the outfit around them: "The user chose shirt
3 and jacket 14 to wear". In the closet list each chosen piece has `"chosen": true` and `can_wear_today: true`.
A pick that drops one is sent back with the broken rule `chosen_piece`, e.g. `the user chose jacket 14 to build the
outfit around: it must be in the outfit`. If no pick keeps them after the retries, the 422 lists `chosen_piece`.

A chosen piece is never left out. It is kept even when its repeat window is running, its fit is off (loose, tight,
short, long), or its print does not suit the vibe. Other rules still apply to it:
warmth, rain shoes, never-pair, and the full-outfit repeats. So a chosen jacket on a hot day can end in a 422 when the
warmth can't fit. A chosen jacket makes every outfit take that jacket: the prompt's jacket line says so, in place of
the usual jacket note, also on a hot day.

`with` is a 400 when:

- it is not a list of item ids: `"with" must be a list of item ids`;
- an id is listed twice: `"with" names an item twice`;
- an id is not in the closet: `"with": there is no item 9999 in the closet`;
- an item is not available (retired, in the laundry or unavailable): `"with": item 7 is retired, so it can't be worn`;
- an item has no kind yet (Needs a kind): `"with": item 5 has no kind yet, so it can't be in an outfit`;
- two items are of one kind: `"with": items 3 and 4 are both a shirt; choose at most one per kind`.

Claude is not run on a 400.

What Claude is sent (tags only, no photos):

- the vibe;
- every available item with its tags, `days_since_worn` (null = never worn) and `can_wear_today` (false while
  its kind's repeat window is still running). Like `damage`, the `kind` tag is left out: the item's own `kind`
  is its slot;
- the weather target from `weather.py`, for the location in the data dir's `settings.json`. With no location,
  the pick goes on without weather;
- each kind's repeat window, the outfits worn in the last 7 days, and the full outfits worn in the last 14 days
  (for the 14-day no-repeat rule);
- liked outfits and recent dislikes (the last 30 days), from the `feedback` table;
- pairings (two pieces) disliked 2 or more times, each with its weight (`0.5 ** dislikes`, see POST /outfits/ID/dislike);
- saved rules and preference notes, from the `rules` table;
- the color rules: at most one bold color or pattern, neutrals go with anything, no clashing patterns, shoes
  match or are darker than the pants for dressy vibes, and browns or blacks for church.

Claude is asked to prefer items not worn in a while.

Jacket: a jacket is required (a pick without one is sent back) when the closet has an available jacket and
either:

- the weather needs a layer (the weather's `layer` flag, a big swing between the high and low, or a warmth
  target starting at 4 or more); or
- the vibe calls for one (church, formal, wedding, interview, funeral) on a day that is not hot.

A hot day is a weather warmth target topping out at 2 or less. On a hot day a jacket vibe takes no jacket, and
the prompt says so. With no forecast, a church vibe still needs a jacket.

Fit and print: the picker leaves some pieces out of a pick. A left-out piece is not in the closet list Claude is
sent, and a pick that uses it anyway is checked as not available:

- an item whose `fit` is `loose`, `tight`, `short` or `long` is left out, unless no piece of a needed kind (shirt,
  pants, shoes; a jacket only when one is required) fits well and can be worn today. Then its kind's bad fits stay in.
  If Claude's picks still break the rules after all the retries (see Checking) and some pieces were left out for a
  bad fit, the picker puts those pieces back in and asks again, up to 3 more Claude runs. `tries` can then reach 6.
- an item with a print whose `print_ok_for` does not include the vibe is left out, when the vibe names a known vibe
  word. Vibe words match as whole words: "work" does not match "workout". A vibe in the user's own words that names none
  is judged by Claude from the tags. A print is a hard limit: no fallback.

The `damage` tag is only a marker for the user: it never leaves a piece out and is not sent to Claude.

When prints leave no available piece of a kind (shirt, pants or shoes) for the vibe, the answer is 409
`"no available shirt has a print that suits this vibe"` (the kind named; several kinds are listed the same way).
Claude is not run.

The prompt asks Claude to follow each item's `flags` (the user's My notes), and to say
in `why` when a piece has `wrinkles_easily: true` (may need ironing or steaming) or `needs_undershirt: true`. A pick
that uses a left-out piece is sent back as a broken rule, e.g. `shirt 3 is left out: it does not fit well` or
`shirt 3 is left out: its print is not for this vibe`.

Two-way pieces (`also_as`): a piece may be picked in the slot its `also_as` names, never as both shirt and jacket in one
outfit. Such a pick breaks the rule `same_piece_twice`: `item 3 is both the shirt and the jacket: a piece fills one slot`.
Its repeat window is the window of the slot it was worn in. A piece worn as a jacket 5 days ago uses the jacket window
(4 days), so it may be the shirt today. A piece worn as the shirt keeps the shirt window (10 days), even when picked as
the jacket. The broken rule then reads e.g. `jacket 12 was worn as a shirt 5 days ago; a piece worn as a shirt can't be
worn again within 10 days`. `can_wear_today` in the closet list follows the same rule. A two-way piece counts toward
"the closet has a jacket" and toward the 409 check of needed kinds. Its fit counts in the slot it can fill, when
deciding which bad fits stay in.

Checking: every pick (the main one and the alternates) is checked by `rules.py` (ids, kind, availability,
same as last, the 14-day full repeat, the per-kind repeat window, warmth, rain shoes, never-pair) and by the
jacket rule, the dress shoes rule and the belt rule. A belt or watch is checked like a jacket: it must be an item of its own kind, available, and outside its kind's repeat window. The full-outfit repeat checks (same as last, 14-day full repeat) compare only shirt, pants, shoes and jacket, so adding or swapping a belt or watch does not make a worn outfit new.

Dress shoes (`dress_shoes`): when the vibe's formality range tops out at 5 or below (laid-back 3-5, lounge 1-3, outdoors 2-5, gym and athletic 1-2, hike 1-4, or the user's own words that name one of these), an outfit's shoes count as dress shoes when their subkind tag is `dress-shoes`, or their formality is above the range's top. Such an outfit breaks the rule, e.g. `shoes 78 are dress shoes: laid-back wants formality 3-5, so pick shoes in that range`. The shoes the user chose ("with") are exempt, and so is a closet with no available shoes in the range (not dress shoes, not below the range) that can be worn today, so a pick still gets an outfit. Casual (1-6), dressier vibes, and own words that name no formality keep dress shoes allowed.

Belt (`needs_belt`): when the outfit's pants have belt loops (subkind tag `jeans`, `chinos`, `dress-pants`, `trousers`, `pleated-trousers`, `khakis`, `cargo`, `corduroys`, `carpenter`, `cargo-shorts` or `chino-shorts`) and the closet has an available belt that can be worn today, `belt` must not be null; an outfit without one breaks the rule and goes back to Claude like the other broken rules, e.g. `pants 5 are jeans, which have belt loops: add a belt that goes with the shoes`. Pants the user chose ("with") are not exempt: chosen belt-loop pants still need a belt. No belt is required with joggers, sweatpants, track-pants, athletic-shorts, swim-trunks, plain shorts, linen-pants or untagged pants, nor when the closet has no usable belt (none available, or none that can be worn today), so a pick still gets an outfit. The prompt says the belt is required with such pants. The watch stays optional.

If any pick (main or alternate) breaks a rule, or fewer than 3 different valid outfits came back,
the broken rules (or "not enough different outfits") go back to Claude, up to 2 more times. Then:

- Claude's first valid main pick (from any try) is shown;
- else the best valid outfit seen (the one whose pieces were not worn for the longest).

Optional rules (`soft_rules`): the prompt also holds the optional fashion rules 11-17 of `docs/fashion-rules.md` (color
wheel pairings, the 60-30-10 split, one statement piece, light and dark contrast for skin tone, mixed textures, seasonal
palettes, the third piece), asked as "weigh each of these". The server does not check them and never sends a pick back
for breaking one. Claude marks each optional rule for every outfit (the main one and each alternate) in the outfit's
`soft_rules` key of its reply. If an outfit to be shown is missing a mark (or has a "not met" with no reason), the
server asks Claude again, like a broken rule, within the same retry limit (up to 2 more times; the retry prompt has a
line like `- (shirt 2, pants 4, shoes 7): no mark (or a "not met" with no reason) for optional rule 14`). After the retries the outfit is shown anyway with the marks it has. A missing mark is
never an error and never a 422, but it can raise `tries`. Marks are not saved with the outfit: they are only in this
answer.

Variety (three directions): the prompt asks for the main pick and the 2 alternates to be three clearly different
looks within the vibe's formality: e.g. one dressed up with the dressiest shoes in the vibe's range (dress shoes only when the range allows them), one everyday with sneakers, one relaxed
with a tee. The server checks the set, and each rule applies only when the closet has the pieces for it:

- no two outfits with the same shoes, when there are enough available shoes in the vibe's formality range that
  can be worn today;
- the three shirts are not all the same subkind tag (e.g. three button-downs), when a shirt of another subkind is
  available in range and can be worn today;
- for a vibe whose formality range starts at 4 or below (casual, laid-back, lounge, outdoors, school, night out, or
  own words that map to one), at least one of the three shirts is a tee (t-shirt, v-neck, long-sleeve-tee), when
  a tee in range can be worn today.

Relaxed vibes (B14), checked on each outfit like a broken rule: a piece above the vibe's formality top is sent back
when the closet has one in range for that slot (untagged formality counts as in range), and a vibe topping out at 5
or below (laid-back, lounge, outdoors) takes no button-down, oxford or dress shirt when another shirt in range can be
worn; its dressed-up look is "the dressiest pieces in range".

The user's chosen pieces ("with") are exempt. Shirts with no subkind or "other" are not compared. A set that breaks
this goes back to Claude like broken rules, with a line `- the 3 outfits together: ...`.

Selection: a reply whose own 3 outfits are all valid and varied is shown as it is. Otherwise the rule above applies
(Claude's first valid main pick, else the best valid outfit seen). Alternates: up to 2 other valid outfits, in the
order Claude gave them, with the ones that keep the variety rules first. There can be fewer than 2. If the set is still not varied after the retries, the most varied set is shown. Variety never makes
a pick fail.

Timing: each pick is one Claude job, and `claude.py` itself asks once more when a reply is not usable JSON. So
a request is 1 to 6 Claude runs, each with a 90 s limit. A real pick took about 20 s, and each retry adds about
as much again. The app should wait at least 2 minutes.

A 200 answer:

```json
{"id": 12, "vibe": "church", "with": [3, 14], "outfit": {"shirt": 3, "pants": 5, "shoes": 9, "jacket": 14, "belt": null, "watch": null},
 "why": "The navy shirt you haven't worn yet goes with ...",
 "soft_rules": [{"rule": 11, "mark": "met", "reason": null}, {"rule": 14, "mark": "cant_tell", "reason": "no skin tone stored"}, {"rule": 17, "mark": "not_met", "reason": "no jacket"}],
 "pieces": {"shirt": {...item...}, "pants": {...}, "shoes": {...}, "jacket": {...}},
 "alternates": [{"id": 13, "outfit": {...}, "why": "...", "soft_rules": [...], "pieces": {...}}],
 "weather": {"high": 58, "low": 36, "feels_like": 47, "rain_chance": 10, "warmth": [3, 5], "rain": false, "layer": true, "notes": ["..."]},
 "tries": 1}
```

- `pieces` are full items (with `photo_url`) for each kind present. `jacket` is null, and missing from
  `pieces`, when there is none.
- `outfit` has `belt` and `watch` keys too, null for now (the picker starts choosing them in a later task). Outfits saved before still load without them.
- `soft_rules` (on the main outfit and on each alternate) lists Claude's marks for the optional rules 11-17, in rule
  order, marked rules only; a rule Claude never marked is left out, so the list can be empty. `mark` is `met`,
  `not_met` or `cant_tell`; `reason` is a short reason or null. Rule 14 is usually `cant_tell`, because the user's skin
  tone is not stored. The server only checks that each rule has a mark, not what the mark says.
- `weather` is null when there is no forecast.
- `tries` is how many picks Claude was asked for (1 to 6; see Fit and print).
- `with` lists the chosen pieces (`[]` with none). The saved outfit keeps `with`, only when there were chosen pieces.
- Each outfit shown (the main one and each alternate) has its own `id`. It is saved in the `outfits` table, so
  feedback can name it.

Errors:

- 400: a bad body, or a bad `with`.
- 409: the closet has no available shirt, pants or shoes, or none whose print suits the vibe. Claude is not run.
- 422: Claude's picks broke the rules 3 times and no pick was valid:
  `{"error": "Claude's picks broke the outfit rules 3 times; ...", "broken": [{"rule", "kind", "item", "message", "pick"}]}`.
- 502: Claude failed. That is a bad reply twice, a run that failed, a 90 s timeout per run, or no `claude`
  program.

```sh
curl -X POST -H 'Content-Type: application/json' -d '{"vibe": "church"}' http://127.0.0.1:8791/outfits
```

## Feedback

The user rates an outfit the picker showed: its `id` from POST /outfits, or an alternate's `id`. Each feedback route
saves a row, then answers with a fresh outfit for the same vibe, so the app can show the next one.

Every feedback answer (like, dislike and doesnt-work) has:

- `feedback_id`, `outfit_id`, `type`, and `outfit`: a fresh pick, same shape as POST /outfits' 200 answer, with
  the weather looked up again. The rated outfit is never picked again in that reply. The pieces of a proposal
  the user has not confirmed yet are left out of that pick. When the rated outfit was built around chosen pieces, the
  fresh pick keeps the same chosen pieces (`with`), except one no longer available (set aside for the pick, in the
  laundry, or retired since), which is dropped.
- If no outfit can be picked, the feedback is still saved: status 200, `outfit` null, and
  `outfit_error: {"status": 422|409|502, "error": "...", "broken"?: [...]}` (the same causes as POST /outfits).

Timing: as POST /outfits, plus one Claude run for `other`. The app should wait at least 2 minutes.

### POST /outfits/ID/like

No body, or `{}`. Any field is a 400.

Saves the outfit as a favorite. Liked outfits go into the next picks ("The user likes these"). The outfit then shows
on GET /favorites. The like row keeps every piece, belt and watch too.

Errors: 400 for a field in the body; 404 for no such outfit id.

```sh
curl -X POST http://127.0.0.1:8791/outfits/12/like
```

### GET /favorites

No body. Answers 200 with the favorites list: a JSON array of the outfits the user liked, newest like first. Each
outfit appears once; liking it again moves it to the top. Empty list `[]` when none.

Each entry:

- `outfit_id`, `vibe`, `why`
- `ids`: the item ids as they were when liked, `{"shirt": 3, "pants": 7, "shoes": 9, "jacket": null, "belt": null, "watch": null}`.
  A kind the outfit has none of is null. A favorite liked before belts and watches existed still loads, with `belt` and `watch` null.
- `liked`: the day of the latest like, `YYYY-MM-DD`

Example entry: `{"outfit_id": 12, "vibe": "casual", "why": "...", "ids": {"shirt": 3, "pants": 7, "shoes": 9, "jacket": null, "belt": null, "watch": null}, "liked": "2026-12-12"}`

This is the shape the iPhone app keeps for each favorite, so the app can rebuild its favorites list from the
server after a reinstall. If the saved outfit is gone, the entry still lists its pieces, with `vibe` and `why`
empty. Dislikes and doesn't-work feedback never show. An outfit taken off with `DELETE /favorites/OUTFIT_ID` does not show until it is liked again. Other methods on /favorites: 405.

```sh
curl http://127.0.0.1:8791/favorites
```

### DELETE /favorites/OUTFIT_ID

No body, or `{}`. Any field is a 400.

Takes the outfit off the favorites list. It saves an `unlike` feedback row. After that, GET /favorites no longer lists
the outfit, and the picker's "The user likes these" no longer includes it. Liking it again (`POST /outfits/ID/like`) puts it
back on top.

A 200 answer is `{"deleted": 12}`, the outfit id.

Errors:

- 404 when the outfit is not on the favorites list: never liked, already removed, or no such id. Nothing is saved then.
- 400 when the body has a field.

This is for the iPhone app, which lets the user remove a favorite. Without this route, a favorites list rebuilt from the
server would bring the removed outfit back.

```sh
curl -X DELETE http://127.0.0.1:8791/favorites/12
```

### POST /outfits/ID/dislike

No body, or `{}`. Any field is a 400.

Taste only: nothing is retired and no rule is saved. Each pair of pieces in the outfit is a pairing. Its
`dislikes` counts every dislike ever, and its `weight` is `0.5 ** dislikes`: 1 never disliked, 0.5 once, 0.25 twice.

A 200 answer adds `pairings`:

```json
{"feedback_id": 8, "outfit_id": 12, "type": "dislike",
 "pairings": [{"items": [3, 5], "dislikes": 2, "weight": 0.25}, {"items": [3, 9], "dislikes": 1, "weight": 0.5}],
 "outfit": {...}}
```

Pairings disliked 2 or more times go into the picker prompt with their weight ("avoid this pairing most"). When
the picker falls back to the best valid outfit, such a pairing lowers that outfit's score. Recent dislikes (the
last 30 days) are listed in the prompt as before.

Errors: 400 for a field in the body; 404 for no such outfit id.

```sh
curl -X POST http://127.0.0.1:8791/outfits/12/dislike
```

### POST /outfits/ID/doesnt-work

Body:

```json
{"pieces": ["shirt", "pants"], "reason": "colors-clash", "text": "the blue and the green fight"}
```

- `pieces`: a non-empty list of `shirt`, `pants`, `shoes`, `jacket`, `belt`, `watch`, or `all` (every piece of the outfit).
  Naming `jacket`, `belt` or `watch` when the outfit has none is a 400.
- `reason`: one of `fit`, `damaged`, `stained`, `lent`, `colors-clash`, `patterns-clash`, `too-dressy`,
  `too-casual`, `too-warm`, `too-cold`, `other`.
- `text`: optional, at most 500 characters, spaces tidied. Required for `other`.

Any other field is a 400. What each reason does:

- `fit`, `damaged`: each named piece's status becomes `retired` at once.
- `stained`, `lent`: each named piece's status becomes `unavailable` at once.
- `colors-clash`, `patterns-clash`: a never-pair rule is saved at once for every pair of named pieces. With one
  named piece, that piece is paired with each other piece in the outfit. A pair already saved is not saved twice:
  its rule comes back with `"already": true`.
- `too-dressy` (formality +1), `too-casual` (formality -1), `too-warm` (warmth +1), `too-cold` (warmth -1): the
  tag was wrong (a piece too warm is warmer than tagged). Nothing is made. The change is proposed, and made only on
  POST /rules/confirm. A piece that can't step goes in `skipped`: already at 1 or 10 (formality) or 1 or 5 (warmth), no such tag yet, or shoes, a belt
  or a watch for warmth (they don't count toward warmth).
- `other`: Claude (`claude -p`, 90 s limit) reads the text with the outfit's tags and turns it into one of the
  reasons above (on the named pieces), or into a short preference note. Nothing is made. `understood` is Claude's
  few words. If Claude fails, the proposal is a note with the user's own words, and `claude_error` says why. If the
  reason maps to a tag change that can't step, the proposal falls back to a note.

Answer: `feedback_id`, `outfit_id`, `type` (`"doesnt_work"`), `reason`, `applied`, `proposed`, `skipped`, and
`outfit` (see above). `understood` and `claude_error` come only with `other`.

- `applied`: changes made at once. A status change is
  `{"type": "status", "item": {...item...}, "was": "available", "undo": {"method": "PATCH", "path": "/items/5", "body": {"status": "available"}}}`.
  A rule is `{"type": "never_pair", "rule": {...rule...}}`.
- `proposed`: changes not made yet, each to be sent to POST /rules/confirm. A tag change is
  `{"type": "tag_change", "item": 5, "kind": "shirt", "tag": "formality", "from": 3, "to": 4, "reason": "too-dressy"}`.
  A note is `{"type": "note", "text": "..."}`.
- `skipped`: sentences saying what was not done.

Errors:

- 400: a bad body (empty or unknown `pieces`, `jacket`, `belt` or `watch` when the outfit has none, an unknown `reason`, `text` over
  500 characters or missing for `other`, an unknown field).
- 404: no such outfit id.

```sh
curl -X POST -H 'Content-Type: application/json' -d '{"pieces": ["shirt", "pants"], "reason": "colors-clash"}' http://127.0.0.1:8791/outfits/12/doesnt-work
```

## Rules

Rules are saved preferences: a never-pair (two pieces that must not be worn together) or a note (a preference
in the user's words). The picker reads them (see Outfits). Tag and status changes are item edits, not rules: they do
not show on GET /rules. Undo them with PATCH /items/ID.

### POST /rules/confirm

Body: a proposal sent back from a feedback answer, as it came or edited by the user (for example, a note's text).

- `{"type": "note", "text": "..."}`: at most 300 characters, spaces tidied. Saved as a rule.
- `{"type": "never_pair", "items": [a, b]}`: two different item ids. Saved as a rule. If it already exists, the
  answer has `"already": true`.
- `{"type": "tag_change", "item": 5, "tag": "formality", "to": 4, "from": 3}` (`tag` is `formality` or
  `warmth`, `to` is 1 to 10 for formality, 1 to 5 for warmth): the tag is set and becomes a hand-set tag of the user's (`tagged_by` is `"user"`; a later
  retag never replaces that key). 409 if the tag is no longer `from`.
- `{"type": "status", "item": 5, "status": "retired"}` (or `"unavailable"`): the status is set.

Answer: 201 `{"type", "rule": {...}}` for a new rule; 200 for an existing never-pair, a tag change, or a status
change. A status change answers `{"type", "item", "was", "undo"}`.

Errors: 400 for a bad proposal; 404 for an unknown item; 409 for a tag change whose `from` is stale.

```sh
curl -X POST -H 'Content-Type: application/json' -d '{"type": "note", "text": "Loose shirts on date nights"}' http://127.0.0.1:8791/rules/confirm
```

### GET /rules

A list of rules, oldest first:

```json
[{"id": 3, "created": "2026-12-12T10:02:00", "type": "never_pair", "items": [3, 5], "reason": "colors-clash", "outfit_id": 12, "pieces": [...]},
 {"id": 4, "created": "2026-12-12T10:05:00", "type": "note", "text": "Loose shirts on date nights"}]
```

`reason` and `outfit_id` are there when the rule came from a feedback reply. `pieces` lists the items that still
exist.

```sh
curl http://127.0.0.1:8791/rules
```

### PATCH /rules/ID

A note changes only `text`. A never-pair changes only `items`. Any other field is a 400. Answer: the rule.

Errors: 400 for another field or an empty body; 404 for an unknown rule or item.

```sh
curl -X PATCH -H 'Content-Type: application/json' -d '{"text": "Loose shirts on date nights, no ties"}' http://127.0.0.1:8791/rules/4
```

### DELETE /rules/ID

Answer: `{"deleted": 4}`.

Errors: 404 for an unknown rule.

```sh
curl -X DELETE http://127.0.0.1:8791/rules/4
```

## For later modules

Feedback is in `server/outfit_buddy/feedback.py`. It writes the `feedback` rows
`{"type": "like"|"dislike"|"doesnt_work", "outfit_id": N, "shirt", "pants", "shoes", "jacket", ...}` and the
`rules` rows `{"type": "never_pair", "items": [a, b], ...}` or `{"type": "note", "text": "..."}`. The picker reads
likes, dislikes, disliked pairings and saved rules through `feedback.taste()` and `feedback.saved_rules()`.
`picker.get_outfit(closet, id)` reads a saved outfit.

Later modules add their routes with `app.register(method, pattern, handler)` in `server/outfit_buddy/app.py`, and
each adds its own section here.
