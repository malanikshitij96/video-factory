# Thumbnail (cover) guide

> From 28 December 2026, upcoming videos open on the hook question at full size from the first frame, with no cover
> flash (see README, "Build targets for upcoming videos"). This guide covers recorded talking-head videos such as video 003.

Learned from video 003 (29 Nov 2026). The owner rejected two covers built by `pipeline/cover.py` and made a
better one with an AI image tool from our cover as the starting point. What made it better, and how we work now.

## What a strong cover has

| Element | Strong (owner's video 003 cover) | Weak (our first attempts) |
|---|---|---|
| Expression | Big, genuine smile; eyes engaged with the camera | Neutral face, mouth closed or mid-word |
| Face size | Head about 60% of the frame width, in the top half; shoulders cropped | Head about 40% of the width, lots of body |
| Background | On-topic imagery (green market chart, numbers) that says "money" at a glance, plus a glow behind the head | The room, blurred and tinted |
| Energy | Orange sparks across the frame; a hand gesture in the foreground for depth | Flat, static |
| Lighting | Even, warm skin; crisp detail; a coloured rim light | Phone-video softness |
| Line 1 | Huge white/silver text with a bevel and a 3D drop shadow | White text with an outline |
| Line 2 | Bigger yellow-to-orange gradient text with a dark red 3D extrusion | Gradient text with an outline |
| Key symbol | The "≠" in red-orange, a different colour from its line, so the twist pops | Same colour as the line |
| Chip | Cyan pill with a soft glow, above the text | Flat pill |
| Colour | Complementary: green background against yellow/orange text | Brand teal or purple, low contrast |
| Text area | Lower 40% of the frame, edge to edge, over the body (never the face), inside the 3:4 grid crop | Same area, smaller |

## How we make covers now

1. **Record a cover moment.** At the end of every take, hold 2-3 seconds of a big smile at the camera
   (and optionally a pointing or "hmm?" gesture). A real smile beats any edit, and it removes the
   frame-hunting step.
2. `pipeline/cover.py` exports the best frames (sharp, smiling, watermark-free) and a draft cover in
   our layout with the agreed text, as a reference.
3. The owner turns the draft into the final cover with an AI image tool, using the table above as the brief.
4. `pipeline/cover.py --import <file>` removes the image tool's corner mark (inpainting),
   fits the image to 1080x1920 and saves `final/cover.png`; `finish.py` shows it as the first half-second.

## Rules that stay

- Words: 2 short lines of at most 3 words each, plus an optional chip with the SEO number ("21 LPA vs 18 LPA").
- No AI tool logo, sparkle or name anywhere on the cover or in captions (project rule 7).
- The face stays the owner's own; do not change identity, only light, colour and expression polish.
