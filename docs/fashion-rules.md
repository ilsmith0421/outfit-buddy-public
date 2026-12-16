# Basic men's fashion rules for Outfit Buddy's picker

Research task R2 (the user, 2026-12-13: the picker pairs pants and a shirt of the same color and makes other simple
mistakes). Each rule is one line: the rule, why, a source, and a mark for whether the picker can check it.

**Marks**
- **code**: the server can check it from the user's item tags (`main_color`, `accent_colors`, `neutral`, `pattern`,
  `formality`, `subkind`, `material`, `cut`, `style`, `seasons`) in `rules.check()` or `picker_broken()`, and send a
  broken outfit back to Claude (the way `MAX_RETRIES` already works).
- **prompt**: too fuzzy for a tag check; it can only be stated in the Claude prompt (`COLOR_RULES` / `STYLE_RULES`
  in `server/outfit_buddy/picker.py`).
- **partial**: a code check catches the clear cases; the rest stays in the prompt.

**Status** says what the picker has today. *Existing* = already in `COLOR_RULES` / `STYLE_RULES` (prompt only; no
rule in `rules.py` checks any of them: `rules.check()` covers only unknown pieces, kind, availability, repeats,
warmth, rain shoes and saved never-pair rules, and `picker_broken()` only the jacket need). *New* = not there at all.

**How the sources were checked.** Pages were fetched on 2026-12-13 (all returned 200). I read the passages that
back the belt/shoes, denim-on-denim, pattern-scale and complementary-color rules. For the other rules the linked
page is the closest reputable guide I could reach; the claim is standard menswear convention, and the page was
not read line by line. Treat those links as "where to read more", not as a quote.

## 1. REQUIRED rules (every outfit must follow)

| # | Rule | Why | Source | Check | Status |
|---|------|-----|--------|-------|--------|
| 1 | Shirt and pants are not the same color. Exception: a deliberate tonal look where the two differ clearly in shade (about two steps lighter or darker) or texture. | Same color, same shade reads as a mistake or a uniform; contrast gives the outfit shape. | [Effortless Gent: matching colors](https://effortlessgent.com/tips-for-matching-colors-outfit/) (contrast and darker-shade advice) | **partial**: code flags equal `main_color` on shirt and pants unless `material` or `pattern` differ (a different `formality` is not contrast); "same shade" needs a shade tag the closet lacks (see follow-ups) | New |
| 2 | The belt matches the shoes in color family and leather: brown with brown, black with black; casual canvas or woven belt with sneakers. | The eye sees belt and shoes together at the waist and feet; a mismatch looks unplanned. | [Effortless Gent: match belt and shoes](https://effortlessgent.com/match-belt-shoes-guide/) | **code**: belt and shoes `main_color` in the same family (black/black, brown shades); skip when the shoes are sneakers or the belt is not leather (`material`) | Existing (prompt line in `STYLE_RULES`; not checked in code) |
| 3 | Black and brown are not mixed in leather: black shoes get a black belt (and watch strap), brown gets brown. Black pants with brown shoes only as a deliberate casual look. | Black and brown leathers clash and look like a mistake. | [Effortless Gent: match belt and shoes](https://effortlessgent.com/match-belt-shoes-guide/) | **partial**: code compares belt/shoe/watch leather colors; "deliberate casual" is prompt-only | Existing for church only (`COLOR_RULES`), New for all vibes |
| 4 | At most one loud pattern; two patterns must differ in scale (large with small) and the rest stays solid. | Two busy patterns compete for attention and fight each other. | [The Modest Man: how to mix patterns](https://www.themodestman.com/how-to-mix-patterns/) (vary the scale) | **partial**: code counts items whose `pattern` is not solid and flags 2 or more unless one is a small-scale or subtle pattern; "scale" is not tagged | Existing as "no two clashing patterns" (prompt only) |
| 5 | Formality of all pieces within one step (no 1 beside a 3). | A hoodie with dress shoes or a blazer with running shoes looks off. | no single source read; standard dress-code logic | **code**: max `formality` minus min over the outfit is at most 1 | Existing in `STYLE_RULES` (prompt only); the number is easy to move into `rules.py` |
| 6 | Shoes fit the pants: no dress shoes with shorts or joggers (socks are not tagged, so "no tall socks with shorts" and "no-show socks with loafers" stay in the prompt); no sandals with a jacket or dressy vibe; no running shoes with a blazer. | Shoe and bottom sit at the same level; a pairing across levels is the commonest "simple mistake". | [The Modest Man: how to wear shorts](https://www.themodestman.com/how-to-wear-shorts/) (loafers, sneakers or similar casual shoes with shorts) | **code**: `subkind` pairs (shorts with dress-shoes/chelsea-boots, joggers or sweatpants with dress-shoes/loafers, blazer with running-shoes/sandals) | Partly in `STYLE_RULES` as "No hoodie or joggers with dress shoes, no blazer with running shoes" (prompt only); shorts are New |
| 7 | Denim on denim only when the washes clearly differ (dark with light, jacket vs jeans). | Near-identical denim reads as a failed matching set. | [The Modest Man: denim on denim](https://www.themodestman.com/denim-on-denim/) ("wear different shades") | **partial**: code flags jeans plus a denim top or jacket (`subkind` jeans, denim-jacket; `material` denim) with the same `main_color`; "wash" is a color-name guess | New |
| 8 | A jacket goes with the other colors, and the one bold color or pattern is not repeated across the jacket, shirt and pants. | Layers are read as one outfit, so a clash shows even more. | [Effortless Gent: matching colors](https://effortlessgent.com/tips-for-matching-colors-outfit/) | **prompt** | Existing (`COLOR_RULES` last line) |
| 9 | A tight athletic piece (shorts, tank, running shoes) is not worn beside a dress piece; the athletic and the dressy sets stay apart. | Same logic as 5 and 6, for the style families. | No single source read; standard dress-code logic | **code** via `style` tags that are adjacent (already stated in `STYLE_RULES`) | Existing (prompt only) |
| 10 | The shoes are not lighter than the pants for a dressy vibe (match or darker). | Dark shoes ground a dressy outfit. | No single source read; common tailoring advice | **partial**: color lightness is not tagged, but black/navy/brown shoes are always safe | Existing (prompt only) |

## 2. OPTIONAL rules (improve an outfit; not enforced)

| # | Rule | Why | Source | Check | Status |
|---|------|-----|--------|-------|--------|
| 11 | Color wheel pairings: neutrals with anything; complementary colors (blue and orange) only with one a darker shade. | Pure complementary colors are high contrast; a dark shade tames them. | [Effortless Gent: matching colors](https://effortlessgent.com/tips-for-matching-colors-outfit/) | **prompt** | New (only "neutrals go with anything" exists) |
| 12 | The 60-30-10 split: about 60% a base color, 30% a second, 10% an accent. | Gives balance without thought. | [Effortless Gent: matching clothes](https://effortlessgent.com/match-clothes-like-a-pro/) (guide; the 60-30-10 wording not found in the page text I read) | **prompt** | New |
| 13 | One statement piece per outfit; the rest quiet. | Gives the eye one place to land. | [The Modest Man: how to mix patterns](https://www.themodestman.com/how-to-mix-patterns/) | **partial**: code counts non-`neutral` `main_color` plus patterns | Existing ("one bold color or pattern", prompt only) |
| 14 | Light and dark contrast fit the wearer's skin tone (dark top with light pants for pale skin, and so on). | Contrast against skin makes a face look sharper or washed out. | none verified; [Effortless Gent: matching colors](https://effortlessgent.com/tips-for-matching-colors-outfit/) is the nearest guide | **prompt** (the user's skin tone is not stored) | New |
| 15 | Mix textures (knit with cotton, denim with wool) so a solid-color outfit does not look flat. | Texture is the "pattern" of a plain outfit. | [Effortless Gent: matching clothes](https://effortlessgent.com/match-clothes-like-a-pro/) (texture matching is named in its intro) | **partial**: `material` differs between pieces | New |
| 16 | Seasonal palettes: earth tones and heavy fabrics in fall and winter; light colors and linen in summer. | Fits the weather and the time of year. | [The Modest Man: layering](https://www.themodestman.com/how-to-layer-without-looking-bulky/) is about layers, not palettes; no palette source read | **partial**: `seasons` and `material` already used | Existing (materials and `seasons` in `STYLE_RULES`); colors by season New |
| 17 | The third piece: a jacket, overshirt or cardigan makes a plain shirt-and-pants look finished. | Layers add depth and shape. | [The Modest Man: layering](https://www.themodestman.com/how-to-layer-without-looking-bulky/) | **code** (jacket choice); the vibe or weather already requires one in `picker_broken()` | Partly existing (needed jacket); "for style" New |

## 3. What this means for the picker

1. Today **every** fashion rule is prompt-only. The two code paths (`rules.check()`, `picker_broken()`) never look at
   color, pattern or formality, so Claude can pair a navy shirt with navy pants and nothing sends it back.
2. The clearest code checks (add to `rules.py`, same shape as `check()` returning a broken-rule dict, then picked up
   by the existing retry loop): **1** same color shirt/pants, **2/3** belt-shoe-watch leather, **5** formality spread,
   **6** shoe-and-bottom `subkind` pairs, **4** two non-solid patterns, **7** denim on denim.
3. The optional rules 11 to 17 stay in the prompt (the partial marks need tags the closet lacks); rules 11 to 15
   add a few lines to `COLOR_RULES`. Rules 8, 9 and 10 stay prompt-led; their code marks are weak.
4. Where the code goes: a new module `server/outfit_buddy/fashion.py` (as in follow-up F54), called from the pick's
   broken-rules step; not inside `rules.check()`.

## 4. Open gaps

- The closet has no shade tag (light/mid/dark) and no color-family list, so rules 1, 2, 7 and 10 can only be matched
  by color name. A small color-family table in `rules.py` (navy, black, grey, brown, tan ...) would do.
- Rules 12 and 14 (60-30-10, skin tone) have no verified source here, and only two sites were used (Effortless Gent,
  The Modest Man), no tailor; they are marked as weak. The 60-30-10 wording is also commonly credited to interior design.
- Rule 5, 9 and 10 have no single menswear page behind them; they are standard dress-code logic.

## 5. Follow-up tasks

F54 (code checks for rules 1 to 7, in `fashion.py`) and F55 (prompt lines for rules 11 to 17).
